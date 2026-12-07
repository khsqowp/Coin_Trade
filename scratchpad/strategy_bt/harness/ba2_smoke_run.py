"""Small local smoke runner for BA2 (1 default cell per family; NO large-scale batch run).

Runs:
  - 8 Coin families x 2 universe modes (survivor_only & with_delisted) = 16 coin cells (8 pairs)
  - 4 US ETF families x 1 universe mode (survivor_only) = 4 US ETF cells
  - Total: 20 cells (all counted in cells_counted_in_denominator), each with 1,000 circular shifts,
    Bonferroni/Holm/DSR post-processing, time OOS, symbol half-split, and paired SURVIVORSHIP_FLAG.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_within_trading_data
from ba2_eval import (
    bonferroni_adjust,
    compare_survivorship_pair,
    deflated_sharpe_ratio,
    evaluate_cell_with_stress,
    holm_adjust,
)
from ba2_loaders import INTERFACE_VERSION, load_coin_universe, load_us_etf_universe, trading_data_root
from ba2_registry import export_catalog_dict, list_plugins, make_cell_spec


def _validated_null_pvalues(stats: dict[str, Any]) -> tuple[float, float]:
    draws = stats.get("n_shifts", 0)
    sampled = stats.get("n_unique_sampled_shifts", 0)
    possible = stats.get("n_unique_possible_shifts", 0)
    skipped = stats.get("null_skipped", True)
    if (type(skipped) is not bool or any(type(n) is not int for n in (draws, sampled, possible))
            or not 0 <= sampled <= possible or draws != sampled
            or skipped != (draws == 0)):
        raise ValueError("Inconsistent BA2 circular null sample counts")
    floor = 1.0 / (draws + 1)
    declared = stats.get("min_achievable_p", 1.0)
    if type(declared) not in (int, float) or declared != floor:
        raise ValueError("Incorrect BA2 circular null p-value floor")
    values = tuple(stats.get(key, 1.0 if skipped else None)
                   for key in ("emp_p_sharpe", "emp_p_net"))
    if any(type(p) not in (int, float) or not math.isfinite(p) or not floor <= p <= 1.0
           for p in values):
        raise ValueError("BA2 circular null p-value outside attainable range")
    for p in values:
        numerator = p * (draws + 1)
        if not math.isclose(numerator, round(numerator), rel_tol=1e-15, abs_tol=1e-12):
            raise ValueError("BA2 circular null p-value is outside the empirical grid")
    return values


def _resolved_null(stats, required):
    return (not stats.get("null_resolution_warning", True)
            and stats.get("n_unique_sampled_shifts", 0) >= required
            and stats.get("min_achievable_p", 1.0) <= 0.05)


def apply_batch_post_processing(
    results: list[dict[str, Any]],
    *,
    min_null_shifts: int = 1000,
    min_unique_shifts: int = 20,
) -> int:
    """Apply Bonferroni/Holm (on both Sharpe and Net p-values), DSR, and full gate check."""
    n_denom = sum(1 for r in results if r.get("counts_in_denominator", True))
    if n_denom < 1:
        return 0
    required = max(min_unique_shifts, min_null_shifts)
    eligible = {}
    for idx, row in enumerate(results):
        stats = row.get("null_stats", {})
        pvalues = _validated_null_pvalues(stats)
        if (row.get("counts_in_denominator", True) and row.get("status") == "OK"
                and row.get("universe_mode") == "with_delisted" and _resolved_null(stats, required)):
            eligible[idx] = pvalues
    p_sharpe, p_net = zip(*eligible.values()) if eligible else ((), ())
    bonf_sh = dict(zip(eligible, bonferroni_adjust(p_sharpe, n_denom), strict=True))
    holm_sh = dict(zip(eligible, holm_adjust(p_sharpe, n_denom), strict=True))
    bonf_net = dict(zip(eligible, bonferroni_adjust(p_net, n_denom), strict=True))
    holm_net = dict(zip(eligible, holm_adjust(p_net, n_denom), strict=True))

    for idx, r in enumerate(results):
        ann = 365.0 if r["market"] == "coin" else 252.0
        m = r["metrics"]
        dsr_info = deflated_sharpe_ratio(
            sharpe_ann=float(m.get("sharpe", 0.0)),
            n_obs=int(m.get("n_obs", 0)),
            skew=float(m.get("skew", 0.0)),
            ex_kurt=float(m.get("ex_kurt", 0.0)),
            n_trials=n_denom,
            ann_factor=ann,
        )
        stress_ok = bool(r.get("stress_retention", {}).get("stress_pass", False))
        conc_ok = bool(
            r.get("oos_checks", {}).get("concentration_pass", False)
            and float(m.get("max_year_log_share", 1.0)) <= 0.70
        )
        ns = r.get("null_stats", {})
        n_shifts_val = int(ns.get("n_shifts", 0))
        null_min_shifts_ok = bool(n_shifts_val >= int(min_null_shifts))
        null_resolution_ok = _resolved_null(ns, required)
        corrected_sh = holm_sh.get(idx, 1.0)
        corrected_net = holm_net.get(idx, 1.0)
        null_ok = (
            not bool(ns.get("null_skipped", True))
            and null_min_shifts_ok
            and null_resolution_ok
            and corrected_sh <= 0.05
            and corrected_net <= 0.05
        )
        r["post_processing"] = {
            "denominator_n": n_denom,
            "bonferroni_p_sharpe": bonf_sh.get(idx, 1.0),
            "holm_p_sharpe": corrected_sh,
            "bonferroni_p_net": bonf_net.get(idx, 1.0),
            "holm_p_net": corrected_net,
            "dsr": dsr_info["dsr"],
            "sr0_ann": dsr_info["sr0_ann"],
            "z_dsr": dsr_info["z_dsr"],
            "null_min_shifts_pass": null_min_shifts_ok,
            "null_resolution_pass": null_resolution_ok,
            "null_pass": bool(null_ok),
            "stress_pass": stress_ok,
            "concentration_pass": conc_ok,
            "passes_adjusted_gate": bool(
                r.get("status") == "OK"
                and null_ok
                and dsr_info["dsr"] >= 0.95
                and r.get("benchmarks", {}).get("beats_static_benchmark", False)
                and r.get("oos_checks", {}).get("time_oos_pass", False)
                and r.get("oos_checks", {}).get("symbol_oos_pass", False)
                and conc_ok
                and stress_ok
                and r.get("universe_mode") == "with_delisted"
            ),
        }
    return n_denom


def run_smoke(
    *,
    out_path: Path,
    n_null_shifts: int = 1000,
    min_qvol_usd: float = 1_000_000.0,
    seed: int = 20261207,
    allow_small_null_for_test: bool = False,
) -> dict[str, Any]:
    out_path = require_within_trading_data(out_path)
    if out_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {out_path}")
    if n_null_shifts < 1000 and not allow_small_null_for_test:
        raise ValueError(f"n_null_shifts must be >= 1000 for smoke/batch runs; got {n_null_shifts}")

    coin_surv = load_coin_universe("survivor_only", min_qvol_usd=min_qvol_usd)
    coin_del = load_coin_universe("with_delisted", min_qvol_usd=min_qvol_usd)
    us_panel = load_us_etf_universe("survivor_only")

    results: list[dict[str, Any]] = []
    by_pair_surv: dict[str, dict[str, Any]] = {}
    by_pair_del: dict[str, dict[str, Any]] = {}

    for spec in list_plugins("coin"):
        for mode, panel in (("survivor_only", coin_surv), ("with_delisted", coin_del)):
            cell = make_cell_spec(
                market="coin",
                plugin=spec.name,
                universe_mode=mode,
                params=spec.default_params,
                cost_mult=1.0,
                lag=1,
                min_qvol_usd=min_qvol_usd,
                delist_haircut=0.0,
            )
            bundle = evaluate_cell_with_stress(
                cell, panel, n_null_shifts=n_null_shifts, seed=seed, run_oos_checks=True
            )
            results.extend(bundle["all_records"])
            for rec in bundle["all_records"]:
                if mode == "survivor_only":
                    by_pair_surv[rec["pair_key"]] = rec
                else:
                    by_pair_del[rec["pair_key"]] = rec

    for spec in list_plugins("us_etf"):
        cell = make_cell_spec(
            market="us_etf",
            plugin=spec.name,
            universe_mode="survivor_only",
            params=spec.default_params,
            cost_mult=1.0,
            lag=1,
            min_qvol_usd=0.0,
            delist_haircut=0.0,
        )
        bundle = evaluate_cell_with_stress(
            cell, us_panel, n_null_shifts=n_null_shifts, seed=seed, run_oos_checks=True
        )
        results.extend(bundle["all_records"])

    n_denom = apply_batch_post_processing(results)

    paired_comparisons = [
        compare_survivorship_pair(by_pair_surv[pk], by_pair_del[pk])
        for pk in sorted(by_pair_surv.keys())
        if pk in by_pair_del
    ]

    payload = {
        "lane": "BA2",
        "interface_version": INTERFACE_VERSION,
        "scope_label": "TRAIN_ONLY_NOT_G",
        "g_eligible": False,
        "smoke_only": True,
        "cells_counted_in_denominator": n_denom,
        "n_null_shifts": int(n_null_shifts),
        "seed": int(seed),
        "catalog_summary": export_catalog_dict(),
        "universe_provenance": {
            "coin_survivor_only": coin_surv.provenance,
            "coin_with_delisted": coin_del.provenance,
            "us_etf_survivor_only": us_panel.provenance,
        },
        "paired_survivorship": paired_comparisons,
        "results": results,
    }
    raw = json.dumps(payload, indent=2, allow_nan=False)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(raw, encoding="utf-8")
    digest = sha256(out_path.read_bytes()).hexdigest()
    print(f"wrote {out_path} ({len(raw)} bytes, sha256={digest[:12]}, cells={n_denom})")
    return payload


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="BA2 small local smoke runner")
    ap.add_argument(
        "--out",
        type=Path,
        default=trading_data_root() / "ba2_smoke_20261207.json",
    )
    ap.add_argument("--null-shifts", type=int, default=1000)
    ap.add_argument("--min-qvol", type=float, default=1_000_000.0)
    a = ap.parse_args(argv)
    run_smoke(out_path=a.out, n_null_shifts=a.null_shifts, min_qvol_usd=a.min_qvol)


if __name__ == "__main__":
    main()
