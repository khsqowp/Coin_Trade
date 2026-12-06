"""M5 TRAIN-only intraday scan, cost stress, and timing null."""
import argparse
import csv
from itertools import product
import json

import numpy as np
import pandas as pd

import hx_coin as H
from h5_coin_core import build_rebal_schedule, sample_shifts
from report_coin import is_flag
from M5_data import STOP, data_path, load_panel
from M5_plugins import WARMUP, episodes, features, plugins, schedule

SCENARIOS = H.SCENARIOS | {"cost_3x": (0.0018, 1)}
COIN_REFS = ["coin_i37_05", "coin_i06_05", "coin_c12_08", "coin_c28_06"]
US_REFS = ["us_x01_credit", "us_b01x_volratio", "us_b25x_purecorr", "us_h3_lowdur"]
SEED = 202612065


def read_reference(path, cutoff):
    dates, returns = [], []
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        has_returns = "daily_ret" in reader.fieldnames
        for row in reader:
            date = pd.Timestamp(row["date"], tz="UTC")
            if date > cutoff:
                break
            if dates and date <= dates[-1]:
                raise ValueError(f"unsorted NAV: {path.name}")
            dates.append(date)
            value = row["daily_ret" if has_returns else "nav"].strip()
            returns.append(float(value) if value else np.nan)
    series = pd.Series(returns, index=pd.DatetimeIndex(dates), dtype=float)
    if not has_returns:
        series = series.pct_change(fill_method=None)
    return series[np.isfinite(series)]


def refs():
    names = [(s, "2023-11-06") for s in COIN_REFS] + [(s, "2018-10-26") for s in US_REFS]
    return {s: read_reference(data_path(f"hx_nav/{s}.csv"), pd.Timestamp(d, tz="UTC")) for s, d in names}


def daily_returns(path, dates):
    if path.failed:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    nav = pd.Series(path.nav[:-1], index=dates[:-1]).resample("1D").last()
    return nav.pct_change(fill_method=None).dropna()


def correlation(returns, reference):
    pairs = pd.concat([returns, reference], axis=1, join="inner").dropna()
    valid = len(pairs) >= 100 and (pairs.nunique() > 1).all()
    return {"rho": float(pairs.iloc[:, 0].corr(pairs.iloc[:, 1])) if valid else None,
            "overlap_days": len(pairs)}


def trade_breakdown(path, ends, weights, dates, symbols):
    if path.failed:
        return None
    basket, symbol = np.nonzero(weights)
    trades = np.asarray(path.trades, dtype=float).reshape(-1, 3)
    if not np.array_equal(trades[:, 2], symbol):
        raise ValueError("trade attribution differs from scheduled exits")
    rows = pd.DataFrame({"year": dates[ends[basket]+1].year,
                         "symbol": np.asarray(symbols)[symbol], "pnl": trades[:, 0]})
    return {
        "baskets": len(ends),
        **{f"by_{group}": rows.groupby(group)["pnl"].agg(["size", "sum"])
           .rename(columns={"size": "trades", "sum": "pnl"})
           .rename(index=str).to_dict("index") for group in ("year", "symbol")},
    }


def score_cell(panel, exercise, references, cid, threshold, hold):
    starts, ends, weights = exercise
    days, targets = schedule(*exercise)
    row = {"id": cid, "threshold": threshold, "hold_hours": hold, "universe": "um"}
    for name, (fee, lag) in SCENARIOS.items():
        path, turnover, active = H.simulate_weights(panel, days, targets, fee, lag)
        score = H.lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, None)
        returns = daily_returns(path, panel.dates)
        sd = returns.std()
        score["sharpe"] = float(returns.mean() / sd * np.sqrt(365)) if sd > 0 else None
        year_scale = (panel.index_ms[1] - panel.index_ms[0]) / H.lane_s.DAY
        score.update(annualized_turnover=turnover / year_scale, active_bar_fraction=active)
        row[name] = score
        if name == "base":
            row["trade_breakdown"] = trade_breakdown(path, ends, weights, panel.dates, panel.symbols)
            row["correlations"] = {key: correlation(returns, ref) for key, ref in references.items()}
    return row


def shifted_episodes(starts, ends, weights, start, span, shift):
    lo = (starts - start + shift) % span
    hi = lo + (ends - starts)
    wraps = hi > span
    return (start + np.r_[lo, np.zeros(wraps.sum(), dtype=int)],
            start + np.r_[np.minimum(hi, span), hi[wraps] - span],
            np.vstack([weights, weights[wraps]]))


