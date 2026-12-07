"""Z2 enrichment ingest: fill regime_validity, validation lifecycle, and failure codes.

Ingests and enriches real TRAIN results from:
  - k3_pilot_20261207.json (coin 33 + us 9 execution-failed)
  - k3_pilot_us_20261207.json (us 17 re-run cells, previously missing from ky_store)
  - x1_early_20261207.json & x1_early_sens_20261207.json (early fixed-rule checks, denom=0)
  - x2_switch_20261207.json (coin 1,525 switch cells)
  - Y5_switch_sleeves_20261208.json & Y5_funding_parity_20261208.json (coin 128 cells, new)
  - y3:{coin,us} backfilled cells (648 unique cells from z2_backfill_y3)

Computes/verifies bull/bear/sideways (상승/하락/횡보) excess return, participation, and
defense rates directly via rm1_regime.label_regimes, runs an explicit RM0-aligned
validation lifecycle (UNTESTED -> SCREENED -> CONFIRMED/FAILED/DATA_INSUFFICIENT, with
CONFIRMED strictly 0), records RM0 failure codes + granular reason codes (2021_CONCENTRATION,
COST_SENSITIVE, DELAY_SENSITIVE, etc.), and populates ky_store.modules.regime_validity.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sys

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))

import k3_evaluate  # noqa: E402
import k3_pilot  # noqa: E402
import y2_ingest  # noqa: E402
import z2_backfill_y3 as zb  # noqa: E402
from research_paths import require_trading_data_dir, require_within_trading_data  # noqa: E402
from rm0_contract import FailureCode, TrialState  # noqa: E402
from rm1_benchmark import ANNUAL, _btc_paths, validate_nav  # noqa: E402
from rm1_regime import label_regimes  # noqa: E402
from rm1_rescore import load_nav  # noqa: E402
from rm3_registry import Component, Identity, Versions  # noqa: E402
from y2_store import KnowledgeStore, canonical, file_sha  # noqa: E402

RESEARCH_STATUS = "TRAIN_ONLY_NOT_G"
REGIME_LABELS_KO = {"bull": "상승", "bear": "하락", "sideways": "횡보"}
PRIMARY_BENCH = {"coin": "BTC", "us": "SPY"}
STRESS_RETENTION_FLOOR = 0.50  # >50% drop in excess under 2x cost or +1-bar delay -> sensitive

ALLOWED_TRANSITIONS = {
    "UNTESTED": ("SCREENED", "FAILED", "DATA_INSUFFICIENT"),
    "SCREENED": ("CONFIRMED", "FAILED", "DATA_INSUFFICIENT"),
    "CONFIRMED": (),
    "FAILED": (),
    "DATA_INSUFFICIENT": (),
}

# Hard diagnostic RM0 failure codes that transition a SCREENED cell to FAILED.
HARD_DIAGNOSTIC_CODES = frozenset({
    FailureCode.BENCHMARK.value,
    FailureCode.CONCENTRATION.value,
    FailureCode.COST_STRESS.value,
    FailureCode.DELAY_STRESS.value,
    FailureCode.TIME_OOS.value,
    FailureCode.SYMBOL_OOS.value,
    FailureCode.NULL_TEST.value,
    FailureCode.EXECUTION.value,
})

_BENCH_CACHE: dict[str, tuple[pd.Series, pd.Series, str]] = {}


def validate_transition(previous: str, target: str, *, allow_confirm: bool = False) -> str:
    """Enforce UNTESTED -> SCREENED -> CONFIRMED/FAILED/DATA_INSUFFICIENT lifecycle."""
    if previous not in ALLOWED_TRANSITIONS or target not in ALLOWED_TRANSITIONS:
        raise ValueError(f"invalid validation state: {previous!r} -> {target!r}")
    if target == "CONFIRMED" and not allow_confirm:
        raise ValueError("CONFIRMED requires explicit G-gate confirmation and approval")
    if previous == target:
        return target
    if target not in ALLOWED_TRANSITIONS[previous]:
        raise ValueError(f"illegal validation transition: {previous} -> {target}")
    return target


def advance_lifecycle(steps: list[str], *, allow_confirm: bool = False) -> str:
    state = "UNTESTED"
    for nxt in steps:
        state = validate_transition(state, nxt, allow_confirm=allow_confirm)
    return state


def rm1_primary_reference(market: str) -> tuple[pd.Series, pd.Series, str]:
    """Load pinned RM1 primary TRAIN benchmark NAV and rm1_regime labels."""
    if market not in _BENCH_CACHE:
        rel = "hx_nav/coin_btc_spot.csv" if market == "coin" else "hx_nav/us_spy.csv"
        gross = load_nav(rel, market)
        primary = PRIMARY_BENCH[market]
        bench = _btc_paths(gross)["BTC"] if market == "coin" else gross
        validate_nav(bench, market)
        labels = label_regimes(gross, market)
        _BENCH_CACHE[market] = (bench, labels, primary)
    return _BENCH_CACHE[market]


def compute_regime_from_nav(nav_values: list[float], dates: list[str], market: str) -> dict:
    """Compute bull/bear/sideways excess, participation, defense via rm1_regime.label_regimes."""
    bench, labels, primary = rm1_primary_reference(market)
    nav = pd.Series(nav_values, index=pd.to_datetime(dates), dtype=float)
    validate_nav(nav, market)
    data = pd.concat([nav.rename("strategy"), bench.rename("benchmark")], axis=1).dropna()
    if len(data) < 3:
        return {"primary": primary, "labeler": "rm1_regime.label_regimes", "regimes": {}}
    paired = data.pct_change().iloc[1:]
    raw = k3_evaluate.relative_by_regime(paired, labels, ANNUAL[market])
    return normalize_regime_block(raw, primary)


def _clean_float(val) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    val = float(val)
    return val if math.isfinite(val) else None


def normalize_regime_block(raw_primary: dict, primary: str) -> dict:
    """Normalize bull/bear/sideways dict into canonical regime metrics."""
    regimes = {}
    for key, ko in REGIME_LABELS_KO.items():
        item = raw_primary.get(key) if isinstance(raw_primary, dict) else None
        if not item:
            continue
        log_ex = _clean_float(item.get("log_excess"))
        ex_cagr = _clean_float(item.get("excess_cagr"))
        part = _clean_float(item.get("participation"))
        defn = _clean_float(item.get("defense"))
        days = int(item.get("days") or 0)
        regimes[key] = {
            "label_ko": ko,
            "status": item.get("status", "SCORED" if days > 0 else "INSUFFICIENT"),
            "days": days,
            "excess_cagr": ex_cagr,
            "log_excess": log_ex,
            "participation": part,
            "defense": defn,
            "valid": bool(log_ex is not None and log_ex > 0),
        }
    return {"primary": primary, "labeler": "rm1_regime.label_regimes", "regimes": regimes}


def extract_regime_for_market(regime_metrics: dict | None, market: str) -> dict:
    primary = PRIMARY_BENCH[market]
    if not isinstance(regime_metrics, dict):
        return {"primary": primary, "labeler": "rm1_regime.label_regimes", "regimes": {}}
    if primary in regime_metrics and isinstance(regime_metrics[primary], dict):
        return normalize_regime_block(regime_metrics[primary], primary)
    if any(k in regime_metrics for k in REGIME_LABELS_KO):
        return normalize_regime_block(regime_metrics, primary)
    return {"primary": primary, "labeler": "rm1_regime.label_regimes", "regimes": {}}


def _check_concentration(year_metrics: dict | None, drop_year: dict | None,
                         market: str) -> tuple[bool, list[str]]:
    reasons = []
    primary = PRIMARY_BENCH[market]
    if isinstance(drop_year, dict):
        # Check BTC and BTC_CASH_50_50 (or primary) for 2021-drop negativity
        refs = ("BTC", "BTC_CASH_50_50") if market == "coin" else (primary,)
        for ref in refs:
            ref_drop = drop_year.get(ref)
            if isinstance(ref_drop, dict):
                v2021 = _clean_float(ref_drop.get("2021"))
                if v2021 is not None and v2021 <= 0:
                    reasons.append("2021_CONCENTRATION")
                    break
    if isinstance(year_metrics, dict):
        ym = year_metrics.get(primary)
        if isinstance(ym, dict):
            sign_change = bool(ym.get("sign_change"))
            largest = ym.get("largest_year")
            if sign_change:
                if largest == 2021:
                    if "2021_CONCENTRATION" not in reasons:
                        reasons.append("2021_CONCENTRATION")
                else:
                    reasons.append(f"SINGLE_YEAR_CONCENTRATION_{largest}")
    return bool(reasons), reasons


def diagnose_cell(
    excess: float | None,
    market: str,
    *,
    error: str | None = None,
    regime_norm: dict | None = None,
    year_metrics: dict | None = None,
    drop_year: dict | None = None,
    cost2_excess: float | None = None,
    delay_excess: float | None = None,
    delay_year_metrics: dict | None = None,
    delay_drop_year: dict | None = None,
    time_halves: list[float] | dict | None = None,
    symbol_halves: list[float] | dict | None = None,
    null_p: float | None = None,
    scenario: dict | None = None,
) -> dict:
    """Run UNTESTED -> SCREENED -> FAILED/DATA_INSUFFICIENT lifecycle and record failure reasons."""
    rm0_codes: list[str] = []
    reasons: list[str] = []
    steps: list[str] = []

    if error:
        steps.append("FAILED")
        rm0_codes.append(FailureCode.EXECUTION.value)
        reasons.append("EXECUTION_ERROR")
        return {
            "validation_status": advance_lifecycle(steps),
            "lifecycle_path": ["UNTESTED", *steps],
            "rm0_codes": rm0_codes,
            "failure_reasons": reasons,
        }

    if excess is None or not math.isfinite(excess):
        steps.append("DATA_INSUFFICIENT")
        rm0_codes.append(FailureCode.DATA_SAMPLE.value)
        reasons.append("DATA_INSUFFICIENT_SAMPLE")
        return {
            "validation_status": advance_lifecycle(steps),
            "lifecycle_path": ["UNTESTED", *steps],
            "rm0_codes": rm0_codes,
            "failure_reasons": reasons,
        }

    # Initial screening step
    if excess <= 0:
        steps.append("FAILED")
        rm0_codes.append(FailureCode.BENCHMARK.value)
        reasons.append("BENCHMARK_UNDERPERFORM")
        if scenario:
            if scenario.get("cost", 1) >= 2:
                rm0_codes.append(FailureCode.COST_STRESS.value)
                reasons.append("COST_SENSITIVE")
            if scenario.get("delay", 1) >= 2:
                rm0_codes.append(FailureCode.DELAY_STRESS.value)
                reasons.append("DELAY_SENSITIVE")
    else:
        steps.append("SCREENED")

    # Concentration diagnostics (2021 dependency / largest-year sign flip)
    conc_fail, conc_reasons = _check_concentration(year_metrics, drop_year, market)
    if conc_fail:
        rm0_codes.append(FailureCode.CONCENTRATION.value)
        reasons.extend(conc_reasons)

    # Cost 2x stress diagnostics
    if cost2_excess is not None and math.isfinite(cost2_excess):
        if cost2_excess <= 0 or (excess > 0 and cost2_excess < STRESS_RETENTION_FLOOR * excess):
            rm0_codes.append(FailureCode.COST_STRESS.value)
            reasons.append("COST_SENSITIVE")

    # +1-bar delay stress diagnostics (and 2021 concentration under delay)
    if delay_excess is not None and math.isfinite(delay_excess):
        if delay_excess <= 0 or (excess > 0 and delay_excess < STRESS_RETENTION_FLOOR * excess):
            rm0_codes.append(FailureCode.DELAY_STRESS.value)
            reasons.append("DELAY_SENSITIVE")
    d_conc_fail, _ = _check_concentration(delay_year_metrics, delay_drop_year, market)
    if d_conc_fail:
        rm0_codes.append(FailureCode.DELAY_STRESS.value)
        rm0_codes.append(FailureCode.CONCENTRATION.value)
        reasons.append("DELAY_2021_CONCENTRATION")

    # Bear regime underperformance diagnostic
    regimes = (regime_norm or {}).get("regimes", {})
    bear = regimes.get("bear")
    if bear and bear.get("days", 0) > 0:
        if (bear.get("log_excess") is not None and bear["log_excess"] < 0):
            reasons.append("BEAR_UNDERPERFORM")
            if bear.get("defense") is not None and bear["defense"] < 0:
                rm0_codes.append(FailureCode.DRAWDOWN.value)
                reasons.append("BEAR_NEGATIVE_DEFENSE")

    # Time & symbol split diagnostics
    if isinstance(time_halves, dict):
        vals = [v for v in time_halves.values() if v is not None]
        if vals and min(vals) <= 0:
            rm0_codes.append(FailureCode.TIME_OOS.value)
            reasons.append("TIME_OOS_FAIL")
    elif isinstance(time_halves, (list, tuple)):
        vals = [v for v in time_halves if v is not None]
        if vals and min(vals) <= 0:
            rm0_codes.append(FailureCode.TIME_OOS.value)
            reasons.append("TIME_OOS_FAIL")

    if isinstance(symbol_halves, dict):
        vals = [v for v in symbol_halves.values() if v is not None]
        if vals and min(vals) <= 0:
            rm0_codes.append(FailureCode.SYMBOL_OOS.value)
            reasons.append("SYMBOL_OOS_FAIL")
    elif isinstance(symbol_halves, (list, tuple)):
        vals = [v for v in symbol_halves if v is not None]
        if vals and min(vals) <= 0:
            rm0_codes.append(FailureCode.SYMBOL_OOS.value)
            reasons.append("SYMBOL_OOS_FAIL")

    # Circular shift null p-value check
    if null_p is not None and math.isfinite(null_p) and null_p >= 0.05:
        rm0_codes.append(FailureCode.NULL_TEST.value)
        reasons.append("NULL_INSIGNIFICANT")

    rm0_unique = list(dict.fromkeys(rm0_codes))
    reasons_unique = list(dict.fromkeys(reasons))

    # Transition SCREENED -> FAILED if any hard diagnostic failed
    if steps[-1] == "SCREENED" and any(c in HARD_DIAGNOSTIC_CODES for c in rm0_unique):
        steps.append("FAILED")

    return {
        "validation_status": advance_lifecycle(steps),
        "lifecycle_path": ["UNTESTED", *steps],
        "rm0_codes": rm0_unique,
        "failure_reasons": reasons_unique,
    }


def _verify_k3_nav_regime_parity(cand: dict, market: str) -> dict:
    """Recompute candidate base regime metrics via rm1_regime and verify parity with stored JSON."""
    base = cand["base"]
    recomputed = compute_regime_from_nav(base["nav"], base["dates"], market)
    stored = extract_regime_for_market(base["regime_metrics"], market)
    max_diff = 0.0
    for label in REGIME_LABELS_KO:
        r_item = recomputed["regimes"].get(label, {})
        s_item = stored["regimes"].get(label, {})
        if r_item.get("days") != s_item.get("days"):
            raise ValueError(f"rm1_regime days mismatch on {market}/{label}")
        for field in ("excess_cagr", "log_excess", "participation", "defense"):
            rv, sv = r_item.get(field), s_item.get(field)
            if rv is not None and sv is not None:
                max_diff = max(max_diff, abs(rv - sv))
    if max_diff > 1e-10:
        raise ValueError(f"rm1_regime parity failed on {market}: max_diff={max_diff}")
    return {"market": market, "max_diff": max_diff, "regimes": recomputed["regimes"]}


def _y3_bench_lookup(td: Path, market: str) -> dict[tuple, dict]:
    """Index Y3 bench evidence by (lookback, threshold, cost, delay) for K3 grid enrichment."""
    import pyarrow.parquet as pq
    import y3_bench
    from rm3_registry import Space

    params_list = [Space(y3_bench.AXES).params_at(i) for i in range(Space(y3_bench.AXES).total)]
    tasks = [{**p, "cost": c, "delay": d} for p in params_list for _, c, d in y3_bench.SCENARIOS]
    part = require_within_trading_data(
        td / "y3_bench_20261208" / market / "parts" / "y3_part_00000000.parquet"
    )
    rows = pq.read_table(part).to_pylist()
    out = {}
    for task, row in zip(tasks, rows, strict=True):
        if row["status"] == "ok" and row["evidence"]:
            key = (task["lookback"], task["threshold"], task["cost"], task["delay"])
            out[key] = json.loads(row["evidence"])
    return out


def _enrich_k3_block(td: Path, filename: str, market: str) -> tuple[list[dict], dict | None]:
    doc = zb.load_json(td / filename)
    block = doc["markets"][market]
    versions = y2_ingest.versions_of(block["versions"])
    data_hash = zb.digest_of(block["provenance"])
    space = dict(y2_ingest.K3_SPACES[market].axes)
    cand = block.get("candidate")
    parity = _verify_k3_nav_regime_parity(cand, market) if cand else None
    bench_map = _y3_bench_lookup(td, market)

    # Candidate diagnostics for the representative cell
    cand_params = cand["params"] if cand else None
    cand_diag = cand["diagnostics"] if cand else {}
    cand_null_p = (cand["circular_null"].get("p_return")
                   if cand and isinstance(cand.get("circular_null"), dict) else None)

    rows = []
    for index, item in enumerate(block["cells"]):
        cell = item["cell"]
        modules = sorted(cell.get("modules", []))
        if Identity(item["v2"], versions).v21 != item["v21"]:
            raise ValueError(f"{filename}[{market}][{index}]: v21 mismatch")
        values = {"lookback": cell["lookback"], "threshold": cell["threshold"],
                  **{m: m in modules for m in y2_ingest.MODULE_SLOTS[market]}}
        in_space = (not set(cell) - {"lookback", "threshold", "modules"}
                    and all(space[k].accepts(v) for k, v in values.items()))

        cost, delay, sample = cell.get("cost", 1), cell.get("delay", 1), cell.get("sample")
        ev = None
        is_cand_base = (cand_params is not None and sample is None and cost == 1 and delay == 1
                        and cell["lookback"] == cand_params["lookback"]
                        and cell["threshold"] == cand_params["threshold"]
                        and modules == sorted(k3_pilot.MODULES[market]))
        if is_cand_base:
            ev = cand["base"]
        elif sample in cand_diag:
            ev = cand_diag[sample]
        elif cand_params and cost == 2 and delay == 1 and sample is None and "cost_2x" in cand_diag:
            if (cell["lookback"] == cand_params["lookback"]
                    and cell["threshold"] == cand_params["threshold"]):
                ev = cand_diag["cost_2x"]
        elif cand_params and cost == 1 and delay == 2 and sample is None and "delay_1bar" in cand_diag:
            if (cell["lookback"] == cand_params["lookback"]
                    and cell["threshold"] == cand_params["threshold"]):
                ev = cand_diag["delay_1bar"]
        if ev is None and sample is None and modules == sorted(k3_pilot.MODULES[market]):
            ev = bench_map.get((cell["lookback"], cell["threshold"], cost, delay))

        regime_norm = (extract_regime_for_market(ev.get("regime_metrics"), market)
                       if isinstance(ev, dict) and "regime_metrics" in ev else {})
        year_metrics = ev.get("year_metrics") if isinstance(ev, dict) else None

        # Gather paired stress/OOS diagnostics for base cells
        cost2_ex = delay_ex = None
        delay_ym = None
        time_h = sym_h = None
        null_p = None
        if sample is None and cost == 1 and delay == 1 and modules == sorted(k3_pilot.MODULES[market]):
            c2 = bench_map.get((cell["lookback"], cell["threshold"], 2, 1))
            d2 = bench_map.get((cell["lookback"], cell["threshold"], 1, 2))
            if c2:
                cost2_ex = c2.get("excess_vs_benchmark")
            if d2:
                delay_ex = d2.get("excess_vs_benchmark")
                delay_ym = d2.get("year_metrics")
        if is_cand_base:
            cost2_ex = cand_diag["cost_2x"].get("excess_vs_benchmark")
            delay_ex = cand_diag["delay_1bar"].get("excess_vs_benchmark")
            delay_ym = cand_diag["delay_1bar"].get("year_metrics")
            time_h = [cand_diag["time_early"].get("excess_vs_benchmark"),
                      cand_diag["time_late"].get("excess_vs_benchmark")]
            sym_h = [cand_diag["symbol_0"].get("excess_vs_benchmark"),
                     cand_diag["symbol_1"].get("excess_vs_benchmark")]
            null_p = cand_null_p

        diag = diagnose_cell(
            item["excess_vs_benchmark"],
            market,
            error=item["error"],
            regime_norm=regime_norm,
            year_metrics=year_metrics,
            cost2_excess=cost2_ex,
            delay_excess=delay_ex,
            delay_year_metrics=delay_ym,
            time_halves=time_h,
            symbol_halves=sym_h,
            null_p=null_p,
            scenario={"cost": cost, "delay": delay},
        )
        codes = item["failure_codes"] or diag["rm0_codes"]
        metrics = dict(ev.get("metrics", {})) if isinstance(ev, dict) else {}
        metrics["failure_reasons"] = diag["failure_reasons"]
        metrics["rm0_failure_codes"] = diag["rm0_codes"]
        metrics["lifecycle_path"] = diag["lifecycle_path"]
        benches = ({n: {"status": b.get("status"), "days": b.get("days"),
                        "excess_cagr": b.get("excess_cagr")}
                    for n, b in ev.get("benchmarks", {}).items()}
                   if isinstance(ev, dict) and "benchmarks" in ev else {})
        rows.append({
            "key": item["v21"], "v2": item["v2"], "versions_json": canonical(block["versions"]),
            "module_versions_json": canonical({m: versions.kernel.version for m in modules}),
            "data_hash": data_hash,
            "cell_json": canonical({"cell": cell, "modules": modules}),
            "scenario_json": canonical({"cost": cost, "delay": delay, "sample": sample}),
            "scope": f"k3:{market}", "market": market, "status": item["state"],
            "failure_code": codes[0] if codes else "",
            "excess": item["excess_vs_benchmark"],
            "excess_json": canonical({"primary": item["excess_vs_benchmark"],
                                      "error": item["error"],
                                      "failure_reasons": diag["failure_reasons"]}),
            "metrics_json": canonical(metrics),
            "regime_json": canonical(regime_norm),
            "benchmarks_json": canonical(benches),
            "research_status": RESEARCH_STATUS,
            "validation_status": diag["validation_status"],
            "denominator": True,
            "space_member": bool(in_space),
            "coord": canonical(values) if in_space else "",
            "identity_kind": "v2_recorded",
            "source": filename,
            "source_ref": f"markets.{market}.cells[{index}]",
            "stale_reason": "",
        })
    return rows, parity


def _switch_modules(cell: dict) -> list[str]:
    mods = []
    det = cell.get("det")
    if det and det != "none":
        mods.append(f"det_{det}")
    for side in ("low", "high"):
        sleeve = cell.get(side)
        if sleeve:
            mods.append(f"sleeve_{sleeve}")
    return sorted(set(mods))


def _enrich_switch_rows(doc: dict, *, scope: str, source: str,
                        versions: Versions, rows_key: str,
                        v2_scope: str) -> list[dict]:
    data_hash = zb.digest_of(doc["provenance"])
    items = doc[rows_key]

    # Index paired stress & symbol-half records by base coordinate
    by_coord: dict[tuple, dict[tuple, dict]] = {}
    for item in items:
        c = item["cell"]
        base_key = (c.get("det"), c.get("window"), c.get("thr"), c.get("hold"),
                    c.get("low"), c.get("high"))
        scen_key = (c.get("cost", 1), c.get("delay", 1), c.get("sample") or "full")
        by_coord.setdefault(base_key, {})[scen_key] = item["record"]

    out = []
    for index, item in enumerate(items):
        cell, record = item["cell"], item["record"]
        v2 = zb.digest_of({"scope": v2_scope, "cell": cell, "data_hash": data_hash})
        excess = record.get("excess_vs_benchmark")
        cost, delay = cell.get("cost", 1), cell.get("delay", 1)
        sample = cell.get("sample")
        is_full = sample in (None, "full")
        is_base = (cost == 1 and delay == 1 and is_full)

        base_key = (cell.get("det"), cell.get("window"), cell.get("thr"), cell.get("hold"),
                    cell.get("low"), cell.get("high"))
        siblings = by_coord.get(base_key, {})

        cost2_rec = siblings.get((2, 1, "full")) if is_base else None
        delay_rec = siblings.get((1, 2, "full")) if is_base else None
        sym0_rec = siblings.get((1, 1, "symbol_0")) if is_base else None
        sym1_rec = siblings.get((1, 1, "symbol_1")) if is_base else None
        sym_halves = ([sym0_rec.get("excess_vs_benchmark"), sym1_rec.get("excess_vs_benchmark")]
                      if sym0_rec and sym1_rec else None)

        regime_norm = extract_regime_for_market(record.get("regime_metrics"), "coin")
        diag = diagnose_cell(
            excess,
            "coin",
            regime_norm=regime_norm,
            year_metrics=record.get("year_metrics"),
            drop_year=record.get("drop_year"),
            cost2_excess=cost2_rec.get("excess_vs_benchmark") if cost2_rec else None,
            delay_excess=delay_rec.get("excess_vs_benchmark") if delay_rec else None,
            delay_year_metrics=delay_rec.get("year_metrics") if delay_rec else None,
            delay_drop_year=delay_rec.get("drop_year") if delay_rec else None,
            time_halves=record.get("time_halves_vs_alt"),
            symbol_halves=sym_halves,
            scenario={"cost": cost, "delay": delay},
        )
        # Preserve y2_ingest's primary screening status convention for screen status
        if excess is None:
            status, primary_code = "DATA_INSUFFICIENT", FailureCode.DATA_SAMPLE.value
        elif excess > 0:
            status, primary_code = "SCREENED", (diag["rm0_codes"][0] if diag["rm0_codes"] else "")
        else:
            status, primary_code = "FAILED", (diag["rm0_codes"][0] if diag["rm0_codes"]
                                              else FailureCode.BENCHMARK.value)

        mods = _switch_modules(cell)
        coord = canonical([cell["det"], cell["window"], cell["thr"], cell["hold"],
                           cell["low"], cell["high"]]) if is_base else ""
        metrics = dict(record.get("metrics", {}))
        metrics["failure_reasons"] = diag["failure_reasons"]
        metrics["rm0_failure_codes"] = diag["rm0_codes"]
        metrics["lifecycle_path"] = diag["lifecycle_path"]
        metrics["switches"] = record.get("switches")
        out.append({
            "key": Identity(v2, versions).v21,
            "v2": v2,
            "versions_json": canonical({k: vars(v) for k, v in vars(versions).items()}),
            "module_versions_json": canonical({m: versions.kernel.version for m in mods}),
            "data_hash": data_hash,
            "cell_json": canonical({"cell": cell, "modules": mods}),
            "scenario_json": canonical({"cost": cost, "delay": delay,
                                        **({"sample": sample} if sample is not None else {})}),
            "scope": scope,
            "market": "coin",
            "status": status,
            "failure_code": primary_code,
            "excess": float(excess) if excess is not None else None,
            "excess_json": canonical({"primary": excess,
                                      "failure_reasons": diag["failure_reasons"]}),
            "metrics_json": canonical(metrics),
            "regime_json": canonical(regime_norm),
            "benchmarks_json": canonical({
                n: {"status": b.get("status"), "days": b.get("days"),
                    "excess_cagr": b.get("excess_cagr")}
                for n, b in record.get("benchmarks", {}).items()
            }),
            "research_status": RESEARCH_STATUS,
            "validation_status": diag["validation_status"],
            "denominator": True,
            "space_member": is_base,
            "coord": coord,
            "identity_kind": "v2_derived",
            "source": source,
            "source_ref": f"{rows_key}[{index}]",
            "stale_reason": "",
        })
    return out


def _enrich_y3_rows(store: KnowledgeStore, td: Path) -> list[dict]:
    """Add paired stress/concentration validation_status and failure_reasons to y3:* cells."""
    latest = store.latest("cells")
    y3_rows = [r for r in latest.values() if r["scope"].startswith("y3:")]
    if not y3_rows:
        return []
    bench_maps = {m: _y3_bench_lookup(td, m) for m in ("coin", "us")}
    updated = []
    for row in y3_rows:
        market = row["market"]
        cell = json.loads(row["cell_json"])["cell"]
        cost, delay = cell.get("cost", 1), cell.get("delay", 1)
        ev = bench_maps[market].get((cell["lookback"], cell["threshold"], cost, delay))
        regime_norm = (extract_regime_for_market(ev.get("regime_metrics"), market)
                       if ev and "regime_metrics" in ev else {})
        c2 = (bench_maps[market].get((cell["lookback"], cell["threshold"], 2, 1))
              if cost == 1 and delay == 1 else None)
        d2 = (bench_maps[market].get((cell["lookback"], cell["threshold"], 1, 2))
              if cost == 1 and delay == 1 else None)
        diag = diagnose_cell(
            row["excess"],
            market,
            regime_norm=regime_norm,
            year_metrics=ev.get("year_metrics") if ev else None,
            cost2_excess=c2.get("excess_vs_benchmark") if c2 else None,
            delay_excess=d2.get("excess_vs_benchmark") if d2 else None,
            delay_year_metrics=d2.get("year_metrics") if d2 else None,
            scenario={"cost": cost, "delay": delay},
        )
        metrics = json.loads(row["metrics_json"] or "{}")
        metrics["failure_reasons"] = diag["failure_reasons"]
        metrics["rm0_failure_codes"] = diag["rm0_codes"]
        metrics["lifecycle_path"] = diag["lifecycle_path"]
        clean = {k: v for k, v in row.items() if k not in ("seq", "digest")}
        clean["regime_json"] = canonical(regime_norm)
        clean["metrics_json"] = canonical(metrics)
        clean["validation_status"] = diag["validation_status"]
        clean["failure_code"] = (diag["rm0_codes"][0] if diag["rm0_codes"]
                                 else row["failure_code"])
        clean["excess_json"] = canonical({"primary": row["excess"],
                                          "failure_reasons": diag["failure_reasons"]})
        updated.append(clean)
    return updated


def _x1_early_summary(td: Path) -> dict:
    x1 = zb.load_json(td / "x1_early_20261207.json")
    out = {}
    for key, val in x1["results"].items():
        if "regime_metrics" in val:
            norm = extract_regime_for_market(val["regime_metrics"], "coin")
        else:
            raw_r = val.get("benchmarks", {}).get("BTC", {}).get("regime", {})
            norm = normalize_regime_block(raw_r, "BTC")
        out[key] = {
            "excess_vs_benchmark": val.get("excess_vs_benchmark"),
            "regimes": norm["regimes"],
        }
    return {
        "status": x1["status"],
        "usable_dates": x1["usable_dates"],
        "results": out,
        "nulls": {k: v.get("p") for k, v in x1.get("nulls", {}).items() if isinstance(v, dict)},
    }


def _validity_summary_label(regimes: dict) -> str:
    pos = [k for k in ("bull", "bear", "sideways") if regimes.get(k, {}).get("valid")]
    if not regimes:
        return "DATA_INSUFFICIENT"
    if len(pos) == 3:
        return "ALL_REGIMES_POSITIVE"
    if not pos:
        return "NONE_POSITIVE"
    return "_".join(k.upper() for k in pos) + "_ONLY"


def _build_module_regime_validity(
    name: str,
    market: str,
    member_rows: list[dict],
    *,
    ablation: dict | None = None,
    x1_early: dict | None = None,
) -> tuple[str, str]:
    """Compute canonical regime_validity JSON and module status from real evaluated cells."""
    primary = PRIMARY_BENCH[market]
    scored = [r for r in member_rows if r.get("excess") is not None]
    base_scored = [r for r in scored if r.get("space_member")] or scored

    if not base_scored:
        # All cells failed execution or lacked data
        has_exec = any(r.get("failure_code") == FailureCode.EXECUTION.value for r in member_rows)
        val_status = "FAILED" if has_exec else "DATA_INSUFFICIENT"
        codes = [FailureCode.EXECUTION.value] if has_exec else [FailureCode.DATA_SAMPLE.value]
        reasons = ["EXECUTION_ERROR"] if has_exec else ["DATA_INSUFFICIENT_SAMPLE"]
        payload = {
            "labeler": "rm1_regime.label_regimes",
            "market": market,
            "primary_benchmark": primary,
            "evaluated_cells": len(member_rows),
            "scored_cells": 0,
            "regimes": {},
            "validity_summary": "EXECUTION_FAILED" if has_exec else "DATA_INSUFFICIENT",
            "validation_status": val_status,
            "failure_codes": codes,
            "failure_reasons": reasons,
            "representative_cell": None,
            "ablation": ablation,
        }
        return val_status, canonical(payload)

    # Pick representative cell = highest base excess (for honest regime profile of best cell)
    rep = max(base_scored, key=lambda r: r["excess"])
    rep_regime = json.loads(rep.get("regime_json") or "{}").get("regimes", {})
    rep_metrics = json.loads(rep.get("metrics_json") or "{}")

    # Also compute median/mean across scored base cells with regime data
    agg_regimes = {}
    for label, ko in REGIME_LABELS_KO.items():
        r_entries = []
        for r in base_scored:
            rg = json.loads(r.get("regime_json") or "{}").get("regimes", {}).get(label)
            if rg and rg.get("days", 0) > 0:
                r_entries.append(rg)
        rep_item = rep_regime.get(label, {})
        if not r_entries and not rep_item:
            continue
        def _mean(field):
            vals = [e[field] for e in r_entries if e.get(field) is not None]
            return sum(vals) / len(vals) if vals else rep_item.get(field)
        rep_log = rep_item.get("log_excess")
        agg_regimes[label] = {
            "label_ko": ko,
            "days": rep_item.get("days") or (r_entries[0]["days"] if r_entries else 0),
            "rep_excess_cagr": rep_item.get("excess_cagr"),
            "rep_log_excess": rep_log,
            "rep_participation": rep_item.get("participation"),
            "rep_defense": rep_item.get("defense"),
            "mean_log_excess": _mean("log_excess"),
            "mean_participation": _mean("participation"),
            "mean_defense": _mean("defense"),
            "valid": bool(rep_log is not None and rep_log > 0),
        }

    # Aggregate validation status & failure reasons from representative + members
    val_counts = Counter(r.get("validation_status", "UNTESTED") for r in base_scored)
    if val_counts["SCREENED"] > 0:
        mod_status = "SCREENED"
    elif val_counts["FAILED"] > 0:
        mod_status = "FAILED"
    elif val_counts["DATA_INSUFFICIENT"] > 0:
        mod_status = "DATA_INSUFFICIENT"
    else:
        mod_status = "UNTESTED"

    # Never CONFIRMED
    if mod_status == "CONFIRMED":
        raise ValueError("module cannot be CONFIRMED in TRAIN ingest")

    rep_reasons = list(rep_metrics.get("failure_reasons", []))
    rep_rm0 = list(rep_metrics.get("rm0_failure_codes", []))
    if ablation and ablation.get("verdict") == "HARMFUL":
        rep_reasons.append("HARMFUL_ABLATION")
    reason_counts = Counter(
        reason
        for r in base_scored
        for reason in json.loads(r.get("metrics_json") or "{}").get("failure_reasons", [])
    )

    payload = {
        "labeler": "rm1_regime.label_regimes",
        "market": market,
        "primary_benchmark": primary,
        "evaluated_cells": len(member_rows),
        "scored_cells": len(scored),
        "base_scored_cells": len(base_scored),
        "validation_counts": dict(sorted(val_counts.items())),
        "regimes": agg_regimes,
        "validity_summary": _validity_summary_label(agg_regimes),
        "validation_status": mod_status,
        "failure_codes": list(dict.fromkeys(rep_rm0)),
        "failure_reasons": list(dict.fromkeys(rep_reasons)),
        "member_failure_reason_counts": dict(sorted(reason_counts.items())),
        "representative_cell": rep["key"],
        "representative_excess": rep["excess"],
        "ablation": ablation,
        "x1_early": x1_early,
    }
    return mod_status, canonical(payload)


def build_module_rows(store: KnowledgeStore, td: Path, x1_summary: dict) -> list[dict]:
    """Build enriched module rows with populated rm1_regime regime_validity for all modules."""
    cells = list(store.latest("cells").values())
    existing_mods = store.latest("modules")
    k3_main = zb.load_json(td / "k3_pilot_20261207.json")
    k3_us = zb.load_json(td / "k3_pilot_us_20261207.json")

    ablation_map = {}
    for m, doc in (("coin", k3_main), ("us", k3_us)):
        cand = doc["markets"][m].get("candidate")
        if cand and cand.get("ablation"):
            for row in cand["ablation"].get("rows", []):
                ablation_map[(m, row["module"])] = row

    x1_by_mod = {
        ("coin", "funding"): x1_summary["results"].get("K3|base"),
        ("coin", "atr_stop"): x1_summary["results"].get("K3|base"),
        ("coin", "sleeve_K3"): x1_summary["results"].get("K3|base"),
        ("coin", "sleeve_FUND"): x1_summary["results"].get("CR3|base"),
    }

    # Collect every module present across existing_mods and all cells
    module_specs: dict[str, dict] = {}
    for key, mod in existing_mods.items():
        module_specs[key] = {
            "key": key, "name": mod["name"], "version": mod["version"],
            "slot": mod["slot"], "market": mod["market"], "source": mod["source"],
        }

    # Add K3 US fixed-kernel modules and X2/Y5 detector/sleeve modules
    slot_map = {
        "funding": "Indicator", "atr_stop": "Stop",
        "ma_ratio": "Indicator", "inverse_vol": "Sizing",
        "det_DD": "RegimeDetector", "det_MA": "RegimeDetector", "det_VOL": "RegimeDetector",
        "sleeve_K3": "Sleeve", "sleeve_FUND": "Sleeve",
        "sleeve_CASH": "Sleeve", "sleeve_BTC": "Sleeve",
    }
    for row in cells:
        market = row["market"]
        m_vers = json.loads(row.get("module_versions_json") or "{}")
        for m_name, m_ver in m_vers.items():
            key = f"{market}:{m_name}@{m_ver}"
            if key not in module_specs:
                module_specs[key] = {
                    "key": key, "name": m_name, "version": m_ver,
                    "slot": slot_map.get(m_name, "Composite"),
                    "market": market, "source": f"{row['source']} (enriched by z2)",
                }

    out = []
    for key in sorted(module_specs):
        spec = module_specs[key]
        market, m_name, m_ver = spec["market"], spec["name"], spec["version"]
        # Match cells that use this module name & version in this market
        members = [
            r for r in cells
            if r["market"] == market
            and json.loads(r.get("module_versions_json") or "{}").get(m_name) == m_ver
        ]
        # For legacy K3 coin/us old version, also include y3/k3 cells if exact version matched
        status, validity_json = _build_module_regime_validity(
            m_name, market, members,
            ablation=ablation_map.get((market, m_name)),
            x1_early=x1_by_mod.get((market, m_name)),
        )
        out.append({
            "key": key,
            "name": m_name,
            "version": m_ver,
            "slot": spec["slot"],
            "market": market,
            "status": status,
            "evidence_json": canonical(sorted(r["key"] for r in members)),
            "regime_validity": validity_json,
            "source": spec["source"],
        })
    return out


def enrich_ingest(store_root: Path | None = None, td: Path | None = None) -> dict:
    """Run full Z2 enrichment ingest (K3 + K3_US + X1 + X2 + Y5 + Y3) idempotently."""
    td = require_trading_data_dir(str(td) if td else os.environ.get("TRADING_DATA_DIR"))
    store = KnowledgeStore(store_root)

    # 1. Enrich K3 coin + K3 us (old failed) + K3 us (fixed re-run, 17 cells)
    k3_coin_rows, coin_parity = _enrich_k3_block(td, "k3_pilot_20261207.json", "coin")
    k3_us_old_rows, _ = _enrich_k3_block(td, "k3_pilot_20261207.json", "us")
    k3_us_new_rows, us_parity = _enrich_k3_block(td, "k3_pilot_us_20261207.json", "us")

    # 2. Enrich X2 switch (1,525 cells)
    x2_doc = zb.load_json(td / "x2_switch_20261207.json")
    x2_here = HERE / "x2_switch.py"
    x2_versions = Versions(
        Component("x2-regime-switch", file_sha(x2_here)),
        Component("x2-static-refs", file_sha(x2_here)),
        Component("x2-fees-" + canonical(x2_doc["fees"]), "1"),
        Component("x2-analyze", file_sha(HERE / "x2_analyze.py")),
    )
    x2_rows = _enrich_switch_rows(
        x2_doc, scope="x2:switch", source="x2_switch_20261207.json",
        versions=x2_versions, rows_key="cells", v2_scope="x2:switch",
    )

    # 3. Ingest & enrich Y5 switch sleeves (128 cells)
    y5_doc = zb.load_json(td / "Y5_switch_sleeves_20261208.json")
    y5_here = HERE / "y5_switch_sleeves.py"
    y5_versions = Versions(
        Component("y5-switch-sleeves", file_sha(y5_here)),
        Component("y5-static-refs", file_sha(y5_here)),
        Component("y5-fees-" + canonical(y5_doc["fees"]), "1"),
        Component("y5-funding-neutral", file_sha(HERE / "y5_funding_neutral.py")),
    )
    y5_rows = _enrich_switch_rows(
        y5_doc, scope="y5:switch", source="Y5_switch_sleeves_20261208.json",
        versions=y5_versions, rows_key="rows", v2_scope="y5:switch",
    )

    # 4. Enrich Y3 cells already in store
    y3_rows = _enrich_y3_rows(store, td)

    all_cells = k3_coin_rows + k3_us_old_rows + k3_us_new_rows + x2_rows + y5_rows + y3_rows
    if any(r["status"] == "CONFIRMED" or r["validation_status"] == "CONFIRMED" for r in all_cells):
        raise ValueError("CONFIRMED is forbidden in TRAIN ingest")

    # 5. Experiment rows for K3 US re-run, Y5 switch, Y5 funding parity, X1 early + sens
    x1_summary = _x1_early_summary(td)
    x1_sens = zb.load_json(td / "x1_early_sens_20261207.json")
    y5_parity = zb.load_json(td / "Y5_funding_parity_20261208.json")
    k3_us_doc = zb.load_json(td / "k3_pilot_us_20261207.json")["markets"]["us"]
    exp_rows = [
        {
            "key": "run:k3_pilot_us:us", "kind": "pilot_run", "scope": "k3:us",
            "status": "FAILED", "failure_code": FailureCode.BENCHMARK.value, "verdict": "",
            "research_status": RESEARCH_STATUS, "registry_ids_json": "[]",
            "cell_keys_json": canonical([r["key"] for r in k3_us_new_rows]),
            "denominator": False,
            "payload_json": canonical({
                "cells": len(k3_us_new_rows),
                "cells_counted_in_denominator": k3_us_doc["cells_counted_in_denominator"],
                "candidate_base_excess": k3_us_doc["candidate"]["base"]["excess_vs_benchmark"],
                "rm1_regime_parity_max_diff": us_parity["max_diff"],
            }),
            "source": "k3_pilot_us_20261207.json", "source_ref": "markets.us",
        },
        {
            "key": "run:y5_switch", "kind": "pilot_run", "scope": "y5:switch",
            "status": "FAILED", "failure_code": FailureCode.DELAY_STRESS.value, "verdict": "",
            "research_status": RESEARCH_STATUS, "registry_ids_json": "[]",
            "cell_keys_json": canonical([r["key"] for r in y5_rows]),
            "denominator": False,
            "payload_json": canonical({
                "cells": len(y5_rows),
                "ledger": y5_doc["ledger"],
                "failure_note": "delay_1bar_drop_2021_negative_vs_BTC",
            }),
            "source": "Y5_switch_sleeves_20261208.json", "source_ref": "summary",
        },
        {
            "key": "run:y5_funding_parity", "kind": "parity_check", "scope": "y5:parity",
            "status": "UNVERIFIED", "failure_code": "", "verdict": "",
            "research_status": RESEARCH_STATUS, "registry_ids_json": "[]",
            "cell_keys_json": "[]", "denominator": False,
            "payload_json": canonical(y5_parity),
            "source": "Y5_funding_parity_20261208.json", "source_ref": "root",
        },
        {
            "key": "run:x1_early", "kind": "fixed_check", "scope": "x1:early",
            "status": "UNVERIFIED", "failure_code": "", "verdict": "",
            "research_status": x1_summary["status"],
            "registry_ids_json": canonical(y2_ingest.registry_ids("x1_early")),
            "cell_keys_json": "[]", "denominator": False,
            "payload_json": canonical(x1_summary),
            "source": "x1_early_20261207.json", "source_ref": "results",
        },
        {
            "key": "run:x1_early_sens", "kind": "fixed_check", "scope": "x1:early_sens",
            "status": "UNVERIFIED", "failure_code": "", "verdict": "",
            "research_status": x1_sens.get("status", x1_summary["status"]),
            "registry_ids_json": "[]", "cell_keys_json": "[]", "denominator": False,
            "payload_json": canonical({"removed_spikes": x1_sens.get("removed_spikes", 21),
                                       "keys": sorted(x1_sens.get("results", {}).keys())}),
            "source": "x1_early_sens_20261207.json", "source_ref": "results",
        },
    ]

    written_cells = store.append("cells", all_cells)
    written_exps = store.append("experiments", exp_rows)

    # 6. Build and write enriched modules table with populated regime_validity
    mod_rows = build_module_rows(store, td, x1_summary)
    written_mods = store.append("modules", mod_rows)

    # 7. Rebuild and persist TrialLedger snapshot
    ledger = zb.build_trial_ledger(store)
    snap = zb.write_trial_ledger_snapshot(store, ledger, {
        "enriched_by": "z2_enrich_ingest",
        "rm1_regime_parity": {
            "k3_coin_max_diff": coin_parity["max_diff"] if coin_parity else None,
            "k3_us_max_diff": us_parity["max_diff"] if us_parity else None,
        },
    })

    latest_cells = list(store.latest("cells").values())
    latest_mods = list(store.latest("modules").values())
    return {
        "written": {"cells": written_cells, "experiments": written_exps, "modules": written_mods},
        "rm1_regime_parity": {
            "k3_coin_max_diff": coin_parity["max_diff"] if coin_parity else None,
            "k3_us_max_diff": us_parity["max_diff"] if us_parity else None,
        },
        "denominator_cells": ledger.summary()["cells_counted_in_denominator"],
        "confirmed_cells": sum(1 for r in latest_cells
                               if r["status"] == "CONFIRMED" or r["validation_status"] == "CONFIRMED"),
        "validation_status_counts": dict(sorted(Counter(r["validation_status"]
                                                        for r in latest_cells).items())),
        "modules_total": len(latest_mods),
        "modules_not_evaluated": sum(1 for m in latest_mods
                                     if m["regime_validity"] in ("", "NOT_EVALUATED", None)),
        "snapshot": snap,
        "store_verify": store.verify(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=None)
    args = parser.parse_args()
    result = enrich_ingest(args.store)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
