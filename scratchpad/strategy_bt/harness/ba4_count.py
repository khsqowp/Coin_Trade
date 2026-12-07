"""Count combined native BA cells and the TREE1 design, without price reads."""
import argparse
import json
import os
from math import prod

from ba4_registry import expand_plugin_grid, export_catalog_dict, list_plugins
from ba2_loaders import COIN_TRAIN_CUTOFF, KR_TRAIN_CUTOFF, US_TRAIN_CUTOFF
from tree1_count import AXIS_COUNTS, COSTS, LAGS, WINDOWS
from research_paths import create_exclusive_data_file, require_trading_data_dir


def count():
    totals = {}
    for market in ("coin", "us_etf", "kr"):
        plugins = list_plugins(market) if market != "kr" else ()
        native = [cell for p in plugins for cell in expand_plugin_grid(p)]
        if len({cell.cell_id for cell in native}) != len(native):
            raise ValueError(f"Duplicate native cell in {market}")
        coords = sum(p.param_grid_size() for p in plugins) if plugins else 2
        with_stress = sum(p.param_grid_size() * len(p.supported_universe_modes)
                          for p in plugins) if plugins else 4
        totals[market] = {
            "families": len(plugins) if plugins else 2,
            "param_combos": coords,
            "native_ba_cells": len(native),
            "tree_rule_coordinates": coords * prod(AXIS_COUNTS.values()),
            "tree_leaves_planned": with_stress * prod(AXIS_COUNTS.values())
            * len(COSTS) * len(LAGS) * len(WINDOWS),
        }
    return {
        "markets": totals,
        "totals": {key: sum(row[key] for row in totals.values()) for key in totals["coin"]},
        "tree_axes": dict(rule_axes=AXIS_COUNTS, costs=COSTS, lags=LAGS, windows=WINDOWS),
        "catalog": export_catalog_dict(),
        "train_cutoffs": dict(coin=COIN_TRAIN_CUTOFF, us_etf=US_TRAIN_CUTOFF, kr=KR_TRAIN_CUTOFF),
        "cells_counted_in_denominator": 0,
    }


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out")
    args = parser.parse_args()
    output = json.dumps(count(), indent=2, sort_keys=True) + "\n"
    if args.out:
        with os.fdopen(create_exclusive_data_file(args.out), "w") as handle:
            handle.write(output)
    else:
        print(output, end="")


if __name__ == "__main__":
    main()
