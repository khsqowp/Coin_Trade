#!/usr/bin/env python3
"""US lane L2 round 3 (PREREG_US_L2_R3_20261223.md; engine identical to R2 except M_CUM=376): SPY drawdown brake to IEF, weekly calendar.

DEV only: rows after 2018-10-26 abort. Worker count = os.cpu_count(); BLAS threads forced to 1.
Null = calendar-preserving circular block permutation of the weekly state path (1e6 draws per cell).
"""
import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"

import json  # noqa: E402
from multiprocessing import get_context  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

CUT = pd.Timestamp("2018-10-26")
BURN = 252
DD_WIN = 252
SMA_N = 200
REENTRY = 8
COST = 0.0005
COST_STRESS = 0.0010
SEED = 20261223
HALF_A_END = pd.Timestamp("2010-12-31")
M_CUM = 376
P_THRESH = 0.05 / M_CUM
THETAS = [0.15, 0.20, 0.30]
BLOCK = 26
EP_DEPTH = 0.10
CHUNK = 1000
B_FULL = 1_000_000
DATA = {}  # filled before the worker pool is created (fork)


def guard(dates) -> pd.DatetimeIndex:
    d = pd.DatetimeIndex(dates)
    if len(d) and d.max() > CUT:
        raise RuntimeError(f"holdout row loaded: {d.max().date()}")
    return d


def build_panel(dates, spy, ief) -> dict:
    return {"dates": guard(dates), "P": np.asarray(spy, float), "I": np.asarray(ief, float)}


def load_panel(path) -> dict:
    px = pd.read_parquet(
        path,
        columns=["ticker", "date", "adj_close"],
        filters=[("date", "<=", CUT.to_pydatetime()), ("ticker", "in", ["SPY", "IEF"])],
    )
    guard(px["date"])
    wide = px.pivot(index="date", columns="ticker", values="adj_close").sort_index().dropna()
    return build_panel(wide.index, wide["SPY"], wide["IEF"])


def decision_states(panel: dict, theta: float):
    """Weekly decisions (last session of ISO week, index >= BURN, <= n-2). Causal: uses data <= t."""
    dates, P = panel["dates"], panel["P"]
    n = len(P)
    s = pd.Series(P)
    dd = P / s.rolling(DD_WIN).max().to_numpy() - 1.0
    sma = s.rolling(SMA_N).mean().to_numpy()
    iso = dates.isocalendar()
    key = iso.year.values * 100 + iso.week.values
    last = pd.Series(np.arange(n), index=dates).groupby(key).max().to_numpy()
    D = last[(last >= BURN) & (last <= n - 2)]
    st, c, S = 1, 0, []
    for t in D:
        if st == 1:
            if dd[t] <= -theta:
                st, c = 0, 0
        else:
            c = c + 1 if P[t] > sma[t] else 0
            if c >= REENTRY:
                st, c = 1, 0
        S.append(st)
    return D, np.asarray(S, float), sma


def eval_map(n: int, D: np.ndarray, S: np.ndarray):
    """Eval sessions k = BURN..n-2; unit = index of last decision <= k (-1 before first decision, weight 1)."""
    k = np.arange(BURN, n - 1)
    pos = np.searchsorted(D, k, side="right") - 1
    unit = np.where(pos >= 0, pos, -1)
    w = np.where(unit >= 0, S[np.maximum(unit, 0)], 1.0)
    return k, unit, w


def port_ret(W, rx, ri, cost, lag=0):
    """r_p[k] = w_k rx_k + (1-w_k) ri_k - cost |w_k - w_{k-1}|; lag=1 applies w_{k-1} (one extra session)."""
    W = np.asarray(W, float)
    if lag:
        W = np.concatenate([np.ones_like(W[..., :1]), W[..., :-1]], axis=-1)
    prev = np.concatenate([W[..., :1], W[..., :-1]], axis=-1)
    return W * rx + (1.0 - W) * ri - cost * np.abs(W - prev)


def cagr_of(r) -> float:
    return float(np.exp(np.log1p(r).sum() * 252.0 / len(r)) - 1.0)


def mdd_of(r) -> float:
    eq = np.cumprod(1.0 + r)
    return float(np.min(eq / np.maximum.accumulate(eq) - 1.0))


def holm(p) -> np.ndarray:
    p = np.asarray(p, float)
    m = len(p)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(np.argsort(p)):
        running = max(running, (m - rank) * p[i])
        adj[i] = min(1.0, running)
    return adj


