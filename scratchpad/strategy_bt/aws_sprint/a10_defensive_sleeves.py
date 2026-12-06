"""A10 frozen TRAIN diagnostic for independently funded US ETF sleeves."""

import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

import lane_t_us_etf as lane_t
from lane_n import CBOE, INPUTS, TREASURY, available_cboe, read_train, signal_days
from lane_q import available_treasury_series
from newi43 import RATE_DIFF, targets as targets_newi43
from research_paths import require_trading_data_dir, require_within_trading_data


HERE = Path(__file__).absolute().parent
PREREG = "PREREG_A10_20261206.md"
PREREG_SHA = "e4d8033cd18f82263a2b28383b2c487f891d2de3755d36537de916c826760eef"
DEPENDENCIES = {
    "lane_t_us_etf.py": "0cf6adff11f1c81ff8587073e41530ca8a318d156793470d7dbd2f4df4ff2f6b",
    "newi43.py": "b44093ab05d23770b6f5dbe08df52bee511b49efe4eade6baac91cccd10dbc8b",
    "lane_q.py": "16d6ad1850790815e141d7b60f1eebecd7e096ea9bf117704c21dc518957df0c",
    "lane_n.py": "fc54329825dffc06f35c29df35fa0f54c018cb0ac20e2c595c232b517f3e4553",
    "newi35.py": "fb2edfd12c4c59326c9a5f8c334ad1921bf68dd8a1222e199ec24c921cc68b68",
    "f_stage1.py": "1b7180b8af93d474eae1ea24c0817747e917f446b6d57a54b580c41e0e9993b2",
    "../orderblock_loop/research_paths.py": "c820757b5ab3d4028e90672415d7adc62930b25d27b9fe4ec76f3553f7307a0e",
}
SOURCE = ("SPY", "NEWI-36", "NEWI-43")
SETTINGS = (
    (0.50, 0.50, 0.00),
    (0.60, 0.40, 0.00),
    (0.70, 0.30, 0.00),
    (0.50, 0.25, 0.25),
    (0.60, 0.20, 0.20),
    (0.70, 0.15, 0.15),
)
FIRST_SIGNAL = 272
P36 = (126, 0.40)
P43 = (252, 2.0)
KEYS = (lane_t.KEY, CBOE, TREASURY)


def verify_contract():
    if lane_t.digest(HERE / PREREG) != PREREG_SHA:
        raise ValueError("frozen A10 preregistration SHA mismatch")
    for filename, expected in DEPENDENCIES.items():
        if lane_t.digest(HERE / filename) != expected:
            raise ValueError(f"frozen dependency SHA mismatch: {filename}")


def verify_inputs(root):
    root = require_within_trading_data(root)
    manifest_path = require_within_trading_data(root / "MANIFEST.csv")
    manifest = lane_t.read_regular(manifest_path, 4096)
    reader = csv.DictReader(manifest.decode("utf-8").splitlines())
    if reader.fieldnames != ["key", "size_bytes", "sha256"]:
        raise ValueError("invalid A10 MANIFEST.csv header")
    expected = {f"raw/{key}": (size, digest) for key, (size, digest, _) in INPUTS.items()
                if key in KEYS}
    records = {}
    for row in reader:
        key = row["key"]
        if None in row or key in records or key not in expected:
            raise ValueError("unexpected or duplicate A10 manifest row")
        records[key] = (int(row["size_bytes"] or ""), row["sha256"])
    if records != expected:
        raise ValueError("manifest does not match the three frozen TRAIN inputs")
    snapshots = {}
    for key in KEYS:
        size, digest = records[f"raw/{key}"]
        source = require_within_trading_data(root / key)
        snapshot = lane_t.read_regular(source, size)
        if len(snapshot) != size or sha256(snapshot).hexdigest() != digest:
            raise ValueError(f"input size or SHA mismatch: {key}")
        snapshots[key] = snapshot
    return snapshots, sha256(manifest).hexdigest(), records


def load_inputs(snapshots):
    _, _, opens, closes, qa = lane_t.aligned_prices(lane_t.read_train_panel(snapshots[lane_t.KEY]))
    cboe = read_train(snapshots[CBOE], CBOE, ["index", "close"])
    treasury = read_train(snapshots[TREASURY], TREASURY, ["10_yr"])
    vix = available_cboe(cboe, closes.index, ("VIX",))["VIX"]
    y10 = available_treasury_series(treasury, closes.index, "10_yr")
    return opens, closes, np.log(vix), y10.diff(RATE_DIFF), qa


def sleeve_orders(closes, log_vix, dy20):
    core_days = np.array([FIRST_SIGNAL])
    core_targets = np.zeros((1, len(lane_t.SYMBOLS)))
    core_targets[0, lane_t.SPY_IDX] = 1.0
    days36 = np.arange(FIRST_SIGNAL, len(closes) - 2, lane_t.NEWI36_REBAL_STEP)
    days43 = signal_days(closes.index, lane_t.START, FIRST_SIGNAL)
    return (
        (core_days, core_targets),
        (days36, lane_t.targets_newi36(closes, days36, *P36)),
        (days43, targets_newi43(log_vix, dy20, days43, *P43)),
    )


