"""Verify one immutable smoke input and publish a deterministic receipt."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from common import Aws, STAGED_BUCKET, add_spend, spend, workspace
from storage import LocalStorage, S3Storage, fingerprint, object_key, publish

SMOKE_LIMIT = 1024 * 1024
STAGED_MANIFEST = "manifest/MANIFEST.csv"
MANIFEST_LIMIT = 2 * SMOKE_LIMIT
SMOKE_MARKER = "COIN_TRADE_SPRINT_SMOKE_OK"


def verify_smoke(path, expected):
    if fingerprint(path) != expected:
        raise ValueError("smoke checksum or size mismatch")
    return expected


def run(storage, key, result, *, expected=None):
    limit = MANIFEST_LIMIT if key == STAGED_MANIFEST else SMOKE_LIMIT
    if key == STAGED_MANIFEST and expected is None:
        raise ValueError("staged manifest requires a pinned size and SHA-256")
    if expected is not None and isinstance(storage, S3Storage):
        info = storage.head(key, expected=expected)
    else:
        info = storage.head(key)
    if info is None or info["size"] > limit:
        raise ValueError("missing input or smoke input exceeds its size limit")
    if expected is not None and info != expected:
        raise ValueError("smoke input does not match pinned size and SHA-256")
    root = workspace(".runtime")
    root.mkdir(mode=0o700, exist_ok=True)
    with TemporaryDirectory(dir=root) as directory:
        source = Path(directory) / "input"
        receipt = Path(directory) / "receipt"
        storage.get(key, source)
        verified = verify_smoke(source, info)
        receipt.write_text(json.dumps({"input": key, **verified}, sort_keys=True) + "\n")
        publish(storage, result, receipt, fingerprint(receipt))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--expected-size", type=int)
    parser.add_argument("--expected-sha256")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--local-store")
    target.add_argument("--bucket")
    parser.add_argument("--apply-local", action="store_true")
    add_spend(parser)
    args = parser.parse_args()
    workspace(".runtime")
    key, result = object_key(args.input), object_key(args.result)
    if (key != STAGED_MANIFEST and not key.startswith(("raw/", "manifests/"))
            or not result.startswith("results/")):
        parser.error("expected a smoke input and results/ output")
    limit = MANIFEST_LIMIT if key == STAGED_MANIFEST else SMOKE_LIMIT
    expected = None
    if args.expected_size is not None or args.expected_sha256 is not None:
        if (args.expected_size is None or not 0 <= args.expected_size <= limit
                or not re.fullmatch(r"[0-9a-f]{64}", args.expected_sha256 or "")):
            parser.error("provide both a valid smoke size and lowercase SHA-256")
        expected = {"size": args.expected_size, "sha256": args.expected_sha256}
    if (key == STAGED_MANIFEST or args.bucket == STAGED_BUCKET and key.startswith("raw/")):
        if expected is None:
            parser.error("staged input requires a pinned size and SHA-256")
    apply_aws = spend(args, Decimal("0.01"), Decimal("5"))
    if args.apply_local and (not args.local_store or apply_aws):
        parser.error("--apply-local requires a local store")
    if apply_aws:
        if not args.bucket:
            parser.error("--yes-spend requires a bucket")
        run(S3Storage(Aws(), args.bucket), key, result, expected=expected)
    elif args.apply_local:
        run(LocalStorage(args.local_store), key, result, expected=expected)
    else:
        print("Dry-run: verify input checksum and publish smoke receipt")


if __name__ == "__main__":
    main()
