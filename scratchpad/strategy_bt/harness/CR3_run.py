"""Fixed CR2 TRAIN diagnostics. No parameter search or holdout entry point."""
from dataclasses import replace
from hashlib import sha256
import csv
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from CR2_factors import MIN_NAMES, factors, portfolio
from CR2_null import daily_ret, sharpe, simulate_batch
from CR2_panel import load_panel, read_auxiliary
from CR2_run import FEE, SEED, btc_buy_hold, equal_weight, observed, stats
from CR3_account import trace
from CR3_early import load_early
from h10_delisted_panel import simulate_weights_dynamic
from research_paths import create_exclusive_data_file, require_trading_data_dir, require_within_trading_data

CELLS = (("funding", 2), ("drawdown", 2), ("premium", 2), ("mom28", 2),
         ("funding", 7), ("premium", 7), ("downside", 7))
SCENARIOS = ("base", "2x", "delay", "3x", "short_slip", "top3_removed", "early", "no_carry")
NEW_N = len(CELLS) * len(SCENARIOS)
RETRY_N = 17
DRAWS = 20_000
BLOCK = 14


def grid(n, step):
    return np.arange(0, n - 2, step)


def perf(r):
    return stats(r, slice(None))


def signal_inputs(dp, spot=None, members=True):
    premium, oi = read_auxiliary(dp.panel)
    if spot is None:
        spot = premium * np.nan
    return factors(dp.panel, spot, premium, oi, members), (spot, premium, oi)


def calendar(dp):
    p = dp.panel
    days = p.dates.tz_localize(None).to_numpy(dtype="datetime64[D]").copy()
    days[-1] = days[-2]
    return days


def exact_shift(dp, days, score, beta, available, actual):
    nets, sharpes = [], []
    for offsets in np.array_split(np.arange(1, len(score)), 12):
        moved = score[(days[:, None] - offsets[None, :]) % len(score)]
        weights = portfolio(moved, beta[days, None], available[days, None], "neutral")
        nav = simulate_batch(dp, days, weights, FEE)
        nets.extend(nav[-1] - 1)
        sharpes.extend(sharpe(daily_ret(nav)))
    return {name: float((1 + np.count_nonzero(np.asarray(x) >= actual[name])) / len(score))
            for name, x in (("net", nets), ("sharpe", sharpes))}


