"""Z2 retroactive registration of Y3 bench/audit/smoke TRAIN cells into ky_store and TrialLedger.

Reads the real TRAIN-only artifacts produced by Y3:
  - y3_bench_20261208/{coin,us}/parts/y3_part_00000000.parquet (324 + 324 = 648 cells)
  - y3_smoke_20261208/ledger.jsonl (216 coin cells, base + cost2x)
  - y3_audit_v3_20261208.json (108 coin + 108 us = 216 base cells; v1/v2 recorded as superseded)

Every cell gets a deterministic RM0 v2 ID (from the real K2 module tree, TRAIN provenance
hash, and cost/delay Scenario) and RM3 v2.1 ID (bound to pinned Y3 Versions). Duplicates
across bench/smoke/audit resolve to the exact same v2.1 key and are verified for consistent
evidence before deduplication. Re-running writes 0 rows and keeps the TrialLedger denominator
strictly invariant. No holdout or sealed data is ever accessed; CONFIRMED is always 0.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))

import k3_pilot  # noqa: E402
import y3_batch  # noqa: E402
import y3_bench  # noqa: E402
from research_paths import require_trading_data_dir, require_within_trading_data  # noqa: E402
from rm0_contract import (  # noqa: E402
    FailureCode,
    Scenario,
    TrialLedger,
    TrialRecord,
    TrialState,
    compute_cell_id,
)
from rm3_registry import Component, Identity, Space, Versions  # noqa: E402
from s1_search import cell_id as s1_cell_id  # noqa: E402
from y2_store import KnowledgeStore, canonical  # noqa: E402

RESEARCH_STATUS = "TRAIN_ONLY_NOT_G"
Y3_BACKFILL_VERSION = "y3-backfill/v1"
SMOKE_SCENARIOS = ((1, 1), (2, 1))
SCENARIO_TAGS = {(1, 1): "base", (2, 1): "cost2", (1, 2): "delay1bar"}
PRIMARY_BENCH = {"coin": "BTC", "us": "SPY"}
LEDGER_SNAPSHOT_NAME = "trial_ledger_snapshot.json"
LEDGER_SIDECAR_NAME = "trial_ledger_snapshot.sha256"

# Pinned RM0 FailureCode mapping for non-RM0 codes recorded by older ingests (e.g. X2).
LEGACY_CODE_MAP = {
    "SCREEN_NONPOSITIVE": FailureCode.BENCHMARK,
    "LEGACY_UNCODED": FailureCode.CONTRACT,
    "LEGACY_NOT_EVALUABLE": FailureCode.DATA_SAMPLE,
    "LEGACY_BLOCKED": FailureCode.DATA_BOUNDARY,
}


def trading_dir() -> Path:
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def digest_of(value) -> str:
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def y3_axes_sha() -> str:
    return digest_of(Space(y3_bench.AXES).declaration())


def load_json(path: Path) -> dict:
    safe = require_within_trading_data(path)
    return json.loads(safe.read_text(encoding="utf-8"))


def _k3_provenance_and_versions(td: Path) -> tuple[dict[str, dict], dict]:
    k3_main = load_json(td / "k3_pilot_20261207.json")
    k3_us = load_json(td / "k3_pilot_us_20261207.json")
    provenance = {
        "coin": k3_main["markets"]["coin"]["provenance"],
        "us": k3_us["markets"]["us"]["provenance"],
    }
    # Y3 ran after the K3 US 8-ULP fix (same K1/K2/K3 accounting & benchmark code as k3_pilot_us).
    pinned = k3_us["markets"]["us"]["versions"]
    return provenance, pinned


def y3_versions_for(market: str, pinned_k3_versions: dict) -> Versions:
    axes_digest = y3_axes_sha()
    return Versions(
        kernel=Component(pinned_k3_versions["kernel"]["name"],
                         pinned_k3_versions["kernel"]["version"]),
        benchmark=Component(pinned_k3_versions["benchmark"]["name"],
                            pinned_k3_versions["benchmark"]["version"]),
        cost=Component(f"{market}-{k3_pilot.FEES[market]}", "1"),
        validation=Component(f"y3-train-grid/axes-sha256:{axes_digest[:16]}",
                             Y3_BACKFILL_VERSION),
    )


def build_y3_identity(market: str, params: dict, cost: int, delay: int,
                      data_hash: str, versions: Versions,
                      tree_fn=None) -> Identity:
    factory = tree_fn or k3_pilot.tree_factory(market)
    modules = sorted(k3_pilot.MODULES[market])
    tree = factory({**params, "modules": modules})
    scenario = Scenario(versions.cost.name, int(cost), int(delay))
    v2 = compute_cell_id(tree, data_hash, scenario)
    return Identity(v2, versions)


def _extract_regime_summary(regime_metrics: dict, primary: str) -> dict:
    block = regime_metrics.get(primary, {})
    out = {}
    for label in ("bull", "bear", "sideways", "warmup"):
        item = block.get(label)
        if not item:
            continue
        out[label] = {
            "status": item.get("status"),
            "days": item.get("days"),
            "excess_cagr": item.get("excess_cagr"),
            "log_excess": item.get("log_excess"),
            "participation": item.get("participation"),
            "defense": item.get("defense"),
        }
    return {primary: out} if out else {}


def _classify_y3_cell(status_raw: str, error: str | None, excess: float | None) -> tuple[str, str]:
    if status_raw != "ok" or error:
        return TrialState.FAILED.value, FailureCode.EXECUTION.value
    if excess is None:
        return TrialState.DATA_INSUFFICIENT.value, FailureCode.DATA_SAMPLE.value
    if excess > 0:
        return TrialState.SCREENED.value, ""
    return TrialState.FAILED.value, FailureCode.BENCHMARK.value


def _bench_entries(td: Path, provenance: dict, pinned: dict) -> list[dict]:
    bench_meta = load_json(td / "y3_bench_20261208.json")
    params_list = [Space(y3_bench.AXES).params_at(i) for i in range(Space(y3_bench.AXES).total)]
    tasks = [(tag, {**p, "cost": c, "delay": d})
             for p in params_list for tag, c, d in y3_bench.SCENARIOS]
    entries = []
    for market in ("coin", "us"):
        data_hash = digest_of(provenance[market])
        versions = y3_versions_for(market, pinned)
        tree_fn = k3_pilot.tree_factory(market)
        part = require_within_trading_data(
            td / "y3_bench_20261208" / market / "parts" / "y3_part_00000000.parquet"
        )
        rows = pq.read_table(part).to_pylist()
        if len(rows) != len(tasks):
            raise ValueError(f"y3_bench/{market}: expected {len(tasks)} rows, got {len(rows)}")
        by_scen = bench_meta["markets"][market]["by_scenario"]
        for idx, ((tag, task), row) in enumerate(zip(tasks, rows, strict=True)):
            if row["id"] != s1_cell_id(task):
                raise ValueError(f"y3_bench/{market}[{idx}]: s1 cell id mismatch")
            p = {"lookback": task["lookback"], "threshold": task["threshold"]}
            ident = build_y3_identity(market, p, task["cost"], task["delay"],
                                      data_hash, versions, tree_fn)
            entries.append({
                "origin": f"y3_bench:{market}",
                "market": market,
                "params": p,
                "cost": task["cost"],
                "delay": task["delay"],
                "identity": ident,
                "versions": versions,
                "data_hash": data_hash,
                "raw_status": row["status"],
                "error": row["error"],
                "evidence_str": row["evidence"],
                "cpu_seconds": float(by_scen[tag]["cpu_mean_s"]),
                "source": f"y3_bench_20261208/{market}/parts/y3_part_00000000.parquet",
                "source_ref": f"ordinal:{idx}",
            })
    return entries


def _smoke_entries(td: Path, provenance: dict, pinned: dict) -> list[dict]:
    ledger_path = require_within_trading_data(td / "y3_smoke_20261208" / "ledger.jsonl")
    lines = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines()
             if line.strip()]
    grid = y3_batch.Grid(y3_bench.AXES, SMOKE_SCENARIOS, group_size=32)
    if len(lines) != grid.total:
        raise ValueError(f"y3_smoke: expected {grid.total} rows, got {len(lines)}")
    market = "coin"
    data_hash = digest_of(provenance[market])
    versions = y3_versions_for(market, pinned)
    tree_fn = k3_pilot.tree_factory(market)
    entries = []
    for idx, row in enumerate(lines):
        task = grid.cell(idx)
        if row["id"] != s1_cell_id(task):
            raise ValueError(f"y3_smoke[{idx}]: s1 cell id mismatch")
        p = {"lookback": task["lookback"], "threshold": task["threshold"]}
        ident = build_y3_identity(market, p, task["cost"], task["delay"],
                                  data_hash, versions, tree_fn)
        entries.append({
            "origin": "y3_smoke:coin",
            "market": market,
            "params": p,
            "cost": task["cost"],
            "delay": task["delay"],
            "identity": ident,
            "versions": versions,
            "data_hash": data_hash,
            "raw_status": row["status"],
            "error": row["error"],
            "evidence_str": row["evidence"],
            "cpu_seconds": 0.0,
            "source": "y3_smoke_20261208/ledger.jsonl",
            "source_ref": f"ordinal:{idx}",
        })
    return entries


def _audit_entries(td: Path, provenance: dict, pinned: dict) -> tuple[list[dict], dict]:
    audit_v3 = load_json(td / "y3_audit_v3_20261208.json")
    params_list = [Space(y3_bench.AXES).params_at(i) for i in range(Space(y3_bench.AXES).total)]
    entries = []
    bounds = {}
    for market in ("coin", "us"):
        mb = audit_v3["markets"][market]
        if mb["fine_cells"] != len(params_list):
            raise ValueError(f"y3_audit_v3/{market}: expected {len(params_list)} fine_cells")
        bounds[market] = {
            "fine_cells": mb["fine_cells"],
            "fine_failed": mb["fine_failed"],
            "fine_excess_min": mb["fine_excess_min"],
            "fine_excess_max": mb["fine_excess_max"],
        }
        data_hash = digest_of(provenance[market])
        versions = y3_versions_for(market, pinned)
        tree_fn = k3_pilot.tree_factory(market)
        for idx, p in enumerate(params_list):
            ident = build_y3_identity(market, p, 1, 1, data_hash, versions, tree_fn)
            entries.append({
                "origin": f"y3_audit_v3:{market}",
                "market": market,
                "params": p,
                "cost": 1,
                "delay": 1,
                "identity": ident,
                "versions": versions,
                "data_hash": data_hash,
                "raw_status": "ok",
                "error": None,
                "evidence_str": None,  # audit JSON stores aggregate table, not per-cell evidence
                "cpu_seconds": 0.0,
                "source": "y3_audit_v3_20261208.json",
                "source_ref": f"markets.{market}.fine[{idx}]",
            })
    return entries, bounds


def _to_store_row(entry: dict, origins: list[str]) -> dict:
    market = entry["market"]
    modules = sorted(k3_pilot.MODULES[market])
    evidence = json.loads(entry["evidence_str"]) if entry["evidence_str"] else {}
    excess = evidence.get("excess_vs_benchmark")
    status, fcode = _classify_y3_cell(entry["raw_status"], entry["error"], excess)
    if status == TrialState.CONFIRMED.value:
        raise ValueError("CONFIRMED is forbidden in TRAIN backfill")
    cell_payload = {**entry["params"], "modules": modules,
                    "cost": entry["cost"], "delay": entry["delay"]}
    base = entry["cost"] == 1 and entry["delay"] == 1
    coord = canonical({**entry["params"], **{m: True for m in modules}}) if base else ""
    primary = PRIMARY_BENCH[market]
    benches = {
        name: {"status": b.get("status"), "days": b.get("days"),
               "excess_cagr": b.get("excess_cagr"),
               "excess_sharpe": b.get("excess_sharpe"),
               "mdd_difference": b.get("mdd_difference")}
        for name, b in evidence.get("benchmarks", {}).items()
    }
    metrics = dict(evidence.get("metrics", {}))
    metrics["y3_origins"] = sorted(origins)
    metrics["y3_cpu_seconds"] = entry["cpu_seconds"]
    if "year_metrics" in evidence:
        metrics["year_metrics"] = evidence["year_metrics"]
    return {
        "key": entry["identity"].v21,
        "v2": entry["identity"].v2,
        "versions_json": canonical({k: vars(v) for k, v in vars(entry["versions"]).items()}),
        "module_versions_json": canonical({m: entry["versions"].kernel.version for m in modules}),
        "data_hash": entry["data_hash"],
        "cell_json": canonical({"cell": cell_payload, "modules": modules}),
        "scenario_json": canonical({"cost": entry["cost"], "delay": entry["delay"], "sample": None}),
        "scope": f"y3:{market}",
        "market": market,
        "status": status,
        "failure_code": fcode,
        "excess": float(excess) if excess is not None else None,
        "excess_json": canonical({"primary": excess, "error": entry["error"]}),
        "metrics_json": canonical(metrics),
        "regime_json": canonical(_extract_regime_summary(evidence.get("regime_metrics", {}), primary)),
        "benchmarks_json": canonical(benches),
        "research_status": RESEARCH_STATUS,
        "validation_status": status,
        "denominator": True,
        "space_member": base,
        "coord": coord,
        "identity_kind": "v2_reconstructed",
        "source": entry["source"],
        "source_ref": entry["source_ref"],
        "stale_reason": "",
    }


def _k3_overlap_audit(td: Path, unique_entries: dict[str, dict]) -> dict:
    """Measure exact (market, params, modules, cost, delay) overlap with K3 pilot runs."""
    by_coord = {}
    for entry in unique_entries.values():
        ev = json.loads(entry["evidence_str"]) if entry["evidence_str"] else {}
        coord = (entry["market"], entry["params"]["lookback"], entry["params"]["threshold"],
                 entry["cost"], entry["delay"])
        by_coord[coord] = ev.get("excess_vs_benchmark")
    k3_main = load_json(td / "k3_pilot_20261207.json")
    k3_us = load_json(td / "k3_pilot_us_20261207.json")
    overlap = {}
    for label, market, items in (
        ("k3_pilot:coin", "coin", k3_main["markets"]["coin"]["cells"]),
        ("k3_pilot:us_failed", "us", k3_main["markets"]["us"]["cells"]),
        ("k3_pilot_us:us", "us", k3_us["markets"]["us"]["cells"]),
    ):
        default_mods = sorted(k3_pilot.MODULES[market])
        matched, diffs = 0, []
        for item in items:
            c = item["cell"]
            if c.get("sample") is None and sorted(c.get("modules", [])) == default_mods:
                coord = (market, c["lookback"], c["threshold"], c.get("cost", 1), c.get("delay", 1))
                if coord in by_coord:
                    matched += 1
                    if item["excess_vs_benchmark"] is not None and by_coord[coord] is not None:
                        diffs.append(abs(item["excess_vs_benchmark"] - by_coord[coord]))
        overlap[label] = {"matched_coords": matched,
                          "max_excess_diff": max(diffs) if diffs else None}
    return overlap


def collect_y3_rows(td: Path | None = None) -> tuple[list[dict], list[dict], dict]:
    """Collect, verify, and deduplicate all Y3 bench/smoke/audit TRAIN cells."""
    td = require_trading_data_dir(str(td) if td else os.environ.get("TRADING_DATA_DIR"))
    provenance, pinned = _k3_provenance_and_versions(td)
    bench = _bench_entries(td, provenance, pinned)
    smoke = _smoke_entries(td, provenance, pinned)
    audit, audit_bounds = _audit_entries(td, provenance, pinned)

    all_entries = bench + smoke + audit
    canonical_by_v21: dict[str, dict] = {}
    origins_by_v21: dict[str, list[str]] = {}
    dedup_by_origin = Counter()

    for entry in all_entries:
        key = entry["identity"].v21
        origins_by_v21.setdefault(key, []).append(entry["origin"])
        if key not in canonical_by_v21:
            if entry["evidence_str"] is None:
                raise ValueError(f"audit cell {key} has no matching bench evidence")
            canonical_by_v21[key] = entry
        else:
            dedup_by_origin[entry["origin"]] += 1
            if entry["evidence_str"] is not None:
                if canonical_by_v21[key]["evidence_str"] != entry["evidence_str"]:
                    raise ValueError(f"conflicting evidence for duplicate v2.1 {key}")

    # Verify audit_v3 min/max matches bench base rows exactly.
    for market, b in audit_bounds.items():
        base_vals = [
            json.loads(e["evidence_str"])["excess_vs_benchmark"]
            for e in canonical_by_v21.values()
            if e["market"] == market and e["cost"] == 1 and e["delay"] == 1
        ]
        if (abs(min(base_vals) - b["fine_excess_min"]) > 1e-12
                or abs(max(base_vals) - b["fine_excess_max"]) > 1e-12):
            raise ValueError(f"y3_audit_v3/{market} min/max disagrees with y3_bench base rows")

    cell_rows = [_to_store_row(entry, origins_by_v21[key])
                 for key, entry in sorted(canonical_by_v21.items())]

    bench_meta = load_json(td / "y3_bench_20261208.json")
    superseded = [name for name in ("y3_audit_20261208.json", "y3_audit_v2_20261208.json")
                  if (td / name).exists()]
    exp_rows = []
    for market in ("coin", "us"):
        m_keys = [r["key"] for r in cell_rows if r["market"] == market]
        exp_rows.append({
            "key": f"run:y3_bench:{market}",
            "kind": "y3_backfill",
            "scope": f"y3:{market}",
            "status": "UNVERIFIED",
            "failure_code": "",
            "verdict": "",
            "research_status": RESEARCH_STATUS,
            "registry_ids_json": "[]",
            "cell_keys_json": canonical(m_keys),
            "denominator": False,
            "payload_json": canonical({
                "cells_unique": len(m_keys),
                "null_1000_shift": bench_meta["markets"][market]["null_1000_shift"],
                "elapsed_s": bench_meta["markets"][market]["elapsed_s"],
                "audit_v3_bounds": audit_bounds[market],
                "superseded_audits": superseded,
            }),
            "source": "y3_bench_20261208.json",
            "source_ref": f"markets.{market}",
        })
    smoke_keys = sorted({e["identity"].v21 for e in smoke})
    exp_rows.append({
        "key": "run:y3_smoke:coin",
        "kind": "y3_backfill_replay",
        "scope": "y3:coin",
        "status": "UNVERIFIED",
        "failure_code": "",
        "verdict": "",
        "research_status": RESEARCH_STATUS,
        "registry_ids_json": "[]",
        "cell_keys_json": canonical(smoke_keys),
        "denominator": False,
        "payload_json": canonical({
            "raw_cells": len(smoke),
            "deduped_against_bench": dedup_by_origin["y3_smoke:coin"],
            "evidence_exact_match": True,
        }),
        "source": "y3_smoke_20261208/ledger.jsonl",
        "source_ref": "ledger.jsonl",
    })

    audit_summary = {
        "raw_evaluated_y3": len(all_entries),
        "raw_breakdown": {
            "y3_bench_coin": sum(1 for e in bench if e["market"] == "coin"),
            "y3_bench_us": sum(1 for e in bench if e["market"] == "us"),
            "y3_smoke_coin": len(smoke),
            "y3_audit_v3_coin": sum(1 for e in audit if e["market"] == "coin"),
            "y3_audit_v3_us": sum(1 for e in audit if e["market"] == "us"),
            "y3_null_runs_diagnostic": sum(
                bench_meta["markets"][m]["null_1000_shift"]["runs"] for m in ("coin", "us")
            ),
            "superseded_audit_files": superseded,
            "superseded_audit_replays": 216 * len(superseded),
        },
        "dedup_within_y3": sum(dedup_by_origin.values()),
        "dedup_by_origin": dict(sorted(dedup_by_origin.items())),
        "unique_y3_cells": len(cell_rows),
        "unique_by_market": dict(sorted(Counter(r["market"] for r in cell_rows).items())),
        "unique_by_status": dict(sorted(Counter(r["status"] for r in cell_rows).items())),
        "k3_pilot_coord_overlap": _k3_overlap_audit(td, canonical_by_v21),
    }
    return cell_rows, exp_rows, audit_summary


def _rm0_failure_codes(row: dict, state: TrialState) -> tuple[FailureCode, ...]:
    if state not in (TrialState.FAILED, TrialState.DATA_INSUFFICIENT):
        return ()
    codes = []
    raw_code = (row.get("failure_code") or "").strip()
    if raw_code:
        for token in raw_code.split(","):
            token = token.strip()
            if not token:
                continue
            if token in FailureCode.__members__:
                codes.append(FailureCode[token])
            elif token in LEGACY_CODE_MAP:
                codes.append(LEGACY_CODE_MAP[token])
    if not codes:
        codes.append(FailureCode.DATA_SAMPLE if state is TrialState.DATA_INSUFFICIENT
                     else FailureCode.BENCHMARK)
    if state is TrialState.DATA_INSUFFICIENT:
        codes = [c for c in codes if c.value.startswith("DATA_")] or [FailureCode.DATA_SAMPLE]
    return tuple(dict.fromkeys(codes))


def _row_cpu_seconds(row: dict) -> float:
    try:
        metrics = json.loads(row.get("metrics_json") or "{}")
    except json.JSONDecodeError:
        return 0.0
    val = metrics.get("y3_cpu_seconds", 0.0)
    return float(val) if isinstance(val, (int, float)) and val >= 0 else 0.0


def build_trial_ledger(store: KnowledgeStore) -> TrialLedger:
    """Reconstruct a verified RM0 TrialLedger from all denominator=True cells in ky_store."""
    ledger = TrialLedger()
    latest = store.latest("cells")
    for key in sorted(latest):
        row = latest[key]
        if not row.get("denominator"):
            continue
        ledger.admit(key)
        status_str = row["status"]
        if status_str == "CONFIRMED":
            raise ValueError(f"CONFIRMED cell forbidden: {key}")
        # STALE cells retain their underlying admission in TrialLedger (as SCREENED/FAILED).
        if status_str == "STALE":
            state = TrialState.FAILED if row.get("failure_code") else TrialState.SCREENED
        else:
            state = TrialState(status_str)
        codes = _rm0_failure_codes(row, state)
        ledger.update(TrialRecord(
            cell_id=key,
            state=state,
            failure_codes=codes,
            cpu_seconds=_row_cpu_seconds(row),
            cost_micros=0,
        ))
    return ledger


def write_trial_ledger_snapshot(store: KnowledgeStore, ledger: TrialLedger,
                                extra_audit: dict | None = None) -> dict:
    """Atomically write the TrialLedger snapshot + SHA-256 sidecar inside ky_store."""
    cells = store.latest("cells")
    by_market_status = Counter()
    for key, rec in ledger._records.items():
        market = cells[key]["market"] if key in cells else "unknown"
        by_market_status[(market, rec.state.value)] += 1
    payload = {
        "schema": "z2_trial_ledger_snapshot/v1",
        "research_status": RESEARCH_STATUS,
        "confirmed_count": sum(1 for r in ledger._records.values()
                               if r.state is TrialState.CONFIRMED),
        "summary": ledger.summary(),
        "by_market_status": {f"{m}:{s}": n for (m, s), n in sorted(by_market_status.items())},
        "audit": extra_audit or {},
        "records": [
            {
                "cell_id": rec.cell_id,
                "state": rec.state.value,
                "failure_codes": [c.value for c in rec.failure_codes],
                "cpu_seconds": rec.cpu_seconds,
                "cost_micros": rec.cost_micros,
            }
            for _, rec in sorted(ledger._records.items())
        ],
    }
    raw = (canonical(payload) + "\n").encode("utf-8")
    digest = sha256(raw).hexdigest()
    target = require_within_trading_data(store.root / LEDGER_SNAPSHOT_NAME)
    sidecar = require_within_trading_data(store.root / LEDGER_SIDECAR_NAME)
    with store._locked():
        store._publish(target, raw)
        store._publish(sidecar, (digest + "\n").encode("utf-8"))
    return {"path": str(target), "sha256": digest, "summary": payload["summary"]}


def backfill_y3(store_root: Path | None = None, td: Path | None = None) -> dict:
    """Idempotently backfill all Y3 bench/smoke/audit cells into ky_store and TrialLedger."""
    store = KnowledgeStore(store_root)
    before_cells = store.latest("cells")
    before_denom = sum(1 for r in before_cells.values() if r["denominator"])

    y3_cells, y3_exps, audit_summary = collect_y3_rows(td)
    already_registered = sum(1 for r in y3_cells if r["key"] in before_cells)

    written_cells = store.append("cells", y3_cells)
    written_exps = store.append("experiments", y3_exps)

    after_cells = store.latest("cells")
    after_denom = sum(1 for r in after_cells.values() if r["denominator"])

    ledger = build_trial_ledger(store)
    if ledger.summary()["cells_counted_in_denominator"] != after_denom:
        raise RuntimeError("TrialLedger denominator disagrees with ky_store denominator")
    snapshot_info = write_trial_ledger_snapshot(store, ledger, audit_summary)

    return {
        "before_denominator": before_denom,
        "after_denominator": after_denom,
        "delta_denominator": after_denom - before_denom,
        "already_in_store": already_registered,
        "written": {"cells": written_cells, "experiments": written_exps},
        "dedup_total": audit_summary["dedup_within_y3"] + already_registered,
        "y3_audit": audit_summary,
        "trial_ledger": ledger.summary(),
        "snapshot": snapshot_info,
        "store_verify": store.verify(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=None)
    args = parser.parse_args()
    result = backfill_y3(args.store)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