def path_summary(nav, dates):
    report = lane_t.summarize(nav, dates)
    half_ids = dates.year * 2 + (dates.month > 6)
    half_indices = np.flatnonzero(np.r_[half_ids[1:] != half_ids[:-1], True])
    half_end = nav[half_indices]
    gains = np.maximum(np.diff(half_end, prepend=1.0), 0.0)
    total = float(gains.sum())
    labels = [f"{dates[i].year}-H{1 + int(dates[i].month > 6)}" for i in half_indices]
    report["half_year_positive_gain_share"] = (
        dict(zip(labels, (gains / total).tolist(), strict=True)) if total > 0 else None
    )
    report["max_half_year_positive_gain_share"] = float(gains.max() / total) if total > 0 else None
    report["daily_nav"] = nav.tolist()
    return report


def evaluate(opens, closes, log_vix, dy20):
    orders = sleeve_orders(closes, log_vix, dy20)
    for days, targets in orders:
        if (targets.shape != (len(days), len(lane_t.SYMBOLS))
                or not np.isfinite(targets).all() or (targets < 0).any()
                or not np.allclose(targets.sum(axis=1), 1.0, atol=1e-12, rtol=0)):
            raise ValueError("invalid frozen sleeve target")
    dates = closes.index[FIRST_SIGNAL:]
    op, cl = opens.to_numpy(), closes.to_numpy()
    cells = [{"id": f"A10-{i:02}", "initial_weights": dict(zip(SOURCE, w, strict=True)),
              "paths": {}} for i, w in enumerate(SETTINGS, 1)]
    benchmarks, fills = {}, {}
    for name, (fee, lag) in lane_t.SCENARIOS.items():
        paths = [lane_t.simulate(op, cl, days, targets, fee, lag) for days, targets in orders]
        sleeve_navs = np.stack([path[0][FIRST_SIGNAL:] for path in paths])
        fills[name] = {"fee_per_side": fee, "lag": lag,
                       "first_fill": closes.index[paths[0][1]].date().isoformat(),
                       "last_fill": dates[-1].date().isoformat()}
        benchmark = path_summary(sleeve_navs[0], dates)
        benchmarks[name] = benchmark
        for weights, cell in zip(SETTINGS, cells, strict=True):
            cell["paths"][name] = compare(np.asarray(weights) @ sleeve_navs, dates, benchmark)
    for cell in cells:
        cell["defense_diagnostic_pass"] = all(p["defense_diagnostic_pass"]
                                               for p in cell["paths"].values())
    return {"dates": dates.strftime("%Y-%m-%d").tolist(), "executions": fills,
            "benchmarks": benchmarks, "cells": cells}


def compare(nav, dates, benchmark):
    report = path_summary(nav, dates)
    relative = {year: report["annual_return"][year] - benchmark["annual_return"][year]
                for year in lane_t.BEAR_YEARS}
    report["bear_relative"] = relative
    report["defense_diagnostic_pass"] = (
        report["net_return"] > 0 and report["max_drawdown"] < benchmark["max_drawdown"]
        and all(value >= 0 for value in relative.values())
    )
    return report


def write_json(out, report):
    payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=out.parent,
                            prefix=".a10_", suffix=".tmp") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
        os.link(stream.name, out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        root = require_within_trading_data(args.data_root)
        out = require_within_trading_data(args.out)
        if not root.is_dir() or out.suffix != ".json" or out.exists() or out.is_relative_to(root):
            raise ValueError("expected staged input and a new JSON path outside the input root")
        if not out.parent.is_dir():
            raise ValueError("output parent must already exist")
        verify_contract()
        snapshots, manifest, inputs = verify_inputs(root)
        opens, closes, log_vix, dy20, qa = load_inputs(snapshots)
        report = {
            "lane": "A10", "scope": "TRAIN_ONLY_NOT_G", "denominator_reserved": len(SETTINGS),
            "train_cutoff": lane_t.CUTOFF.date().isoformat(), "partial_final_year": True,
            "prereg_sha256": PREREG_SHA, "code_sha256": lane_t.digest(Path(__file__)),
            "dependency_sha256": DEPENDENCIES, "manifest_sha256": manifest,
            "input_manifest": {key: {"size_bytes": size, "sha256": digest}
                               for key, (size, digest) in inputs.items()},
            "components": {"NEWI-36": {"id": "T36-06", "trend_lookback": P36[0], "bucket_cap": P36[1]},
                           "NEWI-43": {"id": "12", "lookback": P43[0], "steepness": P43[1]}},
            "data_quality": qa,
            **evaluate(opens, closes, log_vix, dy20),
        }
        write_json(out, report)
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        parser.exit(2, f"A10: {exc}\n")


if __name__ == "__main__":
    main()
