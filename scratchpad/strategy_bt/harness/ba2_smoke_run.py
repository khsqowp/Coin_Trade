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
    evaluate_cell,
    holm_adjust,
)
from ba2_loaders import INTERFACE_VERSION, load_coin_universe, load_us_etf_universe, trading_data_root
from ba2_registry import export_catalog_dict, list_plugins, make_cell_spec


def run_smoke(
    *,
    out_path: Path,
    n_null_shifts: int = 1000,
    min_qvol_usd: float = 1_000_000.0,
    seed: int = 20261207,
) -> dict[str, Any]:
    out_path = require_within_trading_data(out_path)
    if out_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {out_path}")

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
            res = evaluate_cell(cell, panel, n_null_shifts=n_null_shifts, seed=seed, run_oos_checks=True)
            results.append(res)
            if mode == "survivor_only":
                by_pair_surv[cell.pair_key] = res
            else:
                by_pair_del[cell.pair_key] = res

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
        res = evaluate_cell(cell, us_panel, n_null_shifts=n_null_shifts, seed=seed, run_oos_checks=True)
        results.append(res)

    n_denom = sum(1 for r in results if r.get("counts_in_denominator", True))
    p_sharpe = [float(r["null_stats"].get("emp_p_sharpe", 1.0)) for r in results]
    bonf = bonferroni_adjust(p_sharpe, n_denom)
    holm = holm_adjust(p_sharpe, n_denom)

    for idx, r in enumerate(results):
        ann = 365.0 if r["market"] == "coin" else 252.0
        m = r["metrics"]
        dsr_info = deflated_sharpe_ratio(
            sharpe_ann=float(m["sharpe"]),
            n_obs=int(m["n_obs"]),
            skew=float(m["skew"]),
            ex_kurt=float(m["ex_kurt"]),
            n_trials=n_denom,
            ann_factor=ann,
        )
        r["post_processing"] = {
            "denominator_n": n_denom,
            "bonferroni_p_sharpe": bonf[idx],
            "holm_p_sharpe": holm[idx],
            "dsr": dsr_info["dsr"],
            "sr0_ann": dsr_info["sr0_ann"],
            "z_dsr": dsr_info["z_dsr"],
            "passes_adjusted_gate": bool(
                holm[idx] <= 0.05
                and dsr_info["dsr"] >= 0.95
                and r["benchmarks"]["beats_static_benchmark"]
                and r["oos_checks"].get("time_oos_pass", False)
                and (r["oos_checks"].get("symbol_oos_pass", True) if r["market"] == "coin" else True)
                and r["universe_mode"] == "with_delisted"
            ),
        }

    paired_comparisons = [
        compare_survivorship_pair(by_pair_surv[pk], by_pair_del[pk])
        for pk in sorted(by_pair_surv.keys())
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
