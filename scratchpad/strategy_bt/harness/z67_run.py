"""Z67 family: US regime-adaptive allocation over three eras (TRAIN ranges only). Spec: z67_prereg.md, commit 25f2e9b."""
from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

TD = Path(os.environ["TRADING_DATA_DIR"])
FR = TD / "external/equities/factors/french"
IND_FILE = FR / "10_Industry_Portfolios_Daily.csv.zst"
FF_FILE = Path(os.environ.get("FF_FILE", str(FR / "F-F_Research_Data_Factors_daily.csv.zst")))
OUT = TD / "z67_out"
CUT = "2018-10-26"
CUT8 = "20181026"
BURN = 524  # 504-day rank window + 20 days of 21-day vol warm-up (disclosed in report)
COST = 0.0006
VTS = (0.10, 0.15)
CSHARE = (0.5, 1.0)
DETS = ("T200", "VOL", "DD", "T200DD")
SELS = ("EW10", "MOM1_L3", "MOM1_L6", "MOM1_L12", "MOM3_L3", "MOM3_L6", "MOM3_L12", "LV3")
ERAS = {"E1": ("1926-07-01", "1959-12-31"), "E2": ("1960-01-01", "1992-12-31"), "E3": ("1993-02-01", CUT)}
EPIS = {"B1": ("E1", "1929-09-01", "1932-07-31"), "B2": ("E2", "1973-01-01", "1974-12-31"),
        "B3": ("E3", "2000-03-01", "2002-10-31"), "B4": ("E3", "2007-10-01", "2009-03-31")}
SEED = 20261215
FAMILY_CUM = (4327751, 5205418)

# cell = (detector 0-3, or 4 for regime-free; cash share; selection index; vol-target index)
CELLS = ([(d, c, s, v) for d in range(4) for c in CSHARE for s in range(len(SELS)) for v in range(len(VTS))]
         + [(4, 0.0, s, v) for s in range(len(SELS)) for v in range(len(VTS))])
assert len(CELLS) == 144
CD = np.array([x[0] for x in CELLS])
CC = np.array([x[1] for x in CELLS])
CSEL = np.array([x[2] for x in CELLS])
CVT = np.array([x[3] for x in CELLS])


def cell_name(d, c, s, v):
    dn = DETS[d] if d < 4 else "FREE"
    return dn + "|c" + str(c) + "|" + SELS[s] + "|VT" + str(VTS[v])


CELL_NAMES = [cell_name(*x) for x in CELLS]


def assert_cut(idx) -> None:
    mx = pd.Timestamp(max(idx))
    assert mx <= pd.Timestamp(CUT), "TRAIN guard breach: " + str(mx)


def iter_lines(path):
    if str(path).endswith(".zst"):
        proc = subprocess.Popen(["zstd", "-dc", str(path)], stdout=subprocess.PIPE, text=True)
        try:
            yield from proc.stdout
        finally:
            proc.terminate()
            proc.wait()
    else:
        with open(path) as fh:
            yield from fh


def load_ff() -> pd.DataFrame:
    names, rows = None, []
    for line in iter_lines(FF_FILE):
        s = line.strip()
        if names is None:
            if s.startswith(",") and "Mkt-RF" in s:
                names = [x.strip() for x in s.split(",")[1:]]
            continue
        head = s.split(",")[0].strip()
        if len(head) != 8 or not head.isdigit():
            if rows:
                break
            continue
        if head > CUT8:
            break
        rows.append((pd.Timestamp(head), *[float(x) for x in s.split(",")[1:]]))
    df = pd.DataFrame(rows, columns=["date"] + names).set_index("date") / 100.0
    assert_cut(df.index)
    return df


def load_ind() -> pd.DataFrame:
    names, rows, in_vw = None, [], False
    for line in iter_lines(IND_FILE):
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
        if head > CUT8:
            break
        vals = [float(x) for x in s.split(",")[1:]]
        assert len(vals) == len(names), head
        if any(v in (-99.99, -999.0) for v in vals):
            raise ValueError("missing-data sentinel at " + head)
        rows.append((pd.Timestamp(head), *vals))
    df = pd.DataFrame(rows, columns=["date"] + names).set_index("date") / 100.0
    assert_cut(df.index)
    return df


def load_panel():
    ff, ind = load_ff(), load_ind()
    idx = ff.index.intersection(ind.index)
    ff, ind = ff.loc[idx], ind.loc[idx]
    out = pd.DataFrame(index=idx)
    out["rf"] = ff["RF"]
    out["rm"] = ff["Mkt-RF"] + ff["RF"]
    for c in ind.columns:
        out[c] = ind[c]
    assert np.isfinite(out.to_numpy()).all()
    return out, list(ind.columns)


def pct_rank(x, win):
    out = np.full(len(x), np.nan)
    w = sliding_window_view(x, win)
    out[win - 1:] = (w <= w[:, -1:]).mean(axis=1)
    return out


