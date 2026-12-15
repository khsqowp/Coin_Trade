"""Z68 runner: exposure-matched comparison and valid FWER nulls for the Z67 family.
Imports z67_run unchanged (cells, loaders, targets, simulate primitives). Spec: z68_prereg.md, commit 2d304a5."""
from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("FF_FILE", "/home/noroot/CODE/Coin_Trade/trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import z67_run as z  # noqa: E402

COST6 = 0.0006
COST12 = 0.0012
NBLK = 6
MIN_SHIFT = 3
CHUNK = 8
SEED = 20261216
OUT = z.TD / "z68_out"
ERAS = list(z.ERAS)
REG = np.nonzero(z.CD < 4)[0]


def simulate_x(A, TW, sig_idx, cost):
    """Same arithmetic as z67_run.simulate; also returns realized risky exposure on each day."""
    N = A.shape[0]
    K, C = TW.shape[0], TW.shape[1]
    s0 = int(sig_idx[0])
    out = np.zeros((C, N - 1 - s0))
    ex = np.zeros((C, N - 1 - s0))
    w_prev = np.zeros((C, A.shape[1]))
    w_prev[:, -1] = 1.0
    for k in range(K):
        s = int(sig_idx[k])
        end = int(sig_idx[k + 1]) if k + 1 < K else N - 1
        wk = TW[k]
        diff = np.abs(wk - w_prev).sum(axis=1)
        if end <= s:
            w_prev = wk
            continue
        G = np.cumprod(1.0 + A[s + 1: end + 1], axis=0)
        Gw = G @ wk.T
        prev = np.vstack([np.ones((1, C)), Gw[:-1]])
        r = Gw / prev - 1.0
        r[0] = (1.0 - cost * diff) * Gw[0] - 1.0
        out[:, s - s0: end - s0] = r.T
        ex[:, s - s0: end - s0] = ((G[:, :-1] @ wk[:, :-1].T) / Gw).T
        w_prev = wk * G[-1] / Gw[-1][:, None]
    return out, ex


def run_block(A, TW, sig, rm, rf, cost):
    """Cells, plus exposure-matched benchmark per column (constant market/cash mix at the cell mean exposure)."""
    r, ex = simulate_x(A, TW, sig, cost)
    ebar = ex.mean(axis=1)
    TWb = np.repeat(np.stack([ebar, 1.0 - ebar], axis=1)[None], TW.shape[0], axis=0)
    rb, exb = simulate_x(np.column_stack([rm, rf]), TWb, sig, cost)
    return r, rb, ebar, exb.mean(axis=1)


def dS_block(A, TW, sig, rm, rf, cost):
    s0 = int(sig[0])
    m, f = rm[s0 + 1:], rf[s0 + 1:]
    r, rb, _, _ = run_block(A, TW, sig, rm, rf, cost)
    return z.perf(r, m, f)["sharpe"] - z.perf(rb, m, f)["sharpe"]


def perm_flags(F, rng):
    """Permute regime flags in contiguous blocks of NBLK decisions; the remainder stays at the end."""
    nb = F.shape[0] // NBLK
    perm = rng.permutation(nb)
    head = F[: nb * NBLK].reshape(nb, NBLK, F.shape[1])[perm].reshape(nb * NBLK, F.shape[1])
    return np.concatenate([head, F[nb * NBLK:]], axis=0)


def rot_targets(TW, js):
    """Rotate the whole target sequence by one shift per draw. Returns K x (draws*C) x W."""
    K = TW.shape[0]
    idx = (np.arange(K)[:, None] + np.asarray(js)[None, :]) % K
    return TW[idx].reshape(K, len(js) * TW.shape[1], TW.shape[2])


def null_shift(A, TW, sig, rm, rf, B, rng):
    K, C = TW.shape[0], TW.shape[1]
    out = np.empty((B, C))
    for b0 in range(0, B, CHUNK):
        n = min(CHUNK, B - b0)
        js = rng.integers(MIN_SHIFT, K - MIN_SHIFT, size=n)
        out[b0: b0 + n] = dS_block(A, rot_targets(TW, js), sig, rm, rf, COST6).reshape(n, C)
    return out


def null_perm(A, SW, E, F, sig, rm, rf, B, rng):
    C = REG.size
    out = np.empty((B, C))
    for b0 in range(0, B, CHUNK):
        n = min(CHUNK, B - b0)
        parts = [z.cell_targets(SW, E, perm_flags(F, rng), z.CD[REG], z.CC[REG], z.CSEL[REG], z.CVT[REG])
                 for _ in range(n)]
        out[b0: b0 + n] = dS_block(A, np.concatenate(parts, axis=1), sig, rm, rf, COST6).reshape(n, C)
    return out


def year_conc(r, rb, dts):
    yrs = np.asarray(pd.DatetimeIndex(dts).year)
    uy, yi = np.unique(yrs, return_inverse=True)
    M = np.zeros((len(yrs), len(uy)))
    M[np.arange(len(yrs)), yi.ravel()] = 1.0
    ex = (np.log1p(r) - np.log1p(rb)) @ M
    tot = ex.sum(axis=1)
    top3 = np.sort(ex, axis=1)[:, -3:].sum(axis=1)
    share = np.full(len(tot), np.nan)
    pos = tot > 0
    share[pos] = top3[pos] / tot[pos]
    return share, (ex > 0).mean(axis=1)


def observed(A, TW, sig, dates, era, rm, rf, cost):
    s0 = int(sig[0])
    m, f, dts = rm[s0 + 1:], rf[s0 + 1:], dates[s0 + 1:]
    r, rb, ebar, exb = run_block(A, TW, sig, rm, rf, cost)
    pc, pb = z.perf(r, m, f), z.perf(rb, m, f)
    out = {"r": r, "rb": rb, "ebar": ebar, "pc": pc, "pb": pb, "m": m, "f": f,
           "dS": pc["sharpe"] - pb["sharpe"], "dC": pc["calmar"] - pb["calmar"],
           "dCAGR": pc["cagr"] - pb["cagr"], "dMDD": pc["mdd"] - pb["mdd"],
           "gap": np.abs(exb - ebar), "DR": {}}
    for name, (en, b0, b1) in z.EPIS.items():
        if en != era:
            continue
        mask = np.asarray((dts >= pd.Timestamp(b0)) & (dts <= pd.Timestamp(b1)))
        assert mask.sum() > 0, "episode outside window " + name
        out["DR"][name] = (z.mdd_of(r[:, mask]) - z.mdd_of(rb[:, mask])) * 100.0
    out["share3"], out["fracpos"] = year_conc(r, rb, dts)
    return out


def vol_matched(r, m, f, rm, rf, sig, cost):
    ratio = r.std(axis=1, ddof=1) / m.std(ddof=1)
    ev = np.minimum(1.0, ratio)
    TWv = np.repeat(np.stack([ev, 1.0 - ev], axis=1)[None], len(sig), axis=0)
    rv, _ = simulate_x(np.column_stack([rm, rf]), TWv, sig, cost)
    return z.perf(r, m, f)["sharpe"] - z.perf(rv, m, f)["sharpe"], int((ratio > 1.0).sum())


def pvals(nullT, obsT):
    M = nullT.max(axis=1)
    return float((M >= obsT.max()).mean()), (M[:, None] >= obsT[None, :]).mean(axis=0)


def main(B):
    panel, cols = z.load_panel()
    OUT.mkdir(parents=True, exist_ok=True)
    eras, nA, nB = {}, {}, {}
    for ei, era in enumerate(ERAS):
        lo, hi = z.ERAS[era]
        p = panel[(panel.index >= lo) & (panel.index <= hi)]
        d, rm, rf, R = p.index, p["rm"].to_numpy(), p["rf"].to_numpy(), p[cols].to_numpy()
        sig = z.month_end_idx(d)
        A = np.column_stack([R, rf])
        SW, E, F = z.targets(rm, rf, R, sig)
        TW = z.cell_targets(SW, E, F)
        o6 = observed(A, TW, sig, d, era, rm, rf, COST6)
        o12 = observed(A, TW, sig, d, era, rm, rf, COST12)
        dSv, clipped = vol_matched(o6["r"], o6["m"], o6["f"], rm, rf, sig, COST6)
        nA[era] = null_shift(A, TW, sig, rm, rf, B, np.random.default_rng(SEED + ei))
        nB[era] = null_perm(A, SW, E, F, sig, rm, rf, B, np.random.default_rng(SEED + 100 + ei))
        mk = z.perf(o6["m"][None, :], o6["m"], o6["f"])
        eras[era] = {"n_eval": int(len(o6["m"])), "first": str(d[sig[0] + 1].date()), "last": str(d[-1].date()),
                     "market": {k: float(v[0]) for k, v in mk.items()},
                     "cell": {k: v.tolist() for k, v in o6["pc"].items()},
                     "bench": {k: v.tolist() for k, v in o6["pb"].items()},
                     "ebar": o6["ebar"].tolist(), "max_realized_gap": float(o6["gap"].max()),
                     "dS6": o6["dS"].tolist(), "dC6": o6["dC"].tolist(), "dCAGR6": o6["dCAGR"].tolist(),
                     "dMDD6": o6["dMDD"].tolist(), "dS12": o12["dS"].tolist(), "dC12": o12["dC"].tolist(),
                     "dSv": dSv.tolist(), "vol_clipped_cells": clipped,
                     "DR": {k: v.tolist() for k, v in o6["DR"].items()},
                     "share3": o6["share3"].tolist(), "fracpos": o6["fracpos"].tolist()}
        print(era, "done", len(d), "days", "K", len(sig), flush=True)
    obsT = np.min(np.stack([np.array(eras[e]["dS6"]) for e in ERAS]), axis=0)
    nullTA = np.min(np.stack([nA[e] for e in ERAS]), axis=0)
    nullTB = np.min(np.stack([nB[e] for e in ERAS]), axis=0)
    pA_fam, pA = pvals(nullTA, obsT)
    pB_fam, pB = pvals(nullTB, obsT[REG])
    pB_full = np.full(len(z.CELLS), np.nan)
    pB_full[REG] = pB
    res = {"B": B, "family": {"M_obs": float(obsT.max()), "best_cell": z.CELL_NAMES[int(obsT.argmax())],
                              "pA_family": pA_fam, "pB_family_regime128": pB_fam,
                              "holmA_min": float(z.holm_adjust(pA).min()), "holmB_min": float(z.holm_adjust(pB).min()),
                              "minpA": float(pA.min()), "minpB": float(pB.min()),
                              "minpA_x_4327751": min(1.0, float(pA.min()) * 4327751),
                              "minpA_x_5205418": min(1.0, float(pA.min()) * 5205418)},
           "eras": eras, "cells": z.CELL_NAMES, "pA": pA.tolist(), "pB": pB_full.tolist(),
           "holmA": z.holm_adjust(pA).tolist(), "holmB_regime": z.holm_adjust(pB).tolist()}
    (OUT / "z68_result.json").write_text(json.dumps(res, default=float))
    print(json.dumps(res["family"], indent=1))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000)
