"""Audit overlapping economic settings and keep one counted evaluation per arm."""
from collections import Counter
from contextlib import closing
from functools import lru_cache
from io import BytesIO
import json
import sqlite3

import pyarrow.parquet as pq

from ba5_common import MAX_PART, atomic, data, digest, encode
from z13_audit import pinned, year_adjustment
from z14_run import R2, relative
from z17_audit import read
from z17_design import economic
from z17_merge import ChunkStore, chunks, ledger_snapshot, pin_row, projection, sample_rows
from z18_analysis import coordinate, readonly_r3
from z18_merge import root as root_r4
from z19_merge import alias_row, connect, root, same_evidence


class ArchivedR2:
    def __init__(self, base):
        self.path = data(base / R2[0])
        self.manifest = pinned(self.path / "manifest.json", R2[1])

    @lru_cache(maxsize=16)
    def part(self, name):
        receipt = self.manifest["parts"][name]
        blob = read(self.path / name, MAX_PART)
        if digest(blob) != receipt["sha256"]:
            raise ValueError("r2 archived part SHA mismatch")
        rows = pq.read_table(BytesIO(blob), use_threads=False).to_pylist()
        if [r["cell_id"] for r in rows] != receipt["cell_ids"]:
            raise ValueError("r2 archived part IDs mismatch")
        return rows

    def row(self, ordinal, cid, market="coin"):
        group, slot = divmod(ordinal, 16)
        row = self.part(f"z8_{market}_{group:08d}.parquet")[slot]
        if (row["ordinal"], row["cell_id"], row["status"]) != (ordinal, cid, "ok"):
            raise ValueError("r2 historical identity mismatch")
        return row


def coord(raw):
    n, tick, top, combo = json.loads(raw)
    return economic((n, tick, top, tuple(combo)))


def arm_rows(db, round_id):
    query = ("SELECT coord,arm,id,scores,years FROM arms NOT INDEXED "
             "WHERE round=? AND market='coin'")
    for raw, arm, cid, scores, years in db.execute(query, (round_id,)):
        yield coord(raw), arm, cid, json.loads(scores), json.loads(years)


def find_aliases(db, old, legacy, r2_run, r2_rows):
    coords = [{coord(raw) for raw, in prior.execute(
        "SELECT coord FROM arms NOT INDEXED WHERE round=? AND market='coin' AND arm=0", (rid,))}
              for rid, prior in old]
    legacy_coords = {economic(coordinate(row)): row for row in r2_rows}
    prior_coords = set.union(set(legacy_coords), *coords)
    candidates = {(point, arm): (cid, scores, years)
                  for point, arm, cid, scores, years in arm_rows(db, "r5") if point in prior_coords}
    aliases = {}
    matches = Counter()
    divergent = Counter()

    def match(rid, point, arm, cid, scores, years):
        candidate = candidates.get((point, arm))
        if candidate is None:
            return
        if not same_evidence([scores, years], list(candidate[1:])):
            divergent[rid] += 1
            return
        matches[rid] += 1
        aliases.setdefault(candidate[0], cid)

    for rid, prior in old:
        for point, arm, cid, scores, years in arm_rows(prior, rid):
            match(rid, point, arm, cid, scores, years)
    adjust = year_adjustment(r2_run)
    for point in legacy_coords.keys() & prior_coords:
        if (point, 0) not in candidates:
            continue
        entry = legacy_coords[point]
        for arm, cid in enumerate(entry["ids"]):
            saved = legacy.row(entry["ordinal"] + arm, cid)
            metrics = json.loads(saved["evidence"])
            match("r2", point, arm, cid, relative(metrics, "coin"), adjust(metrics) if arm < 3 else {})
    return dict(mapping=aliases, parity=matches, differing=divergent,
                overlap_cells=len(candidates))



def alias_changes(store, rows, mapping, samples):
    pending = []
    for row in rows:
        key = row["key"]
        if not store.index[mapping[key]][5]:
            raise ValueError("historical source ID has no counted admission")
        current = store.index[key]
        alias = alias_row(row)
        if current[0] == pin_row(alias):
            continue
        pins = {pin_row(row)}
        if key in samples:
            pins.add(pin_row(samples[key]))
        if not current[5] or current[0] not in pins:
            raise ValueError("alias correction may only replace this lane's scored row")
        pending.append(alias)
    return pending


def commit_aliases(db, result):
    store = ChunkStore()
    samples = {r["key"]: r for r in sample_rows()}
    ids = result["mapping"]
    with store.transaction():
        store.scan()
        before = sum(bool(r[5]) for r in store.index.values())
        verified = {k: v for k, v in ids.items() if store.index.get(v, (None,) * 6)[5]}
        candidates = (json.loads(blob) for cid, blob in db.execute(
            "SELECT id,payload FROM cells NOT INDEXED") if cid in verified)
        written = 0
        for batch in chunks(candidates):
            changes = alias_changes(store, batch, verified, samples)
            if changes:
                written += store.append_chunk(changes)
                store.index.update({r["key"]: projection(r, pin_row(r)) for r in changes})
            if alias_changes(store, batch, verified, samples):
                raise ValueError("alias replay would write")
        audit = ledger_snapshot(store, {"enriched_by": "z19_overlap"})
        if audit["summary"]["cells_counted_in_denominator"] != before - written:
            raise ValueError("alias denominator mismatch")
    return dict(before=before, written=written, eligible=len(verified),
                missing_prior=len(ids)-len(verified), **audit)


def main():
    from z19_analysis import prepare_legacy

    base = root().parent / "z12_20261208"
    run = prepare_legacy(base)
    rows = json.loads(read(root().parent / "z14_20261208.json", 80 * 1024**2))["records"]["coin"]
    rd = data(root_r4() / "staging.sqlite3").as_uri() + "?mode=ro"
    with (closing(connect()) as db, closing(readonly_r3()) as r3,
          closing(sqlite3.connect(rd, uri=True)) as r4):
        result = find_aliases(db, (("r3", r3), ("r4", r4)), ArchivedR2(base), run, rows)
        atomic(root() / "z19_aliases.json", encode(result))
        print("economic overlap", result["overlap_cells"], result["parity"],
              result["differing"], "unique aliases", len(result["mapping"]), flush=True)
        audit = commit_aliases(db, result)
    atomic(root() / "z19_alias_merge.json", encode(audit))
    print(audit, flush=True)


if __name__ == "__main__":
    main()
