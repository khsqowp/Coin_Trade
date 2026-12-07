"""Fail-closed path helpers for local strategy research runners."""

from pathlib import Path
import os

def _checkout_root():
    parents = Path(__file__).resolve().parents
    # Lambda ships this module flat under /var/task, where no checkout exists above it.
    return parents[3] if len(parents) > 3 else None


REPO_ROOT = _checkout_root()
TRADING_DATA_ROOT = Path("/home/noroot/CODE/Coin_Trade/trading_data")
TRADING_DATA_TARGET = Path("/mnt/hdd2tb/trading_data")


def require_trading_data_dir(configured: str | None) -> Path:
    """Return the canonical repository data root only for an exact env match."""
    expected = TRADING_DATA_ROOT
    if configured != str(expected):
        raise RuntimeError(
            "TRADING_DATA_DIR must exactly equal the repository trading_data directory"
        )
    try:
        link_target = expected.readlink()
    except OSError as exc:
        raise RuntimeError("canonical trading_data root must be the server HDD symlink") from exc
    if link_target != TRADING_DATA_TARGET:
        raise RuntimeError("canonical trading_data link must point directly to the server HDD path")
    try:
        resolved = expected.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise RuntimeError("canonical trading_data HDD target must exist") from exc
    if resolved != TRADING_DATA_TARGET or not resolved.is_dir():
        raise RuntimeError("canonical trading_data must resolve to the server HDD directory")
    return expected


def require_within_trading_data(path: Path) -> Path:
    """Reject lexical escapes and symlinks before any target path is followed."""
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        relative = candidate.relative_to(root)
    except ValueError as exc:
        raise RuntimeError("research input/output path is outside canonical trading_data") from exc
    if any(part == ".." for part in relative.parts):
        raise RuntimeError("research input/output path contains parent traversal")
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise RuntimeError("research input/output path crosses a symlink")
    if candidate != root and root not in candidate.parents:
        raise RuntimeError("research input/output path escaped the canonical data directory")
    return candidate


def require_within_repository(path: Path) -> Path:
    """Reject paths outside the checkout or crossing a symlink."""
    root = REPO_ROOT
    if root is None:
        raise RuntimeError("repository checkout is unavailable in this runtime")
    if root.is_symlink():
        raise RuntimeError("repository root must not be a symlink")
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        relative = candidate.relative_to(root)
    except ValueError as exc:
        raise RuntimeError("research path is outside the repository") from exc
    if any(part == ".." for part in relative.parts):
        raise RuntimeError("research path contains parent traversal")
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise RuntimeError("research path crosses a symlink")
    return candidate


def create_exclusive_data_file(path: Path) -> int:
    """Create a new data artifact without following links or overwriting."""
    target = require_within_trading_data(path)
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow:
        raise RuntimeError("exclusive output requires O_NOFOLLOW support")
    return os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow, 0o600)
