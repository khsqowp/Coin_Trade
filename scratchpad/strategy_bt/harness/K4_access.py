"""Approval and immutable input contract for the K4 one-shot evaluation."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from research_paths import require_trading_data_dir, require_within_trading_data

HERE = Path(__file__).absolute().parent
DATA = "K4_coin_roster_v4"
TARGET = "Coin_Trade/K4/coin_roster_v4/holdout"
ISSUER = "Coin_Trade repository owner"
# Enrollment requires the user's independently authenticated Ed25519 public key.
OWNER_PUBLIC_KEY_PEM = b""
WARMUP = date(2023, 9, 1)
START = date(2023, 11, 7)
END = date(2026, 5, 31)
CELLS = ("K4-01",)
PREREG = "PREREG_COIN_ROSTER_V4_20261206.md"
CODE = ("K4_runner.py", "K4_access.py", "K4_eval.py", "K3_eval.py", "K3_access.py",
        "coin_roster_v4_runner.py",
        "CR2_factors.py", "CR2_null.py", "../orderblock_loop/research_paths.py")
NOFOLLOW = os.O_NOFOLLOW | os.O_CLOEXEC


def digest(raw):
    return sha256(raw).hexdigest()


def strict_json(raw):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate JSON field")
        return result
    return json.loads(raw, object_pairs_hook=unique)


@contextmanager
def scoped_dir():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    path = require_within_trading_data(root / DATA)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | NOFOLLOW)
    try:
        yield fd
    finally:
        os.close(fd)


def read_flat(fd, name, limit, size=None):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name in (".", ".."):
        raise ValueError("Invalid input filename")
    raw_fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | NOFOLLOW, dir_fd=fd)
    with os.fdopen(raw_fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or not 0 < info.st_size <= limit or size not in (None, info.st_size)):
            raise ValueError("Unsafe file type, link count, or byte size")
        raw = stream.read(info.st_size + 1)
        if len(raw) != info.st_size:
            raise ValueError("Input changed while reading")
    return raw


def create_record(fd, name, payload):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW
    raw_fd = os.open(name, flags, 0o600, dir_fd=fd)
    with os.fdopen(raw_fd, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, allow_nan=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.fsync(fd)


def periods():
    first = WARMUP
    while first <= END:
        following = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
        if first < START < following:
            following = START
        last = min(END, following - timedelta(days=1))
        yield f"K4_panel_{first:%Y%m%d}_{last:%Y%m%d}.npz", first.isoformat(), last.isoformat()
        first = following


def validate_manifest(raw):
    manifest = strict_json(raw)
    if set(manifest) != {"target", "universe", "pit_evidence_sha256", "coverage", "partitions"}:
        raise ValueError("Unexpected panel manifest fields")
    if (manifest["target"] != TARGET
            or manifest["coverage"] != "BINANCE_UM_USDT_PERPETUAL_ALL_PIT_PLUS_BTC_SPOT"
            or not re.fullmatch("[0-9a-f]{64}", manifest["pit_evidence_sha256"])):
        raise ValueError("Unapproved panel universe or provenance")
    names = manifest["universe"]
    if (not isinstance(names, list) or len(names) < 13 or names != sorted(set(names))
            or "BTCUSDT" not in names
            or any(not re.fullmatch(r"[A-Z0-9]{2,32}USDT(?:_[0-9]{8})?", n) for n in names)):
        raise ValueError("Manifest requires stable sorted contract IDs including BTCUSDT")
    rows = manifest["partitions"]
    expected = list(periods())
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError("Incomplete approved calendar partitions")
    for row, key in zip(rows, expected, strict=True):
        if (set(row) != {"file", "start", "end", "bytes", "sha256"}
                or (row["file"], row["start"], row["end"]) != key
                or type(row["bytes"]) is not int or not 0 < row["bytes"] <= 64 * 1024**2
                or not re.fullmatch("[0-9a-f]{64}", row["sha256"])):
            raise ValueError("Unsafe filename, period, size or digest in panel contract")
    return manifest


def frozen_document(manifest_raw):
    prereg = (HERE / PREREG).read_bytes()
    state = b"\n\nState FROZEN_APPROVED.\n"
    if state not in prereg or b"DRAFT_UNFROZEN" in prereg:
        raise ValueError("K4 preregistration is not frozen")
    return {"target": TARGET, "cells": list(CELLS), "start": START.isoformat(),
            "end": END.isoformat(), "prereg_sha256": digest(prereg),
            "panel_manifest_sha256": digest(manifest_raw),
            "code_sha256": {name: digest((HERE / name).read_bytes()) for name in CODE},
            "runtime": {"python": sys.version, "numpy": version("numpy"),
                        "pandas": version("pandas")}}


def verify_signature(payload, signature):
    """Use Linux memory descriptors for OpenSSL with no files or caller config."""
    if not OWNER_PUBLIC_KEY_PEM or len(signature) != 64:
        raise PermissionError("User Ed25519 trust anchor or valid signature required")
    with os.fdopen(os.memfd_create("K4_owner"), "w+b") as key, \
         os.fdopen(os.memfd_create("K4_approval"), "w+b") as msg, \
         os.fdopen(os.memfd_create("K4_signature"), "w+b") as sig:
        files = (key, msg, sig)
        for stream, content in zip(files, (OWNER_PUBLIC_KEY_PEM, payload, signature), strict=True):
            stream.write(content)
            stream.flush()
            stream.seek(0)
        fds = tuple(stream.fileno() for stream in files)
        key_path, msg_path, sig_path = (f"/proc/self/fd/{fd}" for fd in fds)
        process = subprocess.run(
            ["/usr/bin/openssl", "pkeyutl", "-verify", "-pubin", "-inkey", key_path,
             "-rawin", "-in", msg_path, "-sigfile", sig_path],
            pass_fds=fds, capture_output=True, check=False, timeout=10,
            env={"OPENSSL_CONF": "/dev/null", "TRADING_DATA_DIR": os.environ["TRADING_DATA_DIR"]})
    if process.returncode:
        raise PermissionError("Owner signature verification failed")


def validate_approval(payload, freeze_id, now):
    approval = strict_json(payload)
    fields = {"issuer", "target", "freeze_id", "start", "end", "issued_at", "expires_at"}
    if (set(approval) != fields or approval["issuer"] != ISSUER
            or approval["target"] != TARGET or approval["freeze_id"] != freeze_id
            or approval["start"] != START.isoformat() or approval["end"] != END.isoformat()):
        raise PermissionError("Approval issuer or execution binding mismatch")
    issued, expires = (datetime.strptime(approval[k], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                       for k in ("issued_at", "expires_at"))
    if not issued <= now < expires or expires - issued > timedelta(days=7):
        raise PermissionError("Approval is outside its signed validity interval")


def authorize_and_reserve(fd):
    if not OWNER_PUBLIC_KEY_PEM:
        raise PermissionError("K4 holdout is disabled until the user public key is enrolled")
    payload = read_flat(fd, "K4_owner_approval.json", 8192)
    signature = read_flat(fd, "K4_owner_approval.sig", 64, 64)
    verify_signature(payload, signature)
    freeze_raw = read_flat(fd, "K4_freeze.json", 32 * 1024)
    freeze_id = digest(freeze_raw)
    validate_approval(payload, freeze_id, datetime.now(timezone.utc))
    manifest_raw = read_flat(fd, "K4_panel_manifest.json", 256 * 1024)
    manifest = validate_manifest(manifest_raw)
    evidence = read_flat(fd, "K4_panel_pit_evidence.json", 4 * 1024**2)
    if digest(evidence) != manifest["pit_evidence_sha256"]:
        raise ValueError("PIT evidence SHA-256 mismatch")
    if strict_json(freeze_raw) != frozen_document(manifest_raw):
        raise ValueError("Frozen runtime, preregistration, or panel manifest mismatch")
    create_record(fd, "K4_holdout_consumed.json",
                  {"freeze_id": freeze_id, "status": "CONSUMED",
                   "cells_counted_in_denominator": len(CELLS)})
    return manifest, freeze_id