def episode_masks(Pe: np.ndarray):
    """Peak-to-recovery windows where SPY drawdown from running peak reaches -EP_DEPTH. Masks over returns."""
    dd = Pe / np.maximum.accumulate(Pe) - 1.0
    L = len(Pe)
    m = L - 1
    neg = dd < 0
    masks, i = [], 0
    while i < L:
        if not neg[i]:
            i += 1
            continue
        a = i
        while i < L and neg[i]:
            i += 1
        b = i - 1
        if dd[a : b + 1].min() <= -EP_DEPTH:
            mask = np.zeros(m, bool)
            mask[max(a - 1, 0) : min(b, m - 1) + 1] = True
            masks.append(mask)
    return masks


def null_weights(C: dict, rng, nd: int) -> np.ndarray:
    """nd calendar-preserving circular block permutations of the weekly state path, mapped to eval sessions."""
    S = C["S"]
    U = len(S)
    nb = U // BLOCK
    if nb < 2:
        raise RuntimeError("too few decision units for block permutation")
    Smat = np.empty((nd, U))
    for b in range(nd):
        o = int(rng.integers(BLOCK))
        Sr = np.roll(S, -o)
        blocks = [Sr[i * BLOCK : (i + 1) * BLOCK] for i in range(nb - 1)] + [Sr[(nb - 1) * BLOCK :]]
        order = rng.permutation(len(blocks))
        Smat[b] = np.concatenate([blocks[j] for j in order])
    unit = C["unit"]
    return np.where(unit >= 0, Smat[:, np.maximum(unit, 0)], 1.0)


def _null_chunk(args):
    cid, ci, nd = args
    C = DATA[cid]
    rng = np.random.default_rng(SEED + 1000003 * cid + ci)
    W = null_weights(C, rng, nd)
    diff = np.log1p(port_ret(W, C["rx"], C["ri"], COST)) - np.log1p(C["rx"])
    return 252.0 * diff.mean(axis=1)


def cell_metrics(C: dict) -> dict:
    rx, ri, w, dates = C["rx"], C["ri"], C["w"], C["dates"]
    rp = port_ret(w, rx, ri, COST)
    diff = np.log1p(rp) - np.log1p(rx)
    mA = np.asarray(dates <= HALF_A_END)
    mB = ~mA
    rp10 = port_ret(w, rx, ri, COST_STRESS)
    d10 = np.log1p(rp10) - np.log1p(rx)
    rpd = port_ret(w, rx, ri, COST, lag=1)
    dd_lag = np.log1p(rpd) - np.log1p(rx)
    masks = C["masks"]
    d_wo = [float(252.0 * diff[~m].mean()) for m in masks]
    calm = np.zeros(len(diff), bool)
    for m in masks:
        calm |= m
    years = len(w) / 252.0
    return {
        "d": float(252.0 * diff.mean()),
        "dA": float(252.0 * diff[mA].mean()),
        "dB": float(252.0 * diff[mB].mean()),
        "cagr": cagr_of(rp),
        "mdd": mdd_of(rp),
        "cagr_bh": cagr_of(rx),
        "mdd_bh": mdd_of(rx),
        "switches_per_year": float(np.count_nonzero(np.diff(w) != 0) / years),
        "participation": float(w[C["bull"]].mean()) if C["bull"].any() else float("nan"),
        "exposure": float(w.mean()),
        "stress10": {
            "d": float(252.0 * d10.mean()),
            "dA": float(252.0 * d10[mA].mean()),
            "dB": float(252.0 * d10[mB].mean()),
            "cagr": cagr_of(rp10),
            "mdd": mdd_of(rp10),
        },
        "delay1": {"d": float(252.0 * dd_lag.mean())},
        "episodes": [
            {"start": str(dates[np.argmax(m)].date()), "end": str(dates[len(m) - 1 - np.argmax(m[::-1])].date()),
             "d_without": x}
            for m, x in zip(masks, d_wo)
        ],
        "d_calm": float(252.0 * diff[~calm].mean()) if (~calm).any() else float("nan"),
    }


