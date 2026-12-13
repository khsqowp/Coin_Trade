"""Time frozen RM2 inputs locally and size the production batch."""
from concurrent.futures import ProcessPoolExecutor
import heapq
from pathlib import Path
import time

from ba5_common import atomic, data, digest, encode
from z25_common import CHUNK, DEADLINE, DRAW, METHODS, load_bundle
from z25_extract import ROOT
from z25_run import Stream

CLOUD_WORKERS = 16
TARGET_SECONDS = int(5.5 * 3600)
REPEATS = 4


def measure(task):
    row, method = task
    stream = Stream(row, method)
    start = time.process_time()
    prefix = stream.draw()
    for _ in range(REPEATS - 1):
        stream.draw()
    elapsed = time.process_time() - start
    if prefix != row["prefix_exceedances"][METHODS.index(method)]:
        raise ValueError(f"historical prefix mismatch: {row['id']} {method}")
    return row["id"], method, elapsed / REPEATS


def plan(rates):
    slots = [0.0] * CLOUD_WORKERS
    for seconds in sorted((s for row in rates.values() for s in row.values()), reverse=True):
        heapq.heapreplace(slots, slots[0] + seconds)
    critical = max(slots)
    groups = min(2_000_000_000 // DRAW, int(TARGET_SECONDS / critical))
    if groups < 1 or groups * critical < 5 * 3600:
        raise ValueError("sizing outside the declared 5–6 hour window")
    return groups * DRAW, groups * critical


def main():
    job = data(ROOT / "job_r12")
    bundle, pin = load_bundle(job / "z25_inputs.json")
    tasks = [(row, method) for row in bundle["representatives"] for method in METHODS]
    if len(tasks) > 300:
        raise ValueError("too many local streams")
    started = time.monotonic()
    rates = {}
    with ProcessPoolExecutor(max_workers=2) as pool:
        for cid, method, seconds in pool.map(measure, tasks):
            rates.setdefault(cid, {})[method] = seconds
    paths, projected = plan(rates)
    batch = dict(bundle_sha256=pin, deadline_seconds=DEADLINE, paths_per_method=paths,
                 chunk_paths=CHUNK, cpu_seconds_per_draw=rates, modeled_compute_seconds=projected,
                 prereg_sha256=digest(Path(__file__).with_name("z25_prereg.md").read_bytes()),
                 local_workers=2, cloud_workers=CLOUD_WORKERS, modeled_cloud_core_speedup=1,
                 local_draws=len(tasks) * REPEATS, local_seconds=time.monotonic() - started,
                 measured_paths_per_cpu_second=DRAW * len(tasks) / sum(sum(r.values()) for r in rates.values()))
    atomic(job / "batch.json", encode(batch))
    print({k: v for k, v in batch.items() if k != "cpu_seconds_per_draw"}, flush=True)


if __name__ == "__main__":
    main()