def sel_weights(C, R, s):
    n = R.shape[1]
    W = np.zeros((len(SELS), n))
    W[0] = 1.0 / n
    j = 1
    for k in (1, 3):
        for L in (3, 6, 12):
            r = C[s] / C[s - 21 * L] - 1.0
            W[j, np.argsort(-r)[:k]] = 1.0 / k
            j += 1
    vol = R[s - 251: s + 1].std(axis=0, ddof=1)
    W[7, np.argsort(vol)[:3]] = 1.0 / 3
    return W


def targets(rm, rf, R, sig_idx):
    """Causal signals at each decision index s (uses only rows <= s)."""
    P = np.cumprod(1.0 + rm)
    sma = pd.Series(P).rolling(200).mean().to_numpy()
    vol21 = pd.Series(rm).rolling(21).std().to_numpy() * np.sqrt(252)
    t200 = P < sma
    voff = pct_rank(vol21, 504) >= 0.80
    ddoff = (P / np.maximum.accumulate(P) - 1.0) <= -0.10
    flags = np.column_stack([t200, voff, ddoff, t200 & ddoff])
    C = np.cumprod(1.0 + R, axis=0)
    K = len(sig_idx)
    SW = np.zeros((K, len(SELS), R.shape[1]))
    E = np.zeros((K, len(SELS), len(VTS)))
    F = np.zeros((K, 4), dtype=bool)
    for k, s in enumerate(sig_idx):
        W = sel_weights(C, R, s)
        sig = (R[s - 62: s + 1] @ W.T).std(axis=0, ddof=1) * np.sqrt(252)
        SW[k] = W
        for v, vt in enumerate(VTS):
            E[k, :, v] = np.minimum(1.0, vt / np.maximum(sig, 1e-12))
        F[k] = flags[s]
    return SW, E, F


def cell_targets(SW, E, F, d_arr=CD, c_arr=CC, s_arr=CSEL, v_arr=CVT):
    Fx = np.concatenate([F, np.zeros((F.shape[0], 1), dtype=bool)], axis=1)
    risk = Fx[:, d_arr]
    e = E[:, s_arr, v_arr]
    cs = np.where(d_arr < 4, c_arr, 0.0)
    e = e * np.where(risk, 1.0 - cs, 1.0)
    inv = SW[:, s_arr, :] * e[:, :, None]
    return np.concatenate([inv, (1.0 - e)[:, :, None]], axis=2)


def simulate(A, TW, sig_idx, cost=COST):
    """A: N x 11 asset returns (10 industries + RF). TW: K x cells x 11 targets set at close of sig_idx[k]."""
    N = A.shape[0]
    K, cells = TW.shape[0], TW.shape[1]
    s0 = int(sig_idx[0])
    out = np.zeros((cells, N - 1 - s0))
    traded = np.zeros(cells)
    w_prev = np.zeros((cells, A.shape[1]))
    w_prev[:, -1] = 1.0
    for k in range(K):
        s = int(sig_idx[k])
        end = int(sig_idx[k + 1]) if k + 1 < K else N - 1
        wk = TW[k]
        diff = np.abs(wk - w_prev).sum(axis=1)
        traded += diff
        if end <= s:
            w_prev = wk
            continue
        G = np.cumprod(1.0 + A[s + 1: end + 1], axis=0)
        Gw = G @ wk.T
        prev = np.vstack([np.ones((1, cells)), Gw[:-1]])
        r = Gw / prev - 1.0
        r[0] = (1.0 - cost * diff) * Gw[0] - 1.0
        out[:, s - s0: end - s0] = r.T
        w_prev = wk * G[-1] / Gw[-1][:, None]
    return out, traded


def mdd_of(x):
    eq = np.cumprod(1.0 + x, axis=1)
    eq0 = np.concatenate([np.ones((x.shape[0], 1)), eq], axis=1)
    return (eq0 / np.maximum.accumulate(eq0, axis=1) - 1.0).min(axis=1)


def perf(r, rm, rf):
    n = r.shape[1]
    eq = np.cumprod(1.0 + r, axis=1)
    cagr = eq[:, -1] ** (252.0 / n) - 1.0
    mdd = mdd_of(r)
    ex = r - rf
    sharpe = ex.mean(axis=1) / ex.std(axis=1, ddof=1) * np.sqrt(252)
    up, dn = rm > 0, rm < 0
    uc = r[:, up].mean(axis=1) / rm[up].mean()
    dc = r[:, dn].mean(axis=1) / rm[dn].mean()
    return {"cagr": cagr, "mdd": mdd, "calmar": cagr / np.abs(mdd), "sharpe": sharpe, "uc": uc, "dc": dc}


def path_dS(rm, rf, R):
    """Sharpe excess vs market hold for every cell, 21-trading-day calendar. Returns (144,)."""
    sig = np.arange(BURN, len(rm) - 1, 21)
    SW, E, F = targets(rm, rf, R, sig)
    r, _ = simulate(np.column_stack([R, rf]), cell_targets(SW, E, F), sig)
    s0 = sig[0]
    m, f = rm[s0 + 1:], rf[s0 + 1:]
    return perf(r, m, f)["sharpe"] - perf(m[None, :], m, f)["sharpe"][0]


def month_end_idx(d):
    per = d.to_period("M")
    last = np.nonzero(np.asarray(per[:-1] != per[1:]))[0]
    return last[last >= BURN]


