"""Verify and reconcile r5 TRAIN receipts, preserving scored sample IDs."""
from collections import Counter
from contextlib import closing
import json
from math import fsum, isclose
from pathlib import Path
import resource
import sqlite3

from ba5_common import SCOPE, atomic, data, digest, encode
from rm0_contract import TrialState
from z13_audit import TOL
from z17_audit import Deadline, read, root as z17_root, stage_market
from z17_merge import ChunkStore, append, chunks, ledger_snapshot, pin_row, sample_rows
from z17_run import prepare

EXPECTED = 446985
PARTS = 27937
MANIFEST_SHA = "86586f3102e86106f539247a7f307ada31ebb5f2418a159f834687b0a1439876"
BATCH_SHA = "d2b99658e2d81ab47c280e1002381e596db7004026aa7471921e555ce0ccf4a0"
PREREG_SHA = "55de9bb0392f02a1ce0f98e700e97414432ce05e58f2b19ae9e0b5167dc2eda2"


def root():
    return data(z17_root().parent / "z19_20261210")


def source():
    return data(root().parent / "z12_20261208/aws_r5/res")


def inputs():
    job = data(z17_root() / "job_r5")
    raw = read(job / "batch.json", 16 * 1024**2)
    if digest(raw) != BATCH_SHA:
        raise ValueError("r5 batch SHA mismatch")
    return job, json.loads(raw)


def connect():
    root().mkdir(exist_ok=True)
    db = sqlite3.connect(data(root() / "staging.sqlite3"))
    db.executescript("""
        PRAGMA temp_store=FILE;
        PRAGMA cache_size=-65536;
        CREATE TABLE IF NOT EXISTS parts(round,market,part,sha,PRIMARY KEY(round,market,part));
        CREATE TABLE IF NOT EXISTS arms(round,market,coord,arm,id,scores,years,
                                      PRIMARY KEY(round,market,coord,arm));
        CREATE TABLE IF NOT EXISTS cells(id PRIMARY KEY,round,payload);
    """)
    return db


def stage(db):
    if digest(Path(__file__).with_name("z19_prereg.md").read_bytes()) != PREREG_SHA:
        raise ValueError("Z19 preregistration changed")
    path = source()
    raw = read(path / "manifest.json", 256 * 1024**2)
    if digest(raw) != MANIFEST_SHA:
        raise ValueError("r5 result SHA mismatch")
    manifest = json.loads(raw)
    job, spec = inputs()
    run, = prepare(job, spec, Deadline(600))
    binding = dict(spec={"grids": spec["grids"]}, batches=[run.batch])
    if (json.loads(read(path / "status.json", 8192)) != {"exit_code": 0}
            or json.loads(read(path / "z12_binding.json", 16 * 1024**2)) != binding):
        raise ValueError("r5 exit code or binding mismatch")
    names = {run.part(group) for group in range(run.grid.groups)}
    ids = manifest["declared_cell_ids"]
    ledger = manifest["ledger"]
    if ((run.grid.market, run.grid.total, len(names)) != ("coin", EXPECTED, PARTS)
            or set(manifest["parts"]) != names or len(ids) != EXPECTED or len(set(ids)) != EXPECTED
            or (manifest["scope"], manifest["state"], manifest["g_pass"]) != (SCOPE, "complete", 0)
            or (manifest["evaluated_cells"], manifest["failed_cells"]) != (EXPECTED, 0)
            or (ledger["cells_counted_in_denominator"], ledger["cost_micros"]) != (EXPECTED, 0)
            or not isclose(fsum(p["cpu_seconds"] for p in manifest["parts"].values()),
                           ledger["cpu_seconds"], rel_tol=1e-12)):
        raise ValueError("inconsistent r5 manifest")
    stage_market(db, "r5", run, path, manifest, ids, 0)
    for table, count in (("parts", PARTS), ("arms", EXPECTED), ("cells", EXPECTED)):
        if db.execute(f"SELECT count(*) FROM {table}").fetchone() != (count,):
            raise ValueError("incomplete r5 staging")


