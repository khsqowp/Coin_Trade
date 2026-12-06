"""Run fixed U1 historical diagnostics and replay the original ETF NAVs."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import random

import numpy as np
import pandas as pd

import u1_data as D
import nulltest_us as N
import m1_data
import m1_plugins
import m2_plugins
import us_roster_runner as H
from research_paths import create_exclusive_data_file

L = D.L
REPLAY_END = pd.Timestamp("2017-12-29")
REFERENCES = {
    "B01X_18": "us_b01x_volratio.csv", "B25X_15": "us_b25x_purecorr.csv",
    "LOWDUR_315": "us_h3_lowdur.csv", "M123_06": "us_m1_m123_06_rybe_spy.csv",
    "M231_13": "us_m2_usdbond_spy.csv",
}
WINDOWS = {
    "gulf": ("1990-07-01", "1990-10-31"),
    "1994": ("1994-01-01", "1994-12-31"),
    "dotcom": ("2000-01-01", "2002-12-31"),
}


def tracking(curve, actual_close):
    nav, qa = D.build_synthetic_bonds(curve, actual_close.index)
    result = {}
    for sym in ("IEF", "TLT"):
        x, y = (f[sym].pct_change().iloc[1:] for f in (nav, actual_close))
        err = x - y
        result[sym] = {
            "n": len(err), "correlation": float(x.corr(y)),
            "tracking_error": float(err.std() * math.sqrt(252)),
            "annualized_mean_bias": float(err.mean() * 252),
            "actual_total": float((1 + y).prod() - 1),
            "synthetic_total": float((1 + x).prod() - 1),
        }
    return result, qa


def align_tips(fred, dates):
    return m1_data.align_pit_frame(fred, dates, pit_lag=2, ffill_limit=3).rename(columns=str.lower)


def historical_schedules(close, fred, cot):
    dates = close.index
    start = dates.searchsorted(D.OOS_COMMON_START)
    low_start = dates.searchsorted(close["LQD"].first_valid_index()) + 315
    tips = align_tips(fred, dates)
    tips_valid = (tips - tips.shift(42)).notna().all(axis=1)
    m1_start = dates.searchsorted(tips_valid[tips_valid].index[0])
    cot_valid = []
    for table in cot.values():
        z = D.m2_cot_data.rolling_zscore(table["spec_net"], 78)
        cot_valid.append(D.align_cot_feature_pit(table, z, dates))
    m2_start = max(start, np.flatnonzero(np.isfinite(cot_valid).all(axis=0))[0])
    b = np.arange(start, len(dates) - 2, 5)
    lo = np.arange(low_start, len(dates) - 2, 10)
    m1 = np.arange(m1_start, len(dates) - 2, 10)
    m2 = D.m2_cot_data.friday_signal_days(dates, m2_start)
    return {
        "B01X_18": (b, H.targets_b01x_18(close, b)),
        "B25X_15": (b, H.targets_b25x_15(close, b)),
        "LOWDUR_315": (lo, H.targets_lowdur_315(close, lo)),
        "M123_06": (m1, m1_plugins.realyield_breakeven_spyonly(close, close, tips, m1, 42, 0.25)),
        "M231_13": (m2, m2_plugins.w_usd_bond_spyonly(close, close, m2, 78, 1.0, cot=cot)),
    }


def stats(nav):
    values = nav.to_numpy()
    r = nav.pct_change().dropna()
    out = L.summarize(values / values[0], nav.index)
    out["sharpe"] = float(r.mean() / r.std() * math.sqrt(252)) if r.std() > 0 else 0.0
    out["annualized_return"] = float((values[-1] / values[0]) ** (252 / len(r)) - 1)
    return out


def window_result(series, begin, end):
    if series.index[0] > pd.Timestamp(begin) or series.index[-1] < pd.Timestamp(end):
        return None
    ref = series.loc[series.index < begin].iloc[-1]
    return float(series.loc[begin:end].iloc[-1] / ref - 1)


def circular(op, cl, days, targets, observed, turnover):
    start = int(days[0])
    span = len(op) - 2 - start
    if span > 1000:
        return N.run_circular_shift_null(
            op, cl, days, targets, observed["sharpe"], observed["net_return"], turnover, 1000, 61206,
        )
    scores = []
    for shift in range(1, span):
        d, t = N.circular_shift_schedule(days, targets, start, span, shift)
        nav, _, turn = N.simulate_fast(op, cl, d, t)
        r = N.nav_to_daily_returns(nav, start)
        scores.append((r.mean() / r.std(ddof=1) * math.sqrt(252), nav[-1] - 1, turn))
    all_scores = np.asarray(scores)
    draws = random.Random(61206).choices(range(len(scores)), k=1000)
    args = ("circular_shift", 61206, observed["sharpe"], observed["net_return"], turnover)
    out = N._summarize_null(*args, *all_scores[draws].T)
    out["exhaustive"] = N._summarize_null(*args, *all_scores.T)
    return out


def randomized_rebalance(op, cl, days, targets, observed, turnover):
    rng = np.random.default_rng(61207)
    start = int(days[0])
    available = np.arange(start + 1, len(op) - 2)
    draws = []
    for _ in range(200):
        schedule = np.r_[start, np.sort(rng.choice(available, len(days) - 1, replace=False))]
        nav, _, turn = N.simulate_fast(op, cl, schedule, targets)
        r = N.nav_to_daily_returns(nav, start)
        draws.append((r.mean() / r.std(ddof=1) * math.sqrt(252), nav[-1] - 1, turn))
    return N._summarize_null(
        "random_rebalance_days", 61207, observed["sharpe"], observed["net_return"],
        turnover, *np.asarray(draws).T,
    )


def evaluate(opens, close, days, targets):
    start = int(days[0])
    dates = close.index
    used = targets.max(axis=0) > 0
    if not all(np.isfinite(f.iloc[start:, used].to_numpy()).all() for f in (opens, close)):
        raise ValueError("missing price after first signal")
    op, cl = (f.fillna(1.0).to_numpy() for f in (opens, close))
    benchmarks = H.simulate_benchmarks(opens.fillna(1.0), close.fillna(1.0), start)
    result = {"start": str(dates[start].date()), "end": str(dates[-1].date()), "scenarios": {}}
    nav_paths = {}
    for name, (fee, lag) in L.SCENARIOS.items():
        nav, first, orders, turn = L.simulate(op, cl, days, targets, fee, lag)
        strategy = pd.Series(nav[start:], index=dates[start:])
        nav_paths[name] = strategy
        paths = {"strategy": strategy, "60/40": benchmarks["BAL_60_40"][name], "SPY": benchmarks["SPY"][name]}
        result["scenarios"][name] = {
            **{key: stats(s) for key, s in paths.items()},
            "first_fill": str(dates[first].date()), "rebalance_orders": orders + 1,
            "target_changes": int(np.count_nonzero(np.any(np.diff(targets, axis=0), axis=1))),
            "turnover": turn,
            "windows": {
                w: {key: window_result(s, *interval) for key, s in paths.items()}
                for w, interval in WINDOWS.items()
            },
        }
    base = result["scenarios"]["base"]
    result["circular"] = circular(op, cl, days, targets, base["strategy"], base["turnover"])
    result["random_rebalance"] = randomized_rebalance(op, cl, days, targets, base["strategy"], base["turnover"])
    return result, nav_paths


def replay(opens, close, fred, cot):
    dates = close.index
    h8, _ = H.build_roster_schedules(close, mode="train")
    d1 = np.arange(260, len(dates) - 2, 10)
    d2 = D.m2_cot_data.friday_signal_days(dates, 253)
    # M2's original warmup starts with the 2001 file and does not use the old DX code.
    cot_m2 = {k: t[t["as_of_date"] >= "2001-01-01"].reset_index(drop=True) for k, t in cot.items()}
    h8["M123_06"] = d1, m1_plugins.realyield_breakeven_spyonly(close, opens, align_tips(fred, dates), d1, 42, 0.25)
    h8["M231_13"] = d2, m2_plugins.w_usd_bond_spyonly(close, opens, d2, 78, 1.0, cot=cot_m2)
    out = {}
    for key, file in REFERENCES.items():
        days, targets = h8[key]
        nav, _, _, _ = L.simulate(opens.to_numpy(), close.to_numpy(), days, targets, 0.001, 1)
        ref = pd.read_csv(D.safe_data_path(Path("hx_nav") / file), parse_dates=["date"]).set_index("date")
        D.assert_cutoff(ref.index, file)
        end = REPLAY_END if key == "M231_13" else D.TRAIN_CUTOFF
        series = pd.Series(nav[days[0]:], index=dates[days[0]:]).loc[:end]
        ref = ref.loc[:end, "nav"]
        if not series.index.equals(ref.index):
            raise ValueError(f"replay date mismatch for {key}")
        diff = float((series - ref).abs().max())
        out[key] = {"n": len(ref), "end": str(end.date()), "max_nav_diff": diff, "matched": diff < 1e-10}
    return out


def main():
    root = D.require_td_root()
    output = D.safe_data_path(root / "u1_time_oos_20261206.json")
    if output.exists():
        raise FileExistsError(output)
    etf = D.load_frozen_etf()
    _, _, actual_o, actual_c, _ = L.aligned_prices(etf)
    curve, curve_meta = D.load_treasury_curve()
    bond_fit, fit_qa = tracking(curve, actual_c)
    print(json.dumps(bond_fit, ensure_ascii=False), flush=True)
    opens, close, bonds, history_qa, provenance = D.make_historical_prices(etf, curve)
    fred, fred_meta = D.load_fred_macro(("BAA10Y", "AAA10Y", "DFII10", "T10YIE"))
    hist_fred = fred.loc[:D.ETF_COMMON_START]
    cot, cot_qa = D.load_cot_history(REPLAY_END)
    hist_cot = {k: t[t["as_of_date"] <= D.ETF_COMMON_START] for k, t in cot.items()}
    schedules = historical_schedules(close, hist_fred, hist_cot)
    evaluated = {}
    for key, (days, targets) in schedules.items():
        evaluated[key], _ = evaluate(opens, close, days, targets)
        print(key, evaluated[key]["start"], evaluated[key]["scenarios"]["base"]["strategy"]["net_return"], flush=True)
    payload = {
        "scope": "TRAIN_ONLY_NOT_G", "cells_counted_in_denominator": len(schedules),
        "cutoff": str(D.TRAIN_CUTOFF.date()), "bond_fit": bond_fit, "fit_qa": fit_qa,
        "historical_bond_qa": history_qa, "bond_windows": {
            key: {sym: window_result(bonds[sym], *period) for sym in ("IEF", "TLT")}
            for key, period in WINDOWS.items()
        },
        "provenance": {**provenance, "treasury": curve_meta, "fred": fred_meta, "cot": cot_qa,
                       "etf_sha256": L.PANEL_SHA},
        "fred_starts": {k: str(hist_fred[k].first_valid_index().date()) for k in hist_fred},
        "replay": replay(actual_o, actual_c, fred, cot), "sleeves": evaluated,
    }
    with os.fdopen(create_exclusive_data_file(output), "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


if __name__ == "__main__":
    main()
