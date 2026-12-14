"""Bounded shared TrialLedger reconciliation with the Z17 on-disk snapshot format."""
from collections import Counter
from contextlib import contextmanager
import fcntl
from hashlib import file_digest, sha256
from itertools import chain
import json
from math import isfinite
import os
from struct import Struct

import pyarrow.parquet as pq

from ba5_common import SCOPE, atomic, data, encode
from rm0_contract import TrialState, _require_hash
from y2_store import IntegrityError
from z2_backfill_y3 import LEDGER_SIDECAR_NAME, LEDGER_SNAPSHOT_NAME
from z17_merge import ChunkStore, projection

COLUMNS = ("key", "seq", "digest", "scope", "v2", "data_hash", "denominator",
           "status", "market", "failure_code", "metrics_json")


PACKED = Struct("<32sQId")


def key_bytes(key):
    if len(key) == 64:
        try:
            raw = bytes.fromhex(key)
        except ValueError:
            return key
        if raw.hex() == key:
            return raw
    return key


class CompactIndex:
    """Retain full SHA-256 values and intern repeated projection metadata."""

    def __init__(self):
        self.records = {}
        self.metadata_ids = {}
        self.metadata = []

    def set(self, key, record):
        pin, seq, scope, v2, data_hash, counted, state, market, codes, cpu = record
        raw = key_bytes(key)
        v2_is_key = v2 == key
        metadata = (scope, data_hash, counted, state, market, codes, v2_is_key)
        meta_id = self.metadata_ids.get(metadata)
        if meta_id is None:
            meta_id = len(self.metadata)
            self.metadata_ids[metadata] = meta_id
            self.metadata.append(metadata)
        blob = PACKED.pack(bytes.fromhex(pin), seq, meta_id, cpu)
        if not v2_is_key:
            blob += encode(v2)
        self.records[raw] = blob

    def unpack(self, key, blob):
        pin, seq, meta_id, cpu = PACKED.unpack_from(blob)
        scope, data_hash, counted, state, market, codes, same = self.metadata[meta_id]
        v2 = key if same else json.loads(blob[PACKED.size:])
        return pin.hex(), seq, scope, v2, data_hash, counted, state, market, codes, cpu

    def get(self, key):
        blob = self.records.get(key_bytes(key))
        return self.unpack(key, blob) if blob is not None else None

    def __contains__(self, key):
        return key_bytes(key) in self.records

    def __getitem__(self, key):
        record = self.get(key)
        if record is None:
            raise KeyError(key)
        return record

    def update(self, records):
        for key, record in records.items():
            self.set(key, record)

    def admit_latest(self, row):
        key = row["key"]
        previous = self.records.get(key_bytes(key))
        if previous is None or row["seq"] > PACKED.unpack_from(previous)[1]:
            self.set(key, projection(row, row["digest"], row["seq"]))

    def items(self, *, sorted_keys=False):
        keys = self.records
        if sorted_keys:
            # Only canonical keys can be admitted. Noncanonical, uncounted rows
            # still participate in replay and remain in the lookup index.
            keys = chain(sorted(key for key in self.records if isinstance(key, bytes)),
                         (key for key in self.records if isinstance(key, str)))
        for raw in keys:
            key = raw.hex() if isinstance(raw, bytes) else raw
            yield key, self.unpack(key, self.records[raw])


class Store(ChunkStore):
    @classmethod
    def reader(cls, root):
        # The writer constructor creates directories. A reader opens only existing files.
        store = cls.__new__(cls)
        store.root = data(root)
        store.lock_path = data(store.root / ".lock")
        return store

    @contextmanager
    def reading(self):
        with self.lock_path.open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            yield

    def scan(self):
        self.index = CompactIndex()
        self.scan_parts(self._manifest()["parts"]["cells"])

    def scan_parts(self, entries):
        for entry in entries:
            path = data(self.root / entry["file"])
            with path.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                    raise IntegrityError("existing knowledge part SHA mismatch")
            with pq.ParquetFile(path) as parquet:
                if parquet.metadata.num_rows != entry["rows"]:
                    raise IntegrityError("existing knowledge part count mismatch")
                for batch in parquet.iter_batches(columns=COLUMNS, batch_size=4096, use_threads=False):
                    for row in batch.to_pylist():
                        self.index.admit_latest(row)


