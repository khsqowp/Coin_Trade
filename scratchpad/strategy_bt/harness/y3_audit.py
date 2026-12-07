"""Y3 staged-vs-full audit on the real K3 TRAIN landscape (coin and US ETF, base scenario).

The K2 modules accept only their declared lattices (lookback 5..60 step 5, threshold -2..2
step 0.5), so the fine landscape is 108 real cells per market. The staged search starts from
a coarse lattice (lookback step 10, threshold step 1) and refines once by 2. The audit
compares its plateaus with full enumeration of the fine lattice, and checks the sampled
miss-rate estimator (s1_search.sample_audit) against the exact miss rate on the same cells.
Thresholds: 0 and the 50/75/90 percentiles of the market's own fine landscape, so the
validity test discriminates. Every cell is evaluated once; all searches reuse that table.
"""
import json
import multiprocessing as mp
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "orderblock_loop"))
import y3_axes as ax  # noqa: E402
import y3_bench as yb  # noqa: E402
from research_paths import create_exclusive_data_file, require_trading_data_dir  # noqa: E402
from rm0_contract import ParamAxis  # noqa: E402
from rm3_registry import Space  # noqa: E402
from s1_search import Recorder, canonical, cell_id, sample_audit  # noqa: E402

FINE = yb.AXES
COARSE = {"lookback": ParamAxis(5, 60, 10, int), "threshold": ParamAxis(-2., 2., 1., float)}
COARSE_STEP = {"lookback": 10, "threshold": 1.0}
DIVISORS = (1, 2)
SAMPLE_SIZES = (40, 80)
SEEDS = (1, 2, 3, 4, 5)
PERCENTILES = (50, 75, 90)


def _excess(cell):
    try:
        return yb.STATE["ev"](cell).get("excess_vs_benchmark")
    except Exception:  # unscored cell, kept as a None table entry
        return None


def _nearest_rank(values, pct):
    ordered = sorted(values)
    return ordered[int(pct / 100 * (len(ordered) - 1))]


def _one_threshold(label, minimum, fine, table, values):
    def make_recorder():
        def evaluate(cell):
            return {"excess_vs_benchmark": table[cell_id(dict(cell))]}
        return Recorder(evaluate)

    full = ax.full_enumeration(FINE, make_recorder(), min_excess=minimum)
    staged = ax.staged_search(COARSE, make_recorder(), divisors=DIVISORS, min_excess=minimum)
    staged_keys = {canonical(p["params"]) for p in staged["final_plateaus"]}
    full_keys = {canonical(p["params"]) for p in full["plateaus"]}
    valid_fine = [p for p, v in zip(fine, values) if v is not None and v >= minimum]
    covered = [any(all(abs(p[k] - v[k]) <= COARSE_STEP[k] * (1 + 1e-9) + 1e-12 for k in COARSE_STEP)
                   for v in staged["valid"]) for p in valid_fine]
    sampled = [sample_audit(FINE, make_recorder(), staged["valid"], declared_step=COARSE_STEP,
                            n=n, seed=seed, min_excess=minimum)["miss_rate"]
               for n in SAMPLE_SIZES for seed in SEEDS]
    exact = (covered.count(False) / len(covered)) if covered else None
    centers = []
    for n in SAMPLE_SIZES:
        for seed in SEEDS:
            rng = random.Random(seed)
            picks = [canonical(fine[rng.randrange(len(fine))]) for _ in range(n)]
            hits = [key for key in picks if key in full_keys]
            if hits:
                centers.append(sum(key not in staged_keys for key in hits) / len(hits))
    plateau_sampled = {"runs_with_centers": len(centers),
                       "miss_rate_mean": mean(centers) if centers else None,
                       "miss_rate_min": min(centers) if centers else None,
                       "miss_rate_max": max(centers) if centers else None}
    return {"label": label, "min_excess": minimum, "valid_fine": len(valid_fine),
            "full_plateaus": len(full_keys), "staged_plateaus": len(staged_keys),
            "staged_status": staged["status"], "staged_cells": staged["cells"],
            "missed_plateaus": len(full_keys - staged_keys),
            "missed_examples": [json.loads(k) for k in sorted(full_keys - staged_keys)][:6],
            "plateau_jaccard": ax.agreement(staged["final_plateaus"], full["plateaus"]),
            "exact_valid_miss_rate": exact,
            "sampled_miss_rate_mean": mean(sampled), "sampled_miss_rate_min": min(sampled),
            "sampled_miss_rate_max": max(sampled), "sampled_runs": len(sampled),
            "plateau_sampled": plateau_sampled}


def audit(market, pool):
    fine = [Space(FINE).params_at(i) for i in range(Space(FINE).total)]
    values = list(pool.map(_excess, fine))
    table = {cell_id(p): v for p, v in zip(fine, values)}
    finite = [v for v in values if v is not None]
    thresholds = [("ge_0", 0.0)] + [(f"p{q}", _nearest_rank(finite, q)) for q in PERCENTILES]
    return {"market": market, "fine_cells": len(fine), "fine_failed": values.count(None),
            "fine_excess_min": min(finite), "fine_excess_max": max(finite),
            "fresh_evaluations": len(table),
            "thresholds": [_one_threshold(label, t, fine, table, values) for label, t in thresholds]}


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if Path.cwd() != HERE.parents[2]:
        raise RuntimeError("run from the repository root")
    out = {"interface": "y3_audit/v3", "coarse": {k: v.step for k, v in COARSE.items()},
           "fine": {k: v.step for k, v in FINE.items()}, "markets": {}}
    for market in ("coin", "us"):
        yb.load(market)  # parent load first so forked workers share pages
        with ProcessPoolExecutor(max_workers=yb.WORKERS, mp_context=mp.get_context("fork")) as pool:
            out["markets"][market] = audit(market, pool)
        print(market, flush=True)
    raw = (json.dumps(out, indent=2, allow_nan=False) + "\n").encode()
    target = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR")) / "y3_audit_v3_20261208.json"
    with os.fdopen(create_exclusive_data_file(target), "wb") as stream:
        stream.write(raw)
    print(target, flush=True)


if __name__ == "__main__":
    main()
