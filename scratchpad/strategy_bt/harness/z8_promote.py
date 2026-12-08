"""Budgeted BA1 follow-up for explicitly mapped K3 candidates."""
from collections import defaultdict
from dataclasses import asdict
from io import BytesIO
import json
import math

import pyarrow as pa
import pyarrow.parquet as pq

from ba1_batch import NULL_DRAWS, iter_cells, validate_metrics
from ba1_panel import batch_identity, build_evaluator
from ba5_common import SCOPE, atomic, data, digest, encode, train_cutoff
from k3_pilot import null_test
from rm3_registry import Component, Identity, Versions
from z8_budget import BudgetStop
from z8_collect_merge import bounded_read, row_for
from z8_k3_worker import ARMS, SCHEMA

MAX_CANDIDATES = 50
FOLLOWUP_SECONDS = {"coin": 125, "us": 150}


def shortlist(rows, limit):
    if type(limit) is not int or not 0 <= limit <= MAX_CANDIDATES:
        raise ValueError("candidate limit outside 0..50")
    groups = defaultdict(dict)
    for row in rows:
        if row["status"] != "ok":
            continue
        cell = json.loads(row["cell"])
        arm = tuple(cell.pop(key) for key in ("sample", "cost", "delay"))
        excess = json.loads(row["evidence"])["excess_vs_benchmark"]
        groups[encode(cell)][arm] = (excess, row)
    candidates = []
    for arms in groups.values():
        if all(arm in arms and math.isfinite(arms[arm][0]) and arms[arm][0] > 0 for arm in ARMS):
            candidates.append(arms[ARMS[0]])
    return [row for _, row in sorted(candidates, key=lambda item: (-item[0], item[1]["cell_id"]))[:limit]]


def _evaluate(k3_run, source, cell, evaluate):
    null = null_test(k3_run.evaluate, json.loads(source["cell"]))
    if null["paths"] != NULL_DRAWS or null["distinct_offsets"] != NULL_DRAWS:
        raise ValueError("K3 follow-up requires 1000 distinct shifts")
    k3_run.budget.check()
    metrics = evaluate(cell)
    validate_metrics(metrics, NULL_DRAWS)
    exceed = sum(value >= metrics["excess"] for value in metrics.pop("null"))
    metrics.pop("returns")
    metrics["null_exceed"] = max(exceed, metrics["null_sharpe_exceed"])
    return dict(ba1=metrics, ba1_null_paths=NULL_DRAWS, k3_null=null)


def _record(run, ordinal, source, target, config, batch):
    versions = Versions(Component("ba1", batch), Component("ba1-reference", batch),
                        Component("ba1-cost", batch), Component("z8-followup-1000", "1"))
    panel = config["panel"]["sha256"]
    identity = Identity(digest(encode([target["contract"], panel, config["train_end"]])), versions)
    return dict(ordinal=ordinal, cell_id=identity.v21, v2=identity.v2, data_hash=panel,
                cell=encode(dict(sample="full", cost=target["cost"], delay=1 + target["delay"],
                                 k3_source=source["cell_id"], ba1=target)).decode(),
                status="missing", evidence=None, error=None, denominator=True, scope=SCOPE,
                market=run.grid.market, versions=encode(asdict(versions)).decode())


def promote(run, rows, config, mapping, output, *, limit, execute=True, store=None, publish=None):
    """Use a plan-pinned one-to-one mapping. An unmapped candidate is reported separately."""
    run.budget.check(collecting=not execute)
    output = data(output)
    expected_market = {"coin": "crypto", "us": "us"}[run.grid.market]
    if config["market"] != expected_market or config.get("null_draws", NULL_DRAWS) != NULL_DRAWS:
        raise ValueError("BA1 market or null count mismatch")
    train_cutoff(config)
    # Bound approved grid expansion before constructing candidate lookup.
    from ba1_batch import grid_size
    if grid_size(config) > 8 * MAX_CANDIDATES:
        raise ValueError("BA1 mapping grid exceeds 400 cells")
    targets = dict(iter_cells(config))
    if (len(set(mapping.values())) != len(mapping) or not set(mapping.values()) <= targets.keys()
            or any((targets[key]["cost"], targets[key]["delay"]) != (1, 0)
                   for key in mapping.values())):
        raise ValueError("BA1 mapping must be one-to-one and target a declared baseline cell")
    batch = batch_identity(config)
    schema = SCHEMA.with_metadata({b"z8_batch": run.batch.encode(), b"ba1_batch": batch.encode()})
    evaluate, result, unsupported = None, [], []
    remote = set(store.keys("results/")) if store is not None else set()
    for ordinal, source in enumerate(shortlist(rows, limit)):
        run.budget.check(collecting=not execute)
        if source["cell_id"] not in mapping:
            unsupported.append(source["cell_id"])
            continue
        target = targets[mapping[source["cell_id"]]]
        row = _record(run, ordinal, source, target, config, batch)
        name = f"z8_{run.grid.market}_followup_{ordinal:03d}.parquet"
        path = data(output / name)
        verification = {key: value for key, value in row.items()
                        if key not in ("status", "evidence", "error")}
        key = "results/" + name
        if key in remote:
            from ba5_common import MAX_PART
            blob = store.get(key, MAX_PART)
            if path.exists() and bounded_read(path) != blob:
                raise ValueError("follow-up checkpoint conflict")
            if not path.exists():
                run.budget.check(collecting=not execute)
                atomic(path, blob)
        if path.exists():
            table = pq.ParquetFile(BytesIO(bounded_read(path))).read(use_threads=False)
            if not table.schema.equals(schema, check_metadata=True) or len(table) != 1:
                raise ValueError("invalid BA1 follow-up checkpoint schema")
            row = table.to_pylist()[0]
            payload = json.loads(row["evidence"] or "null")
            valid = (row["status"] == "ok" and row["error"] is None and isinstance(payload, dict)
                     and payload.get("ba1_null_paths") == NULL_DRAWS
                     and payload.get("k3_null", {}).get("paths") == NULL_DRAWS)
            failed = row["status"] == "failed" and bool(row["error"]) and payload is None
            if (any(row[key] != value for key, value in verification.items())
                    or not (valid or failed)):
                raise ValueError("invalid BA1 follow-up checkpoint")
        elif execute:
            run.budget.check(seconds=FOLLOWUP_SECONDS[run.grid.market])
            if evaluate is None:
                evaluate = build_evaluator(config)
            try:
                evidence = _evaluate(run, source, target, evaluate)
                row.update(status="ok", evidence=encode(evidence).decode())
            except BudgetStop:
                raise
            except (ValueError, ArithmeticError) as exc:
                row.update(status="failed", error=type(exc).__name__)
            run.budget.check()
            stream = BytesIO()
            pq.write_table(pa.Table.from_pylist([row], schema=schema), stream, compression="zstd")
            atomic(path, stream.getvalue())
        if publish is not None and path.exists():
            publish(path)
        result.append(row_for(row, run.batch, name))
    return result, unsupported


def publish_followups(run, store, path):
    from ba5_common import MAX_PART

    run.budget.check()
    key = "results/" + path.name
    blob = bounded_read(path)
    if key in set(store.keys(key)):
        if store.get(key, MAX_PART) != blob:
            raise ValueError("follow-up replay differs from published checkpoint")
    else:
        run.budget.check()
        store.put(key, blob, exclusive=True)
