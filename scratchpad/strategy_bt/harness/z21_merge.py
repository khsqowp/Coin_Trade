"""Verify and reconcile r7 checkpoints, including interrupted runs and local attempts."""
import argparse
from collections import Counter
from contextlib import closing
from io import BytesIO
import json
from math import isfinite
from pathlib import Path
import sqlite3
import tarfile

import pyarrow.parquet as pq

from ba5_common import MAX_PART, SCOPE, atomic, data, digest, encode
from rm0_contract import FailureCode, TrialLedger, TrialRecord, TrialState
from z8_collect_merge import row_for
from z12_standalone_run import Deadline, part_paths, read, receipt
from z21_design import RUNS
from z21_measure import GROUPS, root
from z21_run import prepare

SCHEMA = """
CREATE TABLE IF NOT EXISTS cells(
  id TEXT PRIMARY KEY, run TEXT NOT NULL, ordinal INTEGER NOT NULL,
  status TEXT NOT NULL, part_sha TEXT, payload BLOB NOT NULL,
  UNIQUE(run,ordinal)
);
"""


def connect(path=None):
    db = sqlite3.connect(data(path or root() / "merged.sqlite3"))
    db.execute("PRAGMA temp_store=FILE")
    db.execute("PRAGMA cache_size=-32768")
    db.executescript(SCHEMA)
    return db


def upsert(db, run, row, sha, batch, part, cpu):
    item = row_for(row, batch, part)
    item["scope"] = f"z21:{run}:coin"
    if row["status"] != "missing":
        evidence = json.loads(item["metrics_json"])
        evidence["y3_cpu_seconds"] = cpu
        item["metrics_json"] = encode(evidence).decode()
    blob = encode(item)
    old = db.execute("SELECT id,status,part_sha,payload FROM cells WHERE run=? AND ordinal=?",
                     (run, row["ordinal"])).fetchone()
    expected = row["cell_id"], row["status"], sha, blob
    if old is not None:
        if old[0] != row["cell_id"]:
            raise ValueError("resumed ordinal changed cell identity")
        if old == expected or row["status"] == "missing":
            return "replayed"
        if old[1] != "missing":
            raise ValueError("conflicting outcome for existing cell")
        db.execute("UPDATE cells SET status=?,part_sha=?,payload=? WHERE id=?",
                   (row["status"], sha, blob, row["cell_id"]))
        return "upgraded"
    db.execute("INSERT INTO cells VALUES(?,?,?,?,?,?)",
               (row["cell_id"], run, row["ordinal"], row["status"], sha, blob))
    return "inserted"


def verified_rows(run, group, blob, saved):
    cpu, wall = saved["cpu_seconds"], saved["wall_seconds"]
    if not all(type(x) in (float, int) and isfinite(x) and x >= 0 for x in (cpu, wall)):
        raise ValueError("invalid receipt timing")
    if receipt(run, group, blob, cpu, wall) != saved:
        raise ValueError("receipt or part mismatch")
    return run.decode(blob, group)


def prepare_job(job):
    inventory = json.loads(read(job / "inventory.json", 32 * 1024**2))
    raw = read(job / "batch.json", 65536)
    if digest(raw) != inventory["input"]["batch.json"]["sha256"]:
        raise ValueError("job declaration SHA mismatch")
    batch = json.loads(raw)
    run, = prepare(job, batch, Deadline(600))
    pin = dict(batches=[run.batch], spec={k: v for k, v in batch.items()
               if k not in ("deadline_seconds", "shards")})
    return inventory, batch, run, pin


def seed(job, inventory):
    raw = read(job / "seed.tar", 8 * 1024**2)
    if digest(raw) != inventory["input"]["seed.tar"]["sha256"]:
        raise ValueError("seed archive SHA mismatch")
    with tarfile.open(fileobj=BytesIO(raw), mode="r:") as bundle:
        return {item.name: bundle.extractfile(item).read() for item in bundle if item.isfile()}


def stage(db, job, results, *, seed_only=False):
    job, results = map(data, (job, results))
    inventory, batch, run, pin = prepare_job(job)
    name = batch["run"]
    seeds = seed(job, inventory)
    if json.loads(seeds["z12_binding.json"]) != pin:
        raise ValueError("seed binding mismatch")
    if not seed_only and json.loads(read(results / "z12_binding.json", 65536)) != pin:
        raise ValueError("result binding mismatch")
    manifest = read_manifest(results, run) if not seed_only else None
    receipt_count = Counter()
    with db:
        counts = Counter()
        for group in range(GROUPS if seed_only else run.grid.groups):
            part, side = part_paths(results, run, group)
            if not seed_only and part.is_file():
                blob, saved = read(part, MAX_PART), json.loads(read(side, 8192))
                if manifest is not None and manifest["parts"].get(part.name) != saved:
                    raise ValueError("manifest and result part receipts disagree")
                rows = verified_rows(run, group, blob, saved)
                receipt_count["evaluated"] += len(rows)
                receipt_count["failed"] += len(saved["failed_ids"])
            elif part.name in seeds:
                saved = json.loads(seeds[side.name])
                rows = verified_rows(run, group, seeds[part.name], saved)
            else:
                saved = None
                rows = [dict(run.expected(i), status="missing", evidence=None, error=None)
                        for i in run.grid.ordinals(group)]
            sha = saved["sha256"] if saved else None
            cpu = saved["cpu_seconds"] / len(rows) if saved else 0.
            for row in rows:
                if manifest is not None and manifest["declared_cell_ids"][row["ordinal"]] != row["cell_id"]:
                    raise ValueError("manifest declared identity mismatch")
                counts[upsert(db, name, row, sha, run.batch, part.name, cpu)] += 1
        if manifest is not None and (receipt_count["evaluated"], receipt_count["failed"]) != (
                manifest["evaluated_cells"], manifest["failed_cells"]):
            raise ValueError("manifest evaluated/failed counts differ")
    return counts


