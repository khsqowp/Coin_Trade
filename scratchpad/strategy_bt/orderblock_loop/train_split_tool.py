"""Publish TRAIN snapshots only from provably separable Parquet row groups."""

from contextlib import ExitStack
import ctypes
from dataclasses import dataclass
from datetime import date
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from research_paths import require_trading_data_dir, require_within_trading_data
from resource_guard import heavy_task

CUTOFF = date(2018, 10, 26)
OUTPUT_DIR = Path("cache/orderblock/train_split/2018-10-26")


@dataclass(frozen=True)
class Panel:
    source: str
    filename: str
    id_column: str
    ids: frozenset[str]
    columns: tuple[str, ...] | None = None


PANELS = (
    Panel("us/yahoo_daily_us_etf.parquet", "us_design_etf.parquet", "ticker",
          frozenset("DIA EEM EFA GLD IEF IWM LQD MDY QQQ SPY TLT".split())),
    Panel("kr/daily_etf.parquet", "kr_design_etf.parquet", "code",
          frozenset("069500 091160 091170 091180 102960 102970 114260 117460 117680 117700".split())),
    Panel("kr/daily_indices.parquet", "kr_ks11_calendar.parquet", "code",
          frozenset({"KS11"}), ("code", "date")),
    Panel("macro/fred_series.parquet", "fred_baa10y.parquet", "series_id",
          frozenset({"BAA10Y"})),
)


def _stats(group, index):
    stats = group.column(index).statistics
    if stats is None or not stats.has_min_max or stats.null_count != 0:
        raise ValueError("missing non-null footer bounds")
    return stats.min, stats.max


def _plan(reader, panel):
    """Classify every group before allowing any value decoder call."""
    schema = reader.schema_arrow
    day = schema.field("date")
    identifier = schema.field(panel.id_column)
    if not pa.types.is_date(day.type) or not pa.types.is_string(identifier.type):
        raise ValueError("ambiguous date or identifier schema")
    groups, rows = [], 0
    for index in range(reader.num_row_groups):
        group = reader.metadata.row_group(index)
        if not group.num_rows:
            continue
        columns = {group.column(i).path_in_schema: i for i in range(group.num_columns)}
        low, high = _stats(group, columns["date"])
        first, last = _stats(group, columns[panel.id_column])
        if type(low) is not date or type(high) is not date or low > high:
            raise ValueError("invalid calendar bounds")
        if not isinstance(first, str) or not isinstance(last, str) or first > last:
            raise ValueError("invalid identifier bounds")
        if low > CUTOFF or not any(first <= symbol <= last for symbol in panel.ids):
            continue
        if high > CUTOFF or first != last or first not in panel.ids:
            raise ValueError("potentially eligible rows share a group with excluded rows")
        for column in range(group.num_columns):
            chunk = group.column(column)
            if panel.columns is None or chunk.path_in_schema in panel.columns:
                if chunk.has_dictionary_page or any("DICTIONARY" in e for e in chunk.encodings):
                    raise ValueError("dictionary contents cannot be proved from footer")
        groups.append(index)
        rows += group.num_rows
    if not rows:
        raise ValueError("no eligible rows")
    return groups, rows


def _summary(table, panel):
    days = table["date"]
    identifiers = table[panel.id_column]
    if not len(table) or days.null_count or identifiers.null_count:
        raise ValueError("empty output or null boundary column")
    latest = pc.max(days).as_py()
    if latest > CUTOFF or not set(pc.unique(identifiers).to_pylist()) <= panel.ids:
        raise ValueError("output boundary validation failed")
    return {"rows": len(table), "max_date": latest.isoformat()}


def _stage(reader, panel, groups, rows, destination):
    table = reader.read_row_groups(groups, columns=panel.columns)
    # Drop input schema metadata, which may carry unrelated source information.
    table = table.replace_schema_metadata()
    summary = _summary(table, panel)
    if summary["rows"] != rows:
        raise ValueError("decoded count does not match footer")
    temporary = require_within_trading_data(
        destination.with_name(f".{destination.name}.{uuid4().hex}.partial"))
    flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    with os.fdopen(os.open(temporary, flags, 0o600), "w+b") as stream:
        pq.write_table(table, stream, compression="zstd", write_statistics=False,
                       use_dictionary=False, store_schema=False)
        stream.flush()
        os.fsync(stream.fileno())
        stream.seek(0)
        written = pq.ParquetFile(stream).read()
        if _summary(written, panel) != summary or not written.equals(table):
            raise ValueError("serialized output verification failed")
        stream.seek(0)
        summary["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    return temporary, summary


def _publish(temporary, destination):
    """Move the staged file atomically without replacing any directory entry."""
    libc = ctypes.CDLL(None, use_errno=True)
    rename = libc.renameat2
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p,
                       ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(temporary), -100, os.fsencode(destination), 1):
        errno = ctypes.get_errno()
        raise OSError(errno, os.strerror(errno))


def split():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    lock = require_within_trading_data(root / "cache/.heavy.lock")
    with heavy_task("train_split"), ExitStack() as stack:
        # Hold the conventional sentinel for the whole read and publication.
        lock_fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        stack.callback(lock.unlink)
        stack.callback(os.close, lock_fd)
        output = require_within_trading_data(root / OUTPUT_DIR)
        plans = []
        for panel in PANELS:
            source = require_within_trading_data(root / "external/equities" / panel.source)
            destination = require_within_trading_data(output / panel.filename)
            if destination.exists():
                raise FileExistsError("destination already exists")
            stream = stack.enter_context(
                os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW), "rb"))
            reader = pq.ParquetFile(stream)
            groups, rows = _plan(reader, panel)
            plans.append((reader, panel, groups, rows, destination))
        output.mkdir(parents=True, exist_ok=True)
        staged = [(_stage(reader, panel, groups, rows, destination), destination)
                  for reader, panel, groups, rows, destination in plans]
        return _publish_batch(staged)


def _publish_batch(staged):
    published = []
    try:
        for (temporary, summary), destination in staged:
            _publish(temporary, destination)
            published.append((temporary, destination))
    except OSError:
        for temporary, destination in reversed(published):
            _publish(destination, temporary)
        raise
    return [summary for (_, summary), _ in staged]


def main():
    try:
        reports = split()
    except Exception:
        return 1
    for report in reports:
        print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
