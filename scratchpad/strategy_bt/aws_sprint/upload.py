"""Prepare a reviewed file manifest and stage it using single-PUT SHA-256."""
import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from common import (Aws, AwsError, BUCKET_PATTERN, REGION, ROOT, add_spend,
                    data_root, require_within_repository,
                    require_within_trading_data, spend, validated, workspace)
from storage import LocalStorage, S3Storage, fingerprint, object_key, publish

REPO = ROOT.parents[2]
SOURCES = {
    "external/crypto": "raw/crypto",
    "external/equities": "raw/equities",
    "tick/parquet": "raw/tick/parquet",
    "scratchpad/strategy_bt/data_long": "raw/bars/data_long",
}
TAGS = {"TagSet": [{"Key": "project", "Value": "sprint"}]}
STAGE1_CEILING = Decimal("5")


def source_entry(name):
    if str(Path(name)) != name or ".." in Path(name).parts:
        raise ValueError("source must be a normalized relative path")
    for prefix, key in SOURCES.items():
        if name.startswith(prefix + "/"):
            path = (require_within_repository(REPO / name)
                    if prefix.startswith("scratchpad/")
                    else require_within_trading_data(data_root() / name))
            if not path.is_file():
                raise ValueError("source must be a regular file")
            return path, object_key(key + name[len(prefix):])
    raise ValueError("source outside approved roots")


def build_manifest(selection, destination):
    files = workspace(selection).read_text().splitlines()
    if not files or len(files) != len(set(files)):
        raise ValueError("selection must be nonempty with unique paths")
    rows = []
    for name in sorted(files):
        path, key = source_entry(name)
        rows.append({"source": name, "key": key, **fingerprint(path)})
    with workspace(destination).open("x") as out:
        json.dump(rows, out, indent=2)
        out.write("\n")


def read_manifest(path):
    content = path.read_bytes()
    rows = json.loads(content)
    if not isinstance(rows, list) or not rows:
        raise ValueError("manifest must contain at least one object")
    entries = {}
    for row in rows:
        source, key = source_entry(row["source"])
        if row["key"] != key or key in entries:
            raise ValueError("invalid or duplicate manifest key")
        info = {"size": row["size"], "sha256": row["sha256"]}
        validated(r"[0-9a-f]{64}", info["sha256"])
        if type(info["size"]) is not int or not 0 <= info["size"] <= 5 * 10**9:
            raise ValueError("single PUT requires at most 5 GB per object")
        if source.stat().st_size != info["size"]:
            raise ValueError("manifest size changed")
        entries[key] = (source, info)
    checksum = sha256(content).hexdigest()
    entries[f"manifests/{checksum}.json"] = (path, {"size": len(content), "sha256": checksum})
    return entries


def estimate(entries):
    gib = Decimal(sum(info["size"] for _, info in entries.values())) / 2**30
    # One month reserved, one PUT and up to two HEADs per object per attempt.
    return (gib * Decimal("0.030") + len(entries) * Decimal("0.000010")).quantize(
        Decimal("0.0001"), rounding="ROUND_UP")


def prepare_bucket(aws, bucket):
    owner = bucket.split("-")[3]
    if aws.call("sts", "get-caller-identity").get("Account") != owner:
        raise ValueError("IAM caller account does not match bucket name")
    scope = ("--bucket", bucket, "--expected-bucket-owner", owner)
    try:
        tags = aws.call("s3api", "get-bucket-tagging", *scope)
        if tags.get("TagSet") != TAGS["TagSet"]:
            raise ValueError("existing bucket is outside the sprint scope")
    except AwsError as exc:
        if exc.code != "NoSuchBucket":
            raise
        aws.call("s3api", "create-bucket", "--bucket", bucket,
                 "--object-ownership", "BucketOwnerEnforced",
                 "--create-bucket-configuration", f"LocationConstraint={REGION}")
        aws.call("s3api", "put-bucket-tagging", *scope, "--tagging", json.dumps(TAGS))
    aws.call("s3api", "put-public-access-block", *scope,
             "--public-access-block-configuration",
             "BlockPublicAcls=true,IgnorePublicAcls=true,"
             "BlockPublicPolicy=true,RestrictPublicBuckets=true")


def verify_sources(entries):
    for source, info in entries.values():
        if fingerprint(source) != info:
            raise ValueError("input changed after manifest creation")


def stage(storage, entries):
    for key, (source, info) in entries.items():
        publish(storage, key, source, info)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--reviewed-selection", help="build manifest from a reviewed list")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--bucket")
    target.add_argument("--local-store")
    add_spend(parser)
    parser.add_argument("--apply-local", action="store_true")
    args = parser.parse_args()
    path = workspace(args.manifest)
    if args.reviewed_selection:
        if args.yes_spend or args.apply_local or args.bucket or args.local_store:
            parser.error("manifest build is a standalone local operation")
        build_manifest(args.reviewed_selection, path)
        return
    if args.apply_local and (not args.local_store or args.yes_spend):
        parser.error("--apply-local requires only a local destination")
    entries = read_manifest(path)
    amount = estimate(entries)
    apply_aws = spend(args, amount, STAGE1_CEILING)
    if args.bucket:
        validated(BUCKET_PATTERN, args.bucket)
    if apply_aws:
        if not args.bucket:
            parser.error("--yes-spend requires --bucket")
        verify_sources(entries)
        aws = Aws()
        prepare_bucket(aws, args.bucket)
        stage(S3Storage(aws, args.bucket), entries)
    elif args.apply_local:
        verify_sources(entries)
        stage(LocalStorage(args.local_store), entries)
    print(json.dumps({"objects": len(entries), "reserve_usd": str(amount),
                      "applied": apply_aws or args.apply_local}))


if __name__ == "__main__":
    main()
