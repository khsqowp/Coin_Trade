"""Run the fixed TRAIN-only CR2 screen and every null and stress scenario."""
from dataclasses import replace
import json
import os
from pathlib import Path

import numpy as np

from CR2_factors import factors, portfolio
from CR2_null import daily_ret, sharpe, simulate_batch
from CR2_panel import load_panel, read_auxiliary
from h10_delisted_panel import simulate_weights_dynamic
from research_paths import create_exclusive_data_file, require_within_trading_data

FEE = 0.0006
SHIFTS = 1000
RANDOM = 200
SEED = 20261206
OUTPUT = "CR2_results_btcfix_20261206.json"


def observed(dp, days, targets, mode, fee=FEE, lag=1):
    path, turn, active, exits = simulate_weights_dynamic(dp, days, targets, fee, lag, mode == "long")
    nav = np.zeros(len(dp.panel.opens))
    nav[:len(path.nav)] = path.nav
    trade = np.array([x[0] for x in path.trades])
    loss = -trade[trade < 0].sum()
    return daily_ret(nav), {
        "target_rebalances": int(np.count_nonzero(np.abs(targets).sum(axis=1) > 0)),
        "failed": bool(path.failed), "trades": len(trade),
        "profit_factor": float(trade[trade > 0].sum() / loss) if loss > 0 else None,
        "max_drawdown": float((1 - nav / np.maximum.accumulate(np.r_[1, nav])[1:]).max()),
        "annual_turnover": turn, "active_fraction": active,
        "delist_exits": len(exits),
        "delist_names": sorted({e["symbol"] for e in exits}),
    }


def stats(r, mask):
    return {"net": float(np.prod(1 + r[mask]) - 1), "sharpe": float(sharpe(r[mask]))}


def beat(r, refs):
    return all(r["net"] > x["net"] and r["sharpe"] > x["sharpe"] for x in refs)


def null_tests(dp, days, score, beta, available, mode, actual, rng):
    offsets = rng.choice(np.arange(1, len(score)), SHIFTS, replace=False)
    net = []
    sharpes = []
    for start in range(0, SHIFTS + RANDOM, 100):
        if start < SHIFTS:
            moved = score[(days[:, None] - offsets[None, start:start + 100]) % len(score)]
        else:
            moved = np.where(np.isfinite(score[days, None]),
                             rng.normal(size=(len(days), 100, score.shape[1])), np.nan)
        targets = portfolio(moved, beta[days, None], available[days, None], mode)
        nav = simulate_batch(dp, days, targets, FEE)
        net.extend(nav[-1] - 1)
        sharpes.extend(sharpe(daily_ret(nav)))
    return {
        name: {metric: float((1 + np.count_nonzero(np.asarray(series[sl]) >= actual[metric]))
                             / (1 + len(series[sl])))
               for metric, series in (("net", net), ("sharpe", sharpes))}
        for name, sl in (("shift", slice(SHIFTS)), ("random", slice(SHIFTS, None)))
    }


def btc_buy_hold(opening, closes, fee):
    """Unlevered spot BTC buy-and-hold with entry and terminal fees."""
    if not np.isfinite(opening) or opening <= 0 or not np.all(np.isfinite(closes) & (closes > 0)):
        raise ValueError("BTC spot benchmark requires a complete positive price history")
    nav = closes / (opening * (1 + fee))
    return daily_ret(np.r_[nav, nav[-1] * (1 - fee)])


def equal_weight(dp, days, available, fee, lag):
    targets = available[days].astype(float)
    targets /= np.maximum(targets.sum(axis=1, keepdims=True), 1)
    return observed(dp, days, targets, "long", fee, lag)[0]


def references(dp, days, available, btc_open, btc_closes):
    return {(fee, lag): (btc_buy_hold(btc_open, btc_closes, fee),
                         equal_weight(dp, days, available, fee, lag))
            for fee, lag in ((FEE, 1), (2 * FEE, 1), (FEE, 2))}


