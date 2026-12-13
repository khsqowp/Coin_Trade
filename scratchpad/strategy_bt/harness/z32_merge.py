"""Verify and reconcile r19 checkpoints, including interrupted runs and seeded local prefixes."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import file_digest
from io import BytesIO
import json
from math import isfinite
import os
from pathlib import Path
import sqlite3
import tarfile


from ba5_common import MAX_PART, SCOPE, atomic, data, digest, encode
from z8_collect_merge import row_for
from z12_standalone_run import Deadline, part_paths, read, receipt
from z32_run import prepare
from z32_evidence import root

RUNS = ("r19",)
SCHEMA = """
CREATE TABLE IF NOT EXISTS cells(
  id TEXT PRIMARY KEY, run TEXT NOT NULL, ordinal INTEGER NOT NULL,
  status TEXT NOT NULL, part_sha TEXT, payload BLOB NOT NULL,
  UNIQUE(run,ordinal)
);
"""


def connect(path=None):
    db = sqlite3.connect(data(path or root() / "z32_merged.sqlite3"))
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA cache_size=-16384")
    db.executescript(SCHEMA)
    return db


def upsert(db, run, row, sha, batch, part, cpu):
    item = row_for(row, batch, part)
    item["scope"] = f"z32:{run}:coin"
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
    raw = read(job / "batch.json", 16 * 1024**2)
    if digest(raw) != inventory["input"]["batch.json"]["sha256"]:
        raise ValueError("job declaration SHA mismatch")
    batch = json.loads(raw)
    run, = prepare(job, batch, Deadline(600))
    pin = dict(batches=[run.batch], spec={k: v for k, v in batch.items()
               if k not in ("deadline_seconds", "shards")})
    return inventory, batch, run, pin


def seed(job, inventory):
    raw = read(job / "seed.tar", 24 * 1024**2)
    pin = inventory["input"]["seed.tar"]
    if len(raw) != pin["bytes"] or digest(raw) != pin["sha256"]:
        raise ValueError("seed archive SHA or size mismatch")
    files = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r:") as bundle:
        for item in bundle:
            if not item.isfile() or Path(item.name).name != item.name or item.name in files:
                raise ValueError("invalid or repeated seed member")
            files[item.name] = bundle.extractfile(item).read()
    return files


def stage(db, job, results, *, seed_only=False):
    job, results = map(data, (job, results))
    inventory, batch, run, pin = prepare_job(job)
    name = batch["run"]
    seeds = seed(job, inventory)
    if json.loads(seeds["z12_binding.json"]) != pin:
        raise ValueError("seed binding mismatch")
    if not seed_only and json.loads(read(results / "z12_binding.json", 16 * 1024**2)) != pin:
        raise ValueError("result binding mismatch")
    manifest = read_manifest(results, run) if not seed_only else None
    receipt_count = Counter()
    with db:
        counts = Counter()
        for group in range(run.grid.groups):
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
            elif seed_only:
                continue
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


def summary(db):
    counters = Counter()
    cpu_seconds = 0.0
    query = ("SELECT run,status,COALESCE(json_extract(json_extract(CAST(payload AS TEXT),"
             "'$.metrics_json'),'$.y3_cpu_seconds'),0.0) FROM cells")
    for run, status, cpu in db.execute(query):
        counters[run + "." + status] += 1
        if status != "missing":
            cpu_seconds += float(cpu)
    return dict(cells_counted_in_denominator=counters.total(), cpu_seconds=cpu_seconds,
                cost_micros=0, rows=dict(counters))


def shared_snapshot(store, audit):
    from z2_backfill_y3 import LEDGER_SIDECAR_NAME, LEDGER_SNAPSHOT_NAME

    counters, cpu = Counter(), 0.0
    for _, record in store.index.items():
        _, _, _, _, _, denominator, state, market, _, seconds = record
        if denominator:
            counters[f"{market}:{state.value}"] += 1
            cpu += seconds
    totals = dict(cells_counted_in_denominator=counters.total(), cpu_seconds=cpu, cost_micros=0)
    header = dict(schema="z2_trial_ledger_snapshot/v1", research_status=SCOPE, confirmed_count=0,
                  summary=totals, by_market_status=counters, audit=audit)
    target = data(store.root / LEDGER_SNAPSHOT_NAME)
    pending = data(target.with_name(f".{target.name}.z32.pending"))
    with pending.open("wb") as stream:
        stream.write(encode(header)[:-1] + b',"records":[')
        separator = b""
        for cid, record in store.index.items():
            _, _, _, _, _, denominator, state, _, codes, seconds = record
            if denominator:
                stream.write(separator + encode(dict(cell_id=cid, state=state.value,
                             failure_codes=[code.value for code in codes],
                             cpu_seconds=seconds, cost_micros=0)))
                separator = b","
        stream.write(b"]}\n")
        stream.flush()
        os.fsync(stream.fileno())
    with pending.open("rb") as stream:
        sha = file_digest(stream, "sha256").hexdigest()
    pending.replace(target)
    atomic(store.root / LEDGER_SIDECAR_NAME, (sha + "\n").encode())
    return dict(sha256=sha, summary=totals, by_market_status=counters)


def shared(db):
    from z17_merge import append, chunks
    from z32_shared import Store

    store = Store()
    changes = Counter()
    with store.transaction(), closing(sqlite3.connect(data(root() / "z32_shared_index.sqlite3"))) as disk:
        disk.execute("PRAGMA temp_store=MEMORY")
        disk.execute("PRAGMA cache_size=-16384")
        store.scan_to(disk)
        rows = (json.loads(blob) for blob, in db.execute("SELECT payload FROM cells ORDER BY run,ordinal"))
        for batch in chunks(rows):
            append(store, batch, changes)
        snapshot = shared_snapshot(store, {"enriched_by": "z32_merge", "changes": changes})
        disk.commit()
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r19", type=Path)
    parser.add_argument("--shared", action="store_true")
    args = parser.parse_args()
    if args.r19 is not None:
        args.r19 = data(args.r19)
    changes = {}
    with closing(connect()) as db:
        for name in RUNS:
            results = getattr(args, name)
            changes[name] = stage(db, root()/f"job_{name}", results or root(),
                                  seed_only=results is None)
        report = dict(scope=SCOPE, g_pass=0, changes=changes, denominator=summary(db))
        if args.shared:
            report["shared"] = shared(db)
    atomic(root() / "z32_merge.json", encode(report))
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
