"""SHA-pinned standalone K3 TRAIN measurement for r17 with resumable 14-cell parts."""
import argparse
import fcntl
import json
import multiprocessing as mp
import os
from pathlib import Path
import signal
import time

from ba5_common import MAX_INPUT, atomic, data, digest, encode
from z8_budget import BudgetStop
from z8_inputs import unpack
from z12_standalone_run import (
    Deadline, admitted, check_existing, part_paths, publish, read, receipt, snapshot_name,
)
from z21_design import SNAPSHOT_SHA
from z30_design import LIQUIDITY, LIQUIDITY_BYTES, LIQUIDITY_SHA, RUN
from z30_exec import LIQUIDITY_CAP
from z30_worker import Grid, load_run


def declaration(spec):
    expected = {
        "deadline_seconds", "shards", "run", "points",
        "input_bytes", "input_sha256", "liquidity_bytes", "liquidity_sha256",
    }
    if set(spec) != expected:
        raise ValueError("invalid Z30 batch fields")
    if spec["deadline_seconds"] != 28800 or spec["shards"] != 256:
        raise ValueError("invalid Z30 budget or shard layout")
    if (spec["input_sha256"] != SNAPSHOT_SHA or type(spec["input_bytes"]) is not int
            or not 1 <= spec["input_bytes"] <= MAX_INPUT):
        raise ValueError("invalid Z30 snapshot pin")
    if (spec["liquidity_sha256"] != LIQUIDITY_SHA or type(spec["liquidity_bytes"]) is not int
            or spec["liquidity_bytes"] != LIQUIDITY_BYTES
            or not 1 <= spec["liquidity_bytes"] <= LIQUIDITY_CAP):
        raise ValueError("invalid Z30 liquidity pin")
    if spec["run"] != RUN:
        raise ValueError("invalid Z30 run")
    return [(spec, Grid(spec["points"]))]


def prepare(input_dir, spec, deadline):
    runs = []
    for entry, grid in declaration(spec):
        deadline.check()
        blob = read(input_dir / snapshot_name(grid.market), entry["input_bytes"])
        if len(blob) != entry["input_bytes"] or digest(blob) != entry["input_sha256"]:
            raise ValueError("snapshot SHA-256 or length mismatch")
        liq = read(input_dir / LIQUIDITY, entry["liquidity_bytes"])
        if len(liq) != entry["liquidity_bytes"] or digest(liq) != entry["liquidity_sha256"]:
            raise ValueError("liquidity SHA-256 or length mismatch")
        inputs = unpack(blob, grid.market)
        runs.append(load_run(grid, deadline, inputs=inputs,
                             liquidity_bytes=liq, liquidity_sha=entry["liquidity_sha256"]))
    return runs


def worker(input_dir, spec, output, slot, slots, deadline):
    try:
        for run in prepare(input_dir, spec, deadline):
            for group in run.grid.groups_for(slot, slots):
                run.budget.check()
                part, sidecar = part_paths(output, run, group)
                if part.exists():
                    continue
                cpu, wall = time.process_time(), time.monotonic()
                blob = run.evaluate_group(group)
                result = receipt(run, group, blob, time.process_time() - cpu,
                                 time.monotonic() - wall)
                atomic(sidecar, encode(result))
                run.budget.check()
                atomic(part, blob)
    except BudgetStop:
        raise SystemExit(124) from None


def parallel(input_dir, spec, output, runs, workers, deadline):
    children = []
    slots = min(workers, spec["shards"], max(run.grid.groups for run in runs))
    try:
        for slot in range(slots):
            process = mp.get_context("spawn").Process(
                target=worker, args=(input_dir, spec, output, slot, slots, deadline)
            )
            mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGALRM})
            try:
                process.start()
                children.append(process)
            finally:
                signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        while any(child.exitcode is None for child in children):
            deadline.check()
            if any(child.exitcode not in (None, 0, 124) for child in children):
                raise RuntimeError("Z30 shard failed")
            time.sleep(0.02)
        if any(child.exitcode == 124 for child in children):
            raise BudgetStop("Z30 deadline reached")
        if any(child.exitcode != 0 for child in children):
            raise RuntimeError("Z30 shard failed")
    finally:
        for child in children:
            if child.is_alive():
                child.kill()
        for child in children:
            child.join()


def execute(input_dir, batch, output, workers):
    started = time.monotonic()
    input_dir, batch, output = map(data, (input_dir, batch, output))
    ec2_job = data(f"z12/{RUN}")
    cloud = (os.environ.get("Z30_CLOUD_RUNTIME") == "1"
             and input_dir == ec2_job / "inputs" and batch == input_dir / "batch.json"
             and output == ec2_job / "results")
    if type(workers) is not int or not 1 <= workers <= (256 if cloud else 2):
        raise ValueError("worker count exceeds execution limit")
    spec_bytes = read(batch, 16 * 1024**2)
    spec = json.loads(spec_bytes)
    plan = declaration(spec)
    if plan[0][1].total > 300 and not cloud:
        raise ValueError("local cell cap")
    deadline = Deadline(spec["deadline_seconds"])
    deadline.end = started + spec["deadline_seconds"]
    with deadline.alarm():
        runs = prepare(input_dir, spec, deadline)
        output.mkdir(parents=True, exist_ok=True)
        with data(output / ".z12.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return run_locked(input_dir, output, spec, runs, workers, deadline, started)


def run_locked(input_dir, output, spec, runs, workers, deadline, started):
    binding = data(output / "z12_binding.json")
    pin = encode(dict(
        spec={key: value for key, value in spec.items() if key not in ("deadline_seconds", "shards")},
        batches=[run.batch for run in runs],
    ))
    if binding.exists() and read(binding, 16 * 1024**2) != pin:
        raise ValueError("output is bound to a different Z12 batch")
    if not binding.exists():
        if (output / "manifest.json").exists() or any(output.glob("z8_*.parquet")):
            raise ValueError("existing results have no Z12 batch binding")
        atomic(binding, pin)
    pending = False
    for run in runs:
        for group in range(run.grid.groups):
            check_existing(output, run, group)
            pending |= not part_paths(output, run, group)[0].exists()
    ledger, records = admitted(runs)
    state = "complete"
    try:
        if pending:
            parallel(input_dir, spec, output, runs, workers, deadline)
        deadline.check()
    except BudgetStop:
        state = "deadline"
    except Exception:
        state = "failed"
        raise
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        manifest = publish(output, runs, ledger, records, state, started)
    if state == "complete" and manifest["evaluated_cells"] != len(records):
        raise RuntimeError("Z30 completion is missing cells")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=Path)
    parser.add_argument("batch", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=min(2, len(os.sched_getaffinity(0))))
    args = parser.parse_args()
    try:
        manifest = execute(args.input_dir, args.batch, args.output, args.workers)
    except BudgetStop:
        return 124
    print(json.dumps({key: manifest[key] for key in
          ("state", "evaluated_cells", "failed_cells", "ledger", "wall_seconds")}), flush=True)
    return 124 if manifest["state"] == "deadline" else int(bool(manifest["failed_cells"]))


if __name__ == "__main__":
    raise SystemExit(main())
