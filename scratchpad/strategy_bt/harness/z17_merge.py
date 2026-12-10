"""Reconcile r3 and r4 declaration IDs with the shared TrialLedger in bounded chunks."""
from collections import Counter
from hashlib import file_digest
from itertools import islice
import json
import os
import resource

import pyarrow.parquet as pq

from ba5_common import SCOPE, atomic, data, encode
from rm0_contract import TrialLedger, TrialRecord, TrialState
from y2_store import IntegrityError, TABLES, row_digest
from z2_backfill_y3 import (_rm0_failure_codes, _row_cpu_seconds,
                            LEDGER_SIDECAR_NAME, LEDGER_SNAPSHOT_NAME)
from z8_collect_merge import row_for
from z13_audit import MergeStore
from z16_run import prepare
from z17_audit import connect, read, root, source, spec, Deadline

CHUNK = 4096


class ChunkStore(MergeStore):
    def append_chunk(self, rows):
        self.wanted = {row["key"] for row in rows}
        return self.append("cells", rows)

    def latest(self, table, manifest=None):
        if table != "cells":
            raise ValueError("Z17 only writes cell records")
        return {key: {"digest": self.index[key][0]} for key in self.wanted
                if key in self.index}

    def scan(self):
        index = {}
        for entry in self._manifest()["parts"]["cells"]:
            path = data(self.root / entry["file"])
            with path.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                    raise IntegrityError("existing knowledge part SHA mismatch")
            parquet = pq.ParquetFile(path)
            if parquet.metadata.num_rows != entry["rows"]:
                raise IntegrityError("existing knowledge part count mismatch")
            for batch in parquet.iter_batches(batch_size=256, use_threads=False):
                for row in batch.to_pylist():
                    if row["key"] not in index or index[row["key"]][1] < row["seq"]:
                        index[row["key"]] = projection(row, row["digest"], row["seq"])
        self.index = index


def projection(row, pin, sequence=0):
    if not row["denominator"]:
        return (pin, sequence, row["scope"], row["v2"], row["data_hash"], False,
                TrialState.UNTESTED, row["market"], (), 0.0)
    status = row["status"]
    if status == "STALE":
        status = "FAILED" if row["failure_code"] else "SCREENED"
    state = TrialState(status)
    if state is TrialState.CONFIRMED:
        raise ValueError("confirmed record forbidden")
    return (pin, sequence, row["scope"], row["v2"], row["data_hash"], row["denominator"],
            state, row["market"], _rm0_failure_codes(row, state), _row_cpu_seconds(row))


def pin_row(row):
    return row_digest({key: row.get(key) for key, _ in TABLES["cells"]})


def append(store, rows, counts):
    write = []
    pending = {}
    for row in rows:
        key = row["key"]
        known = store.index.get(key)
        new = projection(row, pin_row(row))
        if known:
            if new[3:6] != known[3:6]:
                raise ValueError("existing cell identity or denominator mismatch")
            if known[0] == new[0] or new[6] is TrialState.UNTESTED:
                counts["replay_or_already_scored"] += 1
                continue
            if known[6] is not TrialState.UNTESTED:
                raise ValueError("existing scored cell has divergent evidence")
            counts["upgraded"] += 1
        else:
            counts["new"] += 1
        write.append(row)
        pending[key] = new
    if write:
        if store.append_chunk(write) != len(write):
            raise ValueError("unexpected shared store write count")
        store.index.update(pending)