class EpisodeNull:
    """Exact flat-to-flat hx_coin accounting, vectorized across independent baskets."""

    def __init__(self, panel):
        self.opens = panel.opens
        self.closes = panel.closes
        self.funding = np.cumsum(panel.settlements[:, 0], axis=0)
        self.final = panel.n_complete

    def net(self, starts, ends, weights, fee):
        filled = starts + 1 < self.final
        entry, exit_ = starts[filled] + 1, np.minimum(ends[filled] + 1, self.final)
        w = weights[filled]
        gross = np.abs(w).sum(axis=1)
        rem = 1 / (1 + fee * gross)
        units = w / self.opens[entry]
        pnl = np.sum(units * (self.opens[exit_] - self.opens[entry]), axis=1)
        funding = np.sum(units * (self.funding[exit_] - self.funding[entry]), axis=1)
        exit_cost = fee * np.sum(np.abs(units) * self.opens[exit_], axis=1)
        factor = rem * (1 + pnl - funding - exit_cost)
        if not np.isfinite(factor).all() or (factor <= 0).any():
            return -1.0
        for offset in range(int((exit_ - entry).max(initial=0))):
            active = entry + offset < exit_
            t, e, q = entry[active]+offset, entry[active], units[active]
            funding = (q * (self.funding[t] - self.funding[e])).sum(axis=1)
            for prices in (self.opens, self.closes):
                if np.any(1 + (q * (prices[t] - self.opens[e])).sum(axis=1) - funding <= 0):
                    return -1.0
        return float(np.expm1(np.log(factor).sum()))


def null_test(engine, exercise, observed):
    if observed is None:
        return None
    days, targets = schedule(*exercise)
    active, _, _ = build_rebal_schedule(engine.final, WARMUP, days, targets)
    span = len(active)
    shifts, mode = sample_shifts(span, 1000, SEED)
    if not np.isclose(engine.net(*exercise, SCENARIOS["base"][0]), observed, rtol=1e-8, atol=1e-10):
        raise ValueError("episode simulator does not match hx_coin")
    null = np.array([engine.net(*shifted_episodes(*exercise, WARMUP, span, k), SCENARIOS["base"][0])
                     for k in shifts])
    p = float((1 + np.count_nonzero(null >= observed)) / (len(null)+1))
    return {"draws": len(null), "seed": SEED, "sampling": mode, "percentile": float((null < observed).mean()*100),
            "net_p95": float(np.quantile(null, .95)), "net_median": float(np.median(null)),
            "p": p, "nav_fail": int(np.sum(null == -1.0)), "null_net_returns": null.tolist()}


def evaluate(panel, feature, plugin, minutes, references):
    settings = list(product(*plugin.axes))
    exercises, cells = [], []
    directions = {a: plugin.fn(feature, a) for a in plugin.axes[0]}
    for i, (threshold, hold) in enumerate(settings):
        exercise = episodes(directions[threshold], hold * (60 // minutes), plugin.warmup)
        row = score_cell(panel, exercise, references, f"{plugin.prefix}-{i+1:02d}", threshold, hold)
        x, y = divmod(i, len(plugin.axes[1]))
        row.update(x=x, y=y)
        exercises.append(exercise)
        cells.append(row)
    summary = H._grid_flatness_and_summary(cells, *map(len, plugin.axes))
    selected = {summary["winner"]}
    for row in cells:
        row["flag"] = is_flag(row)
        if row["flag"]:
            selected.add(row["id"])
    engine = EpisodeNull(panel)
    for row, exercise in zip(cells, exercises):
        if row["id"] in selected and row["base"]["trades"]:
            row["circular_null"] = null_test(engine, exercise, row["base"]["net_return"])
        row["low_corr"] = all(
            row["correlations"][ref]["rho"] is not None and abs(row["correlations"][ref]["rho"]) < .5
            for ref in COIN_REFS
        )
    print(f"{minutes}m {plugin.name}: {summary['winner']}", flush=True)
    return summary | {"cells": cells}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--minutes", type=int, choices=(30, 60), required=True)
    args = ap.parse_args()
    target = data_path(f"M5_{args.minutes}m_20261206.json")
    if target.exists():
        raise FileExistsError(target)
    references = refs()
    panel, oi = load_panel(args.minutes)
    feature = features(panel.signal_frame(), oi, 60 // args.minutes)
    followup = ("compression_break", "volume_follow", "oi_flush_rebound", "wick_absorption")
    selected = plugins(args.minutes, None if args.minutes == 60 else followup,
                       hold_hours=(2, 4, 6) if args.minutes == 60 else (1, 2, 3))
    families = {p.name: evaluate(panel, feature, p, args.minutes, references) for p in selected}
    count = sum(f["settings"] for f in families.values())
    for family in families.values():
        for row in family["cells"]:
            if null := row.get("circular_null"):
                null["p_bonf_round"] = min(1.0, count * null["p"])
    payload = {
        "scope": "TRAIN_ONLY_NOT_G", "bar_minutes": args.minutes, "rows": panel.n_complete,
        "symbols": panel.symbols, "start": panel.dates[0].isoformat(), "last_open_ms": STOP,
        "cells_counted_in_denominator": count, "scenarios": SCENARIOS, "btc_2022": panel.btc_2022,
        "oi_covered_bars_by_symbol": dict(zip(panel.symbols, np.isfinite(oi).sum(axis=0).tolist())),
        "families": families,
    }
    H.lane_s.write_output(target, json.dumps(payload, allow_nan=False) + "\n")
    print(f"cells={count} sha256={H.lane_s.digest(target)} out={target}", flush=True)


if __name__ == "__main__":
    main()
