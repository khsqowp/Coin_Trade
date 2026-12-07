"""Read Z4 Parquet, verify its coverage and replay search budgets."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from math import ceil, fsum, isclose, isfinite
import os
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from z4_grid import axes, module_sets
from research_paths import require_trading_data_dir, require_within_trading_data
from z4_search_policy import Budget, Grid, Visits, plateau_index, search, staged_baseline

FRACTIONS = (.01, .05, .10, .25, .50, 1.0)
Z1_HASHES = {"coin": "039a434d5951badbcc6fed282db863999e1185c30455fcbc1970dfad460b808d",
             "us": "13b1de5f15ec7f802ea463b3edb72465d3f685a094c672e174f599976937a83d"}


def coordinates(grid, row):
    return (tuple(row["modules"]), grid.lookbacks.index(row["lookback"]),
            grid.thresholds.index(row["threshold"]))


def verify(grid, rows, manifest):
    by_scenario = {}
    ids = set()
    scenarios = {"base": (1, 1), "cost_2x": (2, 1), "delay_1bar": (1, 2)}
    for row in rows:
        cell = coordinates(grid, row)
        key = cell, row["scenario"]
        score = row["excess_vs_benchmark"]
        nested = row["cell"]
        scenario = tuple(1 if nested.get(key) is None else nested[key] for key in ("cost", "delay"))
        if coordinates(grid, nested) != cell or scenario != scenarios.get(row["scenario"]):
            raise ValueError(f"coordinate or scenario metadata mismatch {key}")
        if (key in by_scenario or row["v21"] in ids or not row["counts_in_denominator"]
                or row["cost_micros"] != 0 or not isfinite(row["cpu_seconds"])
                or row["cpu_seconds"] < 0
                or (score is None and row["state"] not in ("FAILED", "DATA_INSUFFICIENT"))
                or (score is not None and (not isfinite(score) or row.get("error") is not None))):
            raise ValueError(f"invalid result row {key}")
        by_scenario[key] = row
        ids.add(row["v21"])
    base = {cell: row for (cell, scenario), row in by_scenario.items() if scenario == "base"}
    if (set(base) != set(grid.cells) or len(rows) != manifest["cells_counted_in_denominator"]
            or manifest["status"] != "TRAIN_ONLY_NOT_G"
            or not isclose(fsum(row["cpu_seconds"] for row in rows), manifest["cpu_seconds"])):
        raise ValueError("incomplete grid or inconsistent ledger")
    scored = (cell for cell, row in base.items() if row["excess_vs_benchmark"] is not None)
    best = sorted(scored, key=lambda c: (-base[c]["excess_vs_benchmark"], base[c]["v21"]))[:5]
    expected = {(cell, tag) for cell in best for tag in ("cost_2x", "delay_1bar")}
    if expected != set(by_scenario) - {(cell, "base") for cell in base}:
        raise ValueError("missing, extra or misassigned stress cells")
    if manifest["top"] != [base[c]["v21"] for c in best]:
        raise ValueError("manifest winner list differs from the grid")
    return base, [[by_scenario[cell, tag] for tag in ("base", "cost_2x", "delay_1bar")]
                  for cell in best]


def parity(market, base):
    path = require_within_trading_data(Path(f"z1_{market}_20261208.json"))
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != Z1_HASHES[market]:
        raise ValueError("Z1 result hash mismatch")
    scores = {(row["lookback"], row["threshold"], tuple(row["modules"])): row
              for row in base.values()}
    previous = [row for row in json.loads(raw)["cells"] if row["scenario"] == "base"]
    errors = []
    for row in previous:
        cell = row["cell"]
        match = scores[cell["lookback"], cell["threshold"], tuple(cell["modules"])]
        errors.extend(abs(match[key] - row[key])
                      for key in ("excess_vs_benchmark", "excess_excluding_year"))
    if len(previous) != 100 or any(error > 1e-12 for error in errors):
        raise ValueError("Z1 overlap parity failed")
    return len(previous), max(errors)


def counts(centers, visits, detected, raw):
    observed = centers.intersection(visits.scores)
    verified = centers & detected
    return {"reference": len(centers), "visited": len(observed),
            "verified": len(verified), "missed": len(centers - verified),
            "raw_matches": len(centers & raw) if raw is not None else None}


def compare(grid, base):
    scores = {cell: row["excess_vs_benchmark"] for cell, row in base.items()}
    cpu = {cell: row["cpu_seconds"] for cell, row in base.items()}
    total_cpu = fsum(cpu.values())
    scored = [score for score in scores.values() if score is not None]
    if not scored:
        raise ValueError("no scored evaluation for search audit")
    p75 = float(np.quantile(scored, .75))
    centers = plateau_index(grid, scores)
    high = {cell for cell in centers if scores[cell] >= p75}
    edge = {c for c in centers if c[1] >= grid.stages()[0][0][-1]}
    x55 = {c for c in centers if grid.lookbacks[c[1]] == 55}
    output = []
    for fraction in FRACTIONS:
        bound = Budget(ceil(fraction * len(scores)), fraction * total_cpu + 1e-9)
        for name, method in (("s1", staged_baseline), ("z4", search)):
            visits = Visits(scores.__getitem__, cpu.__getitem__, bound)
            raw = method(grid, visits)
            verified = plateau_index(grid, visits.scores)
            output.append({"method": name, "fraction": fraction, "cell_cap": bound.cells,
                           "cpu_cap": bound.cpu_seconds, "cells": len(visits.scores),
                           "cpu_seconds": float(visits.cpu_used),
                           "zero": counts(centers, visits, verified, raw),
                           "p75": counts(high, visits, verified, raw),
                           "lookback_ge_50": counts(edge, visits, verified, raw),
                           "lookback_55": counts(x55, visits, verified, raw),
                           "raw_unmatched": len(raw - centers) if raw is not None else None,
                           "best_observed": max((v for v in visits.scores.values() if v is not None), default=None)})
    return {"p75_threshold": p75, "base_cpu": total_cpu, "replay": output,
            "centers_per_lookback": dict(sorted(Counter(grid.lookbacks[c[1]] for c in centers).items())),
            "high_centers_per_lookback": dict(sorted(Counter(grid.lookbacks[c[1]] for c in high).items()))}


def succinct(row):
    cell = [row["lookback"], row["threshold"], row["modules"]]
    if row["excess_vs_benchmark"] is None:
        return {"cell": cell, "tag": row["scenario"], "error": row["error"]}
    return {"cell": cell,
            "tag": row["scenario"], "worst": row["excess_vs_benchmark"],
            "excluded": row["excess_excluding_year"],
            "bench": {k: v["excess_cagr"] for k, v in row["benchmarks"].items()},
            "bench_excluded": {k: v["excess_cagr"] for k, v in row["benchmarks_excluding_year"].items()},
            "mdd": row["metrics"]["mdd"], "episodes": row["metrics"]["closed_episodes"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("market", choices=("coin", "us"))
    market = parser.parse_args().market
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    path = require_within_trading_data(Path(f"z4_{market}_20261208.parquet"))
    table = pq.read_table(path)
    manifest = json.loads(table.schema.metadata[b"z4"])
    grid = Grid(*(list(axis.values()) for axis in axes(market).values()), module_sets(market))
    base, top = verify(grid, table.to_pylist(), manifest)
    result = {"market": market, "rows": table.num_rows, "sha256": sha256(path.read_bytes()).hexdigest(),
              "bytes": path.stat().st_size, "full_cpu": manifest["cpu_seconds"],
              "status_counts": dict(Counter(table.column("state").to_pylist())),
              "positive": sum((r["excess_vs_benchmark"] or 0) > 0 for r in base.values()),
              "positive_excluded": sum((r["excess_excluding_year"] or 0) > 0 for r in base.values()),
              "parity": parity(market, base), **compare(grid, base),
              "top": [[succinct(row) for row in group] for group in top]}
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
