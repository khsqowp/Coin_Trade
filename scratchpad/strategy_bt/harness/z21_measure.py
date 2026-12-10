"""Measure and checkpoint the priority prefix of each pinned TRAIN run."""
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
from time import process_time, monotonic

from ba5_common import atomic, data, encode
from z12_standalone_run import Deadline, part_paths, receipt
from z21_design import RUNS, SNAPSHOT, SNAPSHOT_SHA, capacity
from z21_run import prepare

GROUPS = 10


def root():
    return data(Path(os.environ["TRADING_DATA_DIR"]) / "cache/z21_20261210")


def source():
    return data(root().parent / "z11_20261208")


def spec(name, count=None):
    return dict(run=name, count=capacity(name) if count is None else count,
                deadline_seconds=28800, shards=256, input_sha256=SNAPSHOT_SHA,
                input_bytes=data(source() / SNAPSHOT).stat().st_size)


def measure_slot(args):
    name, slot = args
    run, = prepare(source(), spec(name), Deadline(600))
    target = data(root() / f"sample_{name}")
    target.mkdir(parents=True, exist_ok=True)
    result = []
    for group in range(slot, GROUPS, 2):
        target_part, target_receipt = part_paths(target, run, group)
        if target_part.exists():
            from z12_standalone_run import check_existing
            check_existing(target, run, group)
            report = json.loads(target_receipt.read_bytes())
        else:
            start, wall = process_time(), monotonic()
            blob = run.evaluate_group(group)
            report = receipt(run, group, blob, process_time() - start, monotonic() - wall)
            atomic(target_receipt, encode(report))
            atomic(target_part, blob)
        result.append(report)
    return result


def main():
    stats = {}
    for name in RUNS:
        with ProcessPoolExecutor(max_workers=2) as pool:
            receipts = [r for result in pool.map(measure_slot, [(name, 0), (name, 1)])
                        for r in result]
        count = sum(r["cells"] for r in receipts)
        cpu = sum(r["cpu_seconds"] for r in receipts)
        failed = sum(len(r["failed_ids"]) for r in receipts)
        stats[name] = dict(cells=count, failures=failed, cpu=cpu, rate=cpu/count,
                           max_part_rate=max(r["cpu_seconds"]/r["cells"] for r in receipts))
        print(name, stats[name], flush=True)
    atomic(root() / "measurement.json", encode(stats))
    return int(any(row["failures"] for row in stats.values()))


if __name__ == "__main__":
    raise SystemExit(main())
