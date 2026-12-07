"""Count the TREE1 design without loading any market data."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from math import ceil, prod
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))
from research_paths import (REPO_ROOT, create_exclusive_data_file,
                            require_trading_data_dir, require_within_repository)

COSTS = (1, 2, 3)
LAGS = (1, 2)
WINDOWS = ("all", "early_all", "late_all", "early_A", "early_B", "late_A", "late_B")
AXIS_COUNTS = dict(entry=5, exit=5, tp=3, sl=5)
MARKETS = ("coin", "us_etf", "kr")
# Snapshot anchors include earlier registry rows. Only subsequent disjoint rows are added.
LEDGER = {
    "coin": (6863, {299: None, 301: 72, 304: None, 305: None, 310: None, 315: None,
                   321: None, 322: None, 324: None}),
    "us_etf": (2475, {300: None, 301: 79, 302: None, 303: None, 311: None, 314: None}),
    "kr": (131, {319: None}),
    "us_stock_outside_tree": (0, {320: None}),
}


def registry_counts():
    path = require_within_repository(REPO_ROOT / "docs/research/registry.jsonl")
    raw = path.read_bytes()
    rows = {}
    explicit = {}
    for line in raw.splitlines():
        row = json.loads(line)
        key = row["id"]
        if key in rows:
            raise ValueError(f"duplicate registry ID {key}")
        rows[key] = row
        match = re.search(r"분모\s*\+([\d,]+)(?![\d,])", row["note"] or "") or re.search(
            r"분모\s*\+([\d,]+)(?![\d,])", row["title"])
        if match:
            explicit[key] = int(match[1].replace(",", ""))
    totals = {}
    for market, (anchor, additions) in LEDGER.items():
        increments = {key: explicit[key] if split is None else split
                      for key, split in additions.items()}
        totals[market] = dict(anchor=anchor, increments=increments,
                              count=anchor + sum(increments.values()))
    if totals["coin"]["increments"][301] + totals["us_etf"]["increments"][301] != explicit[301]:
        raise ValueError("H7 market attribution differs from the registry")
    return dict(rows=len(rows), last_id=max(rows), sha256=sha256(raw).hexdigest(),
                market=totals, tree_prior=sum(totals[m]["count"] for m in MARKETS),
                reconciled_including_us_stock=sum(v["count"] for v in totals.values()))


def count_tree(plugins, scores):
    base = [dict(market=p.market, family=p.family_id, category=p.category,
                 axes={k: list(v) for k, v in p.axes.items()},
                 base=p.param_grid_size(), modes=list(p.supported_universe_modes),
                 current_ba2=True) for p in plugins]
    base.extend(dict(market="kr", family=name, category=name, axes={}, base=1,
                     modes=["survivor_only", "with_delisted"], current_ba2=False)
                for name in scores)
    totals = {m: Counter() for m in MARKETS}
    for row in base:
        rules = row["base"] * prod(AXIS_COUNTS.values())
        leaf_count = rules * len(row["modes"]) * len(COSTS) * len(LAGS) * len(WINDOWS)
        row.update(rules=rules, leaves=leaf_count)
        total = totals[row["market"]]
        total.update(families=1, base=row["base"], rules=rules, leaves=leaf_count)
        if row["current_ba2"]:
            total.update(ba2_default_cells=row["base"] * len(row["modes"]) * 4,
                         ba2_full_window_requested_stress=row["base"] * len(row["modes"]) * 6)
    return base, totals


def plan(name, base, shape, modes, prior, machine, rate, finalists):
    # Each selected rule is assessed under both lags and all three costs.
    cells = base * prod(shape) * modes * len(COSTS) * len(LAGS) * len(WINDOWS)
    null_runs = finalists * 1000
    hours = (cells + null_runs) * 5.11 / 1000 / 3600
    return dict(name=name, base=base, axis_counts=shape, modes=modes, cells=cells,
                finalists=finalists, null_runs=null_runs, instance=machine,
                hours=[hours * .5, hours * 2], usd=[hours * .5 * rate, hours * 2 * rate],
                p_max=.05 / (prior + cells), p_max_new_only=.05 / cells,
                null_draws_for_resolution=ceil((prior + cells) / .05) - 1)


def smoke():
    import numpy as np
    from ba3_analysis import estimate_trials
    from ba3_engine import FEE, returns, thresholds
    from ba3_run import SCORES, score_for, synthetic

    panel = synthetic()
    prefix = panel.slice(0, 80, np.arange(len(panel.symbols)))
    rules = np.array(list(product((40, 60), (25, 35), (0, .05), (0, .03))))
    series = []
    for family in SCORES:
        score = score_for(panel, family)
        prefix_score = score_for(prefix, family)
        np.testing.assert_allclose(score[:79], prefix_score[:79])
        nav, _ = thresholds(panel, score, rules, FEE["coin"], 1)
        prefix_nav, _ = thresholds(prefix, prefix_score, rules, FEE["coin"], 1)
        # The final prefix row forces liquidation.
        np.testing.assert_allclose(nav[:, :79], prefix_nav[:, :79])
        series.extend(returns(nav)[:, :78])
    nonconstant = [row for row in series if np.std(row) > 1e-15]
    return dict(causality_families=len(SCORES), synthetic_rules=len(series),
                nonconstant=len(nonconstant),
                clusters={str(r): estimate_trials(nonconstant, r) for r in (.5, .7, .9)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="also run a synthetic prefix check")
    parser.add_argument("--out", choices=("tree1_count_20261207.json",))
    args = parser.parse_args()
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    from ba2_loaders import COIN_TRAIN_CUTOFF, KR_TRAIN_CUTOFF, US_TRAIN_CUTOFF
    from ba2_registry import expand_plugin_grid, list_plugins
    from ba3_run import SCENARIOS, SCORES

    plugins = list_plugins()
    families, markets = count_tree(plugins, SCORES)
    ledger = registry_counts()
    prior = ledger["reconciled_including_us_stock"]
    leaves = sum(m["leaves"] for m in markets.values())
    plans = [plan("small_coin", 8, (2, 2, 2, 2), 2, prior, "c7i.2xlarge", .357, 4),
             plan("medium_coin", 24, (3, 3, 3, 3), 2, prior, "c7i.2xlarge", .357, 8),
             plan("large_coin", 462, (5, 5, 3, 5), 2, prior, "c7i.4xlarge", .714, 16)]
    report = dict(cutoffs=dict(zip(MARKETS, (COIN_TRAIN_CUTOFF, US_TRAIN_CUTOFF, KR_TRAIN_CUTOFF))),
                  axis_counts=AXIS_COUNTS, costs=COSTS, lags=LAGS, windows=WINDOWS,
                  native_ba3_scenarios=SCENARIOS, families=families, markets=markets,
                  leaves=leaves, registry=ledger, historical_plus_all_leaves=prior + leaves,
                  plans=plans, cells_counted_in_denominator=0)
    if args.smoke:
        for plugin, row in zip(plugins, families[:len(plugins)], strict=True):
            cells = expand_plugin_grid(plugin, cost_mults=COSTS, lags=LAGS)
            assert len({cell.cell_id for cell in cells}) * prod(AXIS_COUNTS.values()) * len(WINDOWS) == row["leaves"]
        assert sum(row["leaves"] for row in families) == leaves
        report["synthetic_smoke"] = smoke()
    output = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        with os.fdopen(create_exclusive_data_file(root / args.out), "w") as handle:
            handle.write(output)
    else:
        print(output, end="")


if __name__ == "__main__":
    main()
