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
# None when flat-packaged for Lambda (/var/task); code that needs the checkout calls repo_root().
REPO = HERE.parents[2] if len(HERE.parents) > 2 else None
SPRINT = HERE.parent / "aws_sprint"
sys.path[:0] = [str(HERE.parent / "orderblock_loop"), str(SPRINT)]
from research_paths import require_trading_data_dir, require_within_trading_data

CUTOFF = {"crypto": "2023-11-06", "us": "2018-10-26", "kr": "2018-10-26"}
SEALED_DATE = date(2026, 6, 1)
SCOPE = "TRAIN_ONLY_NOT_G"
RUN_ID = re.compile(r"ba5-[a-z0-9-]{1,48}")
PART = re.compile(r"ba1_part_[0-9]{8}\.parquet")
MAX_INPUT = 512 * 1024**2
MAX_PART = 128 * 1024**2
NUMERIC_PANEL_COLUMNS = frozenset({
    "open", "close", "high", "low", "volume", "qvol",
    "funding", "settle0", "settle8", "settle16", "active", "exit", "spot_close",
})
REQUIRED_PANEL_COLUMNS = frozenset({"date", "symbol"}) | (NUMERIC_PANEL_COLUMNS - {"spot_close"})
ALLOWED_PANEL_COLUMNS = frozenset({"date", "symbol"}) | NUMERIC_PANEL_COLUMNS


def repo_root():
    if REPO is None:
        raise RuntimeError("repository checkout is unavailable in this runtime")
    return REPO


def validate_run_id(run_id):
    if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
        raise ValueError(f"invalid BA5 run_id: {run_id!r}")
    return run_id


def data(path):
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    return require_within_trading_data(Path(path))


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(blob):
    return sha256(blob).hexdigest()


def train_cutoff(config):
    end = config["train_end"]
    if not isinstance(end, str) or date.fromisoformat(end).isoformat() != end or end > CUTOFF[config["market"]]:
        raise ValueError("TRAIN cutoff exceeded")
    parsed = date.fromisoformat(end)
    if parsed >= SEALED_DATE:
        raise ValueError("sealed date cutoff forbidden")
    return parsed


def _validate_panel_schema(parquet, *, require_all=False):
    import pyarrow as pa

    schema = parquet.schema_arrow
    names = list(schema.names)
    if len(names) != len(set(names)) or list(parquet.schema.names) != names:
        raise ValueError("panel schema has duplicate or nested columns")
    name_set = set(names)
    extra = name_set - ALLOWED_PANEL_COLUMNS
    if extra:
        raise ValueError(f"panel contains disallowed columns: {sorted(extra)}")
    if require_all:
        missing = REQUIRED_PANEL_COLUMNS - name_set
        if missing:
            raise ValueError(f"panel missing required BA1 columns: {sorted(missing)}")
    if names.count("date") != 1 or schema.field("date").type != pa.date32():
        raise ValueError("panel requires one date32 close-day column")
    for col_name in names:
        if col_name == "date":
            continue
        col_type = schema.field(col_name).type
        if col_name == "symbol":
            if not (pa.types.is_string(col_type) or pa.types.is_large_string(col_type)):
                raise ValueError("panel symbol column must be string")
        elif not (pa.types.is_floating(col_type) or pa.types.is_integer(col_type)
                  or pa.types.is_boolean(col_type)):
            raise ValueError(f"panel column {col_name!r} has non-numeric type: {col_type}")
    return names


def footer(source, limit, *, require_all=False):
    """Read Parquet metadata only. Reject disallowed columns and ambiguous/out-of-bounds dates."""
    import pyarrow.parquet as pq

    if not isinstance(limit, date) or limit >= SEALED_DATE:
        raise ValueError("invalid or sealed TRAIN cutoff")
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
    names = _validate_panel_schema(parquet, require_all=require_all)
    if parquet.schema.names.count("date") != 1 or not parquet.metadata.num_rows:
        raise ValueError("panel has an ambiguous date leaf or no rows")
    index = parquet.schema.names.index("date")
    earliest, latest = limit, date.min
    for group in range(parquet.num_row_groups):
        col = parquet.metadata.row_group(group).column(index)
        stats = col.statistics
        if (col.path_in_schema != "date" or stats is None or not stats.has_min_max
                or stats.null_count != 0 or stats.min > stats.max
                or stats.max > limit or stats.max >= SEALED_DATE):
            raise ValueError("panel TRAIN date statistics missing or out of bounds")
        earliest, latest = min(earliest, stats.min), max(latest, stats.max)
    return dict(rows=parquet.metadata.num_rows, min_close=str(earliest), max_close=str(latest),
                columns=names)


