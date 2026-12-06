"""Lane H5: Crypto verification strengthening & sleeve combination runner.

Strictly TRAIN-only (<= 2023-11-06). Imports frozen runners via hx_coin without
editing any other lane's files. Enforces TRADING_DATA_DIR boundary on all I/O.

Usage:
  TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data \\
    .venv/bin/python -B scratchpad/strategy_bt/harness/h5_coin_run.py \\
    --out $TRADING_DATA_DIR/hx_coin_h5_verify_20261206.json
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import hx_coin as H
import plugins_coin as P1
import plugins_coin_r2 as P2
import plugins_coin_r3 as P3
import report_coin as RC
import h5_coin_core as C

H2_JSON_FILES = (
    "hx_coin_c01_14_20261206.json",
    "hx_coin_c15_24_20261206.json",
    "hx_coin_c25_28_20261206.json",
)

# Coin cumulative denominator tiers (auditable from docs/research/registry.jsonl)
# - h2_only: 399 cells in H2 (C01..C28)
# - coin_sprint_plus_h2: 148 cells (2026-12-05..06 coin sprint: #265,#266,#270,#271,#274-#277,#281,#285,#286,#288) + 399 H2 = 547
# - project_coin_cum: 6370 (pre-Lane-R provisional N_eff) + 35 + 18 + 21 + 18 + 2 + 399 = 6863
COIN_DENOMINATORS = {
    "h2_only": 399,
    "coin_sprint_plus_h2": 547,
    "project_coin_cum": 6863,
}

# Global worker context (populated once per process via initializer)
_W_PANELS: dict[str, H.CryptoPanel] = {}
_W_PLUGINS: dict[str, H.CoinPlugin] = {}


def _all_plugin_map() -> dict[str, H.CoinPlugin]:
    plugins = list(P1.REF_PLUGINS) + list(P1.PLUGINS) + list(P2.PLUGINS) + list(P3.PLUGINS)
    return {p.name: p for p in plugins}


def _init_worker() -> None:
    global _W_PANELS, _W_PLUGINS
    _W_PANELS, _ = H.load_panels(use_cache=True)
    _W_PLUGINS = _all_plugin_map()


def _null_worker(task: tuple) -> tuple[str, dict[str, Any], np.ndarray, np.ndarray]:
    cid, fam_name, axis_a, axis_b, obs_net, obs_sharpe, n_draws, seed, shifts_override = task
    plugin = _W_PLUGINS[fam_name]
    panel = _W_PANELS[plugin.universe]
    sf = panel.signal_frame()
    step = int(plugin.step(axis_a, axis_b))
    days = np.arange(plugin.warmup, panel.n_complete, step, dtype=int)
    targets = plugin.fn(sf, days, axis_a, axis_b)
    # Observed base NAV for exact daily_returns input to DSR
    path, _, _ = H.simulate_weights(panel, days, targets, *H.SCENARIOS["base"], long_only=plugin.long_only)
    ns = H.nav_series(path, panel.dates)
    dr = H.daily_returns(ns).dropna().to_numpy(dtype=float)
    summary, null_nets, null_sharpes = C.run_circular_shift_null_weights(
        panel=panel,
        warmup=plugin.warmup,
        days=days,
        targets=targets,
        obs_net=obs_net,
        obs_sharpe=obs_sharpe,
        obs_daily_rets=dr,
        denoms=COIN_DENOMINATORS,
        n_draws=n_draws,
        seed=seed,
        shifts_override=shifts_override,
    )
    return cid, summary, null_nets, null_sharpes


def _load_h2_families(td: Path) -> dict[str, dict]:
    fams: dict[str, dict] = {}
    for fn in H2_JSON_FILES:
        p = H.require_within_trading_data(td / fn)
        doc = json.loads(p.read_text(encoding="utf-8"))
        for fname, fdata in doc["families"].items():
            fams[fname] = fdata
    return fams


def _analyze_family_plateau(
    fam_name: str,
    fdata: dict,
    plugin: H.CoinPlugin,
    panel: H.CryptoPanel,
) -> dict[str, Any]:
    """Task (1): Enrich every cell of a family with plateau, FLAG-neighbor, and top-year metrics."""
    cells = fdata["cells"]
    flag_map = {c["id"]: RC.is_flag(c) for c in cells}
    lc_map = {c["id"]: (RC.is_flag(c) and RC.is_low_corr(c)) for c in cells}
    by_xy = {(c["x"], c["y"]): c for c in cells}

    enriched = []
    for c in cells:
        x, y = c["x"], c["y"]
        nbs = [
            by_xy[(nx, ny)]
            for nx in (x - 1, x, x + 1)
            for ny in (y - 1, y, y + 1)
            if (nx, ny) != (x, y) and (nx, ny) in by_xy
        ]
        nb_flag_frac = sum(flag_map[o["id"]] for o in nbs) / len(nbs) if nbs else 0.0
        nb_lc_frac = sum(lc_map[o["id"]] for o in nbs) / len(nbs) if nbs else 0.0
        sh = c["base"].get("sharpe")
        sh_flat = None
        if sh is not None and sh > 0 and nbs:
            sh_flat = sum(
                o["base"].get("sharpe") is not None and o["base"]["sharpe"] >= 0.75 * sh
                for o in nbs
            ) / len(nbs)

        # Evaluate NAV for top-year ex-best Sharpe on FLAG/LC or interior top cells
        sc_base = c["base"]
        pos_share = sc_base.get("positive_pnl_share") or {}
        top_year_pnl_share = max(pos_share.values()) if pos_share else None
        top_year_key = max(pos_share, key=lambda k: pos_share[k]) if pos_share else None

        yd = {}
        if flag_map[c["id"]] or c["id"] == fdata.get("winner") or fam_name in ("CR-DISP-SHARPE-LS", "CR-DISP-RESID-SHARPE"):
            _, navs, _ = C.eval_single_cell(plugin, panel, c["axis_a"], c["axis_b"])
            yd = C.year_dependency_metrics(navs["base"], sc_base.get("annual_returns"))

        enriched.append({
            "id": c["id"],
            "family": fam_name,
            "universe": c["universe"],
            "axis_a": c["axis_a"],
            "axis_b": c["axis_b"],
            "x": x,
            "y": y,
            "edge": c["edge"],
            "is_flag": flag_map[c["id"]],
            "is_flag_lc": lc_map[c["id"]],
            "net_return": sc_base["net_return"],
            "mdd": sc_base["mdd"],
            "pf": sc_base["pf"],
            "sharpe": sh,
            "trades": sc_base["trades"],
            "cost_2x_net": c["cost_2x"]["net_return"],
            "delay_1bar_net": c["delay_1bar"]["net_return"],
            "annualized_turnover": sc_base.get("annualized_turnover"),
            "active_days_frac": sc_base.get("active_days_frac"),
            "btc_rel_2022": sc_base.get("2022_btc_relative"),
            "btc_rel_2018": sc_base.get("2018_relative"),
            "corr_i37": c["corr_i37"],
            "corr_i06": c["corr_i06"],
            "corr_btc": c["corr_btc"],
            "flatness": c["flatness"],
            "flatness_pass": c["flatness_pass"],
            "nb_flag_frac": nb_flag_frac,
            "nb_flag_lc_frac": nb_lc_frac,
            "sharpe_flatness_75": sh_flat,
            "annual_returns": sc_base.get("annual_returns"),
            "positive_pnl_share": pos_share,
            "top_year": top_year_key,
            "top_year_pnl_share": top_year_pnl_share,
            **yd,
        })

    flag_lc_cells = [e for e in enriched if e["is_flag_lc"]]
    int_flag_lc = [e for e in flag_lc_cells if not e["edge"]]
    int_flag = [e for e in enriched if e["is_flag"] and not e["edge"]]
    winner_cell = next((e for e in enriched if e["id"] == fdata.get("winner")), None)

    def _best_by_calmar(lst):
        if not lst:
            return None
        return max(lst, key=lambda e: (e["sharpe"] or -99.0, (e["net_return"] or -99.0) / max(e["mdd"] or 1.0, 0.05)))

    best_int_lc = _best_by_calmar(int_flag_lc)
    best_int_flag = _best_by_calmar(int_flag)
    return {
        "family": fam_name,
        "prefix": fdata["prefix"],
        "universe": fdata["universe"],
        "axis_names": fdata["axis_names"],
        "n_cells": len(enriched),
        "n_flag": sum(e["is_flag"] for e in enriched),
        "n_flag_lc": len(flag_lc_cells),
        "n_interior_flag": len(int_flag),
        "n_interior_flag_lc": len(int_flag_lc),
        "winner_id": fdata.get("winner"),
        "winner_is_interior": bool(winner_cell and not winner_cell["edge"]),
        "winner_promotable": fdata.get("winner_promotable"),
        "best_interior_flag_lc_id": best_int_lc["id"] if best_int_lc else None,
        "best_interior_flag_id": best_int_flag["id"] if best_int_flag else None,
        "cells": enriched,
    }


def _evaluate_survivorship_cell(
    label: str,
    plugin: H.CoinPlugin,
    panel: H.CryptoPanel,
    axis_a: Any,
    axis_b: Any,
    drop_sets: dict[str, set[str]],
) -> dict[str, Any]:
    """Run full-universe symbol breakdown + bottom-3 volume leave-out + leave-top1-symbol-out."""
    base_scen, base_navs, base_path = C.eval_single_cell(plugin, panel, axis_a, axis_b)
    sym_names = H.ALT_SYMBOLS if plugin.mode == "um_paired" else panel.symbols
    decomp = C.symbol_contribution_breakdown(base_path, sym_names)

    # Also build leave-top1-symbol-out (skip if top1 == BTC for um_paired, though um_paired uses ALT_SYMBOLS)
    all_drops = dict(drop_sets)
    top1 = decomp["top1_symbol"]
    if top1 and not (plugin.mode == "um_paired" and top1 == H.BTC_SYMBOL):
        all_drops[f"drop_top1_{top1}"] = {top1}

    leave_outs: dict[str, Any] = {}
    for dname, dsyms in all_drops.items():
        sc, navs, _ = C.eval_single_cell(plugin, panel, axis_a, axis_b, drop_symbols=dsyms)
        b = sc["base"]
        yd = C.year_dependency_metrics(navs["base"], b.get("annual_returns"))
        leave_outs[dname] = {
            "dropped_symbols": sorted(dsyms),
            "status": b["status"],
            "net_return": b["net_return"],
            "mdd": b["mdd"],
            "pf": b["pf"],
            "sharpe": b.get("sharpe"),
            "trades": b["trades"],
            "cost_2x_net": sc["cost_2x"]["net_return"],
            "delay_1bar_net": sc["delay_1bar"]["net_return"],
            "btc_rel_2022": b.get("2022_btc_relative"),
            "btc_rel_2018": b.get("2018_relative"),
            "net_ratio_vs_full": (
                float(b["net_return"] / base_scen["base"]["net_return"])
                if (b["net_return"] is not None and base_scen["base"]["net_return"] not in (None, 0.0))
                else None
            ),
            "sharpe_diff_vs_full": (
                float(b["sharpe"] - base_scen["base"]["sharpe"])
                if (b.get("sharpe") is not None and base_scen["base"].get("sharpe") is not None)
                else None
            ),
            "net_excl_best_year": yd.get("net_excl_best_year"),
        }

    return {
        "label": label,
        "family": plugin.name,
        "universe": plugin.universe,
        "mode": plugin.mode,
        "axis_a": axis_a,
        "axis_b": axis_b,
        "full_base": {
            "net_return": base_scen["base"]["net_return"],
            "mdd": base_scen["base"]["mdd"],
            "pf": base_scen["base"]["pf"],
            "sharpe": base_scen["base"].get("sharpe"),
            "trades": base_scen["base"]["trades"],
            "cost_2x_net": base_scen["cost_2x"]["net_return"],
            "delay_1bar_net": base_scen["delay_1bar"]["net_return"],
            "btc_rel_2022": base_scen["base"].get("2022_btc_relative"),
            "btc_rel_2018": base_scen["base"].get("2018_relative"),
        },
        "symbol_decomposition": decomp,
        "leave_outs": leave_outs,
    }


def _build_corr_matrix(nav_map: dict[str, pd.Series]) -> dict[str, dict[str, float | None]]:
    keys = list(nav_map.keys())
    out: dict[str, dict[str, float | None]] = {}
    for a in keys:
        out[a] = {}
        for b in keys:
            out[a][b] = 1.0 if a == b else H.nav_correlation(nav_map[a], nav_map[b])
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n-draws", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=202612065)
    ap.add_argument("--workers", type=int, default=min(12, os.cpu_count() or 4))
    args = ap.parse_args(argv)

    td = H._trading_data_root()
    out_path = H.require_within_trading_data(args.out)
    nav_dir = H.require_within_trading_data(td / "hx_nav")
    nav_dir.mkdir(parents=True, exist_ok=True)

    panels, qa = H.load_panels(use_cache=True)
    plugin_map = _all_plugin_map()
    h2_fams = _load_h2_families(td)

    # ------------------------------------------------------------------
    # Volume rankings for survivorship leave-out
    # ------------------------------------------------------------------
    um_rank_mean = C.rank_symbols_by_qvol(panels["um"], "mean")
    um_rank_med = C.rank_symbols_by_qvol(panels["um"], "median")
    sp_rank_mean = C.rank_symbols_by_qvol(panels["spot"], "mean")
    sp_rank_med = C.rank_symbols_by_qvol(panels["spot"], "median")

    um_bot3_mean = {s for s, _ in um_rank_mean[:3]}
    sp_bot3_mean = {s for s, _ in sp_rank_mean[:3]}
    sp_bot3_med = {s for s, _ in sp_rank_med[:3]}

    print(f"UM bottom-3 (mean & median): {sorted(um_bot3_mean)}")
    print(f"Spot bottom-3 (mean):        {sorted(sp_bot3_mean)}")
    print(f"Spot bottom-3 (median):      {sorted(sp_bot3_med)}")

    # ------------------------------------------------------------------
    # Task (1): Flatness, plateau, and top-year dependency
    # ------------------------------------------------------------------
    tier1_fams = [
        "CR-SPOT-DUALMOM",
        "CR-SPOT-DUALMOM-EXT",
        "CR-SPOT-TSMOM-VT",
        "CR-SPOT-SHARPE-DUALMOM",
    ]
    tier2_fams = [
        "CR-DISP-SHARPE-LS",
        "CR-DISP-RESID-SHARPE",
        "CR-UM-DUALMOM-VT",
        "CR-UM-SHARPE-DUALMOM",
        "CR-SPOT-BREAKOUT-VT",
    ]

    task1_families: dict[str, Any] = {}
    flag_lc_records: list[dict] = []
    for fname in tier1_fams + tier2_fams:
        plug = plugin_map[fname]
        res = _analyze_family_plateau(fname, h2_fams[fname], plug, panels[plug.universe])
        res["tier"] = "FLAG_LC_30" if fname in tier1_fams else "UM15_AND_COMPANION"
        task1_families[fname] = res
        if fname in tier1_fams:
            for c in res["cells"]:
                if c["is_flag_lc"]:
                    flag_lc_records.append(c)

    assert len(flag_lc_records) == 30, f"expected 30 FLAG+LC cells, got {len(flag_lc_records)}"
    print(f"[Task 1] Analyzed {len(task1_families)} families; confirmed {len(flag_lc_records)} FLAG+LC cells.")

    # Pick Tier-2 UM15 & companion representative cells for Tasks (2)-(5)
    c27_best_id = task1_families["CR-UM-SHARPE-DUALMOM"]["best_interior_flag_id"] or "C27-06"
    tier2_cell_specs = [
        ("C12-08", "CR-DISP-SHARPE-LS", 30, 0.4),
        ("C25-02", "CR-DISP-RESID-SHARPE", 18, 0.3),
        ("C25-03", "CR-DISP-RESID-SHARPE", 18, 0.5),
        ("C25-05", "CR-DISP-RESID-SHARPE", 25, 0.3),
        ("C16-11", "CR-UM-DUALMOM-VT", 30, 0.30),
        ("C24-05", "CR-SPOT-BREAKOUT-VT", 21, 0.25),
    ]
    c27_cell = next(c for c in task1_families["CR-UM-SHARPE-DUALMOM"]["cells"] if c["id"] == c27_best_id)
    tier2_cell_specs.append((c27_cell["id"], "CR-UM-SHARPE-DUALMOM", c27_cell["axis_a"], c27_cell["axis_b"]))

    # ------------------------------------------------------------------
    # Task (2): Circular-shift null (1,000 draws) + cumulative denominator p + Reality Check
    # ------------------------------------------------------------------
    # Shared 1,000 shift offsets across Spot active window so we can compute simultaneous
    # White's Reality Check max-statistic over all 30 FLAG+LC cells!
    min_spot_t_active = min(panels["spot"].n_complete - plugin_map[c["family"]].warmup for c in flag_lc_records)
    shared_spot_shifts, _ = C.sample_shifts(min_spot_t_active, args.n_draws, args.seed)

    null_tasks = []
    for c in flag_lc_records:
        null_tasks.append((
            c["id"], c["family"], c["axis_a"], c["axis_b"],
            c["net_return"], c["sharpe"], args.n_draws, args.seed, shared_spot_shifts,
        ))
    for i_t, (cid, fname, a, b) in enumerate(tier2_cell_specs):
        cell_row = next(x for x in task1_families[fname]["cells"] if x["id"] == cid)
        null_tasks.append((
            cid, fname, a, b,
            cell_row["net_return"], cell_row["sharpe"], args.n_draws, args.seed + 100 + i_t, None,
        ))

    print(f"[Task 2] Running {args.n_draws}-draw circular-shift null on {len(null_tasks)} cells using {args.workers} workers...")
    null_results: dict[str, dict[str, Any]] = {}
    spot30_null_nets: list[np.ndarray] = []
    spot30_null_sharpes: list[np.ndarray] = []
    spot30_obs_nets: list[float] = []
    spot30_obs_sharpes: list[float] = []
    flag_lc_ids = {c["id"] for c in flag_lc_records}

    with ProcessPoolExecutor(max_workers=args.workers, initializer=_init_worker) as ex:
        for cid, summary, n_nets, n_sh in ex.map(_null_worker, null_tasks):
            null_results[cid] = summary
            if cid in flag_lc_ids:
                spot30_null_nets.append(n_nets)
                spot30_null_sharpes.append(n_sh)
                spot30_obs_nets.append(summary["obs_net"])
                spot30_obs_sharpes.append(summary["obs_sharpe"] or -10.0)

    # Simultaneous Reality Check across all 30 FLAG+LC cells
    mat_nets = np.vstack(spot30_null_nets)        # (30, B)
    mat_sh = np.vstack(spot30_null_sharpes)       # (30, B)
    rc_max_nets = np.max(mat_nets, axis=0)        # (B,)
    rc_max_sh = np.max(mat_sh, axis=0)            # (B,)
    obs_max_net = float(max(spot30_obs_nets))
    obs_max_sh = float(max(spot30_obs_sharpes))
    rc_p_net = float((int(np.sum(rc_max_nets >= obs_max_net)) + 1) / (args.n_draws + 1))
    rc_p_sh = float((int(np.sum(rc_max_sh >= obs_max_sh)) + 1) / (args.n_draws + 1))

    # Also compute DSR on frozen anchors I37-05 and I06-05 for reference
    anchor_scen_37, anchor_navs_37, anchor_path_37 = C.eval_single_cell(plugin_map["NEWI-37"], panels["um"], 25, 10)
    anchor_scen_06, anchor_navs_06, anchor_path_06 = C.eval_single_cell(plugin_map["NEWI-06"], panels["um"], 1.25, 0.85)
    anchor_dsr = {}
    for aid, nav_s in (("I37-05", anchor_navs_37["base"]), ("I06-05", anchor_navs_06["base"])):
        dr = H.daily_returns(nav_s).dropna().to_numpy(dtype=float)
        anchor_dsr[aid] = {k: C.deflated_sharpe_ratio(dr, n) for k, n in COIN_DENOMINATORS.items()}

    n_pass_p95_both = sum(
        1 for cid in flag_lc_ids
        if null_results[cid]["pass_p95_net"] and null_results[cid]["pass_p95_sharpe"]
    )
    print(
        f"[Task 2] Done. FLAG+LC 30 cells passing p95(net & sharpe): {n_pass_p95_both}/30 | "
        f"RC30 max-Sharpe p={rc_p_sh:.4f}, RC30 max-Net p={rc_p_net:.4f}"
    )

    # ------------------------------------------------------------------
    # Task (3): Survivorship sensitivity (UM 15 bottom-3 + Spot 8 bottom-3 + Symbol Decomposition)
    # ------------------------------------------------------------------
    print("[Task 3] Running survivorship leave-out & per-symbol contribution decomposition...")
    # 3A. All 30 FLAG+LC Spot cells under Spot bottom-3 (mean & median) leave-out
    spot30_leaveout: dict[str, Any] = {}
    for c in flag_lc_records:
        plug = plugin_map[c["family"]]
        sc_m, _, _ = C.eval_single_cell(plug, panels["spot"], c["axis_a"], c["axis_b"], drop_symbols=sp_bot3_mean)
        sc_d, _, _ = C.eval_single_cell(plug, panels["spot"], c["axis_a"], c["axis_b"], drop_symbols=sp_bot3_med)
        spot30_leaveout[c["id"]] = {
            "family": c["family"],
            "edge": c["edge"],
            "full_net": c["net_return"],
            "full_mdd": c["mdd"],
            "full_sharpe": c["sharpe"],
            "drop_bot3_mean_net": sc_m["base"]["net_return"],
            "drop_bot3_mean_mdd": sc_m["base"]["mdd"],
            "drop_bot3_mean_sharpe": sc_m["base"].get("sharpe"),
            "drop_bot3_mean_2x": sc_m["cost_2x"]["net_return"],
            "drop_bot3_mean_b18": sc_m["base"].get("2018_relative"),
            "drop_bot3_mean_b22": sc_m["base"].get("2022_btc_relative"),
            "drop_bot3_med_net": sc_d["base"]["net_return"],
            "drop_bot3_med_mdd": sc_d["base"]["mdd"],
            "drop_bot3_med_sharpe": sc_d["base"].get("sharpe"),
        }

    # 3B. Detailed survivorship + symbol decomposition on UM-15 candidates + anchors + Spot representatives
    detailed_targets = [
        # UM-15 anchors & H2 UM-15 candidates (true 15-UM bottom-3 leave-out)
        ("I37-05", "NEWI-37", 25, 10),
        ("I06-05", "NEWI-06", 1.25, 0.85),
        ("C12-08", "CR-DISP-SHARPE-LS", 30, 0.4),
        ("C25-02", "CR-DISP-RESID-SHARPE", 18, 0.3),
        ("C25-03", "CR-DISP-RESID-SHARPE", 18, 0.5),
        ("C25-05", "CR-DISP-RESID-SHARPE", 25, 0.3),
        ("C16-11", "CR-UM-DUALMOM-VT", 30, 0.30),
        (c27_cell["id"], "CR-UM-SHARPE-DUALMOM", c27_cell["axis_a"], c27_cell["axis_b"]),
        # Spot-8 FLAG+LC representatives + C24-05
        ("C13-04", "CR-SPOT-DUALMOM", 21, 0.25),
        ("C15-13", "CR-SPOT-DUALMOM-EXT", 21, 0.25),
        ("C15-09", "CR-SPOT-DUALMOM-EXT", 14, 0.35),
        ("C20-05", "CR-SPOT-TSMOM-VT", 25, 0.25),
        ("C28-06", "CR-SPOT-SHARPE-DUALMOM", 21, 0.22),
        ("C28-10", "CR-SPOT-SHARPE-DUALMOM", 30, 0.22),
        ("C24-05", "CR-SPOT-BREAKOUT-VT", 21, 0.25),
    ]
    detailed_survivorship: dict[str, Any] = {}
    for cid, fname, a, b in detailed_targets:
        plug = plugin_map[fname]
        panel = panels[plug.universe]
        if plug.universe == "um":
            dsets = {"um_drop_bot3_vol": um_bot3_mean}
        else:
            dsets = {"spot_drop_bot3_mean_vol": sp_bot3_mean, "spot_drop_bot3_med_vol": sp_bot3_med}
        detailed_survivorship[cid] = _evaluate_survivorship_cell(cid, plug, panel, a, b, dsets)

    # ------------------------------------------------------------------
    # Task (4): Compute full 3-scenario NAVs & save to trading_data/hx_nav/coin_<name>.csv
    # ------------------------------------------------------------------
    print("[Task 4] Exporting daily NAV CSVs to trading_data/hx_nav/ ...")
    nav_exports: dict[str, dict[str, Any]] = {}
    sleeve_navs_by_scen: dict[str, dict[str, pd.Series]] = {"base": {}, "cost_2x": {}, "delay_1bar": {}}

    # Benchmarks
    um_btc_nav = pd.Series(
        panels["um"].closes[:, H.UM_IDX[H.BTC_SYMBOL]] / panels["um"].opens[0, H.UM_IDX[H.BTC_SYMBOL]],
        index=panels["um"].dates, dtype=float,
    )
    sp_btc_nav = pd.Series(
        panels["spot"].closes[:, H.SPOT_IDX[H.BTC_SYMBOL]] / panels["spot"].opens[0, H.SPOT_IDX[H.BTC_SYMBOL]],
        index=panels["spot"].dates, dtype=float,
    )
    nav_exports["btc_um"] = C.export_nav_csv(um_btc_nav, nav_dir / "coin_btc_um.csv")
    nav_exports["btc_spot"] = C.export_nav_csv(sp_btc_nav, nav_dir / "coin_btc_spot.csv")

    export_specs = [
        ("i37_05", "I37-05", "NEWI-37", 25, 10),
        ("i06_05", "I06-05", "NEWI-06", 1.25, 0.85),
        ("c13_04", "C13-04", "CR-SPOT-DUALMOM", 21, 0.25),
        ("c15_13", "C15-13", "CR-SPOT-DUALMOM-EXT", 21, 0.25),
        ("c15_09", "C15-09", "CR-SPOT-DUALMOM-EXT", 14, 0.35),
        ("c20_05", "C20-05", "CR-SPOT-TSMOM-VT", 25, 0.25),
        ("c28_06", "C28-06", "CR-SPOT-SHARPE-DUALMOM", 21, 0.22),
        ("c28_10", "C28-10", "CR-SPOT-SHARPE-DUALMOM", 30, 0.22),
        ("c24_05", "C24-05", "CR-SPOT-BREAKOUT-VT", 21, 0.25),
        ("c12_08", "C12-08", "CR-DISP-SHARPE-LS", 30, 0.4),
        ("c25_02", "C25-02", "CR-DISP-RESID-SHARPE", 18, 0.3),
        ("c25_03", "C25-03", "CR-DISP-RESID-SHARPE", 18, 0.5),
        ("c25_05", "C25-05", "CR-DISP-RESID-SHARPE", 25, 0.3),
        ("c16_11", "C16-11", "CR-UM-DUALMOM-VT", 30, 0.30),
        (c27_cell["id"].lower().replace("-", "_"), c27_cell["id"], "CR-UM-SHARPE-DUALMOM", c27_cell["axis_a"], c27_cell["axis_b"]),
    ]

    for slug, cid, fname, a, b in export_specs:
        plug = plugin_map[fname]
        _, navs, _ = C.eval_single_cell(plug, panels[plug.universe], a, b)
        nav_exports[slug] = C.export_nav_csv(navs["base"], nav_dir / f"coin_{slug}.csv")
        for scen in ("base", "cost_2x", "delay_1bar"):
            sleeve_navs_by_scen[scen][cid] = navs[scen]

    # ------------------------------------------------------------------
    # Survival Triage (strictly TRAIN diagnostic, NOT G)
    # ------------------------------------------------------------------
    def _check_survival(cid: str, fname: str, universe: str) -> dict[str, Any]:
        c_row = next(x for x in task1_families[fname]["cells"] if x["id"] == cid)
        nr = null_results[cid]
        sv = detailed_survivorship.get(cid)
        if universe == "spot":
            lo_m = spot30_leaveout.get(cid)
            bot3_net = lo_m["drop_bot3_mean_net"] if lo_m else sv["leave_outs"]["spot_drop_bot3_mean_vol"]["net_return"]
            bot3_mdd = lo_m["drop_bot3_mean_mdd"] if lo_m else sv["leave_outs"]["spot_drop_bot3_mean_vol"]["mdd"]
            bot3_2x = lo_m["drop_bot3_mean_2x"] if lo_m else sv["leave_outs"]["spot_drop_bot3_mean_vol"]["cost_2x_net"]
            bot3_b22 = lo_m["drop_bot3_mean_b22"] if lo_m else sv["leave_outs"]["spot_drop_bot3_mean_vol"]["btc_rel_2022"]
        else:
            lo = sv["leave_outs"]["um_drop_bot3_vol"]
            bot3_net, bot3_mdd, bot3_2x, bot3_b22 = lo["net_return"], lo["mdd"], lo["cost_2x_net"], lo["btc_rel_2022"]

        top1_net = None
        if sv:
            for k, v in sv["leave_outs"].items():
                if k.startswith("drop_top1_"):
                    top1_net = v["net_return"]

        checks = {
            "interior": bool(not c_row["edge"]),
            "flatness_ge_70": bool(c_row["flatness_pass"]),
            "null_p95_net": bool(nr["pass_p95_net"]),
            "null_p95_sharpe": bool(nr["pass_p95_sharpe"]),
            "bot3_leaveout_pass": bool(
                bot3_net is not None and bot3_net > 0
                and bot3_mdd is not None and bot3_mdd <= 0.35
                and bot3_2x is not None and bot3_2x > 0
                and bot3_b22 is not None and bot3_b22 >= 0
            ),
            "ex_best_year_pos": bool((c_row.get("net_excl_best_year") or -1.0) > 0),
            "top1_leaveout_pos": True if top1_net is None else bool(top1_net > 0),
            "bonf_547_shift_z_sharpe": bool(nr["multi_testing"]["coin_sprint_plus_h2"]["pass_bonf_shift_z_sharpe"]),
            "bonf_6863_shift_z_sharpe": bool(nr["multi_testing"]["project_coin_cum"]["pass_bonf_shift_z_sharpe"]),
            "dsr_547_ge_95": bool(nr["multi_testing"]["coin_sprint_plus_h2"]["pass_dsr_95"]),
            "dsr_6863_ge_95": bool(nr["multi_testing"]["project_coin_cum"]["pass_dsr_95"]),
        }
        core_survive = (
            checks["interior"]
            and checks["flatness_ge_70"]
            and checks["null_p95_net"]
            and checks["null_p95_sharpe"]
            and checks["bot3_leaveout_pass"]
            and checks["ex_best_year_pos"]
            and checks["top1_leaveout_pos"]
        )
        return {"id": cid, "family": fname, "universe": universe, "checks": checks, "core_survive": core_survive}

    survival_table = []
    for c in flag_lc_records:
        survival_table.append(_check_survival(c["id"], c["family"], "spot"))
    for cid, fname, _, _ in tier2_cell_specs:
        survival_table.append(_check_survival(cid, fname, plugin_map[fname].universe))

    # Pick cluster representatives for Task (5) sleeve combinations:
    # - Spot Cluster B best surviving FLAG+LC interior cell (prefer C28-06 / C15-13 if core_survive)
    spot_survivors = [s for s in survival_table if s["universe"] == "spot" and s["id"] in flag_lc_ids and s["core_survive"]]
    spot_survivors.sort(key=lambda s: -(null_results[s["id"]]["obs_sharpe"] or -99.0))
    best_spot_id = spot_survivors[0]["id"] if spot_survivors else "C28-06"
    # Second Spot family representative (distinct family from best_spot_id, e.g. C15-13 if best is C28-06)
    alt_spot_cands = [s for s in spot_survivors if s["family"] != spot_survivors[0]["family"]] if spot_survivors else []
    alt_spot_id = alt_spot_cands[0]["id"] if alt_spot_cands else "C15-13"

    # UM Cluster A representative (C12-08 interior or C25-05 interior / C25-02 edge)
    um_a_ids = ["C12-08", "C25-05", "C25-02"]
    um_a_surv = [s for s in survival_table if s["id"] in um_a_ids and s["core_survive"]]
    best_um_a_id = um_a_surv[0]["id"] if um_a_surv else "C12-08"

    print(
        f"[Survival] Spot FLAG+LC core survivors: {len(spot_survivors)}/30 (top={best_spot_id}, alt={alt_spot_id}) | "
        f"UM Cluster A rep: {best_um_a_id} (core_survive={bool(um_a_surv)})"
    )

    # ------------------------------------------------------------------
    # Task (5): Coin Sleeve Combinations (EW & Inverse-Volatility)
    # ------------------------------------------------------------------
    print("[Task 5] Evaluating coin sleeve combinations (EW & Inverse-Vol)...")
    # Ensure best_spot_id and alt_spot_id NAVs are in sleeve_navs_by_scen
    for extra_id in (best_spot_id, alt_spot_id, best_um_a_id):
        if extra_id not in sleeve_navs_by_scen["base"]:
            row = next(c for c in flag_lc_records if c["id"] == extra_id)
            plug = plugin_map[row["family"]]
            _, navs, _ = C.eval_single_cell(plug, panels[plug.universe], row["axis_a"], row["axis_b"])
            slug = extra_id.lower().replace("-", "_")
            nav_exports[slug] = C.export_nav_csv(navs["base"], nav_dir / f"coin_{slug}.csv")
            for scen in ("base", "cost_2x", "delay_1bar"):
                sleeve_navs_by_scen[scen][extra_id] = navs[scen]

    combo_defs = [
        ("base_i37_i06", ["I37-05", "I06-05"]),
        ("i37_i06_spotB", ["I37-05", "I06-05", best_spot_id]),
        ("i37_i06_spotB_alt", ["I37-05", "I06-05", alt_spot_id]),
        ("i37_i06_umA", ["I37-05", "I06-05", best_um_a_id]),
        ("i37_i06_spotB_umA", ["I37-05", "I06-05", best_spot_id, best_um_a_id]),
        ("i37_spotB_umA_noI06", ["I37-05", best_spot_id, best_um_a_id]),
    ]

    # Single-sleeve stats on the EXACT same common UM window (2020-11-01..2023-11-06)
    um_start = str(panels["um"].dates[0].date())
    active_start = "2021-03-01"

    single_common_stats: dict[str, Any] = {}
    for cid in ("I37-05", "I06-05", best_spot_id, alt_spot_id, "C20-05", "C24-05", "C12-08", "C25-02", "C16-11", c27_cell["id"]):
        if cid not in sleeve_navs_by_scen["base"]:
            continue
        s_base = sleeve_navs_by_scen["base"][cid]
        s_um = s_base.loc[s_base.index >= pd.Timestamp(um_start, tz="UTC")]
        s_um = s_um / s_um.iloc[0]
        s_2x = sleeve_navs_by_scen["cost_2x"][cid]
        s_2x_um = s_2x.loc[s_2x.index >= pd.Timestamp(um_start, tz="UTC")]
        s_2x_um = s_2x_um / s_2x_um.iloc[0]
        s_dly = sleeve_navs_by_scen["delay_1bar"][cid]
        s_dly_um = s_dly.loc[s_dly.index >= pd.Timestamp(um_start, tz="UTC")]
        s_dly_um = s_dly_um / s_dly_um.iloc[0]
        ann = s_um.groupby(s_um.index.year).last()
        prev = ann.shift(fill_value=1.0)
        ann_ret = {str(int(y)): float(v) for y, v in (ann / prev - 1.0).items()}
        mdd = float((1.0 - s_um / s_um.cummax()).max())
        net = float(s_um.iloc[-1] - 1.0)
        single_common_stats[cid] = {
            "window": f"{um_start}..2023-11-06",
            "net_return": net,
            "cost_2x_net": float(s_2x_um.iloc[-1] - 1.0),
            "delay_1bar_net": float(s_dly_um.iloc[-1] - 1.0),
            "mdd": mdd,
            "sharpe": H.daily_sharpe(s_um),
            "calmar": float(net / mdd) if mdd > 0 else None,
            "ann_2022": ann_ret.get("2022"),
            "btc_rel_2022": float(ann_ret["2022"] - panels["um"].btc_2022) if "2022" in ann_ret else None,
            "corr_i37": H.nav_correlation(s_um, sleeve_navs_by_scen["base"]["I37-05"]),
            "corr_i06": H.nav_correlation(s_um, sleeve_navs_by_scen["base"]["I06-05"]),
            "corr_btc": H.nav_correlation(s_um, um_btc_nav),
        }

    combo_results: list[dict[str, Any]] = []
    combo_nav_map: dict[str, pd.Series] = {}
    for cname, members in combo_defs:
        for mode in ("ew", "iv"):
            key = f"{cname}_{mode}"
            scen_stats = {}
            base_cnav = None
            for scen in ("base", "cost_2x", "delay_1bar"):
                sub_map = {m: sleeve_navs_by_scen[scen][m] for m in members}
                cnav, _, st = C.combine_sleeves_causal(sub_map, mode=mode, vol_win=60, rebal_step=21, vol_floor=0.005, start_date=um_start)
                st["sharpe_hx"] = H.daily_sharpe(cnav)
                st["btc_rel_2022"] = (
                    float(st["annual_returns"]["2022"] - panels["um"].btc_2022)
                    if "2022" in st["annual_returns"] else None
                )
                scen_stats[scen] = st
                if scen == "base":
                    base_cnav = cnav
            # Post-warmup active window check (2021-03-01 .. 2023-11-06)
            sub_base = {m: sleeve_navs_by_scen["base"][m] for m in members}
            cnav_act, _, st_act = C.combine_sleeves_causal(sub_base, mode=mode, vol_win=60, rebal_step=21, vol_floor=0.005, start_date=active_start)
            st_act["sharpe_hx"] = H.daily_sharpe(cnav_act)

            combo_nav_map[key] = base_cnav
            nav_exports[f"combo_{key}"] = C.export_nav_csv(base_cnav, nav_dir / f"coin_combo_{key}.csv")

            combo_results.append({
                "combo_id": key,
                "name": cname,
                "mode": mode,
                "members": members,
                "base": scen_stats["base"],
                "cost_2x_net": scen_stats["cost_2x"]["net_return"],
                "cost_2x_mdd": scen_stats["cost_2x"]["mdd"],
                "delay_1bar_net": scen_stats["delay_1bar"]["net_return"],
                "delay_1bar_mdd": scen_stats["delay_1bar"]["mdd"],
                "active_window_base": st_act,
                "corr_i37": H.nav_correlation(base_cnav, sleeve_navs_by_scen["base"]["I37-05"]),
                "corr_i06": H.nav_correlation(base_cnav, sleeve_navs_by_scen["base"]["I06-05"]),
                "corr_btc": H.nav_correlation(base_cnav, um_btc_nav),
            })

    # Full sleeve pairwise correlation matrix on common UM window
    corr_keys = ["I37-05", "I06-05", "BTC_UM", best_spot_id, alt_spot_id, "C20-05", "C24-05", "C12-08", "C25-02", "C16-11", c27_cell["id"]]
    corr_navs = {"BTC_UM": um_btc_nav}
    for k in corr_keys:
        if k != "BTC_UM" and k in sleeve_navs_by_scen["base"]:
            corr_navs[k] = sleeve_navs_by_scen["base"][k]
    sleeve_corr_matrix = _build_corr_matrix(corr_navs)

    payload = {
        "harness": "h5_coin_verify",
        "scope": "TRAIN_ONLY_NOT_G",
        "exploratory": True,
        "train_cutoff_ms": H.TRAIN_CUTOFF,
        "last_open_ms": H.LAST_OPEN,
        "new_single_strategy_cells": 0,
        "combo_cells_evaluated": len(combo_results),
        "cells_counted_in_denominator": len(combo_results),
        "denominators_used": COIN_DENOMINATORS,
        "benchmarks": {
            "um_btc_2022": panels["um"].btc_2022,
            "spot_btc_2018_partial": panels["spot"].btc_2018,
            "spot_btc_2022": panels["spot"].btc_2022,
        },
        "volume_rankings": {
            "um_mean_qvol_asc": um_rank_mean,
            "um_median_qvol_asc": um_rank_med,
            "spot_mean_qvol_asc": sp_rank_mean,
            "spot_median_qvol_asc": sp_rank_med,
        },
        "task1_plateau_and_year_dep": task1_families,
        "task2_circular_shift_null": {
            "n_draws": args.n_draws,
            "seed": args.seed,
            "reality_check_30_flag_lc": {
                "n_cells": len(flag_lc_records),
                "obs_max_net": obs_max_net,
                "rc_null_max_net_p95": float(np.quantile(rc_max_nets, 0.95)),
                "rc_emp_p_net": rc_p_net,
                "obs_max_sharpe": obs_max_sh,
                "rc_null_max_sharpe_p95": float(np.quantile(rc_max_sh, 0.95)),
                "rc_emp_p_sharpe": rc_p_sh,
            },
            "anchor_dsr_reference": anchor_dsr,
            "by_cell": null_results,
        },
        "task3_survivorship": {
            "um_bottom3_dropped": sorted(um_bot3_mean),
            "spot_bottom3_mean_dropped": sorted(sp_bot3_mean),
            "spot_bottom3_med_dropped": sorted(sp_bot3_med),
            "spot30_leaveout": spot30_leaveout,
            "detailed_cells": detailed_survivorship,
        },
        "task4_nav_exports": nav_exports,
        "survival_triage": {
            "selected_spot_b_rep": best_spot_id,
            "selected_spot_b_alt": alt_spot_id,
            "selected_um_a_rep": best_um_a_id,
            "rows": survival_table,
        },
        "task5_sleeve_combos": {
            "single_sleeves_common_um_window": single_common_stats,
            "sleeve_corr_matrix": sleeve_corr_matrix,
            "combos": combo_results,
        },
    }

    text = json.dumps(payload, allow_nan=False, indent=2) + "\n"
    H.lane_s.write_output(out_path, text)
    sha = hashlib.sha256(out_path.read_bytes()).hexdigest()
    print(f"WROTE {out_path} ({out_path.stat().st_size} bytes, sha256={sha[:12]})")
    print(f"NAVs exported: {len(nav_exports)} files in {nav_dir}")
    print(f"cells_counted_in_denominator={payload['cells_counted_in_denominator']} (new_single=0, combos={len(combo_results)})")


if __name__ == "__main__":
    main()