def stationary_idx(N, rng, block=20):
    idx = np.empty(N, dtype=np.int64)
    idx[0] = rng.integers(N)
    jump = rng.random(N) < 1.0 / block
    starts = rng.integers(N, size=N)
    for t in range(1, N):
        idx[t] = starts[t] if jump[t] else (idx[t - 1] + 1) % N
    return idx


def era_primary(d, rm, rf, R, sig, era):
    SW, E, F = targets(rm, rf, R, sig)
    r, tr = simulate(np.column_stack([R, rf]), cell_targets(SW, E, F), sig)
    s0 = sig[0]
    dw, m, f = d[s0 + 1:], rm[s0 + 1:], rf[s0 + 1:]
    cell, mk = perf(r, m, f), perf(m[None, :], m, f)
    res = {"cells": {k: v.tolist() for k, v in cell.items()},
           "mkt": {k: float(v[0]) for k, v in mk.items()},
           "turn_2way_per_yr": (tr / len(m) * 252).tolist(),
           "dCalmar": (cell["calmar"] - mk["calmar"][0]).tolist(),
           "dSharpe": (cell["sharpe"] - mk["sharpe"][0]).tolist(),
           "DR_pp": {}}
    for name, (era_name, b0, b1) in EPIS.items():
        if era_name != era:
            continue
        mask = np.asarray((dw >= pd.Timestamp(b0)) & (dw <= pd.Timestamp(b1)))
        assert mask.sum() > 0, "episode outside window " + name
        res["DR_pp"][name] = ((mdd_of(r[:, mask]) - mdd_of(m[mask][None, :])) * 100.0).tolist()
    return res


def holm_adjust(p):
    m = len(p)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(np.argsort(p)):
        running = max(running, min(1.0, (m - rank) * p[i]))
        adj[i] = running
    return adj


def main(n_boot):
    panel, ind_cols = load_panel()
    OUT.mkdir(parents=True, exist_ok=True)
    res = {"cells": CELL_NAMES, "eras": {}, "n_boot": n_boot, "burn": BURN, "cost": COST}
    dS_obs, dS_boot = {}, {}
    for ei, era in enumerate(ERAS):
        lo, hi = ERAS[era]
        p = panel[(panel.index >= lo) & (panel.index <= hi)]
        d, rm, rf, R = p.index, p["rm"].to_numpy(), p["rf"].to_numpy(), p[ind_cols].to_numpy()
        N = len(d)
        res["eras"][era] = {"n_days": N, "first": str(d[0].date()), "last": str(d[-1].date()),
                            "primary_me": era_primary(d, rm, rf, R, month_end_idx(d), era)}
        dS_obs[era] = path_dS(rm, rf, R)
        rng = np.random.default_rng(SEED + ei)
        dS_boot[era] = np.array([path_dS(rm[i], rf[i], R[i]) for i in (stationary_idx(N, rng) for _ in range(n_boot))],
                                dtype=float).reshape(n_boot, len(CELLS))
        print(era, "done", N, "days", flush=True)
    Tc = np.min(np.stack([dS_obs[e] for e in ERAS]), axis=0)
    D = np.stack([dS_boot[e] - dS_obs[e][None, :] for e in ERAS], axis=0)
    Mstar = D.min(axis=0).max(axis=1)
    p_fam = float((Mstar >= Tc.max()).mean())
    p_c = (Mstar[:, None] >= Tc[None, :]).mean(axis=0)
    holm = holm_adjust(p_c)
    res["family"] = {"M_obs": float(Tc.max()), "p_family": p_fam, "best_cell": CELL_NAMES[int(Tc.argmax())],
                     "min_p_c": float(p_c.min()), "min_holm": float(holm.min()),
                     "min_p_times_cum": [float(min(1.0, p_c.min() * k)) for k in FAMILY_CUM]}
    res["cell_stats"] = []
    cands = []
    for ci, name in enumerate(CELL_NAMES):
        ok_a = all(res["eras"][e]["primary_me"]["dCalmar"][ci] > 0 or res["eras"][e]["primary_me"]["dSharpe"][ci] > 0
                   for e in ERAS)
        ok_b = all(v[ci] >= 15 for e in ERAS for v in res["eras"][e]["primary_me"]["DR_pp"].values())
        ok_c = bool(p_c[ci] < 0.05)
        res["cell_stats"].append({"cell": name, "T_min_dSharpe": float(Tc[ci]), "p_c": float(p_c[ci]),
                                  "holm": float(holm[ci]), "a": bool(ok_a), "b": bool(ok_b), "c": ok_c})
        if ok_a and ok_b and ok_c:
            cands.append(name)
    res["candidates"] = cands
    res["count"] = {"a": sum(x["a"] for x in res["cell_stats"]), "b": sum(x["b"] for x in res["cell_stats"]),
                    "c": sum(x["c"] for x in res["cell_stats"]), "pass_all": len(cands)}
    (OUT / "z67_result.json").write_text(json.dumps(res, indent=1, default=float))
    print(json.dumps({"family": res["family"], "count": res["count"]}, indent=1))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000)
