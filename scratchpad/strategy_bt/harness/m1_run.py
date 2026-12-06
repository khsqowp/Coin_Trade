"""Lane M1 runner: US Macro & VIX Term-Structure Regime triage, ex-2008 diagnostics,
1,000x circular-shift null tests (via nulltest_us), and correlations vs existing US & Coin NAVs.

Strictly TRAIN-only (<= 2018-10-26), imports frozen lane_t_us_etf and nulltest_us read-only.
All outputs enforced within TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
import math
import os
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
for _p in (str(HERE), str(AWS_SPRINT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hx_us  # noqa: E402
import lane_t_us_etf as L  # noqa: E402  (frozen; import-only)
import m1_data  # noqa: E402
import m1_plugins  # noqa: E402
import nulltest_us as NT  # noqa: E402  (import-only)

BASE_FEE, BASE_LAG = L.SCENARIOS["base"]
COST2X_FEE, COST2X_LAG = L.SCENARIOS["cost_2x"]

EXISTING_US_NAVS = {
    "SPY": "hx_nav/us_spy.csv",
    "X01": "hx_nav/us_x01_credit.csv",
    "B01X": "hx_nav/us_b01x_volratio.csv",
    "B25X": "hx_nav/us_b25x_purecorr.csv",
    "LOWDUR": "hx_nav/us_h3_lowdur.csv",
}
EXISTING_COIN_NAVS = {
    "I37-05": "hx_nav/coin_i37_05.csv",
    "I06-05": "hx_nav/coin_i06_05.csv",
    "C12-08": "hx_nav/coin_c12_08.csv",
    "C28-06": "hx_nav/coin_c28_06.csv",
}


def load_existing_nav_returns() -> dict[str, pd.Series]:
    """Load existing US & Coin candidate NAV CSVs (strictly <= 2018-10-26 for correlation)."""
    out: dict[str, pd.Series] = {}
    for label, rel in {**EXISTING_US_NAVS, **EXISTING_COIN_NAVS}.items():
        p = L.data_path(Path(rel))
        df = pd.read_csv(p)
        dt = pd.to_datetime(df["date"])
        s = pd.Series(df["nav"].to_numpy(dtype=float), index=dt).sort_index()
        # Restrict strictly to US TRAIN cutoff (<= 2018-10-26)
        s = s.loc[s.index <= L.CUTOFF]
        out[label] = s.pct_change().dropna()
    return out


def compute_ex2008_metrics(
    nav_base: np.ndarray,
    nav_2x: np.ndarray,
    spy_nav: np.ndarray,
    dates: pd.DatetimeIndex,
    start: int,
) -> dict[str, Any]:
    """Compute chained 2009-01 ~ 2018-10 (ex-2008) net return, MDD, Sharpe, and 2008 dependency."""
    idx_active = dates[start:]
    s_base = pd.Series(nav_base[start:], index=idx_active)
    s_2x = pd.Series(nav_2x[start:], index=idx_active)
    s_spy = pd.Series(spy_nav[start:], index=idx_active)

    has_2008 = bool((idx_active.year == 2008).any())
    pre_2009 = idx_active[idx_active.year < 2009]
    post_2008 = idx_active[idx_active.year >= 2009]
    if len(post_2008) < 20:
        return {"available": False, "has_2008": has_2008}

    # Chained anchor: last session of 2008 (or first active session if strategy starts >= 2009)
    anchor_dt = pre_2009[-1] if len(pre_2009) > 0 else post_2008[0]
    sub_b = s_base.loc[anchor_dt:] / float(s_base.loc[anchor_dt])
    sub_2x = s_2x.loc[anchor_dt:] / float(s_2x.loc[anchor_dt])
    sub_s = s_spy.loc[anchor_dt:] / float(s_spy.loc[anchor_dt])

    r_b = sub_b.pct_change().dropna().to_numpy(dtype=float)
    r_s = sub_s.pct_change().dropna().to_numpy(dtype=float)
    sh_b = float(np.mean(r_b) / np.std(r_b, ddof=1) * math.sqrt(252.0)) if np.std(r_b, ddof=1) > 0 else 0.0
    sh_s = float(np.mean(r_s) / np.std(r_s, ddof=1) * math.sqrt(252.0)) if np.std(r_s, ddof=1) > 0 else 0.0

    peaks_b = np.maximum.accumulate(sub_b.to_numpy(dtype=float))
    mdd_b = float((1.0 - sub_b.to_numpy(dtype=float) / peaks_b).max())
    peaks_s = np.maximum.accumulate(sub_s.to_numpy(dtype=float))
    mdd_s = float((1.0 - sub_s.to_numpy(dtype=float) / peaks_s).max())

    r_full = s_base.pct_change().dropna().to_numpy(dtype=float)
    sh_full = float(np.mean(r_full) / np.std(r_full, ddof=1) * math.sqrt(252.0)) if np.std(r_full, ddof=1) > 0 else 0.0

    return {
        "available": True,
        "has_2008": has_2008,
        "window_start": post_2008[0].date().isoformat(),
        "window_end": post_2008[-1].date().isoformat(),
        "ex08_net": float(sub_b.iloc[-1] - 1.0),
        "ex08_net_2x": float(sub_2x.iloc[-1] - 1.0),
        "ex08_spy_net": float(sub_s.iloc[-1] - 1.0),
        "ex08_vs_spy": float((sub_b.iloc[-1] - 1.0) - (sub_s.iloc[-1] - 1.0)),
        "ex08_mdd": mdd_b,
        "ex08_spy_mdd": mdd_s,
        "ex08_sharpe": sh_b,
        "ex08_spy_sharpe": sh_s,
        "full_sharpe": sh_full,
    }


def compute_correlations(
    nav_base: np.ndarray, dates: pd.DatetimeIndex, start: int, ref_rets: dict[str, pd.Series],
) -> dict[str, dict[str, Any]]:
    s = pd.Series(nav_base[start:], index=dates[start:]).pct_change().dropna()
    corrs: dict[str, dict[str, Any]] = {}
    for label, r_ref in ref_rets.items():
        joined = pd.concat([s.rename("cand"), r_ref.rename("ref")], axis=1, sort=True).dropna()
        n_ov = int(len(joined))
        if n_ov < 20:
            corrs[label] = {"corr": None, "overlap_days": n_ov, "status": "NO_OVERLAP" if n_ov == 0 else "TOO_SHORT"}
        else:
            c = float(joined["cand"].corr(joined["ref"]))
            corrs[label] = {
                "corr": round(c, 4),
                "overlap_days": n_ov,
                "overlap_start": joined.index[0].date().isoformat(),
                "overlap_end": joined.index[-1].date().isoformat(),
            }
    return corrs


def is_flag_cell(cell: dict[str, Any]) -> tuple[bool, bool]:
    """Return (flag_strict, flag_2018_only). flag_strict matches report_us.py exactly."""
    b = cell["paths"]["base"]
    x = cell["paths"]["cost_2x"]
    y = cell["paths"]["delay_1bar"]
    sp = b["spy"]
    br = b["bear_relative"]
    core = (
        b["net_return"] > sp["net_return"]
        and b["max_drawdown"] <= 0.8 * sp["max_drawdown"]
        and x["net_return"] > 0.0
        and y["net_return"] > 0.0
    )
    b08 = br.get(2008, br.get("2008"))
    b18 = br.get(2018, br.get("2018"))
    flag_strict = bool(core and b08 is not None and b08 >= 0.0 and b18 is not None and b18 >= 0.0)
    flag_18_only = bool(core and b08 is None and b18 is not None and b18 >= 0.0)
    return flag_strict, flag_18_only


def evaluate_m1_plugins(
    plugins: list[m1_plugins.M1Plugin],
    adj_o: pd.DataFrame,
    adj_c: pd.DataFrame,
    feat: pd.DataFrame,
    ref_rets: dict[str, pd.Series],
) -> dict[str, Any]:
    n = len(adj_c)
    op = adj_o.to_numpy(dtype=float)
    cl = adj_c.to_numpy(dtype=float)
    dates = adj_c.index
    fams: dict[str, Any] = {}

    for p in plugins:
        fam_res = L.evaluate_family(
            p.prefix, adj_o, adj_c, p.axes, p.axis_names,
            lambda a, b, p=p: np.arange(p.warmup, n - 2, p.step(a, b), dtype=int),
            lambda days, a, b, p=p: p.weights(adj_c, adj_o, feat, days, a, b),
        )
        # Augment each cell with ex-2008 metrics, FLAG, and correlations vs existing candidates
        flagged_strict = 0
        flagged_18_only = 0
        for idx_c, (p0, p1) in enumerate(product(*p.axes)):
            cell = fam_res["cells"][idx_c]
            days = np.arange(p.warmup, n - 2, p.step(p0, p1), dtype=int)
            targets = p.weights(adj_c, adj_o, feat, days, p0, p1)
            nav_b, first, _ = NT.simulate_fast(op, cl, days, targets, BASE_FEE, BASE_LAG)
            nav_2x, _, _ = NT.simulate_fast(op, cl, days, targets, COST2X_FEE, COST2X_LAG)
            spy_nav = NT.spy_benchmark_nav(op, cl, first, BASE_FEE)
            ex08 = compute_ex2008_metrics(nav_b, nav_2x, spy_nav, dates, int(days[0]))
            corrs = compute_correlations(nav_b, dates, int(days[0]), ref_rets)
            f_strict, f_18 = is_flag_cell(cell)
            flagged_strict += int(f_strict)
            flagged_18_only += int(f_18)
            cell["flag"] = f_strict
            cell["flag_2018_only_no2008"] = f_18
            cell["ex2008"] = ex08
            cell["correlations"] = {k: v["corr"] for k, v in corrs.items()}
            cell["correlations_detail"] = corrs

        fam_res["pillar"] = p.pillar
        fam_res["pit_sources"] = list(p.pit_sources)
        fam_res["warmup"] = p.warmup
        fam_res["start_date"] = dates[p.warmup].date().isoformat()
        fam_res["flagged"] = flagged_strict
        fam_res["flagged_2018_only"] = flagged_18_only
        fams[p.name] = fam_res

    return fams


def _nulltest_worker(args: tuple) -> dict[str, Any]:
    (
        label, fam_name, cell_id, pillar, p0_name, p0, p1_name, p1,
        step_val, opens, closes, dates, days, targets, n_circ, n_rand, n_boot,
        seed_offset, extra_denoms,
    ) = args
    start = int(days[0])
    nav_obs, first, reallocs, obs_turn = L.simulate(opens, closes, days, targets, BASE_FEE, BASE_LAG)
    nav_fast, first_f, _ = NT.simulate_fast(opens, closes, days, targets, BASE_FEE, BASE_LAG)
    if first_f != first or not np.allclose(nav_obs, nav_fast, rtol=0.0, atol=1e-12):
        raise ValueError(f"simulate_fast mismatch for {label}")
    nav_2x, _, _ = NT.simulate_fast(opens, closes, days, targets, COST2X_FEE, COST2X_LAG)
    nav_dly, _, _ = NT.simulate_fast(opens, closes, days, targets, BASE_FEE, L.SCENARIOS["delay_1bar"][1])

    spy_nav = NT.spy_benchmark_nav(opens, closes, first, BASE_FEE)
    r_strat = NT.nav_to_daily_returns(nav_obs, start)
    r_spy = NT.nav_to_daily_returns(spy_nav, start)
    r_active = r_strat - r_spy
    dates_active = dates[start:]
    dates_ret = dates[start + 1:]

    obs_summary = L.summarize(nav_obs[start:], dates_active)
    spy_summary = L.summarize(spy_nav[start:], dates_active)
    sr_info = NT.sharpe_metrics(r_strat)
    spy_sr_info = NT.sharpe_metrics(r_spy)
    active_ir = NT.sharpe_metrics(r_active)
    obs_sr = sr_info["sharpe_ann"]
    obs_net = obs_summary["net_return"]
    ex08 = compute_ex2008_metrics(nav_obs, nav_2x, spy_nav, dates, start)

    null_circ = NT.run_circular_shift_null(
        opens, closes, days, targets, obs_sr, obs_net, obs_turn, n_circ, 2026120611 + seed_offset,
    )
    null_dir_m = NT.run_random_dirichlet_null(
        opens, closes, days, targets, obs_sr, obs_net, obs_turn, n_rand, 2026120612 + seed_offset, static_only=False,
    )
    null_dir_s = NT.run_random_dirichlet_null(
        opens, closes, days, targets, obs_sr, obs_net, obs_turn, n_rand, 2026120613 + seed_offset, static_only=True,
    )
    null_ep = NT.run_episode_permute_null(
        opens, closes, days, targets, step_val, obs_sr, obs_net, obs_turn, n_rand, 2026120614 + seed_offset,
    )
    boot = NT.year_block_bootstrap(r_strat, r_spy, dates_ret, n_boot, 2026120615 + seed_offset)

    circ_base_d = null_circ["null_sharpe_mean"] / math.sqrt(252.0)
    dsr_raw = {
        k: NT.compute_dsr(sr_info["sharpe_daily"], sr_info["n_days"], sr_info["skew"], sr_info["kurtosis_pearson"], n_t)
        for k, n_t in extra_denoms.items()
    }
    dsr_timing = {
        k: NT.compute_dsr(
            sr_info["sharpe_daily"], sr_info["n_days"], sr_info["skew"],
            sr_info["kurtosis_pearson"], n_t, baseline_sr_daily=circ_base_d,
        )
        for k, n_t in extra_denoms.items()
    }

    bear_rel = {
        str(y): (
            float(obs_summary["annual_return"][y] - spy_summary["annual_return"][y])
            if y in obs_summary["annual_return"] else None
        )
        for y in L.BEAR_YEARS
    }

    return {
        "label": label,
        "family": fam_name,
        "cell_id": cell_id,
        "pillar": pillar,
        "params": {p0_name: p0, p1_name: p1, "step": step_val},
        "window": {
            "start_date": dates_active[0].date().isoformat(),
            "first_fill": dates[first].date().isoformat(),
            "end_date": dates_active[-1].date().isoformat(),
            "n_return_days": int(len(r_strat)),
        },
        "observed": {
            "net_return": float(obs_net),
            "net_cost_2x": float(nav_2x[-1] - 1.0),
            "net_delay_1bar": float(nav_dly[-1] - 1.0),
            "max_drawdown": float(obs_summary["max_drawdown"]),
            "annualized_turnover": float(obs_turn),
            "reallocations": int(reallocs),
            "bear_relative": bear_rel,
            "annual_return": {str(k): float(v) for k, v in obs_summary["annual_return"].items()},
            "spy_net_return": float(spy_summary["net_return"]),
            "spy_max_drawdown": float(spy_summary["max_drawdown"]),
            "spy_sharpe_ann": float(spy_sr_info["sharpe_ann"]),
            "sharpe": sr_info,
            "active_vs_spy": active_ir,
            "ex2008": ex08,
        },
        "nulls": {
            "circular_shift": null_circ,
            "random_dirichlet_matched": null_dir_m,
            "random_dirichlet_static": null_dir_s,
            "random_episode_permute": null_ep,
        },
        "dsr_raw": dsr_raw,
        "dsr_timing_over_circ": dsr_timing,
        "year_block_bootstrap": boot,
        "_nav_dates": [d.date().isoformat() for d in dates_active],
        "_nav_values": nav_obs[start:].tolist(),
    }


def run_nulltest_batch(
    specs: list[tuple[str, m1_plugins.M1Plugin, str, object, object]],
    adj_o: pd.DataFrame,
    adj_c: pd.DataFrame,
    feat: pd.DataFrame,
    ref_rets: dict[str, pd.Series],
    m1_total_cells: int,
    n_circ: int = 1000,
    n_rand: int = 1000,
    n_boot: int = 5000,
    save_nav_prefix: bool = False,
    workers: int | None = None,
) -> dict[str, Any]:
    op = adj_o.to_numpy(dtype=float)
    cl = adj_c.to_numpy(dtype=float)
    dates = adj_c.index
    n = len(adj_c)
    extra_denoms = {
        "m1_only": int(m1_total_cells),
        "us_cumulative_prev_2475": 2475,
        "us_cumulative_with_m1": int(2475 + 8 + 79 + m1_total_cells),
    }

    tasks = []
    for idx, (label, p, cell_id, p0, p1) in enumerate(specs):
        step_val = int(p.step(p0, p1))
        days = np.arange(p.warmup, n - 2, step_val, dtype=int)
        targets = p.weights(adj_c, adj_o, feat, days, p0, p1)
        tasks.append((
            label, p.name, cell_id, p.pillar, p.axis_names[0], p0, p.axis_names[1], p1,
            step_val, op, cl, dates, days, targets, n_circ, n_rand, n_boot, idx * 100, extra_denoms,
        ))

    n_workers = workers if workers is not None else min(max(1, len(tasks)), os.cpu_count() or 1)
    if n_workers <= 1:
        raw_results = [_nulltest_worker(t) for t in tasks]
    else:
        with ProcessPoolExecutor(max_workers=n_workers) as pool:
            raw_results = list(pool.map(_nulltest_worker, tasks))

    results: dict[str, Any] = {}
    nav_files: dict[str, str] = {}
    nav_series_m1: dict[str, pd.Series] = {}

    for res in raw_results:
        label = res["label"]
        d_list = res.pop("_nav_dates")
        v_list = res.pop("_nav_values")
        s_nav = pd.Series(v_list, index=pd.to_datetime(d_list))
        nav_series_m1[label] = s_nav
        # Correlations against existing US + Coin candidates
        s_ret = s_nav.pct_change().dropna()
        corrs_ext: dict[str, Any] = {}
        for ref_k, ref_r in ref_rets.items():
            joined = pd.concat([s_ret.rename("c"), ref_r.rename("r")], axis=1).dropna()
            if len(joined) < 20:
                corrs_ext[ref_k] = {"corr": None, "overlap_days": int(len(joined)), "status": "NO_OVERLAP" if len(joined) == 0 else "TOO_SHORT"}
            else:
                corrs_ext[ref_k] = {
                    "corr": round(float(joined["c"].corr(joined["r"])), 4),
                    "overlap_days": int(len(joined)),
                    "overlap_start": joined.index[0].date().isoformat(),
                    "overlap_end": joined.index[-1].date().isoformat(),
                }
        res["correlations_vs_existing"] = corrs_ext
        if save_nav_prefix:
            out_csv = NT.save_nav_csv(Path("hx_nav") / f"us_m1_{label}.csv", d_list, v_list)
            nav_files[label] = str(out_csv)
        results[label] = res

    # Pairwise correlation among evaluated M1 candidates
    m1_corr_mat = NT.compute_correlation_matrix(nav_series_m1) if len(nav_series_m1) >= 2 else None

    return {
        "lane": "M1",
        "mode": "nulltest",
        "scope": "TRAIN_ONLY_NOT_G",
        "train_cutoff": L.CUTOFF.date().isoformat(),
        "cells_counted_in_denominator": 0,
        "denominators": extra_denoms,
        "config": {"n_circ": n_circ, "n_rand": n_rand, "n_boot": n_boot, "fee": BASE_FEE, "lag": BASE_LAG},
        "nav_files": nav_files,
        "candidates": results,
        "m1_internal_correlations": m1_corr_mat,
    }


def print_summary_table(fams: dict[str, Any]) -> None:
    tot_cells = sum(f["settings"] for f in fams.values())
    tot_flag = sum(f["flagged"] for f in fams.values())
    tot_f18 = sum(f["flagged_2018_only"] for f in fams.values())
    print(f"\n=== M1 Triage Summary: families={len(fams)}, cells={tot_cells}, FLAG={tot_flag}, FLAG_18only(no2008)={tot_f18} ===")
    for name, f in fams.items():
        cells = f["cells"]
        med_net = sorted(c["paths"]["base"]["net_return"] for c in cells)[len(cells) // 2]
        med_mdd = sorted(c["paths"]["base"]["max_drawdown"] for c in cells)[len(cells) // 2]
        w = f["winner"]
        print(
            f"\n[{f['pillar']:15s}] {name} (start={f['start_date']}, n={f['settings']}, "
            f"FLAG={f['flagged']}, F18={f['flagged_2018_only']}, medNet={med_net:.2f}, medMDD={med_mdd:.2f}, "
            f"winner={w['id']} diag={w['diagnostic_pass']} flat={w['flatness']:.2f} int={w['checks']['interior']})"
        )
        top = sorted(
            cells,
            key=lambda c: (c["flag"], c["paths"]["base"]["net_return"] / max(c["paths"]["base"]["max_drawdown"], 0.05)),
            reverse=True,
        )[:3]
        for c in top:
            b = c["paths"]["base"]
            x = c["paths"]["cost_2x"]
            dly = c["paths"]["delay_1bar"]
            br = b["bear_relative"]
            b08 = br.get(2008, br.get("2008"))
            b18 = br.get(2018, br.get("2018"))
            ex = c["ex2008"]
            co = c["correlations"]
            b08_s = f"{b08:+.2f}" if b08 is not None else "  N/A"
            b18_s = f"{b18:+.3f}" if b18 is not None else "  N/A"
            ex_s = f"{ex['ex08_net']:+.2f}(vsSPY {ex['ex08_vs_spy']:+.2f},Sh {ex['ex08_sharpe']:.2f})" if ex.get("available") else "N/A"
            flg = "FLAG" if c["flag"] else ("F18*" if c["flag_2018_only_no2008"] else "")
            print(
                f"   {c['id']} net={b['net_return']:.2f}(SPY {b['spy']['net_return']:.2f}) mdd={b['max_drawdown']:.2f} "
                f"2x={x['net_return']:.2f} dly={dly['net_return']:.2f} b08={b08_s} b18={b18_s} turn={b['annualized_turnover']:.1f} "
                f"ex08={ex_s} corr[L={co.get('LOWDUR')},B01={co.get('B01X')},B25={co.get('B25X')},SPY={co.get('SPY')}] {flg}"
            )


def _select_plugins(round_name: str, only: str) -> list[m1_plugins.M1Plugin]:
    if round_name == "r1":
        pool = list(m1_plugins.PLUGINS_R1)
    elif round_name == "r2":
        pool = list(getattr(m1_plugins, "PLUGINS_R2", ()))
    elif round_name == "all":
        pool = list(m1_plugins.PLUGINS_R1) + list(getattr(m1_plugins, "PLUGINS_R2", ()))
    else:
        raise ValueError(f"unknown round: {round_name}")
    only_set = {s.strip() for s in only.split(",") if s.strip()}
    sel = [p for p in pool if not only_set or p.name in only_set or p.prefix in only_set]
    if only_set and not sel:
        raise ValueError(f"no plugins matched --only: {only}")
    return sel


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Lane M1 US Macro & VIX Regime runner")
    ap.add_argument("--round", choices=("r1", "r2", "all"), default="r1")
    ap.add_argument("--only", default="")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    out = L.data_path(args.out)
    if out.exists():
        raise SystemExit(f"output already exists: {out}")

    _, _, adj_o, adj_c, qa = hx_us.load_panel()
    raw = m1_data.load_external_raw()
    feat = m1_data.build_pit_features(raw, adj_c.index)
    ref_rets = load_existing_nav_returns()
    sel = _select_plugins(args.round, args.only)

    fams = evaluate_m1_plugins(sel, adj_o, adj_c, feat, ref_rets)
    cells = sum(f["settings"] for f in fams.values())
    payload = {
        "lane": "M1",
        "round": args.round,
        "harness": "m1_run",
        "scope": "TRAIN_ONLY_NOT_G",
        "exploratory": True,
        "train_cutoff": L.CUTOFF.date().isoformat(),
        "cells_counted_in_denominator": int(cells),
        "data_quality": qa,
        "external_provenance": raw.provenance,
        "families": fams,
    }
    L.write_output(out, json.dumps(payload, indent=2, allow_nan=False) + "\n")
    print_summary_table(fams)
    print(f"\nSaved: {out} (cells_counted_in_denominator={cells})")


if __name__ == "__main__":
    main()
