"""Evaluate the registered Z4 TRAIN grid through K3 and persist a Parquet ledger."""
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

from k3_hash import source_hash
from k3_pilot import FEES, ROOT, Evaluator, PilotRecorder, data_for, references, versions_for
from research_paths import create_exclusive_data_file, require_trading_data_dir, require_within_trading_data
from rm0_contract import TrialLedger
from rm3_registry import Component
from s1_search import Budget, Recorder, cell_id
from z1_run import CompactEvaluator, SCENARIOS
from z4_grid import axes, module_sets, tree_builder

STATE = {}


class GridRecorder(PilotRecorder):
    def __call__(self, cell):
        # Identity construction is identical to PilotRecorder, using Z4's declared axes.
        from k3_hash import cell_identity
        from rm0_contract import Scenario

        if any(cell[name] not in values for name, values in STATE["axes"].items()):
            raise ValueError("outside Z4 grid")
        key = cell_id(cell)
        if key not in self.ledger.identities:
            scenario = Scenario(self.versions.cost.name, cell.get("cost", 1), cell.get("delay", 1))
            identity = cell_identity(self.evaluator.tree_for(cell), ROOT, STATE["fingerprint"],
                                     scenario, self.versions, self.sources)
            self.ledger.identities[key] = identity
            self.cells_by_id[identity.v21] = cell
        return Recorder.__call__(self, cell)


def evaluate(tasks):
    recorder = GridRecorder(STATE["evaluator"], STATE["versions"])
    recorder.budget = Budget()
    for _, cell in tasks:
        recorder(cell)
    rows = []
    for (scenario, cell), row in zip(tasks, recorder.rows(), strict=True):
        record = recorder.ledger.records[row["v21"]]
        result = recorder.cache[cell_id(cell)]
        rows.append({**row, **cell, "scenario": scenario, "cpu_seconds": record.cpu_seconds,
                     "cost_micros": record.cost_micros, "counts_in_denominator": True,
                     "excess_excluding_year": result.get("excess_excluding_year"),
                     "benchmarks": result.get("benchmarks"),
                     "benchmarks_excluding_year": result.get("benchmarks_excluding_year"),
                     "metrics": result.get("metrics")})
    return rows, list(recorder.ledger.records.values())


def prepare(market):
    from k3_pilot import fingerprint

    panels, provenance, _ = data_for(market)
    benchmarks, labels, primary = references(market)
    evaluator = Evaluator(market, panels, benchmarks, labels, primary, tree_builder(market),
                          FEES[market], start=253 if market == "us" else 0)
    declared = {name: list(axis.values()) for name, axis in axes(market).items()}
    manifest = {"axes": declared, "modules": module_sets(market)}
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    versions = replace(versions_for(market), validation=Component(
        f"z4-train-only/axes-sha256:{digest}", source_hash(Path(__file__), ROOT)))
    STATE.update(axes=declared, versions=versions, evaluator=CompactEvaluator(evaluator),
                 fingerprint=fingerprint(*evaluator.segment({})[:2], benchmarks,
                                         *evaluator.segment({})[2:]))
    return {"market": market, "status": "TRAIN_ONLY_NOT_G", "provenance": provenance,
            "grid": manifest, "axes_sha256": digest, "data_hash": STATE["fingerprint"],
            "versions": {name: vars(value) for name, value in vars(versions).items()}}


def collect(pool, tasks, ledger, root):
    rows = []
    for offset in range(0, len(tasks), 240):
        if min(shutil.disk_usage(path).free for path in (root, ROOT)) < 40 * 1024**3:
            raise RuntimeError("Z4 requires 40 GiB free")
        batch = tasks[offset:offset + 240]
        shards = [batch[i:i + 8] for i in range(0, len(batch), 8)]
        for part, records in pool.map(evaluate, shards):
            for record in records:
                ledger.admit(record.cell_id)
                ledger.update(record)
            rows.extend(part)
        print(f"{len(rows)}/{len(tasks)} cells", flush=True)
    return rows


def run(market, root):
    manifest = prepare(market)
    tasks = [("base", {"lookback": lookback, "threshold": threshold, "modules": list(modules)})
             for lookback, threshold, modules in product(*STATE["axes"].values(), module_sets(market))]
    ledger = TrialLedger()
    workers = min(12, len(os.sched_getaffinity(0)))
    print(f"{market}: {len(tasks)} base cells, {workers} workers", flush=True)
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("fork")) as pool:
        rows = collect(pool, tasks, ledger, root)
        scored = [r for r in rows if r["excess_vs_benchmark"] is not None]
        top = sorted(scored, key=lambda r: (-r["excess_vs_benchmark"], r["v21"]))[:5]
        stresses = [(tag, {**row["cell"], "cost": cost, "delay": delay})
                    for row in top for tag, (cost, delay) in SCENARIOS.items() if tag != "base"]
        rows.extend(collect(pool, stresses, ledger, root))
    summary = ledger.summary()
    if len(rows) != len({row["v21"] for row in rows}) or len(rows) != summary["cells_counted_in_denominator"]:
        raise RuntimeError("Z4 ledger and rows disagree")
    return rows, {**manifest, "top": [r["v21"] for r in top], **summary}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("market", choices=("coin", "us"))
    market = parser.parse_args().market
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if Path.cwd() != ROOT or min(shutil.disk_usage(p).free for p in (root, ROOT)) < 40 * 1024**3:
        raise RuntimeError("Z4 requires repository cwd and 40 GiB free")
    output = require_within_trading_data(Path(f"z4_{market}_20261208.parquet"))
    if output.exists():
        raise FileExistsError(output)
    import pyarrow as pa
    import pyarrow.parquet as pq

    rows, manifest = run(market, root)
    table = pa.Table.from_pylist(rows)
    table = table.replace_schema_metadata({"z4": json.dumps(manifest, allow_nan=False)})
    with os.fdopen(create_exclusive_data_file(output), "wb") as stream:
        pq.write_table(table, stream, compression="zstd")
    print(output.name, len(rows), sha256(output.read_bytes()).hexdigest(), flush=True)


if __name__ == "__main__":
    main()
