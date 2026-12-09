"""SHA-pinned standalone K3 TRAIN measurement with resumable 16-cell parts."""
import argparse
from contextlib import contextmanager
from dataclasses import replace
import fcntl
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import re
import signal
import time

from ba5_common import MAX_INPUT, MAX_PART, SCOPE, atomic, data, digest, encode
from rm0_contract import FailureCode, TrialLedger, TrialState
from rm3_registry import Space
from z8_budget import BudgetStop
from z8_inputs import unpack
from z8_k3_worker import Grid, load_run


class Deadline:
    def __init__(self, seconds):
        self.end = time.monotonic() + seconds

    def check(self, **_):
        if time.monotonic() >= self.end:
            raise BudgetStop("Z12 deadline reached")

    @contextmanager
    def alarm(self):
        self.check()

        def expire(_signum, _frame):
            raise BudgetStop("Z12 deadline reached")

        previous = signal.signal(signal.SIGALRM, expire)
        signal.setitimer(signal.ITIMER_REAL, max(1e-6, self.end - time.monotonic()))
        try:
            yield
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)


def read(path, limit):
    with data(path).open("rb") as handle:
        blob = handle.read(limit + 1)
    if len(blob) > limit:
        raise ValueError("oversized Z12 artifact")
    return blob


def declaration(spec):
    if set(spec) != {"deadline_seconds", "shards", "grids"}:
        raise ValueError("invalid Z12 batch fields")
    for key, cap in (("deadline_seconds", 30000), ("shards", 256)):
        if type(spec[key]) is not int or not 1 <= spec[key] <= cap:
            raise ValueError(f"invalid {key}")
    entries = spec["grids"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 2:
        raise ValueError("Z12 needs one or two grids")
    seen = set()
    for entry in entries:
        if set(entry) - {"expansion"} != {"market", "count", "axes", "scenarios", "input_sha256", "input_bytes"}:
            raise ValueError("invalid Z12 grid fields")
        market = entry["market"]
        if market not in ("coin", "us") or market in seen:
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
                          arms=scenarios, expansion=entry.get("expansion"))


def snapshot_name(market):
    return f"z8_k3_{market}.parquet"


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


def part_paths(output, run, group):
    part = data(output / run.part(group))
    return part, data(part.with_suffix(".receipt.json"))


def receipt(run, group, blob, cpu, wall, timing=None):
    rows = run.decode(blob, group)
    details = {}
    if timing is not None:
        counts = {}
        for row in rows:
            kind = "expansion" if "combination" in json.loads(row["cell"]) else "precision"
            counts[kind] = counts.get(kind, 0) + 1
        if set(timing) != set(counts) or any(
                stat["cells"] != counts[kind] or not math.isfinite(stat["cpu_seconds"])
                or not 0 <= stat["cpu_seconds"] <= cpu for kind, stat in timing.items()):
            raise ValueError("invalid r3 timing receipt")
        details["timing"] = timing
    return dict(batch=run.batch, sha256=digest(blob), cells=len(rows), bytes=len(blob),
                cpu_seconds=cpu, wall_seconds=wall, cell_ids=[row["cell_id"] for row in rows],
                failed_ids=[row["cell_id"] for row in rows if row["status"] == "failed"], **details)


def check_existing(output, run, group):
    part, sidecar = part_paths(output, run, group)
    if not part.exists():
        return
    saved = json.loads(read(sidecar, 8192))
    cpu, wall = saved["cpu_seconds"], saved["wall_seconds"]
    if any(type(value) not in (int, float) or not math.isfinite(value) or value < 0
           for value in (cpu, wall)):
        raise ValueError("invalid checkpoint timing")
    if saved != receipt(run, group, read(part, MAX_PART), cpu, wall, saved.get("timing")):
        raise ValueError("checkpoint SHA-256 or receipt mismatch")


def worker(input_dir, spec, output, slot, slots, deadline):
    try:
        for run in prepare(input_dir, spec, deadline):
            for shard in range(slot, spec["shards"], slots):
                for group in run.grid.groups_for(shard, spec["shards"]):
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


def admitted(runs):
    ledger, records = TrialLedger(), {}
    for run in runs:
        for ordinal in range(run.grid.total):
            record = ledger.admit(run.expected(ordinal)["cell_id"])
            if record.cell_id in records:
                raise ValueError("duplicate declared cell identity")
            records[record.cell_id] = record
    return ledger, records


def publish(output, runs, ledger, records, state, started):
    parts = {}
    for run in runs:
        for group in range(run.grid.groups):
            part, sidecar = part_paths(output, run, group)
            if part.exists():
                result = json.loads(read(sidecar, 8192))
                parts[part.name] = result
                failed = set(result["failed_ids"])
                for cell_id in result["cell_ids"]:
                    ledger.update(replace(records[cell_id],
                        state=TrialState.FAILED if cell_id in failed else TrialState.SCREENED,
                        failure_codes=(FailureCode.EXECUTION,) if cell_id in failed else (),
                        cpu_seconds=result["cpu_seconds"] / result["cells"]))
    manifest = dict(scope=SCOPE, state=state, g_pass=0, parts=parts,
                    wall_seconds=time.monotonic() - started, ledger=ledger.summary(),
                    evaluated_cells=sum(part["cells"] for part in parts.values()),
                    failed_cells=sum(len(part["failed_ids"]) for part in parts.values()),
                    declared_cell_ids=list(records))
    atomic(output / "manifest.json", encode(manifest))
    return manifest


def execute(input_dir, batch, output, workers):
    started = time.monotonic()
    input_dir, batch, output = map(data, (input_dir, batch, output))
    spec_bytes = read(batch, 1024**2)
    spec = json.loads(spec_bytes)
    list(declaration(spec))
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
    if binding.exists() and read(binding, 1024**2) != pin:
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