def verdict(m: dict, p: float) -> dict:
    s1 = m["cagr"] >= m["cagr_bh"]
    s2 = abs(m["mdd"]) <= 0.75 * abs(m["mdd_bh"])
    s3 = m["switches_per_year"] <= 6
    s4 = m["participation"] >= 0.90
    s5 = m["d"] > 0 and m["dA"] > 0 and m["dB"] > 0
    s6 = p < P_THRESH
    s7 = all(e["d_without"] > 0 for e in m["episodes"])
    st = m["stress10"]
    s8 = (st["cagr"] >= m["cagr_bh"] and abs(st["mdd"]) <= 0.75 * abs(m["mdd_bh"])
          and st["d"] > 0 and st["dA"] > 0 and st["dB"] > 0 and m["delay1"]["d"] > 0)
    s9 = m["d_calm"] > 0
    S = {"S1": bool(s1), "S2": bool(s2), "S3": bool(s3), "S4": bool(s4), "S5": bool(s5),
         "S6": bool(s6), "S7": bool(s7), "S8": bool(s8), "S9": bool(s9)}
    if all(S.values()):
        v = "PASS_DEV_CANDIDATE"
    elif s6:
        v = "CONTRADICTED"
    else:
        v = "REJECT"
    return {"S": S, "verdict": v}


def run_all(panel: dict, thetas=THETAS, B: int = B_FULL, workers: int | None = None) -> dict:
    workers = workers or os.cpu_count() or 1
    P, I, dates = panel["P"], panel["I"], panel["dates"]
    n = len(P)
    DATA.clear()
    cells = []
    for cid, th in enumerate(thetas):
        D, S, sma = decision_states(panel, th)
        k, unit, w = eval_map(n, D, S)
        rx = P[k + 1] / P[k] - 1.0
        ri = I[k + 1] / I[k] - 1.0
        Pe = P[BURN:n]
        DATA[cid] = {
            "theta": th, "S": S, "unit": unit, "w": w, "rx": rx, "ri": ri,
            "dates": dates[k + 1], "bull": P[k] > sma[k], "masks": episode_masks(Pe),
        }
        cells.append(cid)
    jobs = [(cid, ci, CHUNK) for cid in cells for ci in range((B + CHUNK - 1) // CHUNK)]
    with get_context("fork").Pool(workers) as pool:
        parts = pool.map(_null_chunk, jobs, chunksize=1)
    out = {}
    for cid in cells:
        dstar = np.concatenate([p_ for (c_, _, _), p_ in zip(jobs, parts) if c_ == cid])[:B]
        C = DATA[cid]
        m = cell_metrics(C)
        d_obs = m["d"]
        p = (1 + int(np.count_nonzero(dstar >= d_obs))) / (1 + len(dstar))
        m["p_null"] = float(p)
        m["null_draws"] = int(len(dstar))
        m["theta"] = C["theta"]
        m["cell"] = f"DD|SPY|IEF|th{C['theta']:.2f}"
        m.update(verdict(m, p))
        out[m["cell"]] = m
    adj = holm([out[c]["p_null"] for c in out])
    for c, a in zip(out, adj):
        out[c]["holm3"] = float(a)
    return out


def main() -> int:
    inp = Path(os.environ.get("INPUT", "/work/input"))
    B = int(os.environ.get("NDRAW", B_FULL))
    outdir = Path(os.environ.get("OUT", "out"))
    outdir.mkdir(parents=True, exist_ok=True)
    panel = load_panel(inp / "yahoo_daily_us_etf.parquet")
    dates = panel["dates"]
    print(f"panel {dates.min().date()}..{dates.max().date()} sessions={len(dates)} cpus={os.cpu_count()} B={B}", flush=True)
    res = run_all(panel, THETAS, B)
    family = "PASS_DEV_CANDIDATE" if any(r["verdict"] == "PASS_DEV_CANDIDATE" for r in res.values()) else (
        "CONTRADICTED" if any(r["verdict"] == "CONTRADICTED" for r in res.values()) else "REJECT")
    summary = {"panel": [str(dates.min().date()), str(dates.max().date())], "K": len(res),
               "M_cum": M_CUM, "p_thresh": P_THRESH, "family_verdict": family, "B": B}
    (outdir / "us_l2_r2_result_20261223.json").write_text(json.dumps({"summary": summary, "cells": res}, indent=1))
    print(json.dumps(summary, indent=1))
    for c, r in res.items():
        print(f"{c} cagr={r['cagr']*100:.2f} bh={r['cagr_bh']*100:.2f} mdd={r['mdd']*100:.1f} bh_mdd={r['mdd_bh']*100:.1f} "
              f"sw/yr={r['switches_per_year']:.2f} part={r['participation']:.3f} d={r['d']:+.4f} dA={r['dA']:+.4f} "
              f"dB={r['dB']:+.4f} p={r['p_null']:.2e} holm3={r['holm3']:.3f} eps={len(r['episodes'])} "
              f"d_calm={r['d_calm']:+.4f} {r['verdict']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