def rows(db):
    return (json.loads(blob) for blob, in db.execute("SELECT payload FROM cells"))


def evidence(row):
    metrics = json.loads(row["metrics_json"])
    metrics.pop("y3_cpu_seconds", None)
    return metrics


def score_evidence(row):
    metrics = evidence(row)
    # Five sample cells had a different diagnostic episode count in AWS.
    # This count is diagnostic and is absent from all selection gates.
    metrics.get("metrics", {}).pop("closed_episodes", None)
    return metrics


def same_evidence(left, right):
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(same_evidence(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(same_evidence(a, b) for a, b in zip(left, right))
    if isinstance(left, float):
        return isclose(left, right, rel_tol=TOL, abs_tol=TOL)
    return left == right


def alias_row(row):
    return dict(row, denominator=False, identity_kind="v2_alias", scope="z19:r5_alias:coin")


def disposition(row, prior, sample):
    if row["status"] != "SCREENED" or not row["denominator"]:
        raise ValueError("expected counted evaluation")
    if prior is None:
        return "new"
    if not prior[5] and prior[0] == pin_row(alias_row(row)):
        return "alias"
    if prior[3:6] != (row["v2"], row["data_hash"], True):
        raise ValueError("r5 identity mismatch")
    if prior[6] is TrialState.UNTESTED:
        return "upgraded"
    if prior[6] is TrialState.SCREENED:
        if prior[0] == pin_row(row):
            return "replay"
        if sample and prior[0] == pin_row(sample) and same_evidence(score_evidence(row), score_evidence(sample)):
            return "sample"
    raise ValueError(f"r5 evidence conflicts with shared store for {row['key']}")


def merge(db):
    samples = {row["key"]: row for row in sample_rows()}
    overlap = sum(db.execute("SELECT 1 FROM cells WHERE id=?", (cid,)).fetchone() is not None
                  for cid in samples)
    episode_differences = 0
    for cid, sample in samples.items():
        found = db.execute("SELECT payload FROM cells WHERE id=?", (cid,)).fetchone()
        if found and evidence(json.loads(found[0]))["metrics"]["closed_episodes"] != (
                evidence(sample)["metrics"]["closed_episodes"]):
            episode_differences += 1
    store = ChunkStore()
    with store.transaction():
        store.scan()
        before = sum(bool(r[5]) for r in store.index.values())
        def check(row):
            return disposition(row, store.index.get(row["key"]), samples.get(row["key"]))

        prior = Counter(map(check, rows(db)))
        if prior["sample"] + sum(
                store.index[cid][2] == "z19:r5_alias:coin" for cid in samples
                if cid in store.index) != overlap or sum(prior.values()) != EXPECTED:
            raise ValueError("r5/sample overlap differs from verified Z17 sample")
        print("ledger before", before, prior, flush=True)
        changes = Counter()
        for batch in chunks(row for row in rows(db) if check(row) in ("new", "upgraded")):
            append(store, batch, changes)
        after = Counter(map(check, rows(db)))
        if changes["new"] != prior["new"] or changes["upgraded"] != prior["upgraded"] or after != Counter({
                "sample": prior["sample"], "alias": prior["alias"],
                "replay": EXPECTED - prior["sample"] - prior["alias"]}):
            raise ValueError("unexpected merge or replay counts")
        origin = "z19_overlap" if prior["alias"] else "z19_merge"
        result = ledger_snapshot(store, {"enriched_by": origin})
        if result["summary"]["cells_counted_in_denominator"] != before + changes["new"]:
            raise ValueError("r5 denominator mismatch")
    return dict(before=before, sample_size=len(samples), sample_episode_differences=episode_differences,
                prior=prior, changes=changes, replay=after, **result)


def main():
    with closing(connect()) as db:
        stage(db)
        print("stage complete", MANIFEST_SHA, flush=True)
        result = merge(db)
    result.update(manifest_sha256=MANIFEST_SHA, parts=PARTS,
                  peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    name = "z19_replay.json" if result["prior"]["alias"] else "z19_merge.json"
    atomic(root() / name, encode(result))
    print(result, flush=True)


if __name__ == "__main__":
    main()
