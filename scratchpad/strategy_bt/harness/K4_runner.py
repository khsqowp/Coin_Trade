"""K4 TRAIN replay and signed, single-consumption holdout entry point."""
import argparse
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).absolute().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "orderblock_loop")]

from K4_access import (CELLS, OWNER_PUBLIC_KEY_PEM, authorize_and_reserve, create_record,
                       read_flat, scoped_dir)
from research_paths import (create_exclusive_data_file, require_trading_data_dir,
                            require_within_trading_data)

from coin_roster_v4_runner import PINS, compare, load_train

TRAIN_OUTPUT = "K4_train_20261206.json"


def train_replay(dp, inputs, blank, cr2, cr3, *, accounting=None):
    from dataclasses import replace

    import numpy as np

    from CR2_factors import factors, portfolio
    from CR2_null import daily_ret
    from CR2_run import FEE, observed
    from CR3_account import trace
    from CR3_run import calendar, grid, perf

    accounting = trace if accounting is None else accounting
    scores, beta, available = inputs
    days = grid(len(beta), 2)
    original = {(r["factor"], r["days"]): r for r in cr2["rows"] if r["mode"] == "neutral"}
    no_carry = replace(dp, panel=replace(dp.panel, settlements=np.zeros_like(dp.panel.settlements)))
    factor = "funding"
    key = f"{factor}-2d"
    prev2, prev3 = original[factor, 2], cr3["rows"][key]
    w = portfolio(scores[factor][days], beta[days], available[days], "neutral")
    base = accounting(dp, days, w)
    base_ret = daily_ret(base[0])
    error = {"CR3_daily": compare(base_ret, prev3["daily_returns"])}
    runs = {"base": perf(base_ret),
            "short_slip": perf(daily_ret(accounting(dp, days, w, short_extra=.002)[0]))}
    pnl = (base[1] + base[2] - base[3]).sum(axis=(0, 2))
    ranking = sorted(range(len(pnl)), key=pnl.__getitem__, reverse=True)
    top = [dp.panel.symbols[j] for j in ranking[:3]]
    if top != prev3["excluded_top3"]:
        raise AssertionError("CR3 top3 changed")
    adjusted, b, a = factors(dp.panel, blank, blank, blank, ~np.isin(dp.panel.symbols, top))
    reduced = portfolio(adjusted[factor][days], b[days], a[days], "neutral")
    for name, panel, weights, fee, lag in (
        ("2x", dp, w, 2 * FEE, 1), ("3x", dp, w, 3 * FEE, 1), ("delay", dp, w, FEE, 2),
        ("no_carry", no_carry, w, FEE, 1), ("top3_removed", dp, reduced, FEE, 1),
    ):
        runs[name] = perf(observed(panel, days, weights, "neutral", fee, lag)[0])
    for k, v in runs.items():
        error[f"CR3_{k}"] = compare(list(v.values()), [prev3["runs"][k][m] for m in v])
    for k, name in (("base", "base"), ("2x", "cost2x"), ("delay", "delay1")):
        error[f"CR2_{k}"] = compare(list(runs[k].values()), [prev2[name][m] for m in runs[k]])
    from CR2_run import stats
    ex2021 = stats(base_ret, calendar(dp).astype("datetime64[Y]") != np.datetime64("2021"))
    error["CR3_ex2021"] = compare(list(ex2021.values()), [prev3["ex2021"][m] for m in ex2021])
    attribution = {name: float(values.sum())
                   for name, values in zip(("direction", "carry", "cost"), base[1:4], strict=True)}
    return {key: {"max_absolute_errors": error, "replayed": runs, "attribution": attribution,
                  "prior_gates": prev3["gates"], "new_selection": False}}


def run_train():
    rows = train_replay(*load_train())
    return {"status": "TRAIN_ONLY_NOT_G", "cells_counted_in_denominator": 0,
            "holdout_cells_reserved": len(CELLS), "sources_sha256": PINS, "rows": rows}


def run_holdout():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if not OWNER_PUBLIC_KEY_PEM:
        raise PermissionError("K4 holdout disabled pending user trust anchor and freeze")
    with scoped_dir() as fd:
        manifest, freeze_id = authorize_and_reserve(fd)
        try:
            from K4_eval import evaluate, load_panel

            snapshots = (read_flat(fd, row["file"], 64 * 1024**2, row["bytes"])
                         for row in manifest["partitions"])
            result = evaluate(load_panel(manifest, snapshots)) | {"freeze_id": freeze_id}
            create_record(fd, "K4_holdout_result.json", result)
        except Exception:
            create_record(fd, "K4_holdout_failed.json",
                          {"freeze_id": freeze_id, "status": "FAILED_CONSUMED",
                           "cells_counted_in_denominator": len(CELLS)})
            raise
    return result


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("mode", choices=("train", "holdout"))
    args = parser.parse_args()
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if args.mode == "holdout":
        designated = HERE.parents[2] / ".venv/bin/python"
        if (Path(sys.executable) != designated or not sys.flags.isolated
                or not sys.flags.dont_write_bytecode):
            raise RuntimeError("Use the designated interpreter with -IB")
        run_holdout()
    else:
        if require_within_trading_data(Path(TRAIN_OUTPUT)).exists():
            raise FileExistsError(TRAIN_OUTPUT)
        result = run_train()
        with os.fdopen(create_exclusive_data_file(Path(TRAIN_OUTPUT)), "w") as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
            stream.write("\n")


if __name__ == "__main__":
    main()
