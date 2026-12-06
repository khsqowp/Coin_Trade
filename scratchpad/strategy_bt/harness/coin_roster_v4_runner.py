"""K3 TRAIN replay and signed, single-consumption holdout entry point."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).absolute().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "orderblock_loop")]

from K3_access import (OWNER_PUBLIC_KEY_PEM, authorize_and_reserve, create_record,
                       read_flat, scoped_dir, strict_json)
from research_paths import (create_exclusive_data_file, require_trading_data_dir,
                            require_within_trading_data)

TRAIN_OUTPUT = "K3_train_20261206.json"
PINS = {
    "CR2_results_btcfix_20261206.json": "f2bb20ec69a0dba447b3cf327406d1e9983f90a1aa89df589b756234cd123c6e",
    "CR3_results_20261206.json": "b11b82abdc65d1880f7da2a840974d6edb8992087401a4bc409270388a0cae5e",
    "d1_daily_panels_20261206.npz": "1102ba713479fe78f8a9d6d11d95cac534d34c95c872ab9a118dc3d2041bbfc8",
    "d1_panel_20261206.json": "40b8b389970bfc312adad6216bb3a35d95521b11aea04851db04bbd116e98032",
    "cache/c1_oos/c1_panel_um_e9f138698db9a4b5.npz": "f30b218961263f628031ebdebc813019b6c1973c5f960d7061c40f6d7729be18",
    "cache/c1_oos/c1_panel_um_e9f138698db9a4b5.meta.json": "ffa50c936d5e99b567bb5fc9d62745d454dfb600ffed544a8eeda59a9fb79452",
}


def train_source(name):
    with require_within_trading_data(Path(name)).open("rb") as stream:
        data = stream.read()
    if sha256(data).hexdigest() != PINS[name]:
        raise ValueError(f"Pinned TRAIN input changed: {name}")
    return data


def compare(actual, expected):
    import numpy as np
    difference = np.max(np.abs(np.asarray(actual) - np.asarray(expected)))
    if not np.isfinite(difference) or difference > 1e-10:
        raise AssertionError(f"TRAIN absolute regression error {difference:.17g}")
    return float(difference)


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
    detail = {}
    no_carry = replace(dp, panel=replace(dp.panel, settlements=np.zeros_like(dp.panel.settlements)))
    for factor in ("funding", "drawdown"):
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
        detail[key] = {"max_absolute_errors": error, "replayed": runs,
                       "prior_gates": prev3["gates"], "new_selection": False}
    return detail


def load_train():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    import numpy as np
    import pandas as pd

    import c1_universe as c1
    from CR2_factors import factors
    from CR2_panel import load_panel
    from CR3_run import normalized

    ref2, ref3 = (strict_json(train_source(k)) for k in tuple(PINS)[:2])
    # The frozen loader gets a cohort-derived path; prove it is one of the pins
    # before the loader can open a data file. Discovery lists directories only.
    cohort = c1.discover_binance_universes()["all_um"]
    extra = tuple(s for s in cohort if s not in c1.USED_UM_SYMBOLS)
    tag = c1._cache_key("um", extra, False)
    prefix = f"cache/c1_oos/c1_panel_um_{tag}"
    expected = {"d1_daily_panels_20261206.npz", "d1_panel_20261206.json",
                prefix + ".npz", prefix + ".meta.json"}
    if set(ref2["sources_sha256"]) != expected or expected != set(tuple(PINS)[2:]):
        raise ValueError("Unexpected TRAIN input roster")
    for name in expected:
        train_source(name)
    dp, _, _, provenance = load_panel()
    if provenance != ref2["sources_sha256"] or provenance != ref3["cr2_panel_sources"]:
        raise ValueError("CR2/CR3 cache provenance mismatch")
    dp = normalized(dp)
    if dp.panel.dates[-2].strftime("%F") != "2023-10-31":
        raise ValueError("TRAIN replay requires CR2 October endpoint")
    blank = pd.DataFrame(np.nan, index=range(len(dp.panel.dates) - 1), columns=dp.panel.symbols)
    return dp, factors(dp.panel, blank, blank, blank), blank, ref2, ref3


def run_train():
    rows = train_replay(*load_train())
    return {"status": "TRAIN_ONLY_NOT_G", "cells_counted_in_denominator": 0,
            "holdout_cells_reserved": 3, "sources_sha256": PINS, "rows": rows}


def run_holdout():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if not OWNER_PUBLIC_KEY_PEM:
        raise PermissionError("K3 holdout disabled pending user trust anchor and freeze")
    with scoped_dir() as fd:
        manifest, freeze_id = authorize_and_reserve(fd)
        try:
            from K3_eval import evaluate, load_panel

            snapshots = (read_flat(fd, row["file"], 64 * 1024**2, row["bytes"])
                         for row in manifest["partitions"])
            result = evaluate(load_panel(manifest, snapshots)) | {"freeze_id": freeze_id}
            create_record(fd, "K3_holdout_result.json", result)
        except Exception:
            create_record(fd, "K3_holdout_failed.json",
                          {"freeze_id": freeze_id, "status": "FAILED_CONSUMED",
                           "cells_counted_in_denominator": 3})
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
