"""Verify r6 receipts and idempotently admit complete or deadline results."""
import argparse
from collections import Counter
from contextlib import closing
import json
from functools import lru_cache
from math import fsum, isclose
from pathlib import Path
import sqlite3

from ba5_common import SCOPE, atomic, data, digest, encode
from z13_audit import year_adjustment
from z17_audit import checked_group, evidence_margins, key, read
from z17_merge import ChunkStore, append, chunks, ledger_snapshot, pin_row, projection
from z8_collect_merge import row_for
from z20_design import root
from z20_run import Deadline, prepare


def inputs():
    job = data(root() / "job_r6")
    ready = json.loads(read(job / "JOB_READY.txt", 8192))
    payload = read(job / "batch.json", 16 * 1024**2)
    if digest(payload) != ready["hashes"]["batch.json"]:
        raise ValueError("r6 batch differs from ready job")
    if digest(Path(__file__).with_name("z20_prereg.md").read_bytes()) != ready["prereg_sha256"]:
        raise ValueError("r6 preregistration differs from ready job")
    return job, json.loads(payload)


def connect(manifest_sha, readonly=False):
    if len(manifest_sha) != 64 or any(c not in "abcdef0123456789" for c in manifest_sha):
        raise ValueError("invalid manifest SHA-256")
    path = data(root() / f"staging_{manifest_sha}.sqlite3")
    if readonly:
        return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db = sqlite3.connect(path)
    db.executescript("""
        PRAGMA temp_store=MEMORY;
        PRAGMA cache_size=-65536;
        CREATE TABLE IF NOT EXISTS parts(part PRIMARY KEY,sha);
        CREATE TABLE IF NOT EXISTS arms(coord,arm,id,scores,years,PRIMARY KEY(coord,arm));
        CREATE TABLE IF NOT EXISTS cells(id PRIMARY KEY,payload);
    """)
    return db


def validate(run, spec, manifest, binding, exit_code):
    names = {run.part(group) for group in range(run.grid.groups)}
    parts = manifest["parts"]
    ids = manifest["declared_cell_ids"]
    ledger = manifest["ledger"]
    count = sum(p["cells"] for p in parts.values())
    failed = sum(len(p["failed_ids"]) for p in parts.values())
    complete = manifest["state"] == "complete"
    if (binding != {"spec": {"grids": spec["grids"]}, "batches": [run.batch]}
            or manifest["scope"] != SCOPE or manifest["g_pass"] != 0
            or manifest["state"] not in ("complete", "deadline")
            or not parts.keys() <= names or len(ids) != run.grid.total or len(set(ids)) != len(ids)
            or (manifest["evaluated_cells"], manifest["failed_cells"]) != (count, failed)
            or (ledger["cells_counted_in_denominator"], ledger["cost_micros"]) != (len(ids), 0)
            or not isclose(fsum(p["cpu_seconds"] for p in parts.values()),
                           ledger["cpu_seconds"], rel_tol=1e-12)
            or (complete and (set(parts) != names or count != run.grid.total))
            or exit_code != (int(bool(failed)) if complete else 124)):
        raise ValueError("r6 manifest, binding or exit code is inconsistent")


def stage(db, path, run, manifest):
    completed = dict(db.execute("SELECT part,sha FROM parts"))
    run.expected = lru_cache(maxsize=16)(run.expected)
    adjust = year_adjustment(run)
    ids = manifest["declared_cell_ids"]
    for group in range(run.grid.groups):
        name = run.part(group)
        saved = manifest["parts"].get(name)
        pin = saved["sha256"] if saved else ""
        if name in completed:
            if completed[name] != pin:
                raise ValueError("staged checkpoint changed")
            continue
        rows = (checked_group(path, run, group, saved) if saved else [
            dict(run.expected(i), status="missing", evidence=None, error=None)
            for i in run.grid.ordinals(group)])
        for row in rows:
            if row["cell_id"] != ids[row["ordinal"]]:
                raise ValueError("r6 declared identity mismatch")
            item = dict(row_for(row, run.batch, name), scope="z20:r6:coin")
            if row["status"] == "ok":
                evidence = json.loads(row["evidence"])
                cell = json.loads(row["cell"])
                arm = run.grid.arms.index((cell["sample"], cell["cost"], cell["delay"]))
                scores = evidence_margins(evidence, "coin")
                years = adjust(evidence) if arm < 3 else {}
                db.execute("INSERT INTO arms VALUES (?,?,?,?,?)",
                           (encode(key(cell)), arm, row["cell_id"], encode(scores), encode(years)))
                evidence["y3_cpu_seconds"] = saved["cpu_seconds"] / saved["cells"]
                item["metrics_json"] = encode(evidence).decode()
            db.execute("INSERT INTO cells VALUES (?,?)", (row["cell_id"], encode(item)))
        db.execute("INSERT INTO parts VALUES (?,?)", (name, pin))
        if group % 256 == 255:
            db.commit()
    db.commit()
    for table, count in (("cells", len(ids)), ("parts", run.grid.groups),
                         ("arms", manifest["evaluated_cells"] - manifest["failed_cells"])):
        if db.execute(f"SELECT count(*) FROM {table}").fetchone() != (count,):
            raise ValueError("r6 staging is incomplete")


def reconcile(store, rows):
    """Reject conflicting evidence before writing the first new chunk."""
    from rm0_contract import TrialState

    for row in rows():
        prior = store.index.get(row["key"])
        if prior is None:
            continue
        fresh = projection(row, pin_row(row))
        if fresh[3:6] != prior[3:6] or prior[2] != "z20:r6:coin":
            raise ValueError("r6 ledger identity conflicts")
        if (fresh[0] != prior[0] and TrialState.UNTESTED not in (fresh[6], prior[6])):
            raise ValueError("r6 ledger score conflicts")
    changes = Counter()
    for group in chunks(rows()):
        append(store, group, changes)
    return Counter({k: changes[k] for k in ("new", "upgraded") if changes[k]})


def merge(db):
    def rows():
        return (json.loads(blob) for blob, in db.execute("SELECT payload FROM cells"))

    store = ChunkStore()
    with store.transaction():
        store.scan()
        before = sum(bool(r[5]) for r in store.index.values())
        changes = reconcile(store, rows)
        snapshot = ledger_snapshot(store, {"enriched_by": "z20_merge"})
        if snapshot["summary"]["cells_counted_in_denominator"] != before + changes["new"]:
            raise ValueError("r6 denominator mismatch")
    return dict(before=before, changes=changes, **snapshot)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    path = data(args.results)
    raw = read(path / "manifest.json", 256 * 1024**2)
    pin = digest(raw)
    if pin != args.manifest_sha256:
        raise ValueError("returned r6 manifest SHA-256 differs")
    manifest = json.loads(raw)
    job, spec = inputs()
    run, = prepare(job, spec, Deadline(1800))
    binding = json.loads(read(path / "z12_binding.json", 1024**2))
    status = json.loads(read(path / "status.json", 8192))
    validate(run, spec, manifest, binding, status["exit_code"])
    with closing(connect(pin)) as db:
        stage(db, path, run, manifest)
        result = merge(db)
    result.update(manifest_sha256=pin, state=manifest["state"],
                  evaluated=manifest["evaluated_cells"], failed=manifest["failed_cells"],
                  declared=run.grid.total, g_pass=0)
    atomic(root() / f"z20_merge_{pin}.json", encode(result))
    print(result, flush=True)


if __name__ == "__main__":
    main()