def r4_declarations():
    path, inputs = source("r4")
    batch = spec("r4")
    runs = prepare(inputs, batch, Deadline(2400))
    manifest = None
    if (path / "manifest.json").is_file():
        manifest = json.loads(read(path / "manifest.json", 256 * 1024**2))
        binding = json.loads(read(path / "z12_binding.json", 65536))
        if binding != dict(batches=[run.batch for run in runs], spec={"grids": batch["grids"]}):
            raise ValueError("r4 declaration binding mismatch")
    ids = manifest["declared_cell_ids"] if manifest else ()
    if ids and len(ids) != sum(r.grid.total for r in runs):
        raise ValueError("r4 declaration count mismatch")
    i = 0
    for run in runs:
        for ordinal in range(run.grid.total):
            row = run.expected(ordinal)
            if ids and ids[i] != row["cell_id"]:
                raise ValueError("r4 declaration identity mismatch")
            i += 1
            row.update(status="missing", evidence=None, error=None)
            item = row_for(row, run.batch, run.part(ordinal // run.grid.group_size))
            yield dict(item, scope=f"z17:r4:{run.grid.market}")


def sample_rows():
    from z17_audit import checked_group
    from z17_run import prepare as prepare_r5

    path = data(root() / "sample")
    if not (path / "manifest.json").is_file():
        return
    batch = json.loads(read(root() / "z17_sample_batch.json", 1024**2))
    manifest = json.loads(read(path / "manifest.json", 1024**2))
    for run in prepare_r5(source("r3")[1], batch, Deadline(600)):
        for group in range(run.grid.groups):
            name = run.part(group)
            receipt = manifest["parts"][name]
            for row in checked_group(path, run, group, receipt):
                item = row_for(row, run.batch, name)
                metrics = json.loads(item["metrics_json"])
                metrics["y3_cpu_seconds"] = receipt["cpu_seconds"] / receipt["cells"]
                yield dict(item, scope=f"z17:r5_sample:{run.grid.market}",
                           metrics_json=encode(metrics).decode())


def chunks(rows):
    while batch := list(islice(rows, CHUNK)):
        yield batch


def ledger_snapshot(store, audit):
    ledger = TrialLedger()
    by_market = Counter()
    for key, row in store.index.items():
        _, _, _, _, _, denominator, state, market, codes, cpu = row
        if denominator:
            ledger.admit(key)
            ledger.update(TrialRecord(key, state, codes, cpu))
            by_market[f"{market}:{state.value}"] += 1
    target = data(store.root / LEDGER_SNAPSHOT_NAME)
    tmp = data(target.with_name(f".{target.name}.{os.getpid()}.tmp"))
    summary = ledger.summary()
    header = dict(schema="z2_trial_ledger_snapshot/v1", research_status=SCOPE,
                  confirmed_count=0, summary=summary, by_market_status=by_market, audit=audit)
    with tmp.open("wb") as stream:
        stream.write(encode(header)[:-1] + b',"records":[')
        for i, key in enumerate(sorted(ledger._records)):
            row = ledger._records[key]
            if i:
                stream.write(b",")
            stream.write(encode(dict(cell_id=key, state=row.state.value,
                                     failure_codes=[c.value for c in row.failure_codes],
                                     cpu_seconds=row.cpu_seconds, cost_micros=row.cost_micros)))
        stream.write(b"]}\n")
        stream.flush()
        os.fsync(stream.fileno())
    with tmp.open("rb") as stream:
        sha = file_digest(stream, "sha256").hexdigest()
    os.replace(tmp, target)
    atomic(data(store.root / LEDGER_SIDECAR_NAME), (sha + "\n").encode())
    return dict(sha256=sha, summary=summary, by_market_status=by_market)


def main():
    store = ChunkStore()
    groups = {}
    with connect() as db, store.transaction():
        store.scan()
        for round_id in ("r3", "r4", "r5_sample"):
            count = db.execute("SELECT count(*) FROM cells WHERE round=?", (round_id,)).fetchone()[0]
            if round_id == "r3" and count != 358680:
                raise ValueError("r3 staging is incomplete")
            if round_id == "r4" and not count:
                items = r4_declarations()
            elif round_id == "r5_sample":
                items = sample_rows()
            else:
                items = (json.loads(blob) for blob, in
                         db.execute("SELECT payload FROM cells NOT INDEXED WHERE round=?", (round_id,)))
            totals = Counter()
            replay = Counter()
            for batch in chunks(items):
                append(store, batch, totals)
                append(store, batch, replay)
            groups[round_id] = totals
            groups[round_id]["verified_replay"] = replay["replay_or_already_scored"]
            if replay["new"] or replay["upgraded"]:
                raise ValueError("merge replay attempted a write")
            print(round_id, totals, flush=True)
        result = ledger_snapshot(store, {"enriched_by": "z17_merge"})
    atomic(data(root() / "z17_merge.json"), encode(dict(groups=groups, peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, **result)))
    print(result, flush=True)


if __name__ == "__main__":
    main()
