"""BA3 partial publication and deterministic global reconciliation."""
import json
import os
import sqlite3
from tempfile import TemporaryDirectory

import pyarrow.parquet as pq

from FX3_checkpoint import atomic_json, validate_artifacts
from research_paths import require_within_trading_data


def shard_spec(value):
    try:
        index, count = map(int, value.split("/"))
    except (AttributeError, ValueError):
        raise ValueError("shard must use zero-based i/N") from None
    if not 0 <= index < count:
        raise ValueError("shard must use zero-based i/N")
    return index, count


def shard_dir(out, index, count):
    return require_within_trading_data(out.with_name(f"{out.name}_shards_{count:06d}") / f"ba3_shard_{index:06d}")


def phase_path(out, number):
    return require_within_trading_data(out / f"ba3_phase_{number:06d}.json")


def produce(checkpoints, plan, index, count):
    for number in range(index, len(plan), count):
        checkpoints.number = number
        checkpoints.phase(plan[number][1])


def import_phases(out, plan, identity, count):
    """Read only committed partials. Publish identical phase files in global order."""
    for index in range(count):
        source = shard_dir(out, index, count)
        marker = require_within_trading_data(source / "ba3_partial.json")
        expected = dict(identity=identity, index=index, count=count,
                        phases=list(range(index, len(plan), count)))
        if not marker.is_file() or json.loads(marker.read_bytes()) != expected:
            raise ValueError(f"missing or incompatible BA3 partial {index}/{count}")
    for number in range(len(plan)):
        source = shard_dir(out, number % count, count)
        phase_file = phase_path(source, number)
        if not phase_file.is_file():
            raise ValueError(f"missing BA3 phase file: {number}")
        phase = json.loads(phase_file.read_bytes())
        if not isinstance(phase, dict) or not {"result", "artifacts"} <= set(phase):
            raise ValueError(f"malformed BA3 phase file: {number}")
        prefixes = (f"ba3_cells_{number:06d}_", f"ba3_terrain_{number:06d}_")
        if any(not name.startswith(prefixes) or not name.endswith(".parquet")
               for name in phase["artifacts"]):
            raise ValueError(f"artifact in wrong BA3 phase: {number}")
        validate_artifacts(source, phase["artifacts"])
        for name in phase["artifacts"]:
            target = require_within_trading_data(out / name)
            if not target.exists():
                os.link(require_within_trading_data(source / name), target)
        validate_artifacts(out, phase["artifacts"])
        checkpoint = phase_path(out, number)
        if not checkpoint.exists():
            atomic_json(checkpoint, phase)
        elif json.loads(checkpoint.read_bytes()) != phase:
            raise ValueError(f"conflicting BA3 phase: {number}")


def reconcile_rows(out, artifacts, expected):
    """Audit the global IDs with a disk-backed uniqueness constraint."""
    out = require_within_trading_data(out)
    if sum(info["rows"] for name, info in artifacts.items() if name.startswith("ba3_cells_")) != expected:
        raise ValueError("Parquet row count differs from trial denominator")
    with TemporaryDirectory(prefix="FX5_row_ids_", dir=out) as work:
        db = sqlite3.connect(require_within_trading_data(os.path.join(work, "ids.sqlite")))
        try:
            db.execute("PRAGMA temp_store = MEMORY")
            db.execute("CREATE TABLE rows (id TEXT NOT NULL PRIMARY KEY CHECK(length(id) > 0)) WITHOUT ROWID")
            for name in artifacts:
                if name.startswith("ba3_cells_"):
                    part = pq.ParquetFile(require_within_trading_data(out / name))
                    for batch in part.iter_batches(columns=["row_id", "counts_in_denominator"]):
                        if not all(value is True for value in batch.column(1).to_pylist()):
                            raise ValueError("BA3 row excluded from denominator")
                        db.executemany("INSERT INTO rows VALUES (?)",
                                       ((value,) for value in batch.column(0).to_pylist()))
            inserted = db.execute("SELECT COUNT(*) FROM rows").fetchone()[0]
            if inserted != expected:
                raise ValueError("reconciled BA3 row count differs from denominator")
        except sqlite3.IntegrityError as error:
            raise ValueError("duplicate or missing BA3 row ID") from error
        finally:
            db.close()
