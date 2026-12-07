"""Read-only historical metadata and RM3 smoke seed import."""
import argparse
import json
import os
from pathlib import Path

from rm3_registry import (data_path, require_trading_data_dir, row, write_rows)
from research_paths import REPO_ROOT, require_within_repository

LEGACY = REPO_ROOT / "docs/research/registry.jsonl"
SMOKE = Path("cache/rm3_smoke_20261207.json")
OUTPUT = Path("cache/rm3_backfill_20261207.parquet")


def legacy_rows():
    source = require_within_repository(LEGACY)
    seen = set()
    with source.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            item = json.loads(line)
            key = item["id"]
            if type(key) is not int or key < 1 or key in seen:
                raise ValueError("invalid or duplicate legacy registry ID")
            seen.add(key)
            # Preserve the research-level verdict, including historical PASS.
            # No complete cell identities are published by this source.
            yield row("legacy_research", "docs/research/registry.jsonl",
                      status=item["verdict"], identity=f"legacy:{key}", payload=item)


def session_row():
    source = data_path(SMOKE, ".json")
    with source.open(encoding="utf-8") as handle:
        item = json.load(handle)
    if (item["schema"] != "rm3/smoke-v1" or item["scope"] != "synthetic"
            or type(item["cells_counted_in_denominator"]) is not int
            or item["cells_counted_in_denominator"] != 0):
        raise ValueError("expected the zero-admission RM3 smoke")
    return row("session_summary", SMOKE.as_posix(), status=item["status"],
               identity="session:RM3:20261207", payload=item)


def backfill(output):
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    target = data_path(output, ".parquet")
    historical = list(legacy_rows())
    seed = session_row()
    return write_rows(target, [*historical, seed]) | {
        "legacy_records": len(historical), "session_records": 1,
        "cells_counted_in_denominator": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    print(json.dumps(backfill(parser.parse_args().out), sort_keys=True))
