"""Preregistered Z8 TRAIN transport timing. Twelve forked shard workers."""
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
import multiprocessing as mp
import json
import sys
import re
import shutil
import time

from ba5_common import data, encode, atomic
from z8_budget import RunBudget
from z8_k3_worker import Grid, Run, load_run
from rm3_registry import Component, Versions
from z8_collect_merge import bounded_read, merge

RUN = None


def shard(output, index):
    start = time.process_time()
    cells = RUN.shard(output, index, 12)
    return cells, time.process_time() - start


def existing_batch(root, market):
    choices = [data(path) for path in root.iterdir()
               if re.fullmatch("[a-f0-9]{64}", path.name) and path.is_dir()
               and next(data(path).glob(f"z8_{market}_[0-9]*.parquet"), None) is not None]
    if len(choices) > 1:
        raise ValueError("multiple resumable Z8 batches for market")
    return choices[0] if choices else None


def main():
    global RUN
    root = data("cache/z8_dryrun_20261208")
    if shutil.disk_usage(data(".")).free < 40 * 1024**3:
        raise RuntimeError("requires at least 40 GiB free")
    root.mkdir(parents=True, exist_ok=True)
    policy = dict(spot_usd_hour=".45", budget_usd="6", overhead_reserve_usd="2",
                  attempts=1, timeout_seconds=7200)
    budget = RunBudget.from_plan(policy, time.time() + 7199)
    for market, count in (("coin", 2000), ("us", 500)):
        if data(root / f"{market}_timing.json").exists():
            continue
        start = time.perf_counter()
        old = existing_batch(root, market)
        RUN = (verified_run(old, market, count, budget) if old else
               load_run(Grid(market, count), budget))
        load = time.perf_counter() - start
        output = data(root / RUN.batch)
        output.mkdir(exist_ok=True)
        start = time.perf_counter()
        with ProcessPoolExecutor(max_workers=12, mp_context=mp.get_context("fork")) as pool:
            stats = list(pool.map(partial(shard, output), range(12)))
        elapsed = time.perf_counter() - start
        files = [data(output / RUN.part(group)) for group in range(RUN.grid.groups)]
        parts = [RUN.decode(path.read_bytes(), group) for group, path in enumerate(files)]
        report = dict(market=market, batch=RUN.batch, cells=sum(map(len, parts)),
                      timed_cells=sum(n for n, _ in stats),
                      failures=sum(row["status"] == "failed" for part in parts for row in part),
                      cpu_seconds=sum(cpu for _, cpu in stats), elapsed_seconds=elapsed,
                      load_seconds=load, parquet_bytes=sum(path.stat().st_size for path in files),
                      workers=12)
        atomic(data(root / f"{market}_timing.json"), encode(report))
        print(report, flush=True)


def verified_run(output, market, count, budget):
    """Recreate the checkpoint plan using the saved validation version and pinned inputs."""
    from io import BytesIO
    import pyarrow.parquet as pq

    run = load_run(Grid(market, count), budget)
    parts = sorted(data(output).glob(f"z8_{market}_[0-9]*.parquet"))
    if not parts:
        raise ValueError("no completed Z8 checkpoints to reconcile")
    parquet = pq.ParquetFile(BytesIO(bounded_read(parts[0])))
    if not 1 <= parquet.metadata.num_rows <= run.grid.group_size:
        raise ValueError("invalid historical checkpoint size")
    version_row = parquet.read(columns=["versions"], use_threads=False).to_pylist()[0]
    versions = Versions(**{name: Component(**entry)
                           for name, entry in json.loads(version_row["versions"]).items()})
    if (replace(run.versions, validation=versions.validation) != versions
            or run.versions.validation.name != versions.validation.name):
        raise ValueError("historical Z8 run changed market, cost, accounting or benchmarks")
    return Run(run.grid, run.evaluate, versions, run.fingerprints, budget)


def merge_bench():
    root = data("cache/z8_dryrun_20261208")
    policy = dict(spot_usd_hour=".45", budget_usd="6", overhead_reserve_usd="2",
                  attempts=1, timeout_seconds=7200)
    budget = RunBudget.from_plan(policy, time.time() + 7199)
    # The interrupted batch preserved its original validation version and published parts.
    if next(root.glob("z8_coin_[0-9]*.parquet"), None) is not None:
        interrupted = verified_run(root, "coin", 2000, budget)
        report = merge([interrupted], root)
        print("interrupted", report["states"], report["written"], report["trial_ledger"], flush=True)
    for market, count in (("coin", 2000), ("us", 500)):
        receipt = json.loads(data(root / f"{market}_timing.json").read_bytes())
        if receipt["market"] != market or receipt["cells"] != count:
            raise ValueError("timing receipt differs from preregistration")
        output = data(root / receipt["batch"])
        run = verified_run(output, market, count, budget)
        if run.batch != receipt["batch"]:
            raise ValueError("timing receipt differs from Parquet batch")
        report = merge([run], output)
        print(market, report["states"], report["written"], report["trial_ledger"], flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--merge-only"]:
        merge_bench()
    elif len(sys.argv) == 1:
        main()
    else:
        raise SystemExit("usage: z8_bench.py [--merge-only]")
