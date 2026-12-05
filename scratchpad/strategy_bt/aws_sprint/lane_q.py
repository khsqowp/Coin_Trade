"""Shared v3 input checks, portfolio evaluation and CLI for Lane Q."""

import argparse
from itertools import product
import json
from pathlib import Path

import numpy as np

from f_stage1 import data_path, digest, write_output
from lane_n import (CBOE, INPUTS, MANIFEST_KEYS, TREASURY, assess, available_cboe,
                    read_train, scenario, signal_days, simulate, verify_inputs)
from newi35 import CUTOFF, KEY, SCENARIOS, aligned_prices


DOCUMENTS = {
    "23": "fc0b25a46286e642f5b7f0800d1b4fc145a5cb9847cc423338d9f627f020896c",
    "43": "0a3dfc28db7e55bb96430ffaf85eb4c41ef4125bf2e8da089a22d1b6d311c291",
    "protocol": "2c3da11f3809bf8a2f292681892fd05ad5dd97c82679f7e28004e022adc3e3a7",
}


def available_treasury_series(frame, dates, column):
    if frame["date"].duplicated().any():
        raise ValueError("duplicate Treasury date")
    if column not in frame.columns:
        raise ValueError(f"missing Treasury column: {column}")
    series = frame.set_index("date")[column]
    if (series.notna() & ~np.isfinite(series)).any():
        raise ValueError("non-finite Treasury yield")
    return series.reindex(dates).ffill(limit=3).shift(1)


def evaluate(opens, closes, axes, axis_names, days, weights, bear_years):
    axis0_name, axis1_name = axis_names
    cells, navs = [], []
    dates = opens.index
    op, cl = opens.to_numpy(), closes.to_numpy()
    for index, (param0, param1) in enumerate(product(*axes), 1):
        targets = weights(param0, param1)
        if (targets.shape != (len(days), op.shape[1]) or not np.isfinite(targets).all() or
                (targets < 0).any() or not np.allclose(targets.sum(axis=1), 1, rtol=0, atol=1e-12)):
            raise ValueError("invalid allocation targets")
        paths = {}
        for name, (fee, lag) in SCENARIOS.items():
            result, nav = scenario(op, cl, dates, days, targets, fee, lag)
            paths[name] = result
            if name == "base":
                navs.append(nav)
        cells.append({"id": f"{index:02}", axis0_name: param0, axis1_name: param1, "paths": paths})
    winner = min(range(len(cells)), key=lambda i: (-cells[i]["paths"]["base"]["net_return"], i))
    dated_nav = dict(zip(dates[days[0]:].strftime("%Y-%m-%d"), navs[winner].tolist(), strict=True))
    return cells, assess(cells, winner, tuple(map(len, axes)), bear_years), dated_nav


def check_documents(family):
    base = Path(__file__)
    frozen = digest(base.with_name(f"PREREG_US_NEWI{family}_20261205.md"))
    protocol = digest(base.with_name("LANE_Q_PROTOCOL_20261205.md"))
    if frozen != DOCUMENTS[family] or protocol != DOCUMENTS["protocol"]:
        raise ValueError("frozen contract SHA-256 mismatch")
    return frozen, protocol


def main(family, extra_keys, run):
    parser = argparse.ArgumentParser(description=f"NEWI-{family} frozen TRAIN diagnostic")
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        root, out = data_path(args.data_root), data_path(args.out)
        if (not root.is_dir() or out.suffix != ".json" or out.exists() or
                not out.parent.is_dir() or out.is_relative_to(root)):
            raise ValueError("require existing raw root and a new JSON path outside raw")
        frozen, protocol = check_documents(family)
        keys = (KEY, *extra_keys)
        snapshots, manifest = verify_inputs(root, keys)
        opens, closes = aligned_prices(read_train(snapshots[KEY], KEY, ["ticker", "open", "close", "adj_close"]))
        cells, winner, dated_nav = run(opens, closes, snapshots)
        report = {
            "family": f"NEWI-{family}", "scope": "TRAIN_ONLY_NOT_G", "manifest_sha256": manifest,
            "prereg_sha256": frozen, "protocol_sha256": protocol, "train_cutoff": CUTOFF.date().isoformat(),
            "partial_final_year": True, "winner_base_daily_nav": dated_nav, "winner": winner, "cells": cells,
            "input_manifest": {f"raw/{key}": {"bytes": INPUTS[key][0], "sha256": INPUTS[key][1]} for key in keys},
            "code_sha256": {name: digest(Path(__file__).with_name(name))
                            for name in (f"newi{family}.py", "lane_q.py", "lane_n.py", "newi35.py", "f_stage1.py")},
        }
        write_output(out, json.dumps(report, indent=2, allow_nan=False) + "\n")
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        parser.exit(2, f"NEWI-{family}: {exc}\n")
