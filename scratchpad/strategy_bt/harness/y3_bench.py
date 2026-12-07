"""Y3 benchmark of the real K3 evaluate path on coin and US ETF TRAIN inputs.

Measures per-cell wall and CPU time for base, cost-2x and +1-bar-delay scenarios with 12
forked workers that share one parent load, the 1,000-shift circular null (k3_pilot.null_test),
worker peak RSS, and Parquet and ledger bytes per row (via y3_batch.write_part). Output is a
JSON in trading_data; the report table is written from it. Read-only on market data.
"""
import json
import multiprocessing as mp
import os
import resource
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean, median, quantiles

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "orderblock_loop"))
import k3_pilot as k  # noqa: E402
import y3_batch as bt  # noqa: E402
from research_paths import create_exclusive_data_file, require_trading_data_dir  # noqa: E402
from rm0_contract import ParamAxis  # noqa: E402
from rm3_registry import Space  # noqa: E402
from s1_search import canonical, cell_id  # noqa: E402

AXES = {"lookback": ParamAxis(5, 60, 5, int), "threshold": ParamAxis(-2., 2., 0.5, float)}  # K2 declared lattices
SCENARIOS = (("base", 1, 1), ("cost2", 2, 1), ("delay1bar", 1, 2))
NULL_CANDIDATES = 12
WORKERS = 12
STATE = {}


def load(market):
    """One parent load. Workers forked afterwards share these pages copy-on-write."""
    start = time.perf_counter()
    panels, _, _ = k.data_for(market)
    benches, labels, primary = k.references(market)
    STATE["ev"] = k.Evaluator(market, panels, benches, labels, primary, k.tree_factory(market),
                              k.FEES[market], start=253 if market == "us" else 0)
    STATE["market"] = market
    return time.perf_counter() - start


def _peak_rss_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def _cell(task):
    tag, cell = task
    wall0, cpu0 = time.perf_counter(), time.process_time()
    try:
        out = STATE["ev"](cell)
        evidence = canonical({key: value for key, value in out.items() if key not in ("nav", "dates")})
        status, error = "ok", None
    except Exception as exc:  # an unscored cell stays in the ledger as failed
        evidence, status, error = "", "failed", f"{type(exc).__name__}: {str(exc)[:200]}"
    return {"scenario": tag, "id": cell_id(cell), "status": status, "error": error,
            "evidence": evidence, "wall": time.perf_counter() - wall0,
            "cpu": time.process_time() - cpu0, "rss_mb": _peak_rss_mb()}


def _null(cell):
    wall0, cpu0 = time.perf_counter(), time.process_time()
    result = k.null_test(STATE["ev"], cell)
    return {"status": result["status"], "paths": result.get("paths"),
            "wall": time.perf_counter() - wall0, "cpu": time.process_time() - cpu0,
            "rss_mb": _peak_rss_mb()}


def _all_params():
    space = Space(AXES)
    return [space.params_at(i) for i in range(space.total)]


def run_market(market, pool):
    load_seconds = load(market)
    params = _all_params()
    tasks = [(tag, {**p, "cost": c, "delay": d}) for p in params for tag, c, d in SCENARIOS]
    start = time.perf_counter()
    cells = list(pool.map(_cell, tasks, chunksize=4))
    elapsed = time.perf_counter() - start
    nulls = list(pool.map(_null, [{**p, "cost": 1, "delay": 1} for p in params[:NULL_CANDIDATES]]))
    rows = [{"ordinal": i, "id": c["id"], "status": c["status"], "error": c["error"],
             "evidence": c["evidence"]} for i, c in enumerate(cells)]
    part_dir = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR")) / "y3_bench_20261208"
    (part_dir / market / "parts").mkdir(parents=True, exist_ok=True)
    bt.write_part(part_dir / market, 0, rows, "y3_bench_20261208")
    part = bt.part_path(part_dir / market, 0)
    ledger_bytes = sum(len(canonical({"ordinal": r["ordinal"], "id": r["id"], "status": r["status"],
                                      "error": r["error"], "evidence": r["evidence"],
                                      "counts_in_denominator": True})) + 1 for r in rows)
    cpu = [c["cpu"] for c in cells]
    wall = [c["wall"] for c in cells]
    def summary(subset):
        cpus = [c["cpu"] for c in subset]
        return {"cells": len(subset), "cpu_mean_s": mean(cpus), "cpu_median_s": median(cpus),
                "cpu_p90_s": quantiles(cpus, n=10)[-1], "wall_mean_s": mean(c["wall"] for c in subset)}
    by_scenario = {tag: summary([c for c in cells if c["scenario"] == tag])
                   for tag, _, _ in SCENARIOS}
    return {
        "market": market, "load_seconds": load_seconds, "param_points": len(params),
        "cells_total": len(cells), "cells_failed": sum(c["status"] == "failed" for c in cells),
        "errors": sorted({c["error"] for c in cells if c["error"]})[:5],
        "elapsed_s": elapsed, "throughput_cells_per_s": len(cells) / elapsed,
        "wall_per_cell_effective_s": elapsed / len(cells),
        "all_cells": summary(cells),
        "by_scenario": by_scenario,
        "peak_worker_rss_mb": max(c["rss_mb"] for c in cells),
        "parent_rss_mb": _peak_rss_mb(),
        "null_1000_shift": {"runs": len(nulls), "statuses": sorted({n["status"] for n in nulls}),
                            "cpu_mean_s": mean(n["cpu"] for n in nulls),
                            "cpu_max_s": max(n["cpu"] for n in nulls),
                            "wall_mean_s": mean(n["wall"] for n in nulls)},
        "bytes_per_row_parquet": part.stat().st_size / len(rows),
        "bytes_per_row_ledger_jsonl": ledger_bytes / len(rows),
        "evidence_bytes_mean": mean(len(r["evidence"]) for r in rows),
        "loadavg_end": os.getloadavg(),
    }


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if Path.cwd() != HERE.parents[2]:
        raise RuntimeError("run from the repository root")
    out = {"interface": "y3_bench/v1", "workers": WORKERS, "markets": {},
           "loadavg_start": os.getloadavg(), "notes": [
               "TRAIN inputs only: coin 2020-11-01..2023-11-01 and US 2005-11-18..2018-10-26 "
               "via k3_pilot.data_for/references", "bootstrap nulls from rm2_null not timed"]}
    for market in ("coin", "us"):
        with ProcessPoolExecutor(max_workers=WORKERS, mp_context=mp.get_context("fork")) as pool:
            out["markets"][market] = run_market(market, pool)
        print(market, out["markets"][market]["elapsed_s"], flush=True)
    raw = (json.dumps(out, indent=2, allow_nan=False) + "\n").encode()
    target = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR")) / "y3_bench_20261208.json"
    with os.fdopen(create_exclusive_data_file(target), "wb") as stream:
        stream.write(raw)
    print(target, flush=True)


if __name__ == "__main__":
    main()
