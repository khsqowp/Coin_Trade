"""Create a fixed-rank, at-most-56-cell TRAIN timing prefix."""
import json
from shutil import disk_usage
from time import monotonic, process_time

from ba5_common import atomic, data, digest, encode
from z12_standalone_run import Deadline, check_existing, part_paths, read, receipt
from z24_sources import root as predecessor
from z26_data import MIB, PINS, SNAPSHOT, root
from z26_design import select
from z26_run import prepare

CELLS = 56
MAX_DECLARATION = 16 * MIB


def selection():
    points, settings = select()
    if len(points) < CELLS // 7:
        raise ValueError("insufficient preregistered coordinates")
    return points, settings


def source_files():
    return {name: read(predecessor() / "job_r11" / name if name == SNAPSHOT else
                       data("cache/hx_coin_intraday/M5_v1_" + name.split("_")[-1]), cap)
            for name, (_, cap) in PINS.items()}


def spec(points, blobs):
    return dict(run="r13", deadline_seconds=28800, shards=256, points=points,
                inputs={name: dict(bytes=len(raw), sha256=digest(raw)) for name, raw in blobs.items()})


def measure():
    dst = data(root() / "measure")
    if disk_usage(root().parent).free < 40 * 1024**3:
        raise ValueError("requires 40 GiB disk headroom")
    dst.mkdir(parents=True, exist_ok=True)
    points, bases = selection()
    print(f"{bases} cross-KEEP bases, {len(points)} clock-lifted settings", flush=True)
    blobs = source_files()
    batch = spec(points[:CELLS // 7], blobs)
    for name, raw in blobs.items():
        if not (dst / name).exists():
            atomic(dst / name, raw)
    run, = prepare(dst, batch, Deadline(3600))
    atomic(dst / "batch.json", encode(batch))
    for group in range(run.grid.groups):
        part, side = part_paths(dst, run, group)
        if part.exists():
            check_existing(dst, run, group)
            saved = json.loads(read(side, 8192))
        else:
            cpu, wall = process_time(), monotonic()
            raw = run.evaluate_group(group)
            saved = receipt(run, group, raw, process_time() - cpu, monotonic() - wall)
            atomic(side, encode(saved))
            atomic(part, raw)
        print(f"group {group}: {saved['cells']} cells, CPU {saved['cpu_seconds']:.3f}s, "
              f"failed {len(saved['failed_ids'])}", flush=True)
        if saved["failed_ids"]:
            raise ValueError("measurement contains failed cells")


if __name__ == "__main__":
    measure()
