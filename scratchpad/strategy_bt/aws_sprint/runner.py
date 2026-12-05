"""Verify one immutable smoke input and publish a deterministic receipt."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from common import Aws, add_spend, spend, workspace
from storage import LocalStorage, S3Storage, fingerprint, object_key, publish
from decimal import Decimal

SMOKE_LIMIT = 1024 * 1024
SMOKE_MARKER = "COIN_TRADE_SPRINT_SMOKE_OK"


def verify_smoke(path, expected):
    if expected["size"] > SMOKE_LIMIT or fingerprint(path) != expected:
        raise ValueError("smoke checksum or size mismatch")
    return expected


def run(storage, key, result):
    info = storage.head(key)
    if info is None or info["size"] > SMOKE_LIMIT:
        raise ValueError("missing input or smoke input exceeds 1 MiB")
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
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--local-store")
    target.add_argument("--bucket")
    parser.add_argument("--apply-local", action="store_true")
    add_spend(parser)
    args = parser.parse_args()
    workspace(".runtime")
    key, result = object_key(args.input), object_key(args.result)
    if not key.startswith(("raw/", "manifests/")) or not result.startswith("results/"):
        parser.error("expected raw/ or manifests/ input and results/ output")
    apply_aws = spend(args, Decimal("0.01"), Decimal("5"))
    if args.apply_local and (not args.local_store or apply_aws):
        parser.error("--apply-local requires a local store")
    if apply_aws:
        if not args.bucket:
            parser.error("--yes-spend requires a bucket")
        run(S3Storage(Aws(), args.bucket), key, result)
    elif args.apply_local:
        run(LocalStorage(args.local_store), key, result)
    else:
        print("Dry-run: verify input checksum and publish smoke receipt")


if __name__ == "__main__":
    main()
