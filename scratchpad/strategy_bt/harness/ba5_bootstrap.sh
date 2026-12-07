#!/usr/bin/env bash
# EC2 user data. The launcher prepends arguments from its validated plan.
set -euo pipefail
[[ $# == 6 && "$4" =~ ^ba5-[a-z0-9-]{1,48}$ && "$5" =~ ^[0-9]+$ ]]
trap '/sbin/shutdown -P now' EXIT
repo=/home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR="$repo/trading_data"
[[ $(readlink "$TRADING_DATA_DIR") == /mnt/hdd2tb/trading_data ]]
[[ $(realpath "$TRADING_DATA_DIR") == /mnt/hdd2tb/trading_data ]]
[[ -d "$TRADING_DATA_DIR" && -x "$repo/.venv/bin/python" ]]
remaining=$(( $5 - $(date +%s) ))
[[ $remaining -gt 0 ]]
# Independent watchdog, even if the Python worker or cloud-init hangs.
systemd-run --quiet --unit="ba5-poweroff-$4" --on-active="${remaining}s" /sbin/shutdown -P now
cd "$repo"
runtime="$TRADING_DATA_DIR/cache/ba5_worker/$4"
[[ ! -L "$TRADING_DATA_DIR/cache" && ! -L "$TRADING_DATA_DIR/cache/ba5_worker" ]]
mkdir -p "$TRADING_DATA_DIR/cache/ba5_worker"
mkdir -m 700 "$runtime"
export TMPDIR="$runtime" XDG_CACHE_HOME="$runtime" NUMBA_CACHE_DIR="$runtime"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
.venv/bin/python -B - "$@" <<'PY'
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import sys
import tarfile

import boto3
from botocore.config import Config

region, bucket, owner, run, _, checksum = sys.argv[1:]
s3 = boto3.client("s3", region_name=region,
                  config=Config(connect_timeout=5, read_timeout=15, retries={"total_max_attempts": 2}))
obj = s3.get_object(Bucket=bucket, Key=f"ba5/{run}/input/code.tar", ExpectedBucketOwner=owner)
with obj["Body"] as body:
    blob = body.read(16 * 1024**2 + 1)
if len(blob) > 16 * 1024**2 or sha256(blob).hexdigest() != checksum:
    raise ValueError("code archive does not match approved SHA-256")
with tarfile.open(fileobj=BytesIO(blob)) as archive:
    for entry in archive:
        if entry.isdir():
            continue
        if not entry.isfile() or not re.fullmatch(
            r"scratchpad/strategy_bt/(harness|aws_sprint|orderblock_loop)/[A-Za-z0-9_]+\.(py|sh)", entry.name
        ):
            raise ValueError("unsafe code archive member")
        target = Path(entry.name)
        if any(p.is_symlink() for p in target.parents):
            raise ValueError("code parent is a symlink")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as out:
            out.write(archive.extractfile(entry).read())
PY
.venv/bin/python -B scratchpad/strategy_bt/harness/ba5_worker.py "$@"
