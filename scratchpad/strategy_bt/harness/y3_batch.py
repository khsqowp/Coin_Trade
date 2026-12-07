"""Y3 sharded, resumable, deterministic batch runner for module-tree grids.

Cells are index-decoded, never materialized: ordinal o maps to params
rm3 Space.params_at(o // S) and scenario scenarios[o % S] (cost, delay in K3 semantics).
Groups of group_size ordinals are the checkpoint unit. Shard i/N owns groups g with
g % N == i. Each group is one Parquet part written atomically (pending file, fsync,
replace). A finished part is never rewritten; an absent or failed-and-retried part is
re-evaluated. Every cell, ok or failed, is a row of the merged ledger, which carries
counts_in_denominator=true on each row. Merge rejects missing, duplicate or misordered rows.
"""
import fcntl
import json
import multiprocessing as mp
import os
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from research_paths import require_within_trading_data  # noqa: E402
from rm3_registry import Space  # noqa: E402
from s1_search import canonical, cell_id  # noqa: E402

INTERFACE = "y3_batch/v1"
DEFAULT_GROUP = 256
MIN_FREE_BYTES = 40 * 1024**3
SCHEMA = pa.schema([("ordinal", pa.int64()), ("id", pa.string()), ("status", pa.string()),
                    ("error", pa.string()), ("evidence", pa.string())])


