import argparse
import csv
from pathlib import Path

from s3_pull_fast import B, HEADER, client, destination, listing, marker, matches, parent


def check_versioning(s3, confirmed=False):
    if confirmed:  # checked with another credential; this IAM user may not read versioning
        return
    status = s3.get_bucket_versioning(Bucket=B).get("Status")
    if status is not None:
        raise ValueError(f"versioning {status}")


def verified(s3, dest):
    path = Path(str(dest) + ".manifest.csv")
    if path.is_symlink() or dest.is_symlink():
        raise ValueError("unsafe path")
    rows = {}
    with path.open(newline="") as f:
        reader = csv.reader(f, strict=True)
        if tuple(next(reader)) != HEADER:
            raise ValueError("invalid manifest header")
        for key, size, tag, result in reader:
            if key in rows:
                raise ValueError(f"duplicate key {key!r}")
            rows[key] = (int(size), tag, result)
    objects = []
    changed = local = 0
    for key, size, tag in listing(s3):
        objects.append((key, tag))
        try:
            directory = marker(key, size)
            expected = "dir_marker" if directory else ("size" if "-" in tag else "md5")
            if not tag or rows.get(key) != (size, tag, expected):
                changed += 1
            elif not directory:
                with parent(dest, key) as (fd, name):
                    local += not matches(fd, name, size)
        except (ValueError, OSError):
            local += 1
    print(f"listed={len(objects)} manifest={len(rows)} unmatched={changed} local_bad={local}", flush=True)
    if changed or local:
        raise ValueError("verification failed")
    return objects


def run(s3, dest, yes=False, confirmed=False):
    deleted = 0
    try:
        check_versioning(s3, confirmed)
        objects = verified(s3, dest)
        if not yes:
            print("dry run")
            return 0
        check_versioning(s3, confirmed)
        for i in range(0, len(objects), 1000):
            batch = [{"Key": k, "ETag": f'"{t}"'} for k, t in objects[i:i+1000]]
            response = s3.delete_objects(Bucket=B, Delete={"Objects": batch})
            if errors := response.get("Errors"):
                raise RuntimeError(f"{len(errors)} delete errors, first {errors[0]!r}")
            if {x["Key"] for x in response["Deleted"]} != {x["Key"] for x in batch}:
                raise RuntimeError("incomplete delete response")
            deleted += len(batch)
        if next(listing(s3), None) is not None:
            raise RuntimeError("bucket still contains objects")
        for page in s3.get_paginator("list_multipart_uploads").paginate(Bucket=B):
            for upload in page.get("Uploads", []):
                s3.abort_multipart_upload(Bucket=B, Key=upload["Key"], UploadId=upload["UploadId"])
        s3.delete_bucket(Bucket=B)
        print(f"deleted {deleted} objects and bucket {B}")
        return 0
    except Exception as exc:
        print(f"STOP confirmed in completed batches={deleted} {type(exc).__name__} {exc}", flush=True)
        return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--versioning-off-confirmed", action="store_true")
    args = parser.parse_args()
    dest = destination()
    raise SystemExit(run(client(), dest, args.yes, args.versioning_off_confirmed))
