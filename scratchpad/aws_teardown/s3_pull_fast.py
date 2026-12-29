import csv
import hashlib
import multiprocessing as mp
import os
import secrets
import stat
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextlib import closing, contextmanager
from pathlib import Path

import boto3
from botocore.config import Config

B = "coin-sprint-302263081555-apne2"
DATA = Path("/home/noroot/CODE/Coin_Trade/trading_data")
HEADER = ("key", "size", "etag", "verified")
OK = ("md5", "size", "dir_marker")


def destination(create=False):
    if os.environ.get("TRADING_DATA_DIR") != str(DATA) or DATA.resolve(strict=True) != Path("/mnt/hdd2tb/trading_data"):
        raise ValueError("unexpected data root")
    archive = DATA / "aws_archive"
    if create:
        archive.mkdir(exist_ok=True)
    if archive.is_symlink() or not archive.is_dir():
        raise ValueError("unsafe archive")
    return archive / B


def client():
    return boto3.session.Session().client("s3", region_name="ap-northeast-2",
        config=Config(max_pool_connections=24, retries={"max_attempts": 10, "mode": "adaptive"}))


def listing(s3):
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=B):
        for obj in page.get("Contents", []):
            yield obj["Key"], obj["Size"], obj["ETag"].strip('"')


def marker(key, size):
    if not key or "\0" in key or any(p in ("", ".", "..") for p in key.removesuffix("/").split("/")):
        raise ValueError("UNSAFE_KEY")
    if key.endswith("/") and size:
        raise ValueError("UNSAFE_KEY")
    return key.endswith("/")


@contextmanager
def parent(dest, key, create=False):
    # Anchor each lookup to an open directory, including the final publish.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(dest, flags)
    try:
        *parts, name = key.split("/")
        for part in parts:
            if create:
                try:
                    os.mkdir(part, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, name
    finally:
        os.close(fd)


def matches(fd, name, size, etag=None):
    try:
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("UNSAFE_KEY")
    if info.st_size != size:
        return False
    if etag is None or "-" in etag:
        return True
    digest = hashlib.md5()
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd), "rb") as f:
        for chunk in iter(lambda: f.read(262144), b""):
            digest.update(chunk)
    return digest.hexdigest() == etag


def pull(obj):
    key, size, tag = obj
    try:
        if marker(key, size):
            return "dir_marker"
        status = "size" if "-" in tag else "md5"
        with parent(_dest, key, True) as (fd, name):
            if matches(fd, name, size, tag):
                return status
            tmp = ".pull-" + secrets.token_hex(16)
            raw = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd)
            try:
                with os.fdopen(raw, "wb") as out, closing(_s3.get_object(
                        Bucket=B, Key=key, IfMatch=f'"{tag}"')["Body"]) as body:
                    while chunk := body.read(262144):
                        out.write(chunk)
                if not matches(fd, tmp, size, tag):
                    return "MISMATCH"
                os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
                tmp = None
            finally:
                if tmp:
                    os.unlink(tmp, dir_fd=fd)
            return status
    except Exception as exc:
        return f"ERROR {type(exc).__name__} {str(exc)[:120]}"


def init(factory, dest, threads):
    global _s3, _dest, _pool
    _s3, _dest, _pool = factory(), dest, ThreadPoolExecutor(threads)


def batch(items):
    return list(_pool.map(pull, items))


def run(dest, factory=client, processes=8, threads=24):
    items = list(listing(factory()))
    total = len(items)
    print("listed", total, "objects", round(sum(x[1] for x in items)/1e9, 3), "GB", flush=True)
    dest.mkdir(exist_ok=True)
    if dest.is_symlink():
        raise ValueError("unsafe destination")
    n = bad = 0
    start = time.monotonic()
    width = threads * 4
    pending = {}
    with tempfile.NamedTemporaryFile("w", dir=dest.parent, newline="", delete=False) as f, \
            ProcessPoolExecutor(processes, mp_context=mp.get_context("spawn"),
                                initializer=init, initargs=(factory, dest, threads)) as pool:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        pos = 0
        while pos < total or pending:
            while pos < total and len(pending) < processes * 2:
                block = items[pos:pos + width]
                pending[pool.submit(batch, block)] = block
                pos += width
            for job in wait(pending, return_when=FIRST_COMPLETED).done:
                for obj, result in zip(pending.pop(job), job.result(), strict=True):
                    writer.writerow((*obj, result))
                    n += 1
                    bad += result not in OK
                    if n % 5000 == 0:
                        rate = n / (time.monotonic() - start)
                        print(f"progress {n}/{total} bad {bad} {rate:.1f}/s ETA {(total-n)/rate:.0f}s", flush=True)
    os.replace(f.name, str(dest) + ".manifest.csv")
    print("DONE total", n, "bad", bad, flush=True)
    return int(bool(bad))


if __name__ == "__main__":
    raise SystemExit(run(destination(True)))