def verify_panel_dates(blob, limit, *, require_all=False):
    """Verify allowlisted schema and every decoded row date against TRAIN/sealed bounds."""
    import pyarrow.parquet as pq

    if not isinstance(limit, date) or limit >= SEALED_DATE:
        raise ValueError("invalid or sealed TRAIN cutoff")
    parquet = pq.ParquetFile(BytesIO(blob))
    names = _validate_panel_schema(parquet, require_all=require_all)
    if not parquet.metadata.num_rows:
        raise ValueError("panel has no rows")
    total_rows = 0
    earliest, latest = limit, date.min
    for batch in parquet.iter_batches(batch_size=65536, columns=["date"]):
        col = batch.column(0)
        if col.null_count != 0:
            raise ValueError("panel contains null close dates")
        for val in col.to_pylist():
            if not isinstance(val, date) or val > limit or val >= SEALED_DATE:
                raise ValueError("panel decoded date out of bounds")
            earliest = min(earliest, val)
            latest = max(latest, val)
            total_rows += 1
    if total_rows != parquet.metadata.num_rows:
        raise ValueError("panel decoded row count mismatch")
    return dict(rows=total_rows, min_close=str(earliest), max_close=str(latest), columns=names)


def panel_snapshot(config, *, require_all=False):
    limit = train_cutoff(config)
    entry = config["panel"]
    rel = Path(entry["path"])
    if (rel.is_absolute() or ".." in rel.parts
            or Path("cache/ba1_inputs") not in rel.parents or rel.suffix != ".parquet"):
        raise ValueError("only a prepared relative BA1 TRAIN Parquet is accepted")
    path = data(rel)
    if data("cache/ba1_inputs") not in path.parents:
        raise ValueError("resolved panel path escaped cache/ba1_inputs")
    with path.open("rb", buffering=0) as handle:
        if not 0 < os.fstat(handle.fileno()).st_size <= MAX_INPUT:
            raise ValueError("panel exceeds single-object staging limit")
        footer(handle, limit, require_all=require_all)
        handle.seek(0)
        blob = handle.read(MAX_INPUT + 1)
    if len(blob) > MAX_INPUT or digest(blob) != entry["sha256"]:
        raise ValueError("panel size or SHA-256 mismatch")
    meta = footer(BytesIO(blob), limit, require_all=require_all)
    row_meta = verify_panel_dates(blob, limit, require_all=require_all)
    if (meta.get("rows") != row_meta["rows"] or meta.get("min_close") != row_meta["min_close"]
            or meta.get("max_close") != row_meta["max_close"]):
        raise ValueError("panel footer statistics disagree with decoded row dates")
    return blob, row_meta


def verify_train_source(token, config, metadata=None):
    from ba5_authority import verify_train_source as verify
    return verify(token, config, metadata)


def aws_clients(region, *services, authority=None):
    from ba5_authority import Authority

    if type(authority) is not Authority or region != authority.claims["region"]:
        raise ValueError("AWS client requires validated BA5 approval")
    if authority.phase == "worker" and services != ("s3",):
        raise PermissionError("BA5 worker is restricted to S3")
    if authority.runtime == "lambda":
        if services != ("ec2", "sts"):
            raise PermissionError("BA5 watchdog requires only EC2 and STS")
    else:
        data(".")
    authority.revalidate()
    import boto3
    from botocore.config import Config

    credentials = {}
    if authority.phase != "worker":
        credentials = {name: os.environ.get(var) for name, var in (
            ("aws_access_key_id", "AWS_ACCESS_KEY_ID"),
            ("aws_secret_access_key", "AWS_SECRET_ACCESS_KEY"),
            ("aws_session_token", "AWS_SESSION_TOKEN"))}
        if not all(credentials.values()):
            raise ValueError("BA5 controller requires explicit short-lived AWS session credentials")
    session = boto3.session.Session(region_name=region, **credentials)
    options = Config(connect_timeout=5, read_timeout=15, retries={"total_max_attempts": 1})
    clients = []
    for service in services:
        authority.check()
        client = session.client(service, config=options)
        client.meta.events.register("before-parameter-build.*.*", authority.before_parameters)
        client.meta.events.register("before-send.*.*", authority.before_send)
        clients.append(client)
    return tuple(clients)


class Store:
    def __init__(self, client, plan):
        self.client = client
        self.bucket = plan["bucket"]
        self.owner = plan["account"]
        self.run_id = validate_run_id(plan["run_id"])
        self.prefix = f"ba5/{self.run_id}/"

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


def fetch_worker_approval(region, bucket, owner, run_id, pin):
    """Read the signed worker envelope object whose SHA-256 is pinned in user data.

    The pin is not a secret and the envelope is still verified by Authority, so this
    one raw read happens before an authority exists; it is restricted to a single key.
    """
    import boto3
    from botocore.config import Config

    if not isinstance(pin, str) or not re.fullmatch(r"[0-9a-f]{64}", pin):
        raise ValueError("worker approval pin must be a SHA-256 hex digest")
    client = boto3.session.Session(region_name=region).client(
        "s3", config=Config(connect_timeout=5, read_timeout=15, retries={"total_max_attempts": 1}))
    key = f"ba5/{validate_run_id(run_id)}/input/worker_approval.json"
    response = client.get_object(Bucket=bucket, Key=key, ExpectedBucketOwner=owner)
    with response["Body"] as body:
        blob = body.read(8193)
    if len(blob) > 8192 or digest(blob) != pin:
        raise ValueError("worker approval object differs from launch pin")
    return json.loads(blob)
