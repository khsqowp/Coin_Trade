"""Z70 runner: tradable sector-ETF test of the Z69 replicated momentum cells. Spec: z70_prereg.md (commit 4ae4e36).
Imports z67_run and z68_run for the cell grammar, simulator, exposure-matched benchmark, nulls and year concentration.
Only the universe (nine SPDR sector ETFs), the regime signal (SPY), the eras and the cost levels differ from Z69."""
from __future__ import annotations

import hashlib
import json
import os
import sys

os.environ.setdefault("FF_FILE", "/home/noroot/CODE/Coin_Trade/trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import z67_run as z  # noqa: E402
import z68_run as z68  # noqa: E402

ETF_FILE = z.TD / "external/equities/us/yahoo_daily_us_etf.parquet"
PANEL_DIR = z.TD / "external/us_sector_etf_z70"
OUT = z.TD / "z70_out"
SECTORS = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
MKT = "SPY"
START = "1998-12-22"
E1_END = "2008-12-31"
BURN = 253
COST_BASE, COST_STRESS = 0.0003, 0.0010
BEAR = {"E1": ("2000-03-01", "2002-10-31"), "E2": ("2007-10-01", "2009-03-31")}
SEED = 20261220
KS = (round(1 * 9 / 10), round(3 * 9 / 10))  # MOM1 -> top-1, MOM3 -> top-3 of 9 sectors
PREREG_CELLS = [
    "T200|c0.5|MOM1_L12|VT0.15", "T200|c0.5|MOM3_L12|VT0.1", "T200|c0.5|MOM3_L12|VT0.15",
    "T200|c1.0|MOM1_L12|VT0.15", "T200DD|c0.5|MOM1_L12|VT0.15", "T200DD|c0.5|MOM3_L6|VT0.1",
    "T200DD|c0.5|MOM3_L12|VT0.1", "T200DD|c0.5|MOM3_L12|VT0.15", "T200DD|c1.0|MOM1_L6|VT0.1",
    "T200DD|c1.0|MOM3_L12|VT0.1", "T200DD|c1.0|MOM3_L12|VT0.15"]


def parse_cell(name):
    det, c, sel, vt = name.split("|")
    return z.DETS.index(det), float(c[1:]), z.SELS.index(sel), {0.1: 0, 0.15: 1}[float(vt[2:])]


PC = [parse_cell(n) for n in PREREG_CELLS]
assert all(z.cell_name(*p) == n for p, n in zip(PC, PREREG_CELLS))
D11 = np.array([p[0] for p in PC])
C11 = np.array([p[1] for p in PC])
S11 = np.array([p[2] for p in PC])
V11 = np.array([p[3] for p in PC])


def load_prices():
    cut = pd.Timestamp(z.CUT).to_pydatetime()
    df = pd.read_parquet(ETF_FILE, columns=["ticker", "date", "adj_close"],
                         filters=[("ticker", "in", SECTORS + [MKT]), ("date", "<=", cut)])
    px = df.pivot(index="date", columns="ticker", values="adj_close").sort_index()
    z.assert_cut(px.index)
    return px[SECTORS + [MKT]]


def sel_weights(C, R, s, ks):
    """Z69 selection layout with k parameterised. The LV3 slot is not used by the 11 cells."""
    n = R.shape[1]
    W = np.zeros((len(z.SELS), n))
    W[0] = 1.0 / n
    j = 1
    for k in ks:
        for L in (3, 6, 12):
            r = C[s] / C[s - 21 * L] - 1.0
            W[j, np.argsort(-r)[:k]] = 1.0 / k
            j += 1
    vol = R[s - 251: s + 1].std(axis=0, ddof=1)
    W[7, np.argsort(vol)[:3]] = 1.0 / 3
    return W


def targets(R, flags, sig_idx, ks=KS):
    """Causal: decision s uses rows <= s only. flags is n x 4 (z67 DETS order), aligned to rows of R."""
    C = np.cumprod(1.0 + R, axis=0)
    K = len(sig_idx)
    SW = np.zeros((K, len(z.SELS), R.shape[1]))
    E = np.zeros((K, len(z.SELS), len(z.VTS)))
    F = np.zeros((K, 4), dtype=bool)
    for k, s in enumerate(sig_idx):
        W = sel_weights(C, R, s, ks)
        vol_p = (R[s - 62: s + 1] @ W.T).std(axis=0, ddof=1) * np.sqrt(252)
        SW[k] = W
        for v, vt in enumerate(z.VTS):
            E[k, :, v] = np.minimum(1.0, vt / np.maximum(vol_p, 1e-12))
        F[k] = flags[s]
    return SW, E, F


def decisions(D):
    per = np.asarray(D.to_period("M"))
    idx = np.nonzero(per[:-1] != per[1:])[0]
    return idx[idx >= BURN]


def era_cut(D):
    return int(np.searchsorted(D.values, np.datetime64(E1_END), side="right")) - 1


def era_inputs(key, sig_all, e1):
    """E1: rows 0..e1. E2: rows e1.. (the 2008-12-31 close opens E2). Returns row slice, mask on sig_all, relative decisions."""
    if key == "E1":
        m = sig_all < e1
        return slice(0, e1 + 1), m, sig_all[m]
    m = sig_all >= e1
    return slice(e1, None), m, sig_all[m] - e1


def observe(key, A, rm, rf, dates, TW, sig, cost=COST_BASE):
    s0 = int(sig[0])
    m, f, dts = rm[s0 + 1:], rf[s0 + 1:], dates[s0 + 1:]
    r, rb, _, _ = z68.run_block(A, TW, sig, rm, rf, cost)
    rs, rbs, _, _ = z68.run_block(A, TW, sig, rm, rf, COST_STRESS)
    pc, pb, pm = z.perf(r, m, f), z.perf(rb, m, f), z.perf(m[None, :], m, f)
    pcs, pbs = z.perf(rs, m, f), z.perf(rbs, m, f)
    dSv, clip = z68.vol_matched(r, m, f, rm, rf, sig, cost)
    _, traded = z.simulate(A, TW, sig, 0.0)
    b0, b1 = BEAR[key]
    mask = np.asarray((dts >= pd.Timestamp(b0)) & (dts <= pd.Timestamp(b1)))
    assert mask.sum() > 0, "bear window outside era " + key
    ex = r - f[None, :]
    dd = np.sqrt((np.minimum(ex, 0.0) ** 2).mean(axis=1))
    share3, fracpos = z68.year_conc(r, rb, dts)
    return {"n_eval": int(len(m)), "first": str(dts[0].date()), "last": str(dts[-1].date()), "K": int(len(sig)),
            "dS": (pc["sharpe"] - pb["sharpe"]).tolist(), "dC": (pc["calmar"] - pb["calmar"]).tolist(),
            "dS_stress": (pcs["sharpe"] - pbs["sharpe"]).tolist(), "dC_stress": (pcs["calmar"] - pbs["calmar"]).tolist(),
            "dSv": dSv.tolist(), "vol_clipped": int(clip),
            "DR": ((z.mdd_of(r[:, mask]) - z.mdd_of(rb[:, mask])) * 100.0).tolist(),
            "turnover_2way_per_yr": (traded / len(m) * 252).tolist(),
            "share3": share3.tolist(), "fracpos": fracpos.tolist(),
            "cell": {k: v.tolist() for k, v in pc.items()}, "bench": {k: v.tolist() for k, v in pb.items()},
            "spy_hold": {k: float(v[0]) for k, v in pm.items()},
            "sortino_cell": (ex.mean(axis=1) / dd * np.sqrt(252)).tolist(),
            "ebar": z68.run_block(A, TW, sig, rm, rf, cost)[2].tolist()}


def null_dS(A, rm, rf, TW, sig, B, rng):
    K, C = TW.shape[0], TW.shape[1]
    out = np.empty((B, C))
    for b0 in range(0, B, z68.CHUNK):
        n = min(z68.CHUNK, B - b0)
        js = rng.integers(z68.MIN_SHIFT, K - z68.MIN_SHIFT, size=n)
        out[b0: b0 + n] = z68.dS_block(A, z68.rot_targets(TW, js), sig, rm, rf, COST_BASE).reshape(n, C)
    return out


def stages(eras, p_c):
    E = list(eras.values())
    n = len(PREREG_CELLS)
    s1 = [all(e["dS"][i] > 0 and e["dC"][i] > 0 for e in E) for i in range(n)]
    s1b = [all(e["dSv"][i] > 0 for e in E) for i in range(n)]
    s2 = [all(e["DR"][i] >= 15.0 for e in E) for i in range(n)]
    s3 = [bool(p_c[i] < 0.05) for i in range(n)]
    s4 = [all(e["dS_stress"][i] > 0 and e["dC_stress"][i] > 0 for e in E) for i in range(n)]
    rep = [all(t) for t in zip(s1, s1b, s2, s3, s4)]
    counts, run = {}, np.ones(n, dtype=bool)
    for nm, arr in (("S1", s1), ("S1b", s1b), ("S2", s2), ("S3", s3), ("S4", s4)):
        run = run & np.array(arr, dtype=bool)
        counts[nm] = {"marginal": int(sum(arr)), "cumulative": int(run.sum())}
    return {"S1": s1, "S1b": s1b, "S2": s2, "S3": s3, "S4": s4, "replicated": rep,
            "counts": counts, "n_replicated": int(sum(rep))}


def verdict(p_fam, st):
    if p_fam < 0.05 and st["n_replicated"] > 0:
        return "SUPPORTIVE"
    if p_fam >= 0.5 or not any(a and b for a, b in zip(st["S1"], st["S1b"])):
        return "CONTRADICTING"
    return "INCONCLUSIVE"


def analyse(D, R, rm, rf, F, B):
    A = np.column_stack([R, rf])
    sig_all = decisions(D)
    SW, E, Fd = targets(R, F, sig_all)
    TW = z.cell_targets(SW, E, Fd, D11, C11, S11, V11)
    e1 = era_cut(D)
    eras, nulls = {}, {}
    for i, key in enumerate(("E1", "E2")):
        rows, m, sig = era_inputs(key, sig_all, e1)
        Ae, rme, rfe, TWe = A[rows], rm[rows], rf[rows], TW[m]
        eras[key] = observe(key, Ae, rme, rfe, D[rows], TWe, sig)
        nulls[key] = null_dS(Ae, rme, rfe, TWe, sig, B, np.random.default_rng(SEED + i))
    obsT = np.min(np.stack([np.array(eras[k]["dS"]) for k in eras]), axis=0)
    nullT = np.min(np.stack([nulls[k] for k in eras]), axis=0)
    p_fam, p_c = z68.pvals(nullT, obsT)
    st = stages(eras, p_c)
    return {"ks": list(KS), "B": B, "M_obs": float(obsT.max()), "best_cell": PREREG_CELLS[int(obsT.argmax())],
            "p_family": float(p_fam), "p_c": p_c.tolist(), "holm": z.holm_adjust(p_c).tolist(),
            "cum_p_min": [min(1.0, float(p_c.min()) * d) for d in (4327751, 5205418)],
            "stages": st, "verdict": verdict(p_fam, st), "eras": eras, "cells": PREREG_CELLS, "E1_end_row": e1}


def build(px):
    rf = z.load_ff()["RF"]
    D0 = px.dropna().index.intersection(rf.index)
    assert str(D0[0].date()) == START, D0[0]
    PX = px.loc[D0]
    ret = PX.pct_change().iloc[1:]
    D = ret.index
    rfa = rf.reindex(D).to_numpy()
    assert np.isfinite(rfa).all()
    spy = px[MKT].dropna()
    P = (1.0 + spy.pct_change().fillna(0.0)).cumprod()
    t200 = (P < P.rolling(200).mean()).reindex(D).fillna(False).to_numpy(dtype=bool)
    dd = ((P / P.cummax() - 1.0) <= -0.10).reindex(D).fillna(False).to_numpy(dtype=bool)
    F = np.column_stack([t200, np.zeros(len(D), dtype=bool), dd, t200 & dd])
    return PX, D, ret[SECTORS].to_numpy(), ret[MKT].to_numpy(), rfa, F


def write_panel(PX):
    PANEL_DIR.mkdir(parents=True, exist_ok=True)
    p = PANEL_DIR / "panel_to_20181026.csv"
    PX.to_csv(p, float_format="%.8f")
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    (PANEL_DIR / "MANIFEST_Z70.csv").write_text(
        "file,rows,bytes,sha256,source,filter,note\n"
        + f"panel_to_20181026.csv,{len(PX)},{p.stat().st_size},{sha},"
        + "external/equities/us/yahoo_daily_us_etf.parquet adj_close (Yahoo via yfinance),"
        + "date<=2018-10-26 and 10 tickers,derived pre-cut panel; source file not hashed by Z70 (has post-cut rows)\n")
    return sha


def run(B):
    px = load_prices()
    PX, D, R, rm, rf, F = build(px)
    sha = write_panel(PX)
    res = analyse(D, R, rm, rf, F, B)
    res.update({"panel_sha256": sha, "panel_rows": int(len(PX)), "date_range": [str(D[0].date()), str(D[-1].date())]})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "z70_result.json").write_text(json.dumps(res, default=float))
    st = res["stages"]
    print("verdict", res["verdict"], "p_family", res["p_family"], "n_replicated", st["n_replicated"],
          "counts", st["counts"], "best", res["best_cell"], flush=True)


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else 2000)
