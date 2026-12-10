"""Verify completed r4 evidence and promote its existing TrialLedger IDs."""
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import resource
import sqlite3

from ba5_common import atomic, data, digest, encode
from rm0_contract import TrialState
from z17_audit import read, source, stage
from z17_merge import ChunkStore, append, chunks, ledger_snapshot, pin_row

EXPECTED = 823606


def root():
    return data(Path(os.environ["TRADING_DATA_DIR"]) / "cache/z18_20261210")


def connect():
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


def rows(db):
    return (json.loads(blob) for blob, in db.execute("SELECT payload FROM cells"))


def check_prior(store, db):
    counts = Counter()
    for row in rows(db):
        prior = store.index.get(row["key"])
        if (prior is None or prior[3:6] != (row["v2"], row["data_hash"], True)
                or row["status"] != "SCREENED"):
            raise ValueError("r4 evidence lacks a matching counted declaration")
        if prior[6] is TrialState.UNTESTED:
            counts["untested"] += 1
        elif prior[6] is TrialState.SCREENED and prior[0] == pin_row(row):
            counts["already_scored"] += 1
        else:
            raise ValueError("r4 conflicts with previously scored evidence")
    return counts


def merge(db):
    store = ChunkStore()
    with store.transaction():
        store.scan()
        before = sum(bool(r[5]) for r in store.index.values())
        prior = check_prior(store, db)
        if sum(prior.values()) != EXPECTED:
            raise ValueError("r4 staged row count mismatch")
        print("ledger before", before, prior, flush=True)
        changes, replay = Counter(), Counter()
        for batch in chunks(rows(db)):
            append(store, batch, changes)
            append(store, batch, replay)
        if changes["new"] or changes["upgraded"] != prior["untested"] or replay != {
                "replay_or_already_scored": EXPECTED}:
            raise ValueError("unexpected ledger reconciliation")
        verified = check_prior(store, db)
        if verified != {"already_scored": EXPECTED}:
            raise ValueError("promotion did not persist in the store index")
        result = ledger_snapshot(store, {"enriched_by": "z18_merge"})
        if result["summary"]["cells_counted_in_denominator"] != before:
            raise ValueError("r4 promotion changed the denominator")
    return dict(before=before, prior=prior, changes=changes, replay=replay, **result)


def main():
    path, _ = source("r4")
    expected = root().parent / "z12_20261208/aws_r4_final/res"
    if data(path) != data(expected):
        raise ValueError("r4 final source differs from authorized collection")
    raw = read(path / "manifest.json", 256 * 1024**2)
    manifest = json.loads(raw)
    if manifest["evaluated_cells"] != EXPECTED or len(manifest["parts"]) != 51476:
        raise ValueError("unexpected r4 final manifest")
    with closing(connect()) as db:
        if not stage(db, "r4"):
            raise ValueError("r4 final is unavailable")
        print("stage complete", digest(raw), flush=True)
        result = merge(db)
    result.update(manifest_sha256=digest(raw), parts=len(manifest["parts"]),
                  peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    atomic(data(root() / "z18_merge.json"), encode(result))
    print(result, flush=True)


if __name__ == "__main__":
    main()
