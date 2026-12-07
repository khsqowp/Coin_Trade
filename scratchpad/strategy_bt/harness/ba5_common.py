"""BA5 allowlist, immutable inputs and shared S3 protocol."""
from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import os
import re
import sys
import struct

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SPRINT = HERE.parent / "aws_sprint"
sys.path[:0] = [str(HERE.parent / "orderblock_loop"), str(SPRINT)]
from research_paths import require_trading_data_dir, require_within_trading_data

CUTOFF = {"crypto": "2023-11-06", "us": "2018-10-26", "kr": "2018-10-26"}
SCOPE = "TRAIN_ONLY_NOT_G"
PART = re.compile(r"ba1_part_[0-9]{8}\.parquet")
MAX_INPUT = 512 * 1024**2
MAX_PART = 128 * 1024**2


def data(path):
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    return require_within_trading_data(Path(path))


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(blob):
    return sha256(blob).hexdigest()


def train_cutoff(config):
    end = config["train_end"]
    if date.fromisoformat(end).isoformat() != end or end > CUTOFF[config["market"]]:
        raise ValueError("TRAIN cutoff exceeded")
    return date.fromisoformat(end)


def footer(source, limit):
    """Read Parquet metadata only. Reject ambiguous date columns/statistics."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    size = source.seek(0, os.SEEK_END)
    if size < 12:
        raise ValueError("truncated Parquet")
    source.seek(0)
    if source.read(4) != b"PAR1":
        raise ValueError("invalid Parquet header")
    source.seek(-8, os.SEEK_END)
    trailer = source.read(8)
    length, magic = struct.unpack("<I4s", trailer)
    if magic != b"PAR1" or not 0 < length <= min(size - 12, 16 * 1024**2):
        raise ValueError("invalid or oversized Parquet metadata")
    source.seek(-8 - length, os.SEEK_END)
    # ParquetFile normally prefetches the tail, which can include row pages.
    parquet = pq.ParquetFile(BytesIO(b"PAR1" + source.read(length) + trailer))
    schema = parquet.schema_arrow
    if schema.names.count("date") != 1 or schema.field("date").type != pa.date32():
        raise ValueError("panel requires one date32 close-day column")
    if parquet.schema.names.count("date") != 1 or not parquet.metadata.num_rows:
        raise ValueError("panel has an ambiguous date leaf or no rows")
    index = parquet.schema.names.index("date")
    earliest, latest = limit, date.min
    for group in range(parquet.num_row_groups):
        col = parquet.metadata.row_group(group).column(index)
        stats = col.statistics
        if (col.path_in_schema != "date" or stats is None or not stats.has_min_max
                or stats.null_count != 0 or stats.min > stats.max or stats.max > limit):
            raise ValueError("panel TRAIN date statistics missing or out of bounds")
        earliest, latest = min(earliest, stats.min), max(latest, stats.max)
    return dict(rows=parquet.metadata.num_rows, min_close=str(earliest), max_close=str(latest))


def panel_snapshot(config):
    limit = train_cutoff(config)
    entry = config["panel"]
    rel = Path(entry["path"])
    if rel.is_absolute() or Path("cache/ba1_inputs") not in rel.parents or rel.suffix != ".parquet":
        raise ValueError("only a prepared relative BA1 TRAIN Parquet is accepted")
    path = data(rel)
    with path.open("rb", buffering=0) as handle:
        if not 0 < os.fstat(handle.fileno()).st_size <= MAX_INPUT:
            raise ValueError("panel exceeds single-object staging limit")
        footer(handle, limit)
        handle.seek(0)
        blob = handle.read(MAX_INPUT + 1)
    if len(blob) > MAX_INPUT or digest(blob) != entry["sha256"]:
        raise ValueError("panel size or SHA-256 mismatch")
    return blob, footer(BytesIO(blob), limit)


def aws_clients(region, *services):
    import boto3
    from botocore.config import Config

    session = boto3.session.Session(region_name=region)
    options = Config(connect_timeout=5, read_timeout=15, retries={"total_max_attempts": 2})
    return tuple(session.client(service, config=options) for service in services)


class Store:
    def __init__(self, client, plan):
        self.client = client
        self.bucket = plan["bucket"]
        self.owner = plan["account"]
        self.prefix = f'ba5/{plan["run_id"]}/'

    def args(self, key):
        return dict(Bucket=self.bucket, Key=self.prefix + key, ExpectedBucketOwner=self.owner)

    def put(self, key, blob, *, exclusive=False):
        opts = {"IfNoneMatch": "*"} if exclusive else {}
        self.client.put_object(**self.args(key), Body=blob, ServerSideEncryption="AES256",
                               Metadata={"sha256": digest(blob)}, **opts)

    def get(self, key, limit=MAX_INPUT):
        response = self.client.get_object(**self.args(key))
        with response["Body"] as body:
            if response["ContentLength"] > limit:
                raise ValueError(f"oversized S3 object: {key}")
            blob = body.read(limit + 1)
        if len(blob) != response["ContentLength"] or digest(blob) != response["Metadata"]["sha256"]:
            raise ValueError(f"S3 object checksum mismatch: {key}")
        return blob

    def keys(self, sub=""):
        pages = self.client.get_paginator("list_objects_v2").paginate(
            Bucket=self.bucket, Prefix=self.prefix + sub, ExpectedBucketOwner=self.owner)
        for page in pages:
            for item in page.get("Contents", ()):
                yield item["Key"].removeprefix(self.prefix)


def atomic(path, blob):
    path = data(path)
    pending = data(path.with_name(path.name + ".ba5_pending"))
    with pending.open("wb") as handle:
        handle.write(blob)
        handle.flush()
        os.fsync(handle.fileno())
    pending.replace(path)