def read_manifest(results, run):
    path = data(results / "manifest.json")
    if not path.exists():
        return None
    manifest = json.loads(read(path, 256 * 1024**2))
    if (manifest["scope"] != SCOPE or manifest["g_pass"] != 0
            or manifest["state"] not in {"complete", "deadline", "failed"}
            or len(manifest["declared_cell_ids"]) != run.grid.total
            or manifest["ledger"]["cells_counted_in_denominator"] != run.grid.total
            or manifest["ledger"]["cost_micros"] != 0
            or not set(manifest["parts"]) <= {run.part(g) for g in range(run.grid.groups)}):
        raise ValueError("invalid result manifest")
    if manifest["state"] == "complete" and manifest["evaluated_cells"] != run.grid.total:
        raise ValueError("complete manifest has missing cells")
    return manifest


def stage_first_attempt(db, name, path):
    """The first build failed under a different validation/code identity."""
    counts = Counter()
    with db:
        for group in range(GROUPS):
            label = f"z8_coin_{group:08d}"
            blob = read(path / (label + ".parquet"), MAX_PART)
            saved = json.loads(read(path / (label + ".receipt.json"), 8192))
            table = pq.read_table(BytesIO(blob), use_threads=False)
            rows = table.to_pylist()
            if (digest(blob) != saved["sha256"] or (len(rows), saved["cells"]) != (14, 14)
                    or table.schema.metadata[b"z8_batch"].decode() != saved["batch"]
                    or [row["cell_id"] for row in rows] != saved["cell_ids"]
                    or [row["cell_id"] for row in rows if row["status"] == "failed"] != saved["failed_ids"]
                    or any(row["market"] != "coin" or row["scope"] != SCOPE or not row["denominator"]
                           for row in rows)):
                raise ValueError("invalid initial attempt receipt")
            for row in rows:
                result = upsert(db, f"attempt1_{name}", row, saved["sha256"],
                                saved["batch"], label + ".parquet", saved["cpu_seconds"] / len(rows))
                counts[result] += 1
    return counts


def summary(db):
    ledger = TrialLedger()
    counters = Counter()
    query = ("SELECT id,run,status,COALESCE(json_extract(json_extract(CAST(payload AS TEXT),"
             "'$.metrics_json'),'$.y3_cpu_seconds'),0.0) FROM cells")
    for cid, run, status, cpu in db.execute(query):
        record = ledger.admit(cid)
        if status != "missing":
            state = TrialState.FAILED if status == "failed" else TrialState.SCREENED
            ledger.update(TrialRecord(record.cell_id, state,
                          (FailureCode.EXECUTION,) if state is TrialState.FAILED else (), cpu))
        counters[(run, status)] += 1
    return dict(ledger.summary(), rows={run+"."+status: n for (run,status), n in counters.items()})


def shared(db):
    from z17_merge import ChunkStore, append, chunks, ledger_snapshot

    store = ChunkStore()
    changes = Counter()
    with store.transaction():
        store.scan()
        rows = (json.loads(blob) for blob, in db.execute("SELECT payload FROM cells ORDER BY run,ordinal"))
        for batch in chunks(rows):
            append(store, batch, changes)
        snapshot = ledger_snapshot(store, {"enriched_by": "z21_merge", "changes": changes})
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r7a", type=Path)
    parser.add_argument("--r7b", type=Path)
    parser.add_argument("--shared", action="store_true")
    args = parser.parse_args()
    changes = {}
    with closing(connect()) as db:
        for name in RUNS:
            path = root() / f"attempt1_{name}"
            if path.is_dir():
                changes[f"attempt1_{name}"] = stage_first_attempt(db, name, path)
            results = getattr(args, name)
            changes[name] = stage(db, root()/f"job_{name}", results or root(),
                                  seed_only=results is None)
        report = dict(scope=SCOPE, g_pass=0, changes=changes, denominator=summary(db))
        if args.shared:
            report["shared"] = shared(db)
        elif all(set(counters) <= {"replayed"} for counters in changes.values()):
            previous = data(root() / "merge.json")
            if previous.is_file():
                shared_report = json.loads(read(previous, 32 * 1024**2)).get("shared")
                if shared_report is not None:
                    report["shared"] = shared_report
    atomic(root() / "merge.json", encode(report))
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
