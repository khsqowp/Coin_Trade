"""Immutable object operations shared by the local and S3 adapters."""
import base64
from hashlib import file_digest
import os
from pathlib import Path
import re
import shutil
from tempfile import NamedTemporaryFile

from common import AwsError, BUCKET_PATTERN, STAGED_BUCKET, validated, workspace


def object_key(key):
    return validated(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*", key)


def fingerprint(path):
    with path.open("rb") as source:
        checksum = file_digest(source, "sha256").hexdigest()
        return {"size": os.fstat(source.fileno()).st_size, "sha256": checksum}


def checksum64(info):
    return base64.b64encode(bytes.fromhex(info["sha256"])).decode()


class LocalStorage:
    def __init__(self, root):
        self.root = workspace(root)

    def head(self, key):
        path = workspace(self.root / object_key(key))
        return fingerprint(path) if path.is_file() else None

    def put(self, key, source, info):
        path = workspace(self.root / object_key(key))
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent) as temp:
            shutil.copyfile(source, temp.name)
            if fingerprint(Path(temp.name)) != info:
                raise ValueError("input changed during copy")
            try:
                os.link(temp.name, path)
            except FileExistsError:
                return False
            return True

    def get(self, key, destination):
        source = workspace(self.root / object_key(key))
        with source.open("rb") as reader, workspace(destination).open("xb") as writer:
            shutil.copyfileobj(reader, writer)


class S3Storage:
    def __init__(self, aws, bucket):
        self.aws = aws
        self.bucket = bucket if bucket == STAGED_BUCKET else validated(BUCKET_PATTERN, bucket)
        self.owner = self.bucket.split("-")[-2]

    def call(self, action, key, *options):
        return self.aws.call("s3api", action, "--bucket", self.bucket,
                             "--expected-bucket-owner", self.owner,
                             "--key", object_key(key), *options)

    def head(self, key, *, expected=None):
        try:
            result = self.call("head-object", key, "--checksum-mode", "ENABLED")
        except AwsError as exc:
            if exc.code in {"404", "NotFound", "NoSuchKey"}:
                return None
            raise
        sha = result.get("Metadata", {}).get("sha256", "")
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError("missing remote sha256 metadata")
        info = {"size": result["ContentLength"], "sha256": sha}
        service_sha = result.get("ChecksumSHA256")
        if expected is not None and info != expected:
            raise ValueError("remote object does not match pinned size and SHA-256")
        if service_sha != checksum64(info):
            # Lane H used CRC32 for raw uploads. The smoke caller pins and
            # hashes the entire downloaded object before publishing a receipt.
            if (expected is None or service_sha is not None
                    or self.bucket != STAGED_BUCKET or not key.startswith("raw/")):
                raise ValueError("remote service checksum does not match metadata")
        return info

    def put(self, key, source, info):
        try:
            self.call("put-object", key, "--body", source, "--if-none-match", "*",
                      "--server-side-encryption", "AES256",
                      "--metadata", f"sha256={info['sha256']}",
                      "--checksum-algorithm", "SHA256",
                      "--checksum-sha256", checksum64(info))
        except AwsError as exc:
            if exc.code in {"412", "PreconditionFailed"}:
                return False
            raise
        return True

    def get(self, key, destination):
        path = workspace(destination)
        if path.exists():
            raise FileExistsError(path)
        self.call("get-object", key, "--checksum-mode", "ENABLED", str(path))


def publish(storage, key, source, info):
    existing = storage.head(key)
    if existing is None:
        storage.put(key, source, info)
        existing = storage.head(key)
    if existing != info:
        raise ValueError("object verification failed")
