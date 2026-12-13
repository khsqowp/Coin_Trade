"""Z25 artifact contract and bounded TRAIN input validation."""
from datetime import date
import json
from pathlib import Path
import re

from ba5_common import SCOPE, data, digest, encode
from rm2_null import tape, tape_digest

BASELINE = 3_860_256
DEADLINE = 28_800
METHODS = ("stationary", "fixed")
DRAW = 4096
CHUNK = 16_777_216
BUNDLE_CAP = 32 * 1024**2
MANIFEST_CAP = 64 * 1024**2
RECEIPT_CAP = 8192
CUTOFF = date(2023, 11, 6)
HEX = re.compile(r"[0-9a-f]{64}")


def read(path, cap):
    with data(path).open("rb") as handle:
        raw = handle.read(cap + 1)
    if len(raw) > cap:
        raise ValueError(f"artifact exceeds {cap} bytes: {Path(path).name}")
    return raw


def window(bounds):
    if len(bounds) != 2:
        raise ValueError("TRAIN window must have two bounds")
    start, end = (date.fromisoformat(v) for v in bounds)
    if [start.isoformat(), end.isoformat()] != list(bounds) or not start < end <= CUTOFF:
        raise ValueError("invalid coin TRAIN window")
    return start, end


def validate(bundle):
    if bundle["scope"] != SCOPE or bundle["baseline"] != BASELINE or not bundle["representatives"]:
        raise ValueError("unexpected TRAIN bundle identity")
    ids = set()
    for row in bundle["representatives"]:
        if not HEX.fullmatch(row["id"]) or row["id"] in ids or row["market"] != "coin":
            raise ValueError("invalid or repeated representative")
        ids.add(row["id"])
        start, end = window(row["dates"])
        if len(row["arms"]) != 7:
            raise ValueError("seven arms required")
        for arm in row["arms"]:
            for value in arm["benchmarks"].values():
                window(value["dates"])
        values = tape(row["tape"])
        if len(values) != (end - start).days or tape_digest(values) != row["tape_sha256"]:
            raise ValueError("TRAIN tape calendar or digest differs")
        if len(row["prefix_exceedances"]) != 2 or any(
                type(n) is not int or not 0 <= n <= DRAW for n in row["prefix_exceedances"]):
            raise ValueError("invalid historical prefix counts")
    return bundle


def load_bundle(path):
    raw = read(path, BUNDLE_CAP)
    return validate(json.loads(raw)), digest(raw)


def load_job(path):
    folder = data(path)
    batch = json.loads(read(folder / "batch.json", 65536))
    bundle, pin = load_bundle(folder / "z25_inputs.json")
    paths = batch["paths_per_method"]
    if (batch["bundle_sha256"] != pin or batch["deadline_seconds"] != DEADLINE
            or batch["chunk_paths"] != CHUNK or type(paths) is not int
            or paths < DRAW or paths % DRAW or paths > 2_000_000_000):
        raise ValueError("R12 job binding differs")
    return batch, bundle, digest(encode(batch))


def seed(cid, method):
    return int(digest(encode([cid, method]))[:16], 16)


def receipt_name(cid, method, offset):
    return f"z25_{cid}_{method}_{offset:010d}.receipt.json"
