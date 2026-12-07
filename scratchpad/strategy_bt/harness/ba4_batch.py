"""Shard the combined BA grid with BA2 evaluation; local verification uses --smoke."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
from itertools import product
import json
import os
from pathlib import Path

from ba4_registry import install_for_batch, list_plugins
from ba2_registry import make_cell_spec
from ba2_eval import compare_survivorship_pair, evaluate_cell_safe
from ba2_loaders import (load_coin_universe, load_us_etf_universe,
                         make_synthetic_coin_panel, extract_survivor_panel)
from research_paths import (create_exclusive_data_file, require_trading_data_dir,
                            require_within_trading_data)

SCENARIOS = tuple(product((1.0, 2.0), (1, 2)))
NULL_DRAWS = 1000


def groups(market=None, smoke=False):
    for spec in list_plugins(market):
        if smoke and spec.name not in ("ba4_coin_basis_momentum", "ba4_us_etf_dual_momentum"):
            continue
        params = [spec.default_params] if smoke else spec.iter_param_dicts()
        for p in params:
            yield tuple(
                make_cell_spec(market=spec.market, plugin=spec.name, universe_mode=mode,
                               params=p, cost_mult=cost, lag=lag,
                               min_qvol_usd=1_000_000.0 if spec.market == "coin" else 0.0)
                for cost, lag in SCENARIOS for mode in spec.supported_universe_modes
            )


def evaluate_group(cells, panels):
    records = [
        evaluate_cell_safe(cell, panels[cell.market, cell.universe_mode], n_null_shifts=NULL_DRAWS)
        for cell in cells
    ]
    pair_rows = {}
    for row in records:
        pair_rows.setdefault(row["pair_key"], {})[row["universe_mode"]] = row
    for pair in pair_rows.values():
        survivor = pair["survivor_only"]
        delisted = pair.get("with_delisted")
        if delisted is not None and survivor["status"] == delisted["status"] == "OK":
            comparison = compare_survivorship_pair(survivor, delisted)
            survivor["survivorship_comparison"] = comparison
            survivor["SURVIVORSHIP_FLAG"] = comparison["SURVIVORSHIP_FLAG"]
        else:
            survivor["SURVIVORSHIP_FLAG"] = None
            survivor["survivorship_pair_status"] = "UNAVAILABLE" if delisted is None else "FAILED"
    by_scenario = {(r["universe_mode"], r["cost_mult"], r["lag"]): r for r in records}
    for row in records:
        row["counts_in_denominator"] = True
        if (row["cost_mult"], row["lag"]) == (1.0, 1):
            checks = [by_scenario[row["universe_mode"], cost, lag]
                      for cost, lag in ((1.0, 1), (2.0, 1), (1.0, 2))]
            row["static_benchmark_stress_pass"] = all(
                r["status"] == "OK" and r["benchmarks"]["beats_static_benchmark"]
                for r in checks
            )
    return records


def gate_counts(records):
    counts = Counter({key: 0 for key in (
        "status_ok", "static_benchmark", "time_split", "symbol_split",
        "event_excluded", "concentration", "circular_p05", "circular_no_resolution_warning",
        "static_benchmark_stress",
    )})
    for row in records:
        if row["status"] != "OK":
            continue
        oos = row["oos_checks"]
        null = row["null_stats"]
        checks = dict(
            status_ok=True,
            static_benchmark_stress=row.get("static_benchmark_stress_pass", False),
            static_benchmark=row["benchmarks"]["beats_static_benchmark"],
            time_split=oos["time_oos_pass"],
            symbol_split=oos["symbol_oos_pass"],
            event_excluded=oos["ex_event_pass"],
            concentration=oos["concentration_pass"],
            circular_p05=(null["n_shifts"] == NULL_DRAWS
                          and max(null["emp_p_net"], null["emp_p_sharpe"]) <= 0.05),
            circular_no_resolution_warning=not null["null_resolution_warning"],
        )
        counts.update(key for key, passed in checks.items() if passed)
    return counts


def _smoke_panels():
    from ba4_test import synthetic_us
    coin = make_synthetic_coin_panel(n_days=1100)
    dates = coin.dates - (coin.dates[366] - coin.dates[0])
    coin = replace(coin, dates=dates, index_ms=dates.as_unit("ms").asi8.copy())
    return {("coin", "with_delisted"): coin, ("coin", "survivor_only"): extract_survivor_panel(coin),
            ("us_etf", "survivor_only"): synthetic_us(1160)}


def _train_panels(market):
    if market == "coin":
        return {(market, mode): load_coin_universe(mode)
                for mode in ("survivor_only", "with_delisted")}
    return {(market, "survivor_only"): load_us_etf_universe()}


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--market", choices=("coin", "us_etf"))
    parser.add_argument("--shard", default="0/1")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    index, count = map(int, args.shard.split("/"))
    if not 0 <= index < count or (not args.smoke and not args.market):
        parser.error("require 0 <= shard index < shard count and --market for TRAIN")
    target = require_within_trading_data(args.out)
    if not target.name.startswith("ba4_") or target.suffix != ".json":
        parser.error("output must be a new ba4_*.json artifact")
    if target.exists():
        parser.error("output already exists")
    planned = [cells for i, cells in enumerate(groups(args.market, args.smoke)) if i % count == index]
    if not planned:
        parser.error("shard has no cells")
    install_for_batch()
    panels = _smoke_panels() if args.smoke else _train_panels(args.market)
    rows = [row for cells in planned for row in evaluate_group(cells, panels)]
    metrics = {
        "scope_label": "TRAIN_ONLY_NOT_G",
        "synthetic": args.smoke,
        "shard": args.shard,
        "cells_counted_in_denominator": len(rows),
        "real_market_cells": 0 if args.smoke else len(rows),
        "status_counts": dict(Counter(row["status"] for row in rows)),
        "gate_pass_counts": dict(gate_counts(rows)),
        "records": rows,
    }
    payload = json.dumps(metrics, allow_nan=False, sort_keys=True)
    with os.fdopen(create_exclusive_data_file(target), "w") as handle:
        handle.write(payload + "\n")


if __name__ == "__main__":
    main()