def admitted(store, *, sorted_keys=False):
    for cid, record in store.index.items(sorted_keys=sorted_keys):
        if record[5]:
            yield cid, record


def snapshot_header(store, audit, *, sorted_totals=False):
    counts = Counter()

    def seconds():
        for cid, record in admitted(store, sorted_keys=sorted_totals):
            _require_hash(cid)
            _, _, _, _, _, _, state, market, _, cpu = record
            if not isfinite(cpu):
                raise ValueError("invalid cumulative resource usage")
            counts[f"{market}:{state.value}"] += 1
            yield cpu

    if sorted_totals:
        cpu = 0.0
        for value in seconds():
            cpu += value
    else:
        cpu = sum(seconds())
    summary = dict(cells_counted_in_denominator=counts.total(), cpu_seconds=cpu, cost_micros=0)
    return dict(schema="z2_trial_ledger_snapshot/v1", research_status=SCOPE,
                confirmed_count=0, summary=summary, by_market_status=counts, audit=audit)


def stream_snapshot(store, header, write, *, sorted_totals=False):
    write(encode(header)[:-1] + b',"records":[')
    separator = b""
    for cid, record in admitted(store, sorted_keys=True):
        _, _, _, _, _, _, state, _, codes, cpu = record
        if not sorted_totals and state is TrialState.UNTESTED and cpu == 0.0:
            cpu = 0.0
        write(separator + encode(dict(cell_id=cid, state=state.value,
                                     failure_codes=[code.value for code in codes],
                                     cpu_seconds=cpu, cost_micros=0)))
        separator = b","
    write(b"]}\n")


def publish_snapshot(store, audit, *, sorted_totals=False):
    header = snapshot_header(store, audit, sorted_totals=sorted_totals)
    target = data(store.root / LEDGER_SNAPSHOT_NAME)
    pending = data(target.with_name(f".{target.name}.{os.getpid()}.tmp"))
    with pending.open("xb") as stream:
        stream_snapshot(store, header, stream.write, sorted_totals=sorted_totals)
        stream.flush()
        os.fsync(stream.fileno())
    with pending.open("rb") as stream:
        sha = file_digest(stream, "sha256").hexdigest()
    pending.replace(target)
    atomic(data(store.root / LEDGER_SIDECAR_NAME), (sha + "\n").encode())
    return dict(sha256=sha, summary=header["summary"], by_market_status=header["by_market_status"])


def verify_snapshot(root, *, last_part=None):
    store = Store.reader(root)
    with store.reading():
        entries = store._manifest()["parts"]["cells"]
        boundary = len(entries) if last_part is None else next(
            i + 1 for i, entry in enumerate(entries) if entry["file"] == last_part
        )
        store.index = CompactIndex()
        store.scan_parts(entries[:boundary])
        with data(store.root / LEDGER_SNAPSHOT_NAME).open("rb") as stream:
            prefix, marker, _ = stream.read(65536).partition(b',"records":[')
            if not marker:
                raise IntegrityError("snapshot header is missing or exceeds its read bound")
            expected = json.loads(prefix + b"}")
            stream.seek(0)
            original = file_digest(stream, "sha256").hexdigest()
        pin = data(store.root / LEDGER_SIDECAR_NAME).read_text().strip()
        header = snapshot_header(store, expected["audit"])
        if header != expected:
            raise IntegrityError(f"snapshot header differs: rebuilt={header!r}, saved={expected!r}")
        rebuilt = sha256()
        stream_snapshot(store, header, rebuilt.update)
        if not pin == original == rebuilt.hexdigest():
            raise IntegrityError("snapshot SHA mismatch between original, sidecar and rebuild")
        live = None
        if boundary != len(entries):
            store.scan_parts(entries[boundary:])
            live = snapshot_header(store, {})
    return dict(sha256=pin, **header, current_manifest=live)
