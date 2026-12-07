"""Exhaustive K3 TRAIN grid with independently charged cost and delay scenarios."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from multiprocessing import get_context
import os
from pathlib import Path
import shutil

from k3_pilot import (
    AXES, FEES, MODULES, ROOT, Evaluator, PilotRecorder, axis_hash, axis_manifest,
    data_for, failure_counts, references, tree_factory, versions_for,
)
from k3_hash import source_hash
from research_paths import create_exclusive_data_file, require_trading_data_dir
from rm0_contract import TrialLedger
from rm3_registry import Component

SCENARIOS = {"base": (1, 1), "cost_2x": (2, 1), "delay_1bar": (1, 2)}
EXCLUDED_YEAR = {"coin": 2021, "us": 2008}
HISTORICAL = {"coin": ("k3_pilot_20261207.json",
                       "6f7ddb85144d2f0d2c32e38aaefe9a4044dfe6f60438af5f654ee7427790029c"),
              "us": ("k3_pilot_us_20261207.json",
                     "4aa22ac2efbae1b71e377ebb629b815ef78cde0c5ef9fe6a6abebcf94c9ba2e6")}
STATE = {}


def settings(market):
    axes = axis_manifest(market)
    names = sorted(MODULES[market])
    for lookback, threshold, *switches in product(*axes.values()):
        yield {"lookback": lookback, "threshold": threshold,
               "modules": [name for name, on in zip(names, switches) if on]}


def evaluate_shard(tasks):
    recorder = PilotRecorder(STATE["evaluate"], STATE["versions"])
    results = []
    for tag, cell in tasks:
        result = recorder(cell)
        results.append({"scenario": tag, **result})
    rows = [{**row, **result} for row, result in zip(recorder.rows(), results, strict=True)]
    return rows, list(recorder.ledger.records.values())


def verdict(rows):
    counts = {}
    for scenario in SCENARIOS:
        selected = [r for r in rows if r["scenario"] == scenario]
        scored = [r for r in selected if r["excess_vs_benchmark"] is not None]
        best = max(scored, key=lambda r: r["excess_vs_benchmark"], default=None)
        counts[scenario] = {
            "attempted": len(selected),
            "scored": len(scored),
            "execution_failed": len(selected) - len(scored),
            "beat_all": sum(r["excess_vs_benchmark"] > 0 for r in scored),
            "beat_all_excluding_year": sum(r["excess_excluding_year"] > 0 for r in scored),
            "beat_all_both_windows": sum(r["excess_vs_benchmark"] > 0
                                         and r["excess_excluding_year"] > 0 for r in scored),
            "best": best,
        }
    grouped = {}
    for row in rows:
        cell = row["cell"]
        key = cell["lookback"], cell["threshold"], tuple(cell["modules"])
        if row["excess_vs_benchmark"] is not None:
            grouped.setdefault(key, []).append(row)
    counts["all_conditions"] = sum(
        len(group) == len(SCENARIOS)
        and all(min(r["excess_vs_benchmark"], r["excess_excluding_year"]) > 0 for r in group)
        for group in grouped.values())
    return counts


def plateaus(rows):
    base = {(r["cell"]["lookback"], r["cell"]["threshold"], tuple(r["cell"]["modules"])): r
            for r in rows if r["scenario"] == "base"}
    retained = []
    lookbacks, thresholds = (list(axis.values()) for axis in AXES.values())
    for lookback, threshold, modules in base:
        i, j = lookbacks.index(lookback), thresholds.index(threshold)
        if i in (0, len(lookbacks) - 1) or j in (0, len(thresholds) - 1):
            continue
        center = base[lookback, threshold, modules]
        score = center["excess_vs_benchmark"]
        if score is None or score <= 0:
            continue
        neighbors = [base[x, y, modules]["excess_vs_benchmark"]
                     for x, y in product(lookbacks[i - 1:i + 2], thresholds[j - 1:j + 2])
                     if (x, y) != (lookback, threshold)]
        if sum(value is not None and value >= .5 * score for value in neighbors) >= 6:
            retained.append(center)
    return retained


def historical_parity(market, rows):
    from rm1b_rescore import _read_rel

    name, expected = HISTORICAL[market]
    raw = _read_rel(name)
    if sha256(raw).hexdigest() != expected:
        raise ValueError("historical K3 result hash mismatch")
    old = json.loads(raw)["markets"][market]
    current = {json.dumps(row["cell"], sort_keys=True): row for row in rows}
    differences = []
    compared = 0
    for row in old["cells"]:
        new = current.get(json.dumps(row["cell"], sort_keys=True))
        if new is None or row["excess_vs_benchmark"] is None:
            continue
        compared += 1
        value = new["excess_vs_benchmark"]
        if value is None or abs(value - row["excess_vs_benchmark"]) > 1e-12:
            differences.append({"cell": row["cell"], "previous": row["excess_vs_benchmark"],
                                "current": value})
    return {"sha256": expected, "compared": compared, "differences": differences,
            "historical_candidate": old["candidate"]["params"]}


def run_market(market):
    panels, provenance, _ = data_for(market)
    benches, labels, primary = references(market)
    evaluator = Evaluator(market, panels, benches, labels, primary, tree_factory(market),
                          FEES[market], start=253 if market == "us" else 0)
    versions = versions_for(market)
    runner_hash = source_hash(Path(__file__), ROOT)
    versions = replace(versions, validation=Component(versions.validation.name, runner_hash))
    STATE.update(evaluate=CompactEvaluator(evaluator), versions=versions)
    tasks = [(tag, {**cell, **({"cost": cost} if cost != 1 else {}),
                           **({"delay": delay} if delay != 1 else {})})
             for cell in settings(market) for tag, (cost, delay) in SCENARIOS.items()]
    workers = min(len(os.sched_getaffinity(0)), len(tasks))
    shards = [tasks[i::workers] for i in range(workers)]
    print(f"{market}: {len(tasks)} scheduled cells, {workers} workers", flush=True)
    ledger = TrialLedger()
    rows = []
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("fork")) as pool:
        for shard_rows, records in pool.map(evaluate_shard, shards):
            rows.extend(shard_rows)
            for record in records:
                ledger.admit(record.cell_id)
                ledger.update(record)
    if len(tasks) != len(rows) or len(tasks) != ledger.summary()["cells_counted_in_denominator"]:
        raise RuntimeError("K3 grid and ledger disagree")
    rows.sort(key=lambda row: row["v21"])
    return {"status": "TRAIN_ONLY_NOT_G", "market": market, "provenance": provenance,
            "axes": axis_manifest(market), "axes_sha256": axis_hash(market),
            "runner_sha256": runner_hash,
            "versions": {key: vars(value) for key, value in vars(versions).items()},
            "excluded_year": EXCLUDED_YEAR[market], "verdict": verdict(rows),
            "historical_parity": historical_parity(market, rows),
            "plateaus": plateaus(rows), **failure_counts(rows), **ledger.summary(), "cells": rows}


class CompactEvaluator:
    def __init__(self, evaluator):
        self.evaluator = evaluator
        self.market = evaluator.market
        self.benchmarks = evaluator.benchmarks
        self.segment = evaluator.segment
        self.tree_for = evaluator.tree_for

    def __call__(self, cell):
        nav, _, result = self.evaluator.run(cell)
        return self.evaluator.score(nav, result, exclude_year=EXCLUDED_YEAR[self.market])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("market", choices=("us", "coin"))
    market = parser.parse_args().market
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if Path.cwd() != ROOT or min(shutil.disk_usage(p).free for p in (root, ROOT)) < 40 * 1024**3:
        raise RuntimeError("Z1 requires repository cwd and 40 GiB free")
    output = Path(f"z1_{market}_20261208.json")
    if (root / output).exists():
        raise FileExistsError(output)
    result = run_market(market)
    raw = (json.dumps(result, indent=2, allow_nan=False) + "\n").encode()
    with os.fdopen(create_exclusive_data_file(output), "wb") as stream:
        stream.write(raw)
    print(output, sha256(raw).hexdigest(), result["cells_counted_in_denominator"], flush=True)


if __name__ == "__main__":
    main()
