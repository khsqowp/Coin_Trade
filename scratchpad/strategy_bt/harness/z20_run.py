"""SHA-pinned standalone K3 TRAIN measurement with resumable 16-cell parts."""
import argparse
import fcntl
import json
import multiprocessing as mp
import os
from pathlib import Path
import re
import signal
import time

from ba5_common import MAX_INPUT, atomic, data, digest, encode
from rm3_registry import Space
from z8_budget import BudgetStop
from z12_standalone_run import (Deadline, admitted, check_existing, part_paths,
                                publish, read, receipt, snapshot_name)
from z8_inputs import unpack
from z20_worker import Grid, load_run


def declaration(spec):
    if set(spec) != {"deadline_seconds", "shards", "grids"}:
        raise ValueError("invalid Z12 batch fields")
    for key, cap in (("deadline_seconds", 28800), ("shards", 256)):
        if type(spec[key]) is not int or not 1 <= spec[key] <= cap:
            raise ValueError(f"invalid {key}")
    entries = spec["grids"]
    if not isinstance(entries, list) or not len(entries) == 1:
        raise ValueError("r6 requires one COIN grid")
    seen = set()
    for entry in entries:
        if set(entry) != {"market", "count", "axes", "scenarios", "input_sha256", "input_bytes", "r6"}:
            raise ValueError("invalid Z12 grid fields")
        market = entry["market"]
        if market != "coin" or market in seen:
            raise ValueError("invalid or duplicate Z12 market")
        if not re.fullmatch("[0-9a-f]{64}", entry["input_sha256"]):
            raise ValueError("invalid input SHA-256")
        size = entry["input_bytes"]
        if type(size) is not int or not 1 <= size <= MAX_INPUT:
            raise ValueError("invalid snapshot size")
        scenarios = entry["scenarios"]
        if (not isinstance(scenarios, list) or any(
                not isinstance(arm, list) or len(arm) != 3 or
                type(arm[1]) is not int or type(arm[2]) is not int for arm in scenarios)):
            raise ValueError("malformed scenarios")
        seen.add(market)
        yield entry, Grid(market, entry["count"], axes=dict(Space.restore(entry["axes"]).axes),
                          arms=scenarios, allocation=entry["r6"])


def prepare(input_dir, spec, deadline):
    runs = []
    for entry, grid in declaration(spec):
        deadline.check()
        blob = read(input_dir / snapshot_name(grid.market), entry["input_bytes"])
        if len(blob) != entry["input_bytes"] or digest(blob) != entry["input_sha256"]:
            raise ValueError("snapshot SHA-256 or length mismatch")
        inputs = unpack(blob, grid.market)  # Checks all date axes before reading payload columns.
        runs.append(load_run(grid, deadline, inputs=inputs))
    return runs


def worker(input_dir, spec, output, slot, slots, deadline):
    try:
        for run in prepare(input_dir, spec, deadline):
            for group in sorted(group for shard in range(slot, spec["shards"], slots)
                                for group in run.grid.groups_for(shard, spec["shards"])):
                run.budget.check()
                part, sidecar = part_paths(output, run, group)
                if part.exists():
                    continue
                cpu, wall = time.process_time(), time.monotonic()
                timing = {} if run.grid.plan else None
                blob = run.evaluate_group(group, timing)
                result = receipt(run, group, blob, time.process_time() - cpu,
                                 time.monotonic() - wall, timing)
                atomic(sidecar, encode(result))
                run.budget.check()
                atomic(part, blob)  # The atomic rename commits the pair.
    except BudgetStop:
        raise SystemExit(124) from None


def parallel(input_dir, spec, output, runs, workers, deadline):
    children = []
    slots = min(workers, spec["shards"], max(run.grid.groups for run in runs))
    try:
        for slot in range(slots):
            process = mp.get_context("spawn").Process(
                target=worker, args=(input_dir, spec, output, slot, slots, deadline))
            # Ensure a pending timer cannot interrupt between start and registration.
            mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGALRM})
            try:
                process.start()
                children.append(process)
            finally:
                signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        while any(child.exitcode is None for child in children):
            deadline.check()
            if any(child.exitcode not in (None, 0, 124) for child in children):
                raise RuntimeError("Z12 shard failed")
            time.sleep(.02)
        if any(child.exitcode == 124 for child in children):
            raise BudgetStop("Z12 deadline reached")
        if any(child.exitcode != 0 for child in children):
            raise RuntimeError("Z12 shard failed")
    finally:
        for child in children:
            if child.is_alive():
                child.kill()
        for child in children:
            child.join()


def execute(input_dir, batch, output, workers, deadline_seconds=None):
    started = time.monotonic()
    input_dir, batch, output = map(data, (input_dir, batch, output))
    spec_bytes = read(batch, 16 * 1024**2)
    spec = json.loads(spec_bytes)
    list(declaration(spec))
    if deadline_seconds is not None:
        if type(deadline_seconds) is not int or not 1 <= deadline_seconds <= spec["deadline_seconds"]:
            raise ValueError("resume deadline must be within the declared budget")
        spec["deadline_seconds"] = deadline_seconds
    if type(workers) is not int or not 1 <= workers <= 256:
        raise ValueError("invalid worker count")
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
        # Evaluation has stopped and all children have been reaped. Only publish receipts.
        signal.setitimer(signal.ITIMER_REAL, 0)
        manifest = publish(output, runs, ledger, records, state, started)
    if state == "complete" and manifest["evaluated_cells"] != len(records):
        raise RuntimeError("Z12 completion is missing cells")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=Path)
    parser.add_argument("batch", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=len(os.sched_getaffinity(0)))
    parser.add_argument("--deadline-seconds", type=int, help="shorten this attempt without changing the batch")
    args = parser.parse_args()
    try:
        manifest = execute(args.input_dir, args.batch, args.output, args.workers, args.deadline_seconds)
    except BudgetStop:
        return 124
    print(json.dumps({key: manifest[key] for key in
          ("state", "evaluated_cells", "failed_cells", "ledger", "wall_seconds")}), flush=True)
    return 124 if manifest["state"] == "deadline" else int(bool(manifest["failed_cells"]))


if __name__ == "__main__":
    raise SystemExit(main())
