"""Y2 knowledge store: append-only Parquet parts, a hashed manifest, and a small query API.

Each table is a list of immutable part files named in manifest.json. manifest.json is
checked against MANIFEST.sha256 on every read, and every part is checked against its
recorded SHA-256. Writes take an exclusive lock; files are published with os.replace.
shortcut: single host, single writer, no crash repair; a crash between writing the
manifest and its sidecar makes the store refuse to open until the sidecar is rewritten;
upgrade to a journaled commit if several writers appear.
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import json
import os
from hashlib import sha256
from pathlib import Path
import sys

import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))
from research_paths import require_trading_data_dir, require_within_trading_data  # noqa: E402

SCHEMA = "ky/v1"
S, F, B = pa.string(), pa.float64(), pa.bool_()
TABLES = {
    "cells": [
        ("key", S), ("v2", S), ("versions_json", S), ("module_versions_json", S),
        ("data_hash", S), ("cell_json", S), ("scenario_json", S), ("scope", S), ("market", S),
        ("status", S), ("failure_code", S), ("excess", F), ("excess_json", S),
        ("metrics_json", S), ("regime_json", S), ("benchmarks_json", S),
        ("research_status", S), ("validation_status", S), ("denominator", B),
        ("space_member", B), ("coord", S), ("identity_kind", S), ("source", S),
        ("source_ref", S), ("stale_reason", S)],
    "experiments": [
        ("key", S), ("kind", S), ("scope", S), ("status", S), ("failure_code", S),
        ("verdict", S), ("research_status", S), ("registry_ids_json", S),
        ("cell_keys_json", S), ("denominator", B), ("payload_json", S), ("source", S),
        ("source_ref", S)],
    "modules": [
        ("key", S), ("name", S), ("version", S), ("slot", S), ("market", S), ("status", S),
        ("evidence_json", S), ("regime_validity", S), ("source", S)],
    "queue": [
        ("key", S), ("lane", S), ("members_json", S), ("addition_json", S), ("priority", F),
        ("state", S), ("source", S)],
}
META = (("seq", pa.int64()), ("digest", S))


class IntegrityError(RuntimeError):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def file_sha(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def row_digest(row):
    payload = {k: v for k, v in row.items() if k not in ("seq", "digest")}
    return sha256(canonical(payload).encode()).hexdigest()


def schema_for(table):
    return pa.schema(list(TABLES[table]) + list(META))


def _match(row, where):
    for column, condition in (where or {}).items():
        value = row.get(column)
        if callable(condition):
            ok = condition(value)
        elif isinstance(condition, (list, tuple, set, frozenset)):
            ok = value in condition
        else:
            ok = value == condition
        if not ok:
            return False
    return True


def select(rows, where=None, order_by=None, desc=False, limit=None):
    out = [row for row in rows if _match(row, where)]
    if order_by is not None:
        out.sort(key=lambda r: (r[order_by] is None,
                                r[order_by] if r[order_by] is not None else 0), reverse=desc)
    return out[:limit] if limit is not None else out


def aggregate(rows, by, field=None, how="count"):
    """Group rows by a tuple of columns. how: count, sum, min, max or mean over non-null field."""
    groups = {}
    for row in rows:
        groups.setdefault(tuple(row[c] for c in by), []).append(row)
    out = {}
    for group in sorted(groups, key=canonical):
        members = groups[group]
        if how == "count":
            out[group] = len(members)
            continue
        values = [m[field] for m in members if m[field] is not None]
        if not values:
            out[group] = None
        elif how == "sum":
            out[group] = sum(values)
        elif how == "min":
            out[group] = min(values)
        elif how == "max":
            out[group] = max(values)
        elif how == "mean":
            out[group] = sum(values) / len(values)
        else:
            raise ValueError(f"unknown aggregate {how}")
    return out


class KnowledgeStore:
    def __init__(self, root=None):
        base = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        self.root = require_within_trading_data(Path(root) if root else base / "ky_store")
        self.root.mkdir(parents=True, exist_ok=True)
        for table in TABLES:
            (self.root / "parts" / table).mkdir(parents=True, exist_ok=True)
        self.lock_path = self.root / ".lock"

    @contextmanager
    def _locked(self):
        with open(self.lock_path, "a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def _publish(self, target, data):
        target = Path(target)
        tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        with open(tmp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)

    def _manifest(self):
        path = self.root / "manifest.json"
        if not path.exists():
            return {"schema": SCHEMA, "seq": 0, "parts": {t: [] for t in TABLES}}
        raw = path.read_bytes()
        sidecar = self.root / "MANIFEST.sha256"
        if not sidecar.exists() or sidecar.read_text().strip() != sha256(raw).hexdigest():
            raise IntegrityError("manifest.json does not match MANIFEST.sha256")
        manifest = json.loads(raw)
        if manifest.get("schema") != SCHEMA:
            raise IntegrityError("store schema mismatch")
        return manifest

    def _commit(self, manifest):
        raw = canonical(manifest).encode()
        self._publish(self.root / "manifest.json", raw)
        self._publish(self.root / "MANIFEST.sha256", sha256(raw).hexdigest().encode() + b"\n")

    def is_duplicate(self, prior_digest, digest):
        return prior_digest == digest

    def append(self, table, rows):
        """Append rows whose key or content is new. Returns the number of rows written."""
        if table not in TABLES:
            raise KeyError(f"unknown table {table}")
        allowed = {name for name, _ in TABLES[table]}
        batch = {}
        for row in rows:
            key = row.get("key")
            if set(row) - allowed or not isinstance(key, str) or not key:
                raise ValueError(f"{table}: row needs a key and only declared columns")
            clean = {name: row.get(name) for name in allowed}
            if key in batch and batch[key] != clean:
                raise ValueError(f"{table}: conflicting rows for one key in one batch")
            batch[key] = clean
        with self._locked():
            manifest = self._manifest()
            latest = {key: row["digest"] for key, row in self.latest(table, manifest).items()}
            fresh = []
            for key, clean in batch.items():
                digest = row_digest(clean)
                if self.is_duplicate(latest.get(key), digest):
                    continue
                manifest["seq"] += 1
                fresh.append({**clean, "seq": manifest["seq"], "digest": digest})
            if not fresh:
                return 0
            index = len(manifest["parts"][table]) + 1
            name = f"parts/{table}/{index:06d}-{manifest['seq']:08d}.parquet"
            target = self.root / name
            if target.exists():
                raise IntegrityError(f"part already exists: {name}")
            tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
            pq.write_table(pa.Table.from_pylist(fresh, schema=schema_for(table)), tmp,
                           compression="zstd")
            with open(tmp, "rb+") as handle:
                os.fsync(handle.fileno())
            os.replace(tmp, target)
            manifest["parts"][table].append({"file": name, "sha256": file_sha(target),
                                             "rows": len(fresh)})
            self._commit(manifest)
            return len(fresh)

    def rows(self, table, manifest=None):
        manifest = manifest or self._manifest()
        out = []
        for part in manifest["parts"][table]:
            path = self.root / part["file"]
            if not path.exists() or file_sha(path) != part["sha256"]:
                raise IntegrityError(f"part fails its recorded SHA-256: {part['file']}")
            batch = pq.read_table(path).to_pylist()
            if len(batch) != part["rows"]:
                raise IntegrityError(f"row count mismatch in {part['file']}")
            out.extend(batch)
        return out

    def latest(self, table, manifest=None):
        best = {}
        for row in self.rows(table, manifest):
            prior = best.get(row["key"])
            if prior is None or row["seq"] > prior["seq"]:
                best[row["key"]] = row
        return best

    def query(self, table, where=None, order_by=None, desc=False, limit=None):
        return select(list(self.latest(table).values()), where, order_by, desc, limit)

    def verify(self):
        manifest = self._manifest()
        counts = {table: len(self.rows(table, manifest)) for table in TABLES}
        listed = {part["file"] for parts in manifest["parts"].values() for part in parts}
        on_disk = {str(p.relative_to(self.root)) for p in (self.root / "parts").rglob("*.parquet")}
        return {"rows": counts, "parts": len(listed), "orphans": sorted(on_disk - listed),
                "manifest_seq": manifest["seq"]}
