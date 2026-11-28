"""Cooperative process-scoped lock for the shared TRAIN trial ledger."""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
from typing import Iterator, TextIO

from research_paths import (
    require_trading_data_dir,
    require_within_repository,
    require_within_trading_data,
)


HERE = Path(__file__).resolve().parent
LEDGER_PATH = HERE / "TRAIN_TRIALS.csv"
PROCESS_LOCK_NAME = ".train_trials.writer.lock"
_PROCESS_LOCK_FD: int | None = None
_PROCESS_LOCK_PID: int | None = None
_PROCESS_LOCK_PATH: Path | None = None


def acquire_process_writer_lock(*, nonblocking: bool = True) -> None:
    """Hold one stable sidecar flock until this process exits.

    The lock file is persistent and must never be unlinked or replaced. A
    process-wide lease lets both text and raw-FD appenders share the same lock
    without relying on the replaceable ledger inode for mutual exclusion.
    """
    global _PROCESS_LOCK_FD, _PROCESS_LOCK_PID, _PROCESS_LOCK_PATH
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    lock_dir = require_within_trading_data(root / "cache" / "orderblock")
    if not lock_dir.is_dir() or lock_dir.is_symlink():
        raise RuntimeError("canonical ledger lock directory must already exist")
    lock_path = require_within_trading_data(lock_dir / PROCESS_LOCK_NAME)
    current_pid = os.getpid()
    if _PROCESS_LOCK_FD is not None and _PROCESS_LOCK_PID == current_pid:
        opened = os.fstat(_PROCESS_LOCK_FD)
        current = lock_path.stat(follow_symlinks=False)
        if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("persistent ledger lock inode changed; refusing writes")
        if _PROCESS_LOCK_PATH != lock_path:
            raise RuntimeError("persistent ledger lock path changed; refusing writes")
        return
    if _PROCESS_LOCK_FD is not None:
        # After fork, drop only this child's inherited descriptor and acquire
        # a fresh open description; the parent retains its own lock reference.
        os.close(_PROCESS_LOCK_FD)
        _PROCESS_LOCK_FD = None
        _PROCESS_LOCK_PID = None
        _PROCESS_LOCK_PATH = None

    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow:
        raise RuntimeError("persistent ledger lock requires O_NOFOLLOW")
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | nofollow, 0o600)
    try:
        operation = fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0)
        fcntl.flock(fd, operation)
        opened = os.fstat(fd)
        current = lock_path.stat(follow_symlinks=False)
        if ((opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino)
                or not stat.S_ISREG(opened.st_mode)):
            raise RuntimeError("persistent ledger lock changed or is not a regular file")
    except BaseException:
        os.close(fd)
        raise
    _PROCESS_LOCK_FD = fd
    _PROCESS_LOCK_PID = current_pid
    _PROCESS_LOCK_PATH = lock_path


def validate_append_target(path: Path = LEDGER_PATH) -> tuple[Path, bool]:
    """Validate an append target before callers perform any filesystem I/O."""
    path = Path(path)
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow or not path.is_absolute():
        raise RuntimeError("ledger append requires O_NOFOLLOW and an absolute regular path")
    canonical = path == LEDGER_PATH
    target = (require_within_repository(path) if canonical
              else require_within_trading_data(path))
    if canonical and not path.exists():
        raise RuntimeError("canonical TRAIN_TRIALS.csv is unavailable")
    return target, canonical


def open_locked_append(path: Path = LEDGER_PATH, *, nonblocking: bool = False) -> TextIO:
    """Return an append stream under the stable process-wide writer lock.

    The shared ledger is the sole repository-root exception. Synthetic fixture
    ledgers must be under the configured repository trading_data directory.
    """
    target, canonical = validate_append_target(path)
    acquire_process_writer_lock(nonblocking=nonblocking)
    nofollow = getattr(os, "O_NOFOLLOW", 0)

    flags = os.O_RDWR | os.O_APPEND | nofollow
    if not canonical:
        flags |= os.O_CREAT
    fd = os.open(target, flags, 0o600)
    try:
        operation = fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0)
        fcntl.flock(fd, operation)
        opened = os.fstat(fd)
        current = target.stat(follow_symlinks=False)
        if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("TRAIN_TRIALS.csv inode changed while acquiring append lock")
        if not stat.S_ISREG(opened.st_mode):
            raise RuntimeError("ledger append target is not a regular file")
        stream = os.fdopen(fd, "a+", newline="", encoding="utf-8")
        fd = -1
        return stream
    finally:
        if fd >= 0:
            os.close(fd)


def open_locked_append_fd(path: Path = LEDGER_PATH, *, nonblocking: bool = False) -> int:
    """Return a raw append FD while retaining the stable process-wide lock."""
    acquire_process_writer_lock(nonblocking=nonblocking)
    stream = open_locked_append(path, nonblocking=nonblocking)
    try:
        return os.dup(stream.fileno())
    finally:
        stream.close()


@contextmanager
def locked_append(path: Path = LEDGER_PATH, *, nonblocking: bool = False
                  ) -> Iterator[TextIO]:
    """Hold the canonical ledger flock and durably flush successful appends."""
    stream = open_locked_append(path, nonblocking=nonblocking)
    try:
        yield stream
        stream.flush()
        os.fsync(stream.fileno())
    finally:
        stream.close()
