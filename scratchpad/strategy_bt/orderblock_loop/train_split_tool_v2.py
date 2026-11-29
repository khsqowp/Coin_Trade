"""Filter approved mixed Parquet input into TRAIN-only snapshots."""

from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from dataclasses import replace
from datetime import date

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from research_paths import TRADING_DATA_TARGET, require_trading_data_dir
from resource_guard import heavy_task
from train_split_tool import CUTOFF, OUTPUT_DIR, PANELS as ORIGINAL_PANELS

DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


PANELS = (
    ORIGINAL_PANELS[0],
    replace(ORIGINAL_PANELS[1], columns=("date", "code", "open", "high", "low", "close", "volume")),
    replace(ORIGINAL_PANELS[2], filename="kr_ks200_index.parquet",
            ids=frozenset({"KS200"}), columns=("date", "code", "open", "high", "low", "close")),
    replace(ORIGINAL_PANELS[3], id_column="series"),
)
KS200_START = date(2010, 1, 4)


def _directory(stack, parent, parts, *, create=False):
    for part in parts:
        if part in ("", ".", "..") or "/" in part:
            raise ValueError("invalid directory component")
        if create:
            try:
                os.mkdir(part, mode=0o700, dir_fd=parent)
            except FileExistsError:
                pass
        parent = os.open(part, DIRECTORY, dir_fd=parent)
        stack.callback(os.close, parent)
    return parent


def _root(stack):
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    anchor = os.open("/", DIRECTORY)
    stack.callback(os.close, anchor)
    return _directory(stack, anchor, TRADING_DATA_TARGET.parts[1:])


def _source(stack, parent, filename):
    fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                 dir_fd=parent)
    stream = stack.enter_context(os.fdopen(fd, "rb"))
    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
        raise ValueError("input must be a regular file")
    return pq.ParquetFile(stream)


def _calendar_days(values):
    kind = values.type
    if pa.types.is_date(kind):
        return pc.cast(values, pa.date32())
    if pa.types.is_timestamp(kind) and kind.tz in (None, "UTC"):
        days = pc.cast(values, pa.date32())
        if pc.any(pc.not_equal(values, pc.cast(days, kind))).as_py():
            raise ValueError("date timestamp has a non-midnight time")
        return days
    raise ValueError("unsupported date representation")


def _filter(batch, panel):
    days = _calendar_days(batch["date"])
    identifiers = batch[panel.id_column]
    if days.null_count or identifiers.null_count or not pa.types.is_string(identifiers.type):
        raise ValueError("invalid boundary columns")
    allowed = pa.array(sorted(panel.ids), type=pa.string())
    mask = pc.and_(pc.less_equal(days, pa.scalar(CUTOFF, type=pa.date32())),
                   pc.is_in(identifiers, value_set=allowed))
    if panel.ids == {"KS200"}:
        mask = pc.and_(mask, pc.greater_equal(days, pa.scalar(KS200_START, type=pa.date32())))
    return batch.filter(mask)


def _summarize(reader, panel):
    rows, latest = 0, None
    for batch in reader.iter_batches(columns=["date", panel.id_column]):
        if len(_filter(batch, panel)) != len(batch):
            raise ValueError("unsafe output rows")
        if len(batch):
            end = pc.max(_calendar_days(batch["date"])).as_py()
            latest = end if latest is None else max(latest, end)
            rows += len(batch)
    if not rows:
        raise ValueError("empty TRAIN output")
    return rows, latest


def _write_selected(reader, stream, panel):
    source_schema = reader.schema_arrow
    names = panel.columns or source_schema.names
    schema = pa.schema([pa.field(name, source_schema.field(name).type,
                                 nullable=source_schema.field(name).nullable) for name in names])
    rows, latest = 0, None
    with pq.ParquetWriter(stream, schema, compression="zstd", write_statistics=False,
                          use_dictionary=False, store_schema=False) as writer:
        for batch in reader.iter_batches(columns=list(names)):
            selected = _filter(batch, panel)
            if not len(selected):
                continue
            end = pc.max(_calendar_days(selected["date"])).as_py()
            latest = end if latest is None else max(latest, end)
            rows += len(selected)
            writer.write_batch(pa.RecordBatch.from_arrays(selected.columns, schema=schema))
    return rows, latest


def _stage(stack, reader, panel, output):
    # Keep the verified unnamed inode open until linkat publishes it.
    fd = os.open(".", os.O_RDWR | os.O_TMPFILE | os.O_CLOEXEC, 0o600, dir_fd=output)
    stream = stack.enter_context(os.fdopen(fd, "w+b"))
    summary = _write_selected(reader, stream, panel)
    stream.flush()
    os.fsync(stream.fileno())
    stream.seek(0)
    if _summarize(pq.ParquetFile(stream), panel) != summary:
        raise ValueError("serialized output verification failed")
    stream.seek(0)
    digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return stream.fileno(), panel.filename, {"rows": summary[0],
        "max_date": summary[1].isoformat(), "sha256": digest}


def _publish(output, staged):
    published = []
    try:
        for fd, filename, _ in staged:
            # With a destination dir_fd this is linkat(AT_SYMLINK_FOLLOW).
            # The source is the open inode, and an existing destination fails.
            os.link(f"/proc/self/fd/{fd}", filename, dst_dir_fd=output, follow_symlinks=True)
            published.append((fd, filename))
            if not os.path.samestat(os.fstat(fd), os.stat(filename, dir_fd=output,
                                                         follow_symlinks=False)):
                raise OSError("published inode changed")
        os.fsync(output)
    except OSError:
        for fd, filename in reversed(published):
            current = os.stat(filename, dir_fd=output, follow_symlinks=False)
            if os.path.samestat(os.fstat(fd), current):
                os.unlink(filename, dir_fd=output)
        raise
    return [summary for _, _, summary in staged]


def _release_lock(cache, fd):
    try:
        current = os.stat(".heavy.lock", dir_fd=cache, follow_symlinks=False)
        owned = os.fstat(fd)
        if (current.st_dev, current.st_ino) == (owned.st_dev, owned.st_ino):
            os.unlink(".heavy.lock", dir_fd=cache)
    finally:
        os.close(fd)


def split():
    with heavy_task("train_split_v2"), ExitStack() as stack:
        root = _root(stack)
        cache = _directory(stack, root, ("cache",))
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
        lock = os.open(".heavy.lock", flags, 0o600, dir_fd=cache)
        stack.callback(_release_lock, cache, lock)
        output = _directory(stack, cache, OUTPUT_DIR.parts[1:], create=True)
        readers = []
        for panel in PANELS:
            try:
                os.stat(panel.filename, dir_fd=output, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise FileExistsError("destination already exists")
            path = Path(panel.source)
            parent = _directory(stack, root, ("external", "equities", *path.parts[:-1]))
            readers.append((_source(stack, parent, path.name), panel))
        staged = [_stage(stack, reader, panel, output) for reader, panel in readers]
        current = _directory(stack, root, OUTPUT_DIR.parts)
        if not os.path.samestat(os.fstat(output), os.fstat(current)):
            raise OSError("output directory replaced")
        return _publish(output, staged)


def main():
    try:
        reports = split()
    except Exception:
        print("TRAIN_SPLIT_FAILED", file=sys.stderr)
        return 1
    for report in reports:
        print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
