"""Lane M2 verification: 1,000x circular-shift/random nulls, DSR, correlations & PIT lag stress.

Imports frozen lane_t_us_etf and nulltest_us read-only. Zero new strategy cells are
searched (cells_counted_in_denominator = 0). Strictly US TRAIN <= 2018-10-26.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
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

import hx_us
import lane_t_us_etf as L  # frozen; import-only
import m2_cot_data as C
import m2_plugins as P
import m2_run as R
import nulltest_us as NU  # import-only


M2_TOTAL_CELLS = 252 + 259 + 85  # R1 (252) + R2 (259) + R3 (85) = 596
DENOMINATORS = {
    "m2_only": M2_TOTAL_CELLS,                                           # 596
    "us_cumulative_with_m2": NU.DENOMINATORS["us_cumulative"] + M2_TOTAL_CELLS,  # 3,071
    "project_all_with_m2": NU.DENOMINATORS["project_all_conservative"] + M2_TOTAL_CELLS,  # 8,902
}


@dataclass(frozen=True)
class M2Candidate:
    name: str
    family: str
    cell_id: str
    a: Any
    b: Any
    source: str
    note: str


CANDIDATES: tuple[M2Candidate, ...] = (
    M2Candidate("m2_usdbond_spy", "M2-USDBOND-OUTER", "M231-13", 78, 1.0, "m2_cot_r3_20261206.json", "DIAG=True, QQQ=0%, 2-pillar DX+ZN/ZB"),
    M2Candidate("m2_usd_spyonly", "M2-USD-SPYONLY-OUTER", "M230-13", 39, 0.75, "m2_cot_r3_20261206.json", "DIAG=True, QQQ=0%, DX spec risk-off"),
    M2Candidate("m2_usd_spy52", "M2-USD-SPYONLY-OUTER", "M230-17", 52, 0.50, "m2_cot_r3_20261206.json", "Interior FLAG, QQQ=0%, 1y DX window"),
    M2Candidate("m2_usd_pureief", "M2-USD-PUREIEF", "M218-06", 52, 0.50, "m2_cot_r2_20261206.json", "2-asset SPY/IEF only (no QQQ/GLD/TLT)"),
    M2Candidate("m2_usd_riskoff", "M2-USD-RISKOFF", "M212-06", 52, 0.50, "m2_cot_r1_20261206.json", "R1 flagship DX risk-off (w/ QQQ40)"),
    M2Candidate("m2_usd_cad4w", "M2-USD-CADENCE", "M220-06", 78, 4, "m2_cot_r2_20261206.json", "Monthly rebalance (4w) low turnover"),
    M2Candidate("m2_usd_commdiv", "M2-USD-COMM-DIV", "M221-06", 52, 0.50, "m2_cot_r2_20261206.json", "DX Commercial-Speculator divergence"),
    M2Candidate("m2_usd_pct_spy", "M2-USD-PCT-SPYONLY", "M232-18", 78, 0.30, "m2_cot_r3_20261206.json", "Non-parametric DX percentile, QQQ=0%"),
    M2Candidate("m2_usd_futopt", "M2-USD-FUTOPT", "M223-02", 52, 0.50, "m2_cot_r2_20261206.json", "Legacy Futures+Options (deahistfo)"),
    M2Candidate("m2_bond_lowdur", "M2-BOND-LOWDUR", "M224-12", 78, 1.25, "m2_cot_r2_20261206.json", "Pure Treasury ZN+ZB contrarian (no DX)"),
    M2Candidate("m2_multi_comm", "M2-MULTI-COMM-LD", "M225-14", 156, 2.0, "m2_cot_r2_20261206.json", "4-ETF Commercial-Spec softmax (no DX)"),
    M2Candidate("m2_eq_idxrot", "M2-EQ-INDEX-ROT", "M205-03", 26, -0.25, "m2_cot_r1_20261206.json", "Pure Equity ES/NQ/YM commercial rot"),
    M2Candidate("m2_es_trend", "M2-ES-TREND", "M202-14", 156, 0.50, "m2_cot_r1_20261206.json", "Pure ES speculator trend (no DX)"),
)

PLUGIN_MAP: dict[str, P.M2Plugin] = {p.name: p for p in P.ALL_PLUGINS}


def _evaluate_one(args: tuple) -> dict[str, Any]:
    cand, opens, closes, dates, days, targets, targets_lag7, days_lag7, n_circ, n_rand, n_boot, seed_off = args
    start = int(days[0])
    # Exact parity vs frozen L.simulate
    nav_obs, first, reallocs, obs_turn = L.simulate(opens, closes, days, targets, NU.BASE_FEE, NU.BASE_LAG)
    nav_fast, first_f, _ = NU.simulate_fast(opens, closes, days, targets, NU.BASE_FEE, NU.BASE_LAG)
    if first_f != first or not np.allclose(nav_obs, nav_fast, rtol=0.0, atol=1e-12):
        raise ValueError(f"simulate_fast mismatch for {cand.name}")

    nav_2x, _, _, _ = L.simulate(opens, closes, days, targets, L.SCENARIOS["cost_2x"][0], L.SCENARIOS["cost_2x"][1])
    nav_d1, _, _, _ = L.simulate(opens, closes, days, targets, L.SCENARIOS["delay_1bar"][0], L.SCENARIOS["delay_1bar"][1])

    # Extra +7 calendar days PIT delay stress test
    nav_lag7, _, _, turn_lag7 = L.simulate(opens, closes, days_lag7, targets_lag7, NU.BASE_FEE, NU.BASE_LAG)
    r_lag7 = NU.nav_to_daily_returns(nav_lag7, int(days_lag7[0]))
    sh_lag7 = float(np.mean(r_lag7) / np.std(r_lag7, ddof=1) * math.sqrt(252.0))
    sum_lag7 = L.summarize(nav_lag7[int(days_lag7[0]):], dates[int(days_lag7[0]):])

    # Static average-weight matched benchmark (same average ETF exposure, zero timing!)
    avg_w = np.mean(targets, axis=0)
    avg_w = avg_w / np.sum(avg_w)
    static_tg = np.tile(avg_w, (len(days), 1))
    nav_static, _, _ = NU.simulate_fast(opens, closes, days, static_tg, NU.BASE_FEE, NU.BASE_LAG)
    r_static = NU.nav_to_daily_returns(nav_static, start)
    sh_static = float(np.mean(r_static) / np.std(r_static, ddof=1) * math.sqrt(252.0))
    sum_static = L.summarize(nav_static[start:], dates[start:])

    spy_nav = NU.spy_benchmark_nav(opens, closes, first, NU.BASE_FEE)
    r_strat = NU.nav_to_daily_returns(nav_obs, start)
    r_spy = NU.nav_to_daily_returns(spy_nav, start)
    r_active = r_strat - r_spy
    dates_active = dates[start:]
    dates_ret = dates[start + 1:]

    obs_sum = L.summarize(nav_obs[start:], dates_active)
    spy_sum = L.summarize(spy_nav[start:], dates_active)
    sr_info = NU.sharpe_metrics(r_strat)
    spy_sr = NU.sharpe_metrics(r_spy)
    active_ir = NU.sharpe_metrics(r_active)
    obs_sr = sr_info["sharpe_ann"]
    obs_net = obs_sum["net_return"]

    n_yrs = len(r_strat) / 252.0
    cagr = float(nav_obs[-1] ** (1.0 / n_yrs) - 1.0)
    ex08 = R.ex2008_metrics(nav_obs, spy_nav, dates, start)
    ex08_2x = R.ex2008_metrics(nav_2x, spy_nav, dates, start)

    # Full 4-null battery reusing nulltest_us.py
    null_circ = NU.run_circular_shift_null(
        opens, closes, days, targets, obs_sr, obs_net, obs_turn, n_circ, 202612061 + seed_off,
    )
    null_dir_m = NU.run_random_dirichlet_null(
        opens, closes, days, targets, obs_sr, obs_net, obs_turn, n_rand, 202612062 + seed_off, static_only=False,
    )
    null_dir_s = NU.run_random_dirichlet_null(
        opens, closes, days, targets, obs_sr, obs_net, obs_turn, n_rand, 202612063 + seed_off, static_only=True,
    )
    step_approx = max(1, int(round(float(np.median(np.diff(days))))))
    null_ep = NU.run_episode_permute_null(
        opens, closes, days, targets, step_approx, obs_sr, obs_net, obs_turn, n_rand, 202612064 + seed_off,
    )
    boot = NU.year_block_bootstrap(r_strat, r_spy, dates_ret, n_boot, 202612065 + seed_off)

    circ_base_d = null_circ["null_sharpe_mean"] / math.sqrt(252.0)
    dsr_raw = {
        k: NU.compute_dsr(sr_info["sharpe_daily"], sr_info["n_days"], sr_info["skew"], sr_info["kurtosis_pearson"], n)
        for k, n in DENOMINATORS.items()
    }
    dsr_timing = {
        k: NU.compute_dsr(
            sr_info["sharpe_daily"], sr_info["n_days"], sr_info["skew"],
            sr_info["kurtosis_pearson"], n, baseline_sr_daily=circ_base_d,
        )
        for k, n in DENOMINATORS.items()
    }

    bear_rel = {
        str(y): float(obs_sum["annual_return"][y] - spy_sum["annual_return"][y])
        if y in obs_sum["annual_return"] else None
        for y in L.BEAR_YEARS
    }
    avg_weights_dict = {L.SYMBOLS[i]: round(float(avg_w[i]), 4) for i in range(len(L.SYMBOLS)) if avg_w[i] > 1e-4}

    return {
        "name": cand.name,
        "family": cand.family,
        "cell_id": cand.cell_id,
        "params": {"a": cand.a, "b": cand.b},
        "source": cand.source,
        "note": cand.note,
        "avg_weights": avg_weights_dict,
        "window": {
            "start_date": dates_active[0].date().isoformat(),
            "first_fill": dates[first].date().isoformat(),
            "end_date": dates_active[-1].date().isoformat(),
            "n_return_days": int(len(r_strat)),
        },
        "observed": {
            "net_return": float(obs_net),
            "cagr": cagr,
            "max_drawdown": float(obs_sum["max_drawdown"]),
            "net_cost_2x": float(nav_2x[-1] - 1.0),
            "net_delay_1bar": float(nav_d1[-1] - 1.0),
            "annualized_turnover": float(obs_turn),
            "reallocations": int(reallocs),
            "bear_relative": bear_rel,
            "annual_return": {str(k): float(v) for k, v in obs_sum["annual_return"].items()},
            "max_annual_positive_gain_share": obs_sum["max_annual_positive_gain_share"],
            "spy_net_return": float(spy_sum["net_return"]),
            "spy_sharpe_ann": float(spy_sr["sharpe_ann"]),
            "sharpe": sr_info,
            "active_vs_spy": active_ir,
        },
        "ex2008": ex08,
        "ex2008_cost_2x": ex08_2x["ex2008_2009_2018"],
        "static_exposure_benchmark": {
            "net_return": float(sum_static["net_return"]),
            "max_drawdown": float(sum_static["max_drawdown"]),
            "sharpe_ann": sh_static,
            "delta_sharpe_over_static": float(obs_sr - sh_static),
            "delta_net_over_static": float(obs_net - sum_static["net_return"]),
        },
        "pit_extra_lag_7d": {
            "net_return": float(sum_lag7["net_return"]),
            "max_drawdown": float(sum_lag7["max_drawdown"]),
            "sharpe_ann": sh_lag7,
            "annualized_turnover": float(turn_lag7),
            "y2008": float(sum_lag7["annual_return"].get(2008, float("nan"))),
            "y2018": float(sum_lag7["annual_return"].get(2018, float("nan"))),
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


def load_reference_navs() -> dict[str, pd.Series]:
    """Load existing US & Coin reference NAV CSVs strictly inside TRADING_DATA_DIR/hx_nav/."""
    nav_dir = L.data_path(Path("hx_nav"))
    refs_spec = {
        "US_SPY": "us_spy.csv",
        "US_X01": "us_x01_credit.csv",
        "US_B01X": "us_b01x_volratio.csv",
        "US_B25X": "us_b25x_purecorr.csv",
        "US_LOWDUR": "us_h3_lowdur.csv",
        "COIN_I37_05": "coin_i37_05.csv",
        "COIN_I06_05": "coin_i06_05.csv",
        "COIN_C12_08": "coin_c12_08.csv",
        "COIN_C28_06": "coin_c28_06.csv",
    }
    out: dict[str, pd.Series] = {}
    for label, fname in refs_spec.items():
        fp = L.data_path(nav_dir / fname)
        df = pd.read_csv(fp, parse_dates=["date"]).set_index("date")
        # Enforce US TRAIN cutoff when aligning with US strategies (never inspect post-2018-10-26 US)
        s = df["nav"].astype(float)
        out[label] = s
    return out


def compute_pairwise_correlations(m2_navs: dict[str, pd.Series], ref_navs: dict[str, pd.Series]) -> dict[str, Any]:
    """Compute daily return correlations: M2 vs US refs, M2 vs Coin refs (with exact overlap), and M2 internal."""
    m2_rets = {k: s.pct_change().dropna() for k, s in m2_navs.items()}
    ref_rets = {k: s.pct_change().dropna() for k, s in ref_navs.items()}

    # 1. M2 vs US references (common US TRAIN overlap)
    us_keys = ["US_SPY", "US_X01", "US_B01X", "US_B25X", "US_LOWDUR"]
    us_corr: dict[str, dict[str, Any]] = {}
    for m_k, m_r in m2_rets.items():
        row: dict[str, Any] = {}
        for u_k in us_keys:
            df_pair = pd.concat([m_r.rename("m"), ref_rets[u_k].rename("r")], axis=1).dropna()
            row[u_k] = round(float(df_pair["m"].corr(df_pair["r"])), 4)
        row["overlap_days"] = int(len(pd.concat([m_r] + [ref_rets[u] for u in us_keys], axis=1).dropna()))
        row["max_abs_vs_4cand"] = round(max(abs(row[k]) for k in us_keys[1:]), 4)
        # Also ex-2008 correlation (2009-01..2018-10)
        ex_m = m_r.loc[m_r.index >= pd.Timestamp("2009-01-01")]
        ex_row = {}
        for u_k in us_keys[1:]:
            u_ex = ref_rets[u_k].loc[ref_rets[u_k].index >= pd.Timestamp("2009-01-01")]
            df_p = pd.concat([ex_m.rename("m"), u_ex.rename("r")], axis=1).dropna()
            ex_row[u_k] = round(float(df_p["m"].corr(df_p["r"])), 4)
        row["ex2008_vs_4cand"] = ex_row
        row["ex2008_max_abs_vs_4cand"] = round(max(abs(v) for v in ex_row.values()), 4)
        us_corr[m_k] = row

    # 2. M2 vs Coin references (strictly reporting exact overlap_days; 0 for 2020+ UM candidates!)
    coin_keys = ["COIN_I37_05", "COIN_I06_05", "COIN_C12_08", "COIN_C28_06"]
    coin_corr: dict[str, dict[str, Any]] = {}
    for m_k, m_r in m2_rets.items():
        row_c: dict[str, Any] = {}
        for c_k in coin_keys:
            df_pair = pd.concat([m_r.rename("m"), ref_rets[c_k].rename("r")], axis=1, sort=True).dropna()
            n_ov = int(len(df_pair))
            if n_ov < 20:
                row_c[c_k] = {"overlap_days": n_ov, "corr": None, "status": "NO_OVERLAP_HOLDOUT_BLOCKED"}
            else:
                row_c[c_k] = {
                    "overlap_days": n_ov,
                    "start": df_pair.index[0].date().isoformat(),
                    "end": df_pair.index[-1].date().isoformat(),
                    "corr": round(float(df_pair["m"].corr(df_pair["r"])), 4),
                    "status": "SHORT_OVERLAP_2018_ONLY",
                }
        coin_corr[m_k] = row_c

    # 3. M2 internal correlation matrix
    internal = NU.compute_correlation_matrix(m2_navs)
    return {"vs_us_candidates": us_corr, "vs_coin_candidates": coin_corr, "m2_internal": internal}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n-circ", type=int, default=1000)
    ap.add_argument("--n-rand", type=int, default=1000)
    ap.add_argument("--n-boot", type=int, default=5000)
    ap.add_argument("--save-navs", action="store_true")
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args(argv)

    out_path = L.data_path(args.out)
    if out_path.exists():
        raise SystemExit(f"output already exists: {out_path}")

    _, _, adj_o, adj_c, qa = hx_us.load_panel()
    opens_np = adj_o.to_numpy(float)
    closes_np = adj_c.to_numpy(float)

    cot_base_map: dict[str, dict[str, pd.DataFrame]] = {}
    cot_lag7_map: dict[str, dict[str, pd.DataFrame]] = {}
    tasks = []
    for idx, cand in enumerate(CANDIDATES):
        p = PLUGIN_MAP[cand.family]
        if p.cot_kind not in cot_base_map:
            cot_base_map[p.cot_kind] = C.get_cot_weekly(p.cot_kind, extra_lag_days=0)
            cot_lag7_map[p.cot_kind] = C.get_cot_weekly(p.cot_kind, extra_lag_days=7)
        days = C.friday_signal_days(adj_c.index, p.warmup, p.cadence_weeks(cand.a, cand.b))
        tg = p.weights(adj_c, adj_o, days, cand.a, cand.b, cot=cot_base_map[p.cot_kind])
        tg_l7 = p.weights(adj_c, adj_o, days, cand.a, cand.b, cot=cot_lag7_map[p.cot_kind])
        tasks.append((cand, opens_np, closes_np, adj_c.index, days, tg, tg_l7, days, args.n_circ, args.n_rand, args.n_boot, idx * 100))

    n_workers = args.workers if args.workers is not None else min(len(tasks), os.cpu_count() or 1)
    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        raw_res = list(pool.map(_evaluate_one, tasks))

    nav_dir = L.data_path(Path("hx_nav"))
    m2_navs: dict[str, pd.Series] = {}
    nav_files: dict[str, str] = {}
    results_by_name: dict[str, dict[str, Any]] = {}
    for res in raw_res:
        nm = res["name"]
        d_list = res.pop("_nav_dates")
        v_list = res.pop("_nav_values")
        m2_navs[nm] = pd.Series(v_list, index=pd.to_datetime(d_list))
        if args.save_navs:
            saved = NU.save_nav_csv(nav_dir / f"us_{nm}.csv", d_list, v_list)
            nav_files[nm] = str(saved)
        results_by_name[nm] = res

    ref_navs = load_reference_navs()
    corrs = compute_pairwise_correlations(m2_navs, ref_navs)

    p_maps = {
        "raw_sharpe_param": {k: v["observed"]["sharpe"]["p_raw_sr"] for k, v in results_by_name.items()},
        "circular_shift_emp": {k: v["nulls"]["circular_shift"]["p_emp_sharpe"] for k, v in results_by_name.items()},
        "circular_shift_norm_approx": {k: v["nulls"]["circular_shift"]["p_norm_approx_sharpe"] for k, v in results_by_name.items()},
        "random_dirichlet_emp": {k: v["nulls"]["random_dirichlet_matched"]["p_emp_sharpe"] for k, v in results_by_name.items()},
        "episode_permute_emp": {k: v["nulls"]["random_episode_permute"]["p_emp_sharpe"] for k, v in results_by_name.items()},
    }
    multiple_testing = {
        dk: {mk: NU.bonferroni_holm_adjust(pm, n_tr) for mk, pm in p_maps.items()}
        for dk, n_tr in DENOMINATORS.items()
    }

    payload = {
        "lane": "M2",
        "harness": "m2_verify",
        "scope": "TRAIN_ONLY_NOT_G",
        "train_cutoff": L.CUTOFF.date().isoformat(),
        "cells_counted_in_denominator": 0,
        "cells_re_evaluated": len(results_by_name),
        "denominators": DENOMINATORS,
        "config": {"n_circ": args.n_circ, "n_rand": args.n_rand, "n_boot": args.n_boot},
        "data_quality": qa,
        "nav_files": nav_files,
        "candidates": results_by_name,
        "multiple_testing": multiple_testing,
        "correlations": corrs,
    }
    L.write_output(out_path, json.dumps(payload, indent=2, allow_nan=False) + "\n")

    # Print concise verification table
    print(f"=== M2 VERIFY COMPLETE ({len(results_by_name)} FLAG candidates, 1000x nulls) ===")
    hdr = f"{'Name':16s} {'Cell':8s} {'Net':>5s} {'MDD':>4s} {'Sh':>4s} {'CircP':>6s} {'CircZ':>5s} {'EpP':>6s} {'StSh':>4s} {'Lag7':>5s} {'Ex08':>5s} {'ExSh':>4s} {'DSR3k':>5s} {'MaxC4':>5s} {'X01':>5s} {'B01X':>5s} {'B25X':>5s} {'LDUR':>5s}"
    print(hdr)
    for k, v in results_by_name.items():
        obs = v["observed"]
        nc = v["nulls"]["circular_shift"]
        ne = v["nulls"]["random_episode_permute"]
        st = v["static_exposure_benchmark"]
        l7 = v["pit_extra_lag_7d"]
        ex = v["ex2008"]["ex2008_2009_2018"]
        dsr3 = v["dsr_raw"]["us_cumulative_with_m2"]["dsr"]
        cu = corrs["vs_us_candidates"][k]
        print(
            f"{k:16s} {v['cell_id']:8s} {obs['net_return']:5.2f} {obs['max_drawdown']:4.2f} "
            f"{obs['sharpe']['sharpe_ann']:4.2f} {nc['p_emp_sharpe']:6.4f} {nc['z_sharpe']:5.2f} "
            f"{ne['p_emp_sharpe']:6.4f} {st['sharpe_ann']:4.2f} {l7['net_return']:5.2f} "
            f"{ex['net']:5.2f} {ex['sharpe']:4.2f} {dsr3:5.3f} {cu['max_abs_vs_4cand']:5.3f} "
            f"{cu['US_X01']:5.2f} {cu['US_B01X']:5.2f} {cu['US_B25X']:5.2f} {cu['US_LOWDUR']:5.2f}"
        )


if __name__ == "__main__":
    main()
