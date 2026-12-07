"""BA3 phase publication and verified restart."""
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile

import pyarrow.parquet as pq

from research_paths import require_within_trading_data


def atomic_json(path, value):
    path = require_within_trading_data(path)
    with tempfile.NamedTemporaryFile(prefix=path.name + ".", suffix=".pending",
                                     dir=path.parent, delete=False) as stream:
        stream.write(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    Path(stream.name).replace(path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def artifact_info(path):
    path = require_within_trading_data(path)
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(sha256=checksum, bytes=path.stat().st_size,
                rows=pq.ParquetFile(path).metadata.num_rows)


def validate_artifacts(out, artifacts):
    for name, info in artifacts.items():
        if Path(name).name != name or artifact_info(out / name) != info:
            raise ValueError(f"BA3 checkpoint artifact mismatch: {name}")


@contextmanager
def run_lock(out, identity):
    out.mkdir(exist_ok=True)
    lock = require_within_trading_data(out / "ba3_run.lock")
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "rb") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        marker = require_within_trading_data(out / "ba3_identity.json")
        if marker.exists():
            if json.loads(marker.read_bytes()) != identity:
                raise ValueError("BA3 output belongs to another configuration or code version")
        else:
            for entry in out.iterdir():
                if entry != lock and not entry.name.startswith("ba3_identity.json."):
                    raise ValueError("BA3 output already contains unversioned artifacts")
            atomic_json(marker, identity)
        yield


class Checkpoints:
    def __init__(self, out, cell_writer, terrain_writer, clean):
        self.out = out
        self.cell_writer = cell_writer
        self.terrain_writer = terrain_writer
        self.clean = clean
        self.artifacts = {}
        self.number = 0

    def phase(self, compute):
        tag = f"{self.number:06d}"
        self.number += 1
        checkpoint = require_within_trading_data(self.out / f"ba3_phase_{tag}.json")
        if checkpoint.exists():
            phase = json.loads(checkpoint.read_bytes())
            validate_artifacts(self.out, phase["artifacts"])
        else:
            with ExitStack() as stack:
                cells = stack.enter_context(self.cell_writer(f"ba3_cells_{tag}"))
                terrain_writer = stack.enter_context(self.terrain_writer(f"ba3_terrain_{tag}"))
                result = compute(cells, terrain_writer)
            phase = dict(result=result, artifacts={
                path.name: artifact_info(path) for path in cells.parts + terrain_writer.parts
            })
            phase = self.clean(phase)
            atomic_json(checkpoint, phase)
        self.artifacts.update(phase["artifacts"])
        return phase["result"]


