"""Bounded K5 TRAIN entry point; real holdout is disabled before any I/O."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import process_time, monotonic

HERE = Path(__file__).absolute().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "orderblock_loop")]

from research_paths import (create_exclusive_data_file, require_trading_data_dir,
                            require_within_trading_data)

OUTPUT = Path("K5_train_20261207.json")


def run_holdout():
    raise PermissionError("K5 holdout disabled: no owner trust anchor, freeze or verified PIT panel")


def adapt(dp, first, last):
    import numpy as np
    import pandas as pd

    from K5_engine import Panel

    p = dp.panel
    if not p.dates[:-1].equals(pd.date_range(first, last, tz="UTC")):
        raise ValueError("Unexpected K5 TRAIN calendar")
    takes = slice(None, -1)
    event = np.zeros_like(p.qvol_eff, dtype=bool)
    for j, day in enumerate(dp.delist_day):
        if day is not None:
            if not 0 <= day < len(event):
                raise ValueError("Archived end event outside TRAIN")
            event[day, j] = True
    vol = p.qvol_eff > 0
    open_ok = dp.tradable[takes] & vol & (p.opens[takes] > 0)
    close_ok = vol & np.isfinite(p.closes[takes]) & (p.closes[takes] > 0)
    return Panel(tuple(p.symbols), p.dates[takes], p.opens[takes], p.closes[takes], open_ok, close_ok,
                 dp.mark_opens[takes], dp.mark_closes[takes], p.qvol_eff, p.funding,
                 p.settlements[takes, 0], p.settlements[takes, 1:].sum(axis=1),
                 event, np.full_like(p.qvol_eff, np.nan))


def run_train():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if require_within_trading_data(OUTPUT).exists():
        raise FileExistsError(OUTPUT)
    from coin_roster_v4_runner import PINS, load_train
    from CR3_early import load_early
    from K5_engine import THRESHOLDS
    from K5_eval import FAMILY_N, PROJECT_N_MIN, evaluate

    cpu, wall = process_time(), monotonic()
    dp, _, _, _, ref3 = load_train()
    early_sources = ref3["early_cache_sources"]
    for filename in ("t1_um2020_04e1f1487d6b0822.npz", "t1_um2020_04e1f1487d6b0822.meta.json"):
        path = require_within_trading_data(Path("cache/t1_time_oos") / filename)
        if sha256(path.read_bytes()).hexdigest() != early_sources[filename]:
            raise ValueError("Early TRAIN cache changed")
    early_dp, hashes = load_early()
    if hashes != early_sources:
        raise ValueError("Early TRAIN provenance mismatch")
    p = adapt(dp, "2020-11-01", "2023-10-31")
    early = adapt(early_dp, "2020-01-01", "2020-10-31")
    input_cpu = process_time() - cpu
    rows = {}
    for threshold in THRESHOLDS:
        rows[str(threshold)] = evaluate(p, threshold, early=early)
        print(f"K5 {threshold}: {rows[str(threshold)]['status']}", flush=True)
    return {"status": "TRAIN_ONLY_NOT_G", "cells_counted_in_denominator": len(THRESHOLDS),
            "family_n": FAMILY_N, "project_n_min": PROJECT_N_MIN, "pins": PINS | hashes,
            "dates": [str(p.dates[0].date()), str(p.dates[-1].date())],
            "early_dates": [str(early.dates[0].date()), str(early.dates[-1].date())],
            "symbols": list(p.symbols), "early_symbols": list(early.symbols),
            "archived_exit_events": int(p.end_event.sum()), "early_exit_events": int(early.end_event.sum()),
            "input_cpu_seconds": input_cpu, "cpu_seconds": process_time() - cpu,
            "wall_seconds": monotonic() - wall, "rows": rows}


if __name__ == "__main__":
    if sys.argv[1:] == ["holdout"]:
        run_holdout()
    elif sys.argv[1:] == ["train"]:
        result = run_train()
        raw = (json.dumps(result, indent=2, allow_nan=False) + "\n").encode()
        with os.fdopen(create_exclusive_data_file(OUTPUT), "wb") as stream:
            stream.write(raw)
        print(OUTPUT)
    else:
        raise SystemExit("Usage: K5_runner.py train")
