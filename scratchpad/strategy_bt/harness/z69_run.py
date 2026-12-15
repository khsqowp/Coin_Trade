"""Z69 runner: independent 49-industry confirmation of the Z68 momentum survivors. Spec: z69_prereg.md (commit 511f53f).
Imports z67_run and z68_run unchanged for loaders, cell grammar, simulator, observed stats and nulls."""
from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("FF_FILE", "/home/noroot/CODE/Coin_Trade/trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402
import z67_run as z  # noqa: E402
import z68_run as z68  # noqa: E402

IND49 = z.TD / "external/french/raw_zip_z69_20261215/49_Industry_Portfolios_Daily.csv"
OUT = z.TD / "z69_out"
COST6, COST12 = z68.COST6, z68.COST12
SEED = 20261219
# label used for episode lookup in z68.observed: EA holds bear B2 (E2), EB holds B3 and B4 (E3)
ERA_U = {"EA": ("1969-07-01", "1992-12-31", "E2"), "EB": ("1993-02-01", z.CUT, "E3")}
KS_PROP = (5, 15)   # MOM1 -> top-5 of 49, MOM3 -> top-15 of 49 (proportional, primary)
KS_IDENT = (1, 3)   # identical count (sensitivity)
PREREG_CELLS = [
    "T200|c0.5|MOM1_L12|VT0.15", "T200|c0.5|MOM3_L12|VT0.1", "T200|c0.5|MOM3_L12|VT0.15",
    "T200|c1.0|MOM1_L12|VT0.15", "T200DD|c0.5|MOM1_L12|VT0.15", "T200DD|c0.5|MOM3_L6|VT0.1",
    "T200DD|c0.5|MOM3_L12|VT0.1", "T200DD|c0.5|MOM3_L12|VT0.15", "T200DD|c1.0|MOM1_L6|VT0.1",
    "T200DD|c1.0|MOM1_L6|VT0.15", "T200DD|c1.0|MOM3_L6|VT0.1", "T200DD|c1.0|MOM3_L12|VT0.1",
    "T200DD|c1.0|MOM3_L12|VT0.15"]


def parse_cell(name):
    det, c, sel, vt = name.split("|")
    return (z.DETS.index(det), float(c[1:]), z.SELS.index(sel), {0.1: 0, 0.15: 1}[float(vt[2:])])


PC = [parse_cell(n) for n in PREREG_CELLS]
assert all(z.cell_name(*p) == n for p, n in zip(PC, PREREG_CELLS))
D13 = np.array([p[0] for p in PC])
C13 = np.array([p[1] for p in PC])
S13 = np.array([p[2] for p in PC])
V13 = np.array([p[3] for p in PC])


def sel_weights_k(C, R, s, ks):
    """Same layout as z67 sel_weights; ks = (k for MOM1, k for MOM3)."""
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


def targets_k(rm, rf, R, sig_idx, ks):
    """Copy of z67 targets() with the selection k parameterised. Causal: uses rows <= s."""
    P = np.cumprod(1.0 + rm)
    sma = np.asarray(np.convolve(P, np.ones(200) / 200.0, mode="full")[: len(P)])
    sma[:199] = np.nan
    vol21 = np.full(len(rm), np.nan)
    for t in range(20, len(rm)):
        vol21[t] = rm[t - 20: t + 1].std(ddof=1) * np.sqrt(252)
    t200 = P < sma
    voff = z.pct_rank(vol21, 504) >= 0.80
    ddoff = (P / np.maximum.accumulate(P) - 1.0) <= -0.10
    flags = np.column_stack([t200, voff, ddoff, t200 & ddoff])
    C = np.cumprod(1.0 + R, axis=0)
    K = len(sig_idx)
    SW = np.zeros((K, len(z.SELS), R.shape[1]))
    E = np.zeros((K, len(z.SELS), len(z.VTS)))
    F = np.zeros((K, 4), dtype=bool)
    for k, s in enumerate(sig_idx):
        W = sel_weights_k(C, R, s, ks)
        sig = (R[s - 62: s + 1] @ W.T).std(axis=0, ddof=1) * np.sqrt(252)
        SW[k] = W
        for v, vt in enumerate(z.VTS):
            E[k, :, v] = np.minimum(1.0, vt / np.maximum(sig, 1e-12))
        F[k] = flags[s]
    return SW, E, F


def sortino(r, f):
    ex = r - f[None, :]
    dd = np.sqrt((np.minimum(ex, 0.0) ** 2).mean(axis=1))
    return ex.mean(axis=1) / dd * np.sqrt(252)


START8 = "19690701"
MISSING = []


def load_ind49():
    """z67 load_ind logic for the 49-industry VW block: rows before 1969-07-01 skipped (file starts 1926),
    dates with any missing-value sentinel dropped whole (complete-case; disclosed in report), cut guard kept."""
    names, rows, in_vw = None, [], False
    for line in z.iter_lines(IND49):
        s = line.strip()
        if "Average Value Weighted Returns -- Daily" in s:
            in_vw = True
            continue
        if "Average Equal Weighted Returns" in s:
            break
        if not in_vw:
            continue
        if names is None:
            if s.startswith(","):
                names = [x.strip() for x in s.split(",")[1:]]
            continue
        head = s.split(",")[0].strip()
        if len(head) != 8 or not head.isdigit():
            continue
        if head > z.CUT8:
            break
        if head < START8:
            continue
        vals = [float(x) for x in s.split(",")[1:]]
        assert len(vals) == len(names), head
        if any(v in (-99.99, -999.0) for v in vals):
            MISSING.append(head)
            continue
        rows.append((z.pd.Timestamp(head), *vals))
    df = z.pd.DataFrame(rows, columns=["date"] + names).set_index("date") / 100.0
    z.assert_cut(df.index)
    return df, names


def load_panel49():
    ff = z.load_ff()
    ind, names = load_ind49()
    idx = ff.index.intersection(ind.index)
    ff, ind = ff.loc[idx], ind.loc[idx]
    out = z.pd.DataFrame(index=idx)
    out["rf"] = ff["RF"]
    out["rm"] = ff["Mkt-RF"] + ff["RF"]
    for c in names:
        out[c] = ind[c]
    assert np.isfinite(out.to_numpy()).all()
    return out, names


def era_run(panel, cols, key, ks, B, seed):
    lo, hi, label = ERA_U[key]
    p = panel[(panel.index >= lo) & (panel.index <= hi)]
    d, rm, rf, R = p.index, p["rm"].to_numpy(), p["rf"].to_numpy(), p[cols].to_numpy()
    sig = z.month_end_idx(d)
    A = np.column_stack([R, rf])
    SW, E, F = targets_k(rm, rf, R, sig, ks)
    TW = z.cell_targets(SW, E, F, D13, C13, S13, V13)
    o6 = z68.observed(A, TW, sig, d, label, rm, rf, COST6)
    o12 = z68.observed(A, TW, sig, d, label, rm, rf, COST12)
    dSv, clipped = z68.vol_matched(o6["r"], o6["m"], o6["f"], rm, rf, sig, COST6)
    _, traded = z.simulate(A, TW, sig, COST6)
    nA = z68.null_shift(A, TW, sig, rm, rf, B, np.random.default_rng(seed))
    m, f = o6["m"], o6["f"]
    mk = z.perf(m[None, :], m, f)
    ex = {"cell_sortino": sortino(o6["r"], f).tolist(), "bench_sortino": sortino(o6["rb"], f).tolist()}
    info = {"n_eval": int(len(m)), "first": str(d[sig[0] + 1].date()), "last": str(d[-1].date()),
            "K": int(len(sig)), "market": {k: float(v[0]) for k, v in mk.items()},
            "cell": {k: v.tolist() for k, v in o6["pc"].items()},
            "bench": {k: v.tolist() for k, v in o6["pb"].items()},
            "turnover_2way_per_yr": (traded / len(m) * 252).tolist(), **ex,
            "ebar": o6["ebar"].tolist(), "max_realized_gap": float(o6["gap"].max()),
            "dS6": o6["dS"].tolist(), "dC6": o6["dC"].tolist(), "dCAGR6": o6["dCAGR"].tolist(),
            "dMDD6": o6["dMDD"].tolist(), "dS12": o12["dS"].tolist(), "dC12": o12["dC"].tolist(),
            "dSv": dSv.tolist(), "vol_clipped_cells": clipped,
            "DR": {k: v.tolist() for k, v in o6["DR"].items()},
            "share3": o6["share3"].tolist(), "fracpos": o6["fracpos"].tolist()}
    return info, nA


def stages(info, eras, pc):
    keys = list(eras)
    s1 = [all(eras[e]["dS6"][i] > 0 and eras[e]["dC6"][i] > 0 for e in keys) for i in range(len(PREREG_CELLS))]
    s1b = [all(eras[e]["dSv"][i] > 0 for e in keys) for i in range(len(PREREG_CELLS))]
    s2 = [all(eras[e]["DR"][b][i] >= 15 for e in keys for b in eras[e]["DR"]) for i in range(len(PREREG_CELLS))]
    s3 = [bool(pc[i] < 0.05) for i in range(len(PREREG_CELLS))]
    s4 = [all(eras[e]["dS12"][i] > 0 and eras[e]["dC12"][i] > 0 for e in keys) for i in range(len(PREREG_CELLS))]
    rep = [a and b and c and d and e for a, b, c, d, e in zip(s1, s1b, s2, s3, s4)]
    cum, run = {}, np.ones(len(PREREG_CELLS), dtype=bool)
    for nm, arr in (("S1", s1), ("S1b", s1b), ("S2", s2), ("S3", s3), ("S4", s4)):
        run = run & np.array(arr)
        cum[nm] = {"marginal": int(sum(arr)), "cumulative": int(run.sum())}
    return {"cells": {"S1": s1, "S1b": s1b, "S2": s2, "S3": s3, "S4": s4, "replicated": rep}, "counts": cum,
            "n_replicated": int(sum(rep))}


def run_variant(panel, cols, ks, B, tag):
    info, nA, obs = {}, {}, {}
    for ei, key in enumerate(ERA_U):
        info[key], nA[key] = era_run(panel, cols, key, ks, B, SEED + ei)
        obs[key] = np.array(info[key]["dS6"])
        print(tag, key, "done", info[key]["n_eval"], "eval days", flush=True)
    obsT = np.min(np.stack([obs[k] for k in ERA_U]), axis=0)
    nullT = np.min(np.stack([nA[k] for k in ERA_U]), axis=0)
    p_fam, p_c = z68.pvals(nullT, obsT)
    holm = z.holm_adjust(p_c)
    st = stages(info, info, p_c)
    verdict = "CONFIRMED" if (p_fam < 0.05 and st["n_replicated"] > 0) else "NOT CONFIRMED"
    return {"tag": tag, "ks": list(ks), "B": B, "M_obs": float(obsT.max()),
            "best_cell": PREREG_CELLS[int(obsT.argmax())], "p_family": float(p_fam),
            "p_c": p_c.tolist(), "holm": holm.tolist(), "min_p_c": float(p_c.min()),
            "p_c_times_4327751": [min(1.0, float(p_c.min()) * 4327751)], "p_c_times_5205418": [min(1.0, float(p_c.min()) * 5205418)],
            "stages": st, "verdict": verdict, "eras": info}


def main(B):
    panel, cols = load_panel49()
    assert len(cols) == 49, len(cols)
    print("missing-sentinel dates dropped:", MISSING, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    res = {"missing_dates_dropped": MISSING, "cells": PREREG_CELLS, "prop": run_variant(panel, cols, KS_PROP, B, "prop"),
           "ident": run_variant(panel, cols, KS_IDENT, B, "ident")}
    (OUT / "z69_result.json").write_text(json.dumps(res, default=float))
    for t in ("prop", "ident"):
        r = res[t]
        print(t, "verdict", r["verdict"], "p_family", r["p_family"], "n_replicated", r["stages"]["n_replicated"],
              "counts", r["stages"]["counts"], flush=True)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000)