def bootstrap(r):
    """One-sided centered circular moving-block null for mean daily return."""
    rng = np.random.default_rng(SEED)
    centered = r - r.mean()
    length = len(r)
    exceed = 0
    for _ in range(DRAWS // 200):
        starts = rng.integers(length, size=(200, (length + BLOCK - 1) // BLOCK))
        ix = ((starts[:, :, None] + np.arange(BLOCK)) % length).reshape(200, -1)[:, :length]
        exceed += int(np.count_nonzero(centered[ix].mean(axis=1) >= r.mean()))
    return {"p": (1 + exceed) / (DRAWS + 1), "exceedances": exceed}


def clusters(corr):
    unseen = set(range(len(corr)))
    groups = []
    while unseen:
        group = {min(unseen)}
        frontier = set(group)
        while frontier:
            frontier = {j for i in frontier for j in unseen - group if corr[i, j] > .7}
            group.update(frontier)
        unseen -= group
        groups.append(sorted(group))
    return groups


def join_nav(days, r, name):
    path = require_within_trading_data(Path("hx_nav") / f"coin_{name}.csv")
    other = {}
    with path.open() as stream:
        for row in csv.DictReader(stream):
            if row["date"] > "2023-11-06":
                break
            other[row["date"]] = float(row["daily_ret"])
    series = pd.Series(r, index=days).groupby(level=0).agg(lambda x: np.prod(1 + x) - 1)
    aligned = pd.DataFrame({"cr3": series, "existing": pd.Series(other).rename(index=pd.Timestamp)}).dropna()
    return {"n": len(aligned), "pearson": float(aligned.corr().iloc[0, 1])}


def capacity(orders, dp):
    # Ex-post daily turnover, and a prior-day-only 7-day median estimate.
    qv = pd.DataFrame(dp.panel.qvol_eff)
    values = {}
    for name, volume in (("same_day", qv), ("prior7", qv.rolling(7, min_periods=6).median().shift())):
        flow = orders[:-1].sum(axis=-1)
        known = (flow > 1e-12) & (volume.to_numpy() > 0)
        scaled = np.divide(.01 * volume.to_numpy(), flow, out=np.full_like(flow, np.inf), where=known)
        values[name] = {"initial_usdt": float(scaled[known].min()) if known.any() else None,
                        "unpriced_orders": int(((flow > 1e-12) & ~known).sum()),
                        "terminal_orders_excluded": int(np.count_nonzero(orders[-1].sum(axis=-1))),
                        "per_symbol_usdt": {s: float(scaled[:, j].min()) for j, s in enumerate(dp.panel.symbols)
                                            if known[:, j].any()}}
    return values


def breakdown(dp, days, result):
    nav, direction, carry, cost, orders, exits = result
    pnl = direction + carry - cost
    by_symbol = pnl.sum(axis=(0, 2))
    monthly = pd.DataFrame(pnl.sum(axis=(1, 2)), index=pd.to_datetime(days)).groupby(
        pd.to_datetime(days).strftime("%Y-%m")).sum()[0].to_dict()
    leg = {label: {key: float(x[..., i].sum()) for key, x in
                   (("direction", direction), ("carry", carry), ("fees", cost), ("net", pnl))}
           for i, label in enumerate(("long", "short"))}
    fills = [{"date": str(days[d]), "symbol": dp.panel.symbols[j], "signed_notional": value,
              "close_day_pnl": float(pnl[d, j].sum()), "close_fee": FEE * abs(value)}
             for (d, j), value in exits.items()]
    perc = {key: 100 * float(x) / (nav[-1] - 1) for key, x in
            (("long_net_carry", carry[..., 0].sum()), ("long_positive_day_symbol_carry", carry[..., 0].clip(min=0).sum()),
             ("total_net_carry", carry.sum()))} if nav[-1] != 1 else {}
    return {"leg": leg, "funding_pct_of_net": perc, "monthly": monthly,
            "by_symbol": dict(zip(dp.panel.symbols, by_symbol)), "forced_exits": fills,
            "capacity": capacity(orders, dp)}


def early_result(dp, inputs, factor, step):
    scores, beta, available = inputs
    score = scores[factor]
    counts = (np.isfinite(score) & np.isfinite(beta) & available).sum(axis=1)
    days = grid(len(score), step)
    targets = portfolio(score[days], beta[days], available[days], "neutral")
    ret, details = observed(dp, days, targets, "neutral")
    perf_stats = perf(ret)
    return perf_stats | details | {"max_names": int(counts.max()),
                                   "days_with_min_names": int((counts >= MIN_NAMES).sum()),
                                   "gate": details["target_rebalances"] >= 12 and not details["failed"]
                                   and min(perf_stats.values()) > 0}


def analyze(dp, raw, inputs, early, factor, step, source, btc_open):
    score, beta, available = inputs
    score = score[factor]
    days = grid(len(score), step)
    dates = calendar(dp)
    targets = portfolio(score[days], beta[days], available[days], "neutral")
    base = trace(dp, days, targets)
    r = daily_ret(base[0])
    for k, v in perf(r).items():
        np.testing.assert_allclose(v, source["base"][k], rtol=1e-9, atol=1e-11)
    frozen, _, _, _ = simulate_weights_dynamic(dp, days, targets, FEE, 1)
    np.testing.assert_allclose(base[0], frozen.nav, rtol=1e-10, atol=1e-11)
    batch = simulate_batch(dp, days, targets[:, None, :], FEE)[:, 0]
    np.testing.assert_allclose(base[0], batch, rtol=1e-8, atol=1e-11)
    detail = breakdown(dp, dates, base)
    top = sorted(detail["by_symbol"], key=detail["by_symbol"].get, reverse=True)[:3]
    members = ~np.isin(dp.panel.symbols, top)
    new, new_beta, new_available = factors(dp.panel, *raw, members)
    reduced = portfolio(new[factor][days], new_beta[days], new_available[days], "neutral")
    zero_funding = replace(dp, panel=replace(dp.panel, settlements=np.zeros_like(dp.panel.settlements)))
    runs = {"base": perf(r), "short_slip": perf(daily_ret(trace(dp, days, targets, short_extra=.002)[0]))}
    for name, panel, weights, fee, lag in (
        ("2x", dp, targets, 2 * FEE, 1), ("delay", dp, targets, FEE, 2),
        ("3x", dp, targets, 3 * FEE, 1), ("top3_removed", dp, reduced, FEE, 1),
        ("no_carry", zero_funding, targets, FEE, 1),
    ):
        ret, info = observed(panel, days, weights, "neutral", fee, lag)
        runs[name] = perf(ret) | {"failed": info["failed"]}
    for name, reference in (("2x", "cost2x"), ("delay", "delay1")):
        for key in ("net", "sharpe"):
            np.testing.assert_allclose(runs[name][key], source[reference][key], rtol=1e-9, atol=1e-11)
    runs["early"] = early_result(*early, factor, step)
    ex = stats(r, dates.astype("datetime64[Y]") != np.datetime64("2021"))
    refs = {
        "spot_btc": perf(btc_buy_hold(btc_open, raw[0]["BTCUSDT"].to_numpy(), FEE)),
        "um_equal_weight": perf(equal_weight(dp, days, available, FEE, 1)),
    }
    out = {"runs": runs, "cr2_gates": source["gates"], "cr2_random_p": source["null"]["random"],
           "cr2_time": source["time"], "cr2_symbol_halves": source["halves"], "excluded_top3": top,
           "ex2021": ex, "references": refs, "attribution": detail,
           "shift": exact_shift(dp, days, score, beta, available, runs["base"]), "bootstrap": bootstrap(r),
           "nav_correlations": {x: join_nav(dates, r, x) for x in ("i37_05", "i06_05", "c12_08", "c28_06")},
           "daily_returns": r.tolist()}
    gates = {name: min(runs[name]["net"], runs[name]["sharpe"]) > 0 and not runs[name].get("failed", False)
             for name in ("base", "2x", "delay", "3x", "short_slip", "top3_removed")}
    gates.update({"early": runs["early"]["gate"], "shift_raw": max(out["shift"].values()) <= .05,
                  "bootstrap_144": out["bootstrap"]["p"] <= .05 / 144,
                  "bootstrap_total": out["bootstrap"]["p"] <= .05 / (144 + NEW_N + RETRY_N),
                  "equal_weight": all(runs["base"][k] > refs["um_equal_weight"][k] for k in ("net", "sharpe")),
                  **{k: source["gates"][k] for k in ("time", "symbols", "bear2022", "ex2021", "random")}})
    out["gates"] = gates
    return out


def normalized(dp):
    p = dp.panel
    if p.dates[-1] > pd.Timestamp("2023-11-07", tz="UTC"):
        raise ValueError("Unexpected TRAIN panel endpoints")
    valid = dp.tradable & np.isfinite(p.opens) & (p.opens > 0)
    np.testing.assert_allclose(dp.mark_opens[valid], p.opens[valid])
    return replace(dp, tradable=valid)


def run():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    output = Path("CR3_results_20261206.json")
    if require_within_trading_data(output).exists():
        raise FileExistsError(output)
    ref_path = require_within_trading_data(Path("CR2_results_btcfix_20261206.json"))
    ref_bytes = ref_path.read_bytes()
    reference = json.loads(ref_bytes)
    assert sha256(ref_bytes).hexdigest() == "f2bb20ec69a0dba447b3cf327406d1e9983f90a1aa89df589b756234cd123c6e"
    dp, spot, btc_open, provenance = load_panel()
    assert provenance == reference["sources_sha256"]
    dp = normalized(dp)
    early_dp, early_sources = load_early()
    early_dp = normalized(early_dp)
    inputs, raw = signal_inputs(dp, spot)
    early = (early_dp, signal_inputs(early_dp)[0])
    rows = {}
    baseline = {(row["factor"], row["days"]): row for row in reference["rows"] if row["mode"] == "neutral"}
    assert set(CELLS) == {key for key, row in baseline.items()
                          if all(v for k, v in row["gates"].items() if k != "shift_bonferroni")}
    for factor, step in CELLS:
        key = f"{factor}-{step}d"
        rows[key] = analyze(dp, raw, inputs, early, factor, step, baseline[factor, step], btc_open)
        print(key, rows[key]["gates"], flush=True)
    # Treat the terminal fee as part of the final calendar session for correlations.
    returns = np.asarray([x["daily_returns"] for x in rows.values()])
    calendar_returns = np.column_stack((returns[:, :-2], (1 + returns[:, -2]) * (1 + returns[:, -1]) - 1))
    corr = np.corrcoef(calendar_returns)
    groups = [[list(rows)[j] for j in cluster] for cluster in clusters(corr)]
    payload = {"status": "TRAIN_ONLY_NOT_G", "cells_counted_in_denominator": NEW_N + RETRY_N,
               "distinct_cells": NEW_N, "partial_retry_cells": RETRY_N,
               "total_with_cr2": 144 + NEW_N + RETRY_N, "scenarios_counted": SCENARIOS,
               "cr2_sha256": sha256(ref_bytes).hexdigest(), "cr2_panel_sources": provenance,
               "early_cache_sources": early_sources, "early_names": early_dp.panel.symbols,
               "early_dates": [str(early_dp.panel.dates[0].date()), str(early_dp.panel.dates[-2].date())],
               "early_delisted": [s for s, d in zip(early_dp.panel.symbols, early_dp.delist_day) if d is not None],
               "bootstrap_draws": DRAWS, "bootstrap_block_days": BLOCK,
               "nonzero_shift_offsets": len(dp.panel.dates) - 2, "dates": calendar(dp).astype(str).tolist(),
               "correlation_order": list(rows), "correlations": corr.tolist(), "clusters": groups,
               "representatives": [cluster[0] for cluster in groups[:2]], "rows": rows}
    content = json.dumps(payload, indent=2, allow_nan=False) + "\n"
    with os.fdopen(create_exclusive_data_file(output), "w") as stream:
        stream.write(content)


if __name__ == "__main__":
    run()