def evaluate(dp, step, score, beta, eligible, mode, halves, masks, refs, half_refs):
    days = np.arange(0, len(score) - 2, step)
    whole = masks["full"]
    entry = {}
    for name, (fee, lag) in {"base": (FEE, 1), "cost2x": (FEE * 2, 1), "delay1": (FEE, 2)}.items():
        targets = portfolio(score[days], beta[days], eligible[days], mode)
        r, details = observed(dp, days, targets, mode, fee, lag)
        benchmarks = refs[(fee, lag)]
        perf = stats(r, whole)
        comparators = [stats(x, whole) for x in benchmarks] if mode == "long" else [{"net": 0, "sharpe": 0}]
        entry[name] = perf | details | {"beat": beat(perf, comparators)}
        if name == "base":
            base = r
            entry["target_beta_max"] = float(abs((targets * np.nan_to_num(beta[days])).sum(axis=1)).max())
            entry["target_net_max"] = float(abs(targets.sum(axis=1)).max())
    hold, ew = refs[(FEE, 1)]
    entry["time"] = {}
    for name, mask in masks.items():
        if name == "full":
            continue
        perf = stats(base, mask)
        btc, market = stats(hold, mask), stats(ew, mask)
        count = int(np.count_nonzero(np.abs(targets[masks[name][days + 1]]).sum(axis=1) > 0))
        benchmarks = [btc, market] if mode == "long" else [{"net": 0, "sharpe": 0}]
        entry["time"][name] = perf | {"btc": btc, "market": market, "rebalances": count,
                                     "beat": count >= 12 and beat(perf, benchmarks)}
    entry["halves"] = {}
    for name, half_score in halves.items():
        half_r, details = observed(dp, days, portfolio(half_score[days], beta[days], eligible[days], mode), mode)
        perf = stats(half_r, whole)
        sub_ew = half_refs[name]
        benchmarks = [stats(hold, whole), stats(sub_ew, whole)] if mode == "long" else [{"net": 0, "sharpe": 0}]
        entry["halves"][name] = perf | details | {"beat": details["target_rebalances"] >= 24 and beat(perf, benchmarks)}
    rng = np.random.default_rng(SEED)
    entry["null"] = null_tests(dp, days, score, beta, eligible, mode, entry["base"], rng)
    entry["gates"] = {
        "benchmark": entry["base"]["beat"] and not entry["base"]["failed"],
        "time": all(entry["time"][name]["beat"] for name in ("early", "late")),
        "symbols": all(x["beat"] and not x["failed"] for x in entry["halves"].values()),
        "cost2x": entry["cost2x"]["beat"] and not entry["cost2x"]["failed"],
        "delay1": entry["delay1"]["beat"] and not entry["delay1"]["failed"],
        "ex2021": entry["time"]["ex2021"]["beat"],
        "bear2022": entry["time"]["2022"]["net"] >= entry["time"]["2022"]["btc"]["net"],
        "shift": max(entry["null"]["shift"].values()) <= 0.05,
        "random": max(entry["null"]["random"].values()) <= 0.05,
    }
    return entry


def main():
    dp, spot, btc_open, sources = load_panel()
    premium, oi = read_auxiliary(dp.panel)
    scores, beta, available = factors(dp.panel, spot, premium, oi)
    panel = dp.panel
    valid = dp.tradable & np.isfinite(panel.opens) & (panel.opens > 0)
    dp = replace(dp, tradable=valid)
    tradable_names = [i for i in np.flatnonzero(valid.any(axis=0)) if panel.symbols[i] != "BTCUSDT"]
    split = np.array_split(np.random.default_rng(SEED).permutation(tradable_names), 2)
    halves = {str(i + 1): np.isin(np.arange(len(panel.symbols)), part) for i, part in enumerate(split)}
    half_scores = {name: factors(panel, spot, premium, oi, members)[0] for name, members in halves.items()}
    # Final fee is attributed to the final October session.
    dates = panel.dates.to_numpy(dtype="datetime64[D]")
    dates[-1] = dates[-2]
    masks = {"full": np.ones(len(dates), dtype=bool), "early": dates < np.datetime64("2022-01-01"),
             "late": dates >= np.datetime64("2022-01-01"),
             "ex2021": dates.astype("datetime64[Y]") != np.datetime64("2021"),
             "2022": dates.astype("datetime64[Y]") == np.datetime64("2022")}
    entries = []
    planned = len(scores) * 4
    bench = {}
    for step in (2, 7):
        days = np.arange(0, len(available) - 2, step)
        refs = references(dp, days, available, btc_open, spot["BTCUSDT"].to_numpy())
        bench[step] = {f"{fee:.4f}_{lag}": [stats(r, masks["full"]) for r in pair]
                       for (fee, lag), pair in refs.items()}
        half_refs = {name: equal_weight(dp, days, available & members, FEE, 1)
                     for name, members in halves.items()}
        for factor, score in scores.items():
            for mode in ("long", "neutral"):
                result = evaluate(dp, step, score, beta, available, mode, {name: hs[factor] for name, hs in half_scores.items()},
                                  masks, refs, half_refs)
                gates = result["gates"]
                gates["shift_bonferroni"] = max(result["null"]["shift"].values()) <= 0.05 / planned
                entries.append({"factor": factor, "days": step, "mode": mode, **result})
            print(f"{len(entries)}/{planned} {factor} {step}d", flush=True)
    payload = {
        "status": "TRAIN_ONLY_NOT_G", "cells_counted_in_denominator": len(entries),
        "dates": [str(panel.dates[0]), "2023-10-31"], "sources_sha256": sources,
        "symbols": list(panel.symbols), "symbols_with_bars": [panel.symbols[i] for i in np.flatnonzero(valid.any(axis=0))],
        "active_delisted": [panel.symbols[i] for i, day in enumerate(dp.delist_day) if day is not None],
        "halves": {name: list(np.array(panel.symbols)[members]) for name, members in halves.items()},
        "reference_order": ["spot_BTC", "UM_equal_weight"], "references": bench, "seed": SEED,
        "null_draws": {"shift": SHIFTS, "random": RANDOM}, "rows": entries,
    }
    with os.fdopen(create_exclusive_data_file(Path(OUTPUT)), "w") as stream:
        json.dump(payload, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(require_within_trading_data(Path(OUTPUT)))


if __name__ == "__main__":
    main()
