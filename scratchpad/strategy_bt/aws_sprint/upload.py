"""Stage a reviewed dataset in the existing Seoul sprint bucket."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from decimal import Decimal
from hashlib import sha256
import io
import json
from pathlib import Path

from common import (REGION, ROOT, add_spend,
                    data_root, require_within_repository,
                    require_within_trading_data, spend, validated, workspace)
from storage import LocalStorage, fingerprint, publish

REPO = ROOT.parents[2]
SOURCES = {
    "external/crypto": "raw/crypto",
    "external/equities": "raw/equities",
    "tick/parquet": "raw/tick/parquet",
    "scratchpad/strategy_bt/data_long": "raw/bars/data_long",
}
BUCKET = "coin-sprint-302263081555-apne2"
OWNER = "302263081555"
CSV_KEY = "manifest/MANIFEST.csv"
WORKERS = 8
PART_SIZE = 64 * 2**20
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
            full_key = key + name[len(prefix):]
            if len(full_key.encode()) > 1024 or any(ord(char) < 32 for char in full_key):
                raise ValueError("invalid S3 key")
            return path, full_key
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
        if type(info["size"]) is not int or info["size"] < 0:
            raise ValueError("invalid object size")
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


def sprint_client():
    import boto3
    import botocore.session
    from botocore.config import Config
    from botocore.credentials import CredentialResolver, SharedCredentialProvider

    data_root()
    session = botocore.session.Session()
    session.set_config_variable("config_file", "/dev/null")
    session.register_component("credential_provider", CredentialResolver([
        SharedCredentialProvider("/home/noroot/.aws/credentials", profile_name="default")
    ]))
    return boto3.Session(botocore_session=session).client(
        "s3", region_name=REGION,
        endpoint_url="https://s3.ap-northeast-2.amazonaws.com",
        config=Config(ignore_configured_endpoint_urls=True, max_pool_connections=WORKERS,
                      connect_timeout=10, read_timeout=90,
                      retries={"mode": "standard", "total_max_attempts": 4}),
    )


def remote_info(client, key):
    from botocore.exceptions import ClientError

    try:
        response = client.head_object(Bucket=BUCKET, Key=key, ExpectedBucketOwner=OWNER)
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {"404", "NotFound", "NoSuchKey"}:
            return None
        raise
    return {"size": response["ContentLength"], "sha256": response.get("Metadata", {}).get("sha256")}


def source_stamp(source):
    stat = source.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def stage_object(client, key, source, info, stamp, config):
    if source_stamp(source) != stamp:
        return "source_changed"
    existing = remote_info(client, key)
    if existing is not None:
        return "matched" if existing == info else "mismatch"
    client.upload_file(
        str(source), BUCKET, key,
        ExtraArgs={"ExpectedBucketOwner": OWNER, "Metadata": {"sha256": info["sha256"]},
                   "ServerSideEncryption": "AES256", "ChecksumAlgorithm": "CRC32"},
        Config=config,
    )
    if source_stamp(source) != stamp:
        return "source_changed"
    return "matched" if remote_info(client, key) == info else "mismatch"


def publish_csv(client, entries):
    contents = io.StringIO(newline="")
    writer = csv.writer(contents)
    writer.writerow(("key", "size_bytes", "sha256"))
    for key, (_, info) in sorted(entries.items()):
        writer.writerow((key, info["size"], info["sha256"]))
    body = contents.getvalue().encode()
    info = {"size": len(body), "sha256": sha256(body).hexdigest()}
    existing = remote_info(client, CSV_KEY)
    if existing is None:
        client.put_object(Bucket=BUCKET, Key=CSV_KEY, Body=body,
                          ExpectedBucketOwner=OWNER, ContentType="text/csv",
                          IfNoneMatch="*", ServerSideEncryption="AES256",
                          Metadata={"sha256": info["sha256"]}, ChecksumAlgorithm="SHA256")
        existing = remote_info(client, CSV_KEY)
    if existing != info:
        raise ValueError("CSV manifest HeadObject verification failed")
    return info


def stage_sprint(client, entries, stamps):
    from boto3.s3.transfer import TransferConfig

    serial = TransferConfig(use_threads=False, multipart_threshold=PART_SIZE,
                            preferred_transfer_client="classic")
    parallel = TransferConfig(max_concurrency=WORKERS, multipart_threshold=PART_SIZE,
                              multipart_chunksize=PART_SIZE,
                              preferred_transfer_client="classic")
    ordered = sorted(entries, key=lambda key: (entries[key][1]["size"], key))
    counts = Counter()

    def upload_one(key, config):
        try:
            status = stage_object(client, key, *entries[key], stamps[key], config)
        except Exception as exc:
            print(f"error {key} {safe_error(exc)}", flush=True)
            return "error"
        if status != "matched":
            print(f"{status} {key}", flush=True)
        return status

    small = [key for key in ordered if entries[key][1]["size"] < PART_SIZE]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for status in pool.map(lambda key: upload_one(key, serial), small):
            counts[status] += 1
            if sum(counts.values()) % 500 == 0:
                print(f"progress {dict(counts)}", flush=True)
    for key in ordered[len(small):]:
        print(f"large {key} {entries[key][1]['size']}", flush=True)
        counts[upload_one(key, parallel)] += 1
    return counts


def safe_error(exc):
    from botocore.exceptions import ClientError

    name = type(exc).__name__
    if isinstance(exc, ClientError):
        code = exc.response["Error"].get("Code", "")
        if code in {"403", "AccessDenied", "InvalidAccessKeyId", "ExpiredToken",
                    "SignatureDoesNotMatch", "SlowDown", "412", "PreconditionFailed"}:
            return f"{name} ({code})"
    return name


def verify_sources(entries):
    stamps = {}
    for key, (source, info) in entries.items():
        stamp = source_stamp(source)
        if fingerprint(source) != info or source_stamp(source) != stamp:
            raise ValueError("input changed after manifest creation")
        stamps[key] = stamp
    return stamps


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
    if apply_aws:
        if args.bucket != BUCKET:
            parser.error(f"--yes-spend requires the existing sprint bucket {BUCKET}")
        entries = {key: entry for key, entry in entries.items() if key.startswith("raw/")}
        stamps = verify_sources(entries)
        print(json.dumps({"objects": len(entries), "reserve_usd": str(amount)}), flush=True)
        try:
            client = sprint_client()
            remote_info(client, min(entries, key=lambda key: entries[key][1]["size"]))
            counts = stage_sprint(client, entries, stamps)
            print(json.dumps({"head_results": counts}), flush=True)
            if counts["matched"] != len(entries):
                raise SystemExit("raw object verification incomplete")
            print(json.dumps({"manifest": publish_csv(client, entries)}), flush=True)
        except Exception as exc:
            raise SystemExit(safe_error(exc)) from None
        return
    elif args.apply_local:
        verify_sources(entries)
        stage(LocalStorage(args.local_store), entries)
    print(json.dumps({"objects": len(entries), "reserve_usd": str(amount),
                      "applied": apply_aws or args.apply_local}))


if __name__ == "__main__":
    main()
