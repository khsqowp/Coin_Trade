"""Backfill pinned Z4 TRAIN results into the shared Parquet-backed TrialLedger."""
from collections import Counter
import fcntl
from hashlib import sha256
import io
import json

import pyarrow.parquet as pq

from rm0_contract import FailureCode
from y2_store import canonical
from z4_audit import Grid, axes, module_sets, verify
import z7_backfill_z1 as z7
from z7_backfill_z1 import zb, ze

INPUTS = {
    "coin": (8854, "61532dee1c1a17c0ffbc34fc075bda0d9352891633f51a2fae81120497b509ce"),
    "us": (934, "3449ca027a5e91a32df958072c31fc4570a2d3b82061b147e8a8159f1623a80b"),
}
SCOPE = "z10:z4"


def load_input(td, market):
    count, digest = INPUTS[market]
    filename = f"z4_{market}_20261208.parquet"
    raw = zb.require_within_trading_data(td / filename).read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"{filename}: unverified input")
    parquet = pq.ParquetFile(io.BytesIO(raw))
    manifest = json.loads(parquet.schema_arrow.metadata[b"z4"])
    cutoff = z7.INPUTS[market][0]
    if (manifest["market"] != market or manifest["provenance"]["train_cutoff"] != cutoff
            or manifest["status"] != z7.RESEARCH_STATUS or manifest["cost_micros"] != 0
            or manifest["cells_counted_in_denominator"] != count
            or parquet.metadata.num_rows != count):
        raise ValueError(f"{filename}: invalid TRAIN manifest")
    rows = [row for batch in parquet.iter_batches(batch_size=1024) for row in batch.to_pylist()]
    grid = Grid(*(list(axis.values()) for axis in axes(market).values()), module_sets(market))
    verify(grid, rows, manifest)
    return filename, normalize(manifest, rows)


def normalize(manifest, rows):
    market = manifest["market"]
    versions = z7.versions_of(manifest["versions"])
    cells = []
    for row in rows:
        if z7.Identity(row["v2"], versions).v21 != row["v21"]:
            raise ValueError("Z4 v2.1 identity mismatch")
        if (row["state"] not in {"SCREENED", "FAILED", "DATA_INSUFFICIENT"}
                or any(code not in FailureCode.__members__ for code in row["failure_codes"])):
            raise ValueError("invalid Z4 lifecycle record")
        # Arrow fills optional nested struct fields with null on base rows.
        cell = {key: value for key, value in row["cell"].items() if value is not None}
        for bench in (row.get("benchmarks") or {}).values():
            if bench and bench.get("dates") and max(bench["dates"]) > z7.INPUTS[market][0]:
                raise ValueError("Z4 benchmark dates exceed TRAIN cutoff")
        cells.append({**row, "cell": cell,
                      "metrics": row.get("metrics") or {},
                      "benchmarks": row.get("benchmarks") or {},
                      "benchmarks_excluding_year": row.get("benchmarks_excluding_year") or {}})
    axis_values = {**manifest["grid"]["axes"],
                   **{name: [False, True] for name in manifest["grid"]["modules"][-1]}}
    return {**manifest, "axes": axis_values, "excluded_year": z7.EXCLUDED_YEAR[market], "cells": cells}


def prior_z1(existing, doc):
    market = doc["market"]
    data_hash = zb.digest_of(doc["provenance"])
    cost = doc["versions"]["cost"]
    matches = {}
    for row in existing.values():
        if (row["scope"] == z7.SCOPE and row["market"] == market and row["denominator"]
                and row["research_status"] == z7.RESEARCH_STATUS and row["data_hash"] == data_hash
                and row["source"] == f"z1_{market}_20261208.json"
                and json.loads(row["versions_json"])["cost"] == cost):
            coord = z7.coordinate(json.loads(row["cell_json"])["cell"])
            matches.setdefault(coord, []).append(row)
    return matches


def to_row(item, indexed, filename, index, doc):
    row = z7.to_row(item, indexed, filename, index, doc)
    metrics = json.loads(row["metrics_json"])
    metrics["z4_state"] = metrics.pop("z1_state")
    metrics["z4_data_fingerprint"] = doc["data_hash"]
    metrics["z4_cpu_seconds"] = item["cpu_seconds"]
    # The shared RM0 rebuild currently reads this field for per-cell CPU.
    metrics["y3_cpu_seconds"] = item["cpu_seconds"]
    return {**row, "scope": SCOPE, "source_ref": f"row[{index}]",
            "metrics_json": canonical(metrics)}


def plan_market(existing, filename, doc):
    market = doc["market"]
    indexed = z7.index_source(doc)
    prior = z7.prior_trials(existing, market, doc)
    z1 = prior_z1(existing, doc)
    counts, source_states = Counter(), Counter()
    fresh = []
    for index, item in enumerate(doc["cells"]):
        source_states[item["state"]] += 1
        key = item["v21"]
        coord = z7.coordinate(item["cell"])
        if key in existing:
            row = existing[key]
            if row["market"] != market or not row["denominator"]:
                raise ValueError("Z4 v2.1 matches an incompatible admission")
            source = "z1" if row["scope"] == z7.SCOPE else row["scope"].split(":")[0]
            counts[f"v21:{source}"] += 1
            continue
        scopes = {row["scope"].split(":")[0] for row in prior.get(coord, [])
                  if z7.equivalent(item, row, market)}
        if any(z7.equivalent(item, row, market) for row in z1.get(coord, [])):
            scopes.add("z1")
        if scopes:
            counts["+".join(sorted(scopes))] += 1
            continue
        fresh.append(to_row(item, indexed, filename, index, doc))
    return fresh, {"input": len(doc["cells"]), "planned": len(fresh),
                   "source_states": dict(source_states), "skipped": dict(sorted(counts.items())),
                   "added_states": dict(Counter(row["status"] for row in fresh))}


def backfill(store_root=None):
    td = zb.trading_dir()
    inputs = [load_input(td, market) for market in INPUTS]
    store = z7.InsertOnlyStore(store_root)
    lock = zb.require_within_trading_data(store.root / ".z7_backfill.lock")
    with lock.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        before = z7.report_counts(store.root)
        existing = store.latest("cells")
        rows, audits = [], {}
        for filename, doc in inputs:
            planned, audit = plan_market(existing, filename, doc)
            rows.extend(planned)
            audits[doc["market"]] = audit
        if len({r["key"] for r in rows}) != len(rows):
            raise ValueError("duplicate Z4 v2.1 across markets")
        written = store.append("cells", rows)
        current = store.latest("cells")
        if (written != len(rows) or len(current) != len(existing) + written
                or any(current.get(key) != row for key, row in existing.items())):
            raise RuntimeError("concurrent ky_store change; retry reconciliation")
        ledger = zb.build_trial_ledger(store)
        if ledger.summary()["cells_counted_in_denominator"] != before["denominator_cells"] + written:
            raise RuntimeError("ky_store/TrialLedger denominator mismatch")
        snapshot = zb.write_trial_ledger_snapshot(store, ledger, {"enriched_by": "z10_backfill_z4"})
        after = z7.report_counts(store.root)
        if (after["denominator_cells"] != before["denominator_cells"] + written
                or snapshot["summary"] != after["trial_ledger"]):
            raise RuntimeError("ky_store/TrialLedger reconciliation failed; retry the backfill")
        return {"before": before, "after": after, "written": written,
                "snapshot": snapshot, "by_market": audits}


if __name__ == "__main__":
    print(json.dumps(backfill(), indent=2, ensure_ascii=False, sort_keys=True))
