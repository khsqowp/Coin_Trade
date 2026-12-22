#!/usr/bin/env python3
"""US lane L2 DEV evaluation (PREREG_US_L2_20261222.md). Date guard at 2018-10-26. No holdout rows are loaded."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

CUT = pd.Timestamp("2018-10-26")
BURN = 252
COST = 0.0005
COST_STRESS = 0.0010
SEED = 20261222
NDRAW = 2000
YAHOO_REL = "external/equities/us/yahoo_daily_us_etf.parquet"
FF_REL = "external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv"
BEAR = (pd.Timestamp("2007-10-09"), pd.Timestamp("2009-03-09"))
HALF_A_END = pd.Timestamp("2010-12-31")


def guard(dates) -> pd.DatetimeIndex:
    d = pd.DatetimeIndex(dates)
    if len(d) and d.max() > CUT:
        raise RuntimeError(f"holdout row loaded: {d.max().date()}")
    return d


def load_rf(root: Path) -> pd.Series:
    rows = []
    with open(root / FF_REL) as fh:
        for line in fh:
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 5 or len(parts[0]) != 8 or not parts[0].isdigit():
                continue
            d = pd.Timestamp(parts[0])
            if d > CUT:
                break  # stop at first row after the cut, as the prereg loader does
            rf = float(parts[4])
            if rf <= -99:
                continue  # CRSP missing sentinel
            rows.append((d, rf / 100.0))
    return pd.Series(dict(rows), dtype=float).sort_index()


def make_panel(dates, spy, qqq, ief, rf) -> dict:
    return {
        "dates": guard(dates),
        "SPY": np.asarray(spy, float),
        "QQQ": np.asarray(qqq, float),
        "IEF": np.asarray(ief, float),
        "RF": np.asarray(rf, float),
    }


def load_panel(root: Path) -> dict:
    px = pd.read_parquet(
        root / YAHOO_REL,
        columns=["ticker", "date", "adj_close"],
        filters=[("date", "<=", CUT.to_pydatetime()), ("ticker", "in", ["SPY", "QQQ", "IEF"])],
    )
    guard(px["date"])
    wide = px.pivot(index="date", columns="ticker", values="adj_close").sort_index().dropna()
    df = wide.join(load_rf(root).rename("RF"), how="inner").dropna()
    return make_panel(df.index, df["SPY"], df["QQQ"], df["IEF"], df["RF"])


def fwd_ret(p: np.ndarray) -> np.ndarray:
    """ret[k] = p[k+1]/p[k]-1: the return earned by a position set at close k."""
    return p[1:] / p[:-1] - 1.0


def cash_ret(rf: np.ndarray) -> np.ndarray:
    return rf[1:]  # cash earns the RF of the day after the decision


def month_end_idx(dates: pd.DatetimeIndex) -> np.ndarray:
    s = pd.Series(np.arange(len(dates)), index=dates)
    return s.groupby([dates.year, dates.month]).max().to_numpy()


def week_end_idx(dates: pd.DatetimeIndex) -> np.ndarray:
    s = pd.Series(np.arange(len(dates)), index=dates)
    iso = dates.isocalendar()
    return s.groupby([iso.year.values, iso.week.values]).max().to_numpy()


def eval_idx(dates, idx):
    return idx[(idx >= BURN) & (idx <= len(dates) - 2)]


def weights_from_decisions(n: int, idx: np.ndarray, val: np.ndarray) -> np.ndarray:
    w = np.full(n, np.nan)
    w[idx] = val
    w[:BURN] = 1.0
    return pd.Series(w).ffill().fillna(1.0).to_numpy()


def cell_weights(pan: dict, cell: dict) -> np.ndarray:
    """Weights w[k] in X for k in 0..T-2 (set at close k, earn ret[k]). Uses data dated <= k only."""
    dates = pan["dates"]
    T = len(dates)
    px = pan[cell["X"]]
    h = cell["h"]
    if h == "H1":
        lag = 21 * cell["L"]
        idx = eval_idx(dates, month_end_idx(dates))
        cr = np.cumprod(1.0 + pan["RF"])
        val = (px[idx] / px[idx - lag] - 1.0 > cr[idx] / cr[idx - lag] - 1.0).astype(float)
        return weights_from_decisions(T - 1, idx, val)
    if h == "H2":
        n_sma, band = cell["N"], cell["b"]
        sma = pd.Series(px).rolling(n_sma).mean().to_numpy()
        idx = eval_idx(dates, week_end_idx(dates))
        state, vals = 1.0, []
        for t in idx:
            if state == 1.0 and px[t] < sma[t] * (1.0 - band):
                state = 0.0
            elif state == 0.0 and px[t] > sma[t] * (1.0 + band):
                state = 1.0
            vals.append(state)
        return weights_from_decisions(T - 1, idx, np.array(vals))
    if h == "H3":
        lag = 21 * cell["M"]
        idx = eval_idx(dates, month_end_idx(dates))
        ief = pan["IEF"]
        cond = px[idx] / px[idx - lag] - 1.0 > ief[idx] / ief[idx - lag] - 1.0
        if cell["gate"] == "on":
            sma200 = pd.Series(px).rolling(200).mean().to_numpy()
            cond = cond & (px[idx] > sma200[idx])
        return weights_from_decisions(T - 1, idx, cond.astype(float))
    raise ValueError(h)


def port_ret(W: np.ndarray, rx: np.ndarray, rf: np.ndarray, cost: float) -> np.ndarray:
    """W: (draws, n) weights. Cost is charged on the decision day when the weight changes (first day free)."""
    W = np.atleast_2d(W)
    prev = np.concatenate([W[:, :1], W[:, :-1]], axis=1)
    return W * rx + (1.0 - W) * rf - cost * np.abs(W - prev)


def cagr(r: np.ndarray) -> float:
    return float(np.exp(np.log1p(r).sum() * 252.0 / len(r)) - 1.0)


def mdd(r: np.ndarray) -> float:
    eq = np.cumprod(1.0 + r)
    return float(np.min(eq / np.maximum.accumulate(eq) - 1.0))


def holm(p: np.ndarray) -> np.ndarray:
    m = len(p)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(np.argsort(p)):
        running = max(running, (m - rank) * p[i])
        adj[i] = min(1.0, running)
    return adj


def evaluate_cell(w: np.ndarray, pan: dict, xkey: str, fkind: str, rng, ndraw: int = NDRAW) -> dict:
    dates = pan["dates"]
    k = np.arange(BURN, len(dates) - 1)
    n = len(k)
    rx = fwd_ret(pan[xkey])[k]
    rf = (cash_ret(pan["RF"]) if fkind == "CASH" else fwd_ret(pan["IEF"]))[k]
    we = w[k]
    rp = port_ret(we, rx, rf, COST)[0]
    diff = np.log1p(rp) - np.log1p(rx)
    dk = dates[k]
    mA = np.asarray(dk <= HALF_A_END)
    mB = ~mA
    mex = ~np.asarray((dk >= BEAR[0]) & (dk <= BEAR[1]))
    d = 252.0 * diff.mean()
    # circular shift of the weight path only; returns, costs recomputed on the shifted path
    j = rng.integers(63, n - 63 + 1, size=ndraw)
    Wb = we[(np.arange(n)[None, :] + j[:, None]) % n]
    db = 252.0 * (np.log1p(port_ret(Wb, rx, rf, COST)) - np.log1p(rx)[None, :]).mean(axis=1)
    p = (1 + int(np.count_nonzero(db >= d))) / (1 + ndraw)
    rps = port_ret(we, rx, rf, COST_STRESS)[0]
    dst = np.log1p(rps) - np.log1p(rx)
    switches = int(np.count_nonzero(np.diff(we) != 0))
    return {
        "d": float(d),
        "dA": float(252.0 * diff[mA].mean()),
        "dB": float(252.0 * diff[mB].mean()),
        "d_ex_bear": float(252.0 * diff[mex].mean()),
        "p_circ": float(p),
        "cagr": cagr(rp),
        "mdd": mdd(rp),
        "cagr_bh": cagr(rx),
        "mdd_bh": mdd(rx),
        "switches_per_year": switches / (n / 252.0),
        "stress": {
            "d": float(252.0 * dst.mean()),
            "dA": float(252.0 * dst[mA].mean()),
            "dB": float(252.0 * dst[mB].mean()),
            "cagr": cagr(rps),
            "mdd": mdd(rps),
        },
        "n": int(n),
        "exposure": float(we.mean()),
    }


def build_grid() -> list[dict]:
    cells = []
    for X in ["SPY", "QQQ"]:
        for F in ["CASH", "IEF"]:
            for L in [3, 6, 9, 12]:
                cells.append({"h": "H1", "X": X, "F": F, "L": L})
            for N in [150, 200, 250]:
                for b in [0.0, 0.02, 0.04]:
                    cells.append({"h": "H2", "X": X, "F": F, "N": N, "b": b})
        for M in [3, 6, 12]:
            for gate in ["on", "off"]:
                cells.append({"h": "H3", "X": X, "F": "IEF", "M": M, "gate": gate})
    return cells


def cell_id(c: dict) -> str:
    if c["h"] == "H1":
        return f"H1|{c['X']}|{c['F']}|L{c['L']}"
    if c["h"] == "H2":
        return f"H2|{c['X']}|{c['F']}|N{c['N']}|b{c['b']}"
    return f"H3|{c['X']}|IEF|M{c['M']}|gate{c['gate']}"


def verdicts(out: list[dict]) -> list[dict]:
    adj = holm(np.array([r["p_circ"] for r in out]))
    for r, a in zip(out, adj):
        r["holm"] = float(a)
        s1 = r["cagr"] >= r["cagr_bh"]
        s2 = abs(r["mdd"]) <= 0.75 * abs(r["mdd_bh"])
        s3 = r["switches_per_year"] <= 6
        s4 = r["d"] > 0 and r["dA"] > 0 and r["dB"] > 0
        s5 = bool(a < 0.05)
        s7 = r["d_ex_bear"] > 0
        st = r["stress"]
        s6 = st["cagr"] >= r["cagr_bh"] and abs(st["mdd"]) <= 0.75 * abs(r["mdd_bh"]) and st["d"] > 0 and st["dA"] > 0 and st["dB"] > 0
        r["S"] = {"S1": bool(s1), "S2": bool(s2), "S3": bool(s3), "S4": bool(s4), "S5": s5, "S6_obs": bool(s6), "S7": bool(s7)}
        if s1 and s2 and s3 and s4 and s5 and s7:
            r["verdict"] = "PASS_DEV_CANDIDATE"
        elif s5:
            r["verdict"] = "CONTRADICTED"
        else:
            r["verdict"] = "REJECT"
    return out


def run_all(pan: dict, ndraw: int = NDRAW) -> list[dict]:
    rng = np.random.default_rng(SEED)
    out = []
    for c in build_grid():
        r = evaluate_cell(cell_weights(pan, c), pan, c["X"], c["F"], rng, ndraw)
        r["cell"] = cell_id(c)
        out.append(r)
    return verdicts(out)


def main() -> int:
    root = Path(os.environ["TRADING_DATA_DIR"])
    pan = load_panel(root)
    dates = pan["dates"]
    print(f"panel {dates.min().date()}..{dates.max().date()} sessions={len(dates)} eval_sessions={len(dates) - 1 - BURN}")
    res = run_all(pan)
    passes = [r["cell"] for r in res if r["verdict"] == "PASS_DEV_CANDIDATE"]
    summary = {
        "panel": [str(dates.min().date()), str(dates.max().date())],
        "K": len(res),
        "n_pass": len(passes),
        "min_holm": min(r["holm"] for r in res),
        "n_S1_S2": sum(1 for r in res if r["S"]["S1"] and r["S"]["S2"]),
        "n_S5": sum(1 for r in res if r["S"]["S5"]),
        "n_contradicted": sum(1 for r in res if r["verdict"] == "CONTRADICTED"),
        "verdict_family": "PASS_DEV_CANDIDATE" if passes else ("CONTRADICTED" if any(r["verdict"] == "CONTRADICTED" for r in res) else "REJECT"),
    }
    out_dir = root / "us_l2_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "us_l2_result_20261222.json").write_text(json.dumps({"summary": summary, "cells": res}, indent=1))
    print(json.dumps(summary, indent=1))
    for r in sorted(res, key=lambda x: x["holm"]):
        print(f"{r['cell']:<28} cagr={r['cagr']*100:6.2f} bh={r['cagr_bh']*100:6.2f} mdd={r['mdd']*100:6.1f} "
              f"bh_mdd={r['mdd_bh']*100:6.1f} sw/yr={r['switches_per_year']:5.1f} d={r['d']:+.4f} "
              f"dA={r['dA']:+.4f} dB={r['dB']:+.4f} p={r['p_circ']:.4f} holm={r['holm']:.3f} {r['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