class Grid:
    """Index-decoded cell grid over an rm3 Space and a scenario list in K3 (cost, delay) semantics."""

    def __init__(self, axes, scenarios=((1, 1),), group_size=DEFAULT_GROUP):
        scenarios = tuple(tuple(pair) for pair in scenarios)
        if (not scenarios or len(set(scenarios)) != len(scenarios)
                or any(type(v) is not int for pair in scenarios for v in pair)
                or any(c not in (1, 2) or d not in (1, 2) for c, d in scenarios)
                or (1, 1) not in scenarios):
            raise ValueError("scenarios must be unique (cost, delay) pairs in {1,2}, base (1,1) included")
        if type(group_size) is not int or group_size < 1:
            raise ValueError("group_size must be a positive int")
        self.axes = axes
        self.space = Space(axes)
        self.scenarios = scenarios
        self.group_size = group_size
        self.total = self.space.total * len(scenarios)
        self.groups = -(-self.total // group_size)

    def cell(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError("ordinal outside grid")
        cost, delay = self.scenarios[ordinal % len(self.scenarios)]
        return {**self.space.params_at(ordinal // len(self.scenarios)), "cost": cost, "delay": delay}

    def ordinals(self, group):
        return range(group * self.group_size, min(self.total, (group + 1) * self.group_size))

    def identity(self, evaluator_id):
        return sha256(canonical({
            "interface": INTERFACE, "declaration": self.space.declaration(),
            "scenarios": self.scenarios, "group_size": self.group_size,
            "total": self.total, "evaluator": evaluator_id}).encode()).hexdigest()


_WORKER = None


def _init(factory, args):
    global _WORKER
    _WORKER = factory(*args)


def _run(cell):
    try:
        result = _WORKER(cell)
        if not isinstance(result, dict):
            raise TypeError("evaluate must return a dict")
        return "ok", canonical(result), None
    except Exception as exc:  # an unscored cell stays in the ledger as failed
        return "failed", "", f"{type(exc).__name__}: {str(exc)[:200]}"


def part_path(out, group):
    return require_within_trading_data(out / "parts" / f"y3_part_{group:08d}.parquet")


def _ids(grid, group):
    return [cell_id(grid.cell(o)) for o in grid.ordinals(group)]


def read_part(grid, out, group, identity):
    path = part_path(out, group)
    if not path.exists():
        return None
    table = pq.read_table(path)
    if (table.schema.metadata or {}).get(b"y3_identity") != identity.encode():
        raise ValueError(f"part identity mismatch: {group}")
    rows = table.to_pylist()
    if [r["ordinal"] for r in rows] != list(grid.ordinals(group)):
        raise ValueError(f"part ordinals mismatch: {group}")
    if [r["id"] for r in rows] != _ids(grid, group):
        raise ValueError(f"part cell ids mismatch: {group}")
    if any(r["status"] not in ("ok", "failed") for r in rows):
        raise ValueError(f"invalid status in part: {group}")
    return rows


def write_part(out, group, rows, identity):
    path = part_path(out, group)
    pending = path.with_suffix(".pending")
    table = pa.Table.from_pylist(rows, schema=SCHEMA.with_metadata({b"y3_identity": identity.encode()}))
    with pending.open("wb") as handle:
        pq.write_table(table, handle, compression="zstd")
        handle.flush()
        os.fsync(handle.fileno())
    pending.replace(path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def shard_groups(grid, index, count):
    if type(index) is not int or type(count) is not int or not 0 <= index < count:
        raise ValueError("shards use zero-based i/N")
    return range(index, grid.groups, count)


def run_shard(grid, evaluator, out, index, count, identity, *, workers=10, retry_failed=False,
              min_free_bytes=MIN_FREE_BYTES):
    """evaluator = (factory, args). factory(*args) must return evaluate(cell) -> dict."""
    out = require_within_trading_data(out)
    (out / "parts").mkdir(parents=True, exist_ok=True)
    (out / "locks").mkdir(exist_ok=True)
    lock = open(out / "locks" / f"shard_{index:04d}_of_{count:04d}.lock", "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise RuntimeError("shard already running") from None
    stats = {"groups": 0, "written": 0, "evaluated": 0, "skipped": 0}
    pool = None
    try:
        for group in shard_groups(grid, index, count):
            stats["groups"] += 1
            stale = part_path(out, group).with_suffix(".pending")
            if stale.exists():
                stale.unlink()
            rows = read_part(grid, out, group, identity)
            if rows is None:
                rows = [dict(ordinal=o, id=cell_id(grid.cell(o)), status="failed",
                             error=None, evidence="") for o in grid.ordinals(group)]
                todo = rows
            else:
                todo = [r for r in rows if r["status"] == "failed" and retry_failed]
            if not todo:
                stats["skipped"] += 1
                continue
            if shutil.disk_usage(out).free < min_free_bytes:
                raise RuntimeError("free disk below the configured floor")
            if pool is None:
                pool = ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("fork"),
                                           initializer=_init, initargs=evaluator)
            cells = [grid.cell(r["ordinal"]) for r in todo]
            results = list(pool.map(_run, cells, chunksize=max(1, len(cells) // (4 * workers))))
            for row, (status, text, error) in zip(todo, results, strict=True):
                row.update(status=status, evidence=text, error=error)
            write_part(out, group, rows, identity)
            stats["written"] += 1
            stats["evaluated"] += len(todo)
    finally:
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()
    return stats


def merge(grid, out, identity):
    """Read every part, check it, and write the canonical JSONL denominator ledger."""
    out = require_within_trading_data(out)
    rows = []
    for group in range(grid.groups):
        part = read_part(grid, out, group, identity)
        if part is None:
            raise ValueError(f"missing part {group}")
        rows.extend(part)
    if len(rows) != grid.total or [r["ordinal"] for r in rows] != list(range(grid.total)):
        raise ValueError("ledger rows differ from the grid denominator")
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate cell id in ledger")
    lines = [canonical({"ordinal": r["ordinal"], "id": r["id"], "status": r["status"],
                        "error": r["error"], "evidence": r["evidence"],
                        "counts_in_denominator": True}) + "\n" for r in rows]
    raw = "".join(lines).encode()
    ledger = require_within_trading_data(out / "ledger.jsonl")
    pending = ledger.with_suffix(".pending")
    with pending.open("wb") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    pending.replace(ledger)
    ok = sum(r["status"] == "ok" for r in rows)
    return {"rows": len(rows), "ok": ok, "failed": len(rows) - ok,
            "sha256": sha256(raw).hexdigest(), "bytes": len(raw)}


def k3_evaluator(market):
    """Default evaluate: K3 Evaluator on TRAIN inputs. NAV and date series are dropped from evidence."""
    import k3_pilot as k
    panels, _, _ = k.data_for(market)
    benches, labels, primary = k.references(market)
    evaluator = k.Evaluator(market, panels, benches, labels, primary, k.tree_factory(market),
                            k.FEES[market], start=253 if market == "us" else 0)

    def evaluate(cell):
        return {key: value for key, value in evaluator(cell).items() if key not in ("nav", "dates")}
    return evaluate


def register_ledger_rows(rows, grid, id_for_cell, ledger=None):
    """Admit merged Y3 batch rows into an RM0 TrialLedger with deduplication by canonical v2.1 ID."""
    from rm0_contract import FailureCode, TrialLedger, TrialRecord, TrialState

    target = TrialLedger() if ledger is None else ledger
    admitted_new, deduped = 0, 0
    for row in rows:
        cell = grid.cell(row["ordinal"])
        v21 = id_for_cell(cell)
        if v21 in target._records:
            deduped += 1
            continue
        target.admit(v21)
        admitted_new += 1
        if row["status"] != "ok":
            state, codes = TrialState.FAILED, (FailureCode.EXECUTION,)
        else:
            ev = json.loads(row["evidence"]) if row.get("evidence") else {}
            excess = ev.get("excess_vs_benchmark")
            if excess is None:
                state, codes = TrialState.DATA_INSUFFICIENT, (FailureCode.DATA_SAMPLE,)
            elif excess > 0:
                state, codes = TrialState.SCREENED, ()
            else:
                state, codes = TrialState.FAILED, (FailureCode.BENCHMARK,)
        target.update(TrialRecord(cell_id=v21, state=state, failure_codes=codes))
    return target, {"admitted_new": admitted_new, "deduped": deduped,
                    "denominator": target.summary()["cells_counted_in_denominator"]}
