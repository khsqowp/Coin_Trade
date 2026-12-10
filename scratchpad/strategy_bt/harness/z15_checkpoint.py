"""Create an upload snapshot of closed Z12 parts without copying their payloads."""
import argparse
import json
from pathlib import Path

from ba5_common import atomic, data, encode
from z12_standalone_run import read


def stage(results, staging):
    results, staging = map(data, (results, staging))
    binding = results / "z12_binding.json"
    if not binding.exists():
        return
    staging.mkdir(parents=True, exist_ok=True)
    atomic(staging / binding.name, read(binding, 16 * 1024**2))
    completed = 0
    for part in sorted(results.glob("z8_*.parquet")):
        sidecar = part.with_suffix(".receipt.json")
        saved = json.loads(read(sidecar, 8192))
        for src in (sidecar, part):
            dest = data(staging / src.name)
            if not dest.exists():
                dest.hardlink_to(data(src))
        completed += saved["cells"]
    progress = encode({"completed_cells": completed})
    atomic(results / "progress.json", progress)
    atomic(staging / "progress.json", progress)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("staging", type=Path)
    args = parser.parse_args()
    stage(args.results, args.staging)
