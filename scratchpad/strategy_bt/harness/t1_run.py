"""Lane T1: Crypto Time-OOS Validation (2018-07 ~ 2020-10 Spot & 2020-01 ~ 2020-10 Real UM).

Fixed-rule Time-OOS validation (NO new grid search; denominator = 3 fixed candidates):
  1. I37-05 (NEWI-37, breakout=25, exit=10)       -> BTC beta-neutral bilateral breakout
  2. C28-06 (CR-SPOT-SHARPE-DUALMOM, lb=21, tv=0.22) -> Spot long-only vol-target dual momentum
  3. C12-08 (CR-DISP-SHARPE-LS, lb=30, disp=0.4)  -> Dollar-neutral dispersion-gated Sharpe L/S

Funding assumptions on Spot synthetic shorts (2018-07 ~ 2020-10):
  - fund_0bp: pure price-based synthetic short, 0 bp/day funding (6bp/12bp trading fee only)
  - fund_short_3bp: conservative borrow/adverse-funding cost — every open SHORT leg (qty < 0,
    including BTC hedge short in I37-05 and short alts in I37-05 / C12-08) PAYS 3 bp/day
    (1 bp per 8h slot = 10.95%/yr); long legs pay 0 bp/day. C28-06 is spot long-only (unaffected).

Usage:
  TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data \\
    .venv/bin/python -B scratchpad/strategy_bt/harness/t1_run.py \\
    --out /home/noroot/CODE/Coin_Trade/trading_data/t1_time_oos_20261206.json
"""
from __future__ import annotations

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_within_trading_data
import c1_run as C1R  # read-only import
import c1_universe as C1  # read-only import
import h5_coin_core as h5  # read-only import
import h10_delisted_panel as h10  # read-only import
import hx_coin as H  # read-only import
import i_crypto_lane_p_r2 as lane_p  # frozen runner, read-only import
import i_crypto_lane_s as lane_s  # frozen runner, read-only import
import plugins_coin as pc1  # read-only import
import plugins_coin_r3 as pc3  # read-only import
import t1_data as T1

SCENARIOS = lane_s.SCENARIOS  # base=(0.0006, 1), cost_2x=(0.0012, 1), delay_1bar=(0.0006, 2)
CANDIDATES = ("I37-05", "C28-06", "C12-08")
NAV_CSV_ATOL = 5.1e-11  # Frozen CSV rounds NAV to 10 decimal places.
NULL_DRAWS = 1000
NULL_SEED = 202612062

DENOM_BENCHMARKS = {
    "t1_standalone": 3,        # 3 fixed rules evaluated in T1 Time-OOS
    "sprint_recent": 554,      # C1 551 + T1 3
    "coin_cumulative": 6870,   # C1 6,867 + T1 3
}


# ---------------------------------------------------------------------------
# Metrics, sub-period, crash, yearly, and stitching helpers
# ---------------------------------------------------------------------------
def period_return(nav: pd.Series | None, start_date: str, end_date: str) -> dict[str, Any]:
    """Compounded return, MDD, and Sharpe of nav over [start_date, end_date] inclusive."""
    if nav is None or len(nav) < 2:
        return {"n_days": 0, "net_return": None, "mdd": None, "sharpe": None}
    rets = H.daily_returns(nav).dropna()
    t0 = pd.Timestamp(start_date, tz="UTC")
    t1 = pd.Timestamp(end_date, tz="UTC")
    sub_r = rets.loc[(rets.index >= t0) & (rets.index <= t1)]
    if len(sub_r) == 0:
        return {"n_days": 0, "net_return": None, "mdd": None, "sharpe": None}
    arr = sub_r.to_numpy(dtype=float)
    eq = np.concatenate([[1.0], np.cumprod(1.0 + arr)])
    peaks = np.maximum.accumulate(eq)
    mdd = float(np.max(1.0 - eq / peaks))
    net = float(eq[-1] - 1.0)
    sd = float(np.std(arr, ddof=1)) if len(arr) >= 15 else None
    sh = float(np.mean(arr) / sd * math.sqrt(365.0)) if (sd and sd > 1e-12) else None
    return {"n_days": int(len(arr)), "net_return": net, "mdd": mdd, "sharpe": sh}


def detailed_yearly_and_crash(nav: pd.Series | None, btc_nav: pd.Series | None = None) -> dict[str, Any]:
    """Compute per-year returns, 2020-03 COVID crash, BTC-relative bear stats, and 2021 concentration."""
    if nav is None or len(nav) < 10:
        return {"by_year": {}, "march_2020": {}, "covid_crash_feb19_mar31": {}, "concentration": {}}
    rets = H.daily_returns(nav).dropna()
    btc_rets = H.daily_returns(btc_nav).dropna() if btc_nav is not None else None

    by_year: dict[str, dict[str, Any]] = {}
    years = sorted(set(rets.index.year.tolist()))
    for yr in years:
        yr_r = rets.loc[rets.index.year == yr]
        arr = yr_r.to_numpy(dtype=float)
        eq = np.concatenate([[1.0], np.cumprod(1.0 + arr)])
        mdd = float(np.max(1.0 - eq / np.maximum.accumulate(eq)))
        net = float(eq[-1] - 1.0)
        sd = float(np.std(arr, ddof=1)) if len(arr) >= 20 else None
        sh = float(np.mean(arr) / sd * math.sqrt(365.0)) if (sd and sd > 1e-12) else None
        btc_yr = None
        vs_btc = None
        if btc_rets is not None:
            br = btc_rets.reindex(yr_r.index).dropna()
            if len(br) == len(yr_r) and len(br) > 0:
                btc_yr = float(np.prod(1.0 + br.to_numpy(dtype=float)) - 1.0)
                vs_btc = float(net - btc_yr)
        by_year[str(yr)] = {
            "n_days": int(len(arr)), "net_return": net, "mdd": mdd,
            "sharpe": sh, "btc_return": btc_yr, "vs_btc": vs_btc,
        }

    mar20 = period_return(nav, "2020-03-01", "2020-03-31")
    covid_peak_trough = period_return(nav, "2020-02-19", "2020-03-31")
    y20_pre = period_return(nav, "2020-01-01", "2020-10-31")
    if btc_nav is not None:
        b_mar = period_return(btc_nav, "2020-03-01", "2020-03-31")["net_return"]
        b_cov = period_return(btc_nav, "2020-02-19", "2020-03-31")["net_return"]
        if mar20["net_return"] is not None and b_mar is not None:
            mar20["btc_return"] = b_mar
            mar20["vs_btc"] = float(mar20["net_return"] - b_mar)
        if covid_peak_trough["net_return"] is not None and b_cov is not None:
            covid_peak_trough["btc_return"] = b_cov
            covid_peak_trough["vs_btc"] = float(covid_peak_trough["net_return"] - b_cov)

    total_net = float(np.prod(1.0 + rets.to_numpy(dtype=float)) - 1.0)
    total_log = float(math.log(max(1.0 + total_net, 1e-12)))
    y21_net = by_year.get("2021", {}).get("net_return")
    y21_log_share = (
        float(math.log(max(1.0 + y21_net, 1e-12)) / total_log)
        if (y21_net is not None and total_log > 1e-9) else None
    )
    pos_sum = sum(v["net_return"] for v in by_year.values() if v["net_return"] > 0)
    y21_pos_share = (
        float(y21_net / pos_sum) if (y21_net is not None and y21_net > 0 and pos_sum > 1e-9) else None
    )
    ex21 = rets.loc[rets.index.year != 2021]
    ex21_arr = ex21.to_numpy(dtype=float)
    ex21_net = float(np.prod(1.0 + ex21_arr) - 1.0) if len(ex21_arr) else None
    ex21_sd = float(np.std(ex21_arr, ddof=1)) if len(ex21_arr) >= 30 else None
    ex21_sh = float(np.mean(ex21_arr) / ex21_sd * math.sqrt(365.0)) if (ex21_sd and ex21_sd > 1e-12) else None
    ex21_mdd = None
    if len(ex21_arr):
        eq = np.concatenate([[1.0], np.cumprod(1.0 + ex21_arr)])
        ex21_mdd = float(np.max(1.0 - eq / np.maximum.accumulate(eq)))

    return {
        "total_net_return": total_net,
        "total_mdd": C1R.compute_nav_metrics(nav)["mdd"],
        "total_sharpe": H.daily_sharpe(nav),
        "by_year": by_year,
        "march_2020": mar20,
        "covid_crash_feb19_mar31": covid_peak_trough,
        "year_2020_jan_oct": y20_pre,
        "concentration": {
            "y21_net": y21_net,
            "y21_log_share": y21_log_share,
            "y21_pos_year_share": y21_pos_share,
            "ex_2021_net": ex21_net,
            "ex_2021_mdd": ex21_mdd,
            "ex_2021_sharpe": ex21_sh,
            "ex_2021_n_days": int(len(ex21_arr)),
        },
    }


def stitch_navs(oos_nav: pd.Series, train_nav: pd.Series) -> pd.Series:
    """Chain Time-OOS daily returns (<= 2020-10-31) with frozen UM TRAIN daily returns (>= 2020-11-01)."""
    boundary = pd.Timestamp("2020-11-01", tz="UTC")
    early = oos_nav.loc[oos_nav.index < boundary]
    late = train_nav.loc[train_nav.index >= boundary]
    if early.empty or late.empty or early.index[-1] + pd.Timedelta(days=1) != late.index[0]:
        raise ValueError("NAV segments must be consecutive at the splice")
    previous = train_nav.loc[train_nav.index < boundary]
    base = float(previous.iloc[-1]) if not previous.empty else 1.0
    return pd.concat([early, late * (float(early.iloc[-1]) / base)]).rename("nav")


# ---------------------------------------------------------------------------
# Candidate execution (fixed parameters, zero tuning)
# ---------------------------------------------------------------------------
def run_fixed_candidate_t1(
    candidate_id: str,
    dp: h10.DynamicPanel,
    short_funding_bps_day: float = 0.0,
    scenarios: dict[str, tuple[float, int]] | None = None,
) -> dict[str, Any]:
    """Run one of {I37-05, C28-06, C12-08} on a DynamicPanel with optional conservative short funding."""
    scen_map = scenarios or SCENARIOS
    panel = dp.panel
    sf = C1.make_signal_frame(panel)
    scenarios_out: dict[str, Any] = {}
    base_nav: pd.Series | None = None
    base_path = None
    base_delist_events: list[dict[str, Any]] = []
    aux: dict[str, Any] = {}

    if candidate_id == "I37-05":
        exits, entries, entry_betas, alt_indices, alt_symbols, in_sig_hist, beta_hist = (
            T1.signals_newi37_t1(sf, dp.delist_day, 25, 10)
        )
        aux = {
            "mode": "i37", "exits": exits, "entries": entries, "entry_betas": entry_betas,
            "alt_indices": alt_indices, "alt_symbols": alt_symbols,
            "in_sig_hist": in_sig_hist, "beta_hist": beta_hist, "trade_symbols": alt_symbols,
        }
        for name, (fee, lag) in scen_map.items():
            path, events = T1.simulate_newi37_t1(
                dp, exits, entries, entry_betas, alt_indices, fee, lag, short_funding_bps_day,
            )
            sc = lane_p.score(path, panel.dates, alt_symbols, panel.btc_2022)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            sc["calmar"] = float(sc["net_return"] / sc["mdd"]) if (sc["net_return"] is not None and sc["mdd"] and sc["mdd"] > 1e-12) else None
            sc["n_delist_liquidations"] = len(events)
            scenarios_out[name] = sc
            if name == "base":
                base_nav, base_path, base_delist_events = ns, path, events

    elif candidate_id == "C28-06":
        days = np.arange(50, panel.n_complete, 5, dtype=int)
        targets = pc3.c28_spot_sharpe_dualmom_vt(sf, days, 21, 0.22)
        aux = {
            "mode": "weights", "long_only": True, "warmup": 50,
            "days": days, "targets": targets, "trade_symbols": panel.symbols,
        }
        for name, (fee, lag) in scen_map.items():
            path, ann_turn, active_frac, events = T1.simulate_weights_t1(
                dp, days, targets, fee, lag, long_only=True, short_funding_bps_day=short_funding_bps_day,
            )
            sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            sc["calmar"] = float(sc["net_return"] / sc["mdd"]) if (sc["net_return"] is not None and sc["mdd"] and sc["mdd"] > 1e-12) else None
            sc["annualized_turnover"] = ann_turn
            sc["active_days_frac"] = active_frac
            sc["n_delist_liquidations"] = len(events)
            scenarios_out[name] = sc
            if name == "base":
                base_nav, base_path, base_delist_events = ns, path, events

    elif candidate_id == "C12-08":
        days = np.arange(105, panel.n_complete, 5, dtype=int)
        targets = pc1.c12_disp_sharpe_ls(sf, days, 30, 0.4)
        aux = {
            "mode": "weights", "long_only": False, "warmup": 105,
            "days": days, "targets": targets, "trade_symbols": panel.symbols,
        }
        for name, (fee, lag) in scen_map.items():
            path, ann_turn, active_frac, events = T1.simulate_weights_t1(
                dp, days, targets, fee, lag, long_only=False, short_funding_bps_day=short_funding_bps_day,
            )
            sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            sc["calmar"] = float(sc["net_return"] / sc["mdd"]) if (sc["net_return"] is not None and sc["mdd"] and sc["mdd"] > 1e-12) else None
            sc["annualized_turnover"] = ann_turn
            sc["active_days_frac"] = active_frac
            sc["n_delist_liquidations"] = len(events)
            scenarios_out[name] = sc
            if name == "base":
                base_nav, base_path, base_delist_events = ns, path, events
    else:
        raise ValueError(f"unsupported candidate_id: {candidate_id}")

    return {
        "candidate_id": candidate_id,
        "short_funding_bps_day": float(short_funding_bps_day),
        "scenarios": scenarios_out,
        "base_nav": base_nav,
        "base_path": base_path,
        "base_delist_events": base_delist_events,
        "aux": aux,
    }


# ---------------------------------------------------------------------------
# 1,000-draw Circular-Shift Null Tests (delisting-safe & funding-aware)
# ---------------------------------------------------------------------------
def _summarize_null(
    obs_net: float,
    obs_sharpe: float | None,
    obs_daily_rets: np.ndarray,
    null_nets: np.ndarray,
    null_sharpes: np.ndarray,
    n_fail: int,
    meta: dict[str, Any],
) -> dict[str, Any]:
    b_draws = len(null_nets)
    emp_p_net = float((int(np.sum(null_nets >= obs_net)) + 1) / (b_draws + 1))
    pct_net = float(np.mean(null_nets < obs_net) * 100.0)
    p95_net = float(np.quantile(null_nets, 0.95, method="linear"))
    mean_net = float(np.mean(null_nets))
    med_net = float(np.median(null_nets))
    sd_net = float(np.std(null_nets, ddof=1))
    z_net = float((obs_net - mean_net) / sd_net) if sd_net > 0 else None
    p_z_net = float(h5.norm_sf(z_net)) if z_net is not None else None

    valid_sh = null_sharpes[np.isfinite(null_sharpes)]
    if obs_sharpe is not None and len(valid_sh) == b_draws:
        emp_p_sh = float((int(np.sum(valid_sh >= obs_sharpe)) + 1) / (b_draws + 1))
        pct_sh = float(np.mean(valid_sh < obs_sharpe) * 100.0)
        p95_sh = float(np.quantile(valid_sh, 0.95, method="linear"))
        mean_sh = float(np.mean(valid_sh))
        med_sh = float(np.median(valid_sh))
        sd_sh = float(np.std(valid_sh, ddof=1))
        z_sh = float((obs_sharpe - mean_sh) / sd_sh) if sd_sh > 0 else None
        p_z_sh = float(h5.norm_sf(z_sh)) if z_sh is not None else None
    else:
        emp_p_sh = pct_sh = p95_sh = mean_sh = med_sh = sd_sh = z_sh = p_z_sh = None

    bonf = {}
    for label, n_denom in DENOM_BENCHMARKS.items():
        dsr_info = h5.deflated_sharpe_ratio(obs_daily_rets, n_denom)
        bonf[label] = {
            "n_denom": int(n_denom),
            "alpha_bonf": 0.05 / n_denom,
            "emp_p_net_bonf": min(1.0, emp_p_net * n_denom),
            "emp_p_sharpe_bonf": min(1.0, emp_p_sh * n_denom) if emp_p_sh is not None else None,
            "shift_z_p_sharpe_bonf": min(1.0, p_z_sh * n_denom) if p_z_sh is not None else None,
            "dsr": dsr_info["dsr"],
            "sr0_ann": dsr_info["sr0_ann"],
            "pass_bonf_shift_z_sharpe": bool(p_z_sh is not None and p_z_sh * n_denom < 0.05),
            "pass_dsr_95": bool(dsr_info["dsr"] is not None and dsr_info["dsr"] >= 0.95),
        }

    return {
        **meta,
        "n_draws": int(b_draws), "n_failed_draws": int(n_fail),
        "obs_net": float(obs_net),
        "obs_sharpe": float(obs_sharpe) if obs_sharpe is not None else None,
        "null_net_mean": mean_net, "null_net_median": med_net, "null_net_sd": sd_net, "null_net_p95": p95_net,
        "emp_p_net": emp_p_net, "pct_net": pct_net, "z_net": z_net, "p_z_net": p_z_net,
        "null_sharpe_mean": mean_sh, "null_sharpe_median": med_sh, "null_sharpe_sd": sd_sh, "null_sharpe_p95": p95_sh,
        "emp_p_sharpe": emp_p_sh, "pct_sharpe": pct_sh, "z_sharpe": z_sh, "p_z_sharpe": p_z_sh,
        "pass_single_p95_both": bool(emp_p_net <= 0.05 and emp_p_sh is not None and emp_p_sh <= 0.05),
        "pass_single_p95_sharpe": bool(emp_p_sh is not None and emp_p_sh <= 0.05),
        "bonferroni_and_dsr": bonf,
    }


def run_null_weights_t1(
    dp: h10.DynamicPanel,
    warmup_start: int,
    days: np.ndarray,
    targets: np.ndarray,
    long_only: bool,
    short_funding_bps_day: float,
    obs_net: float,
    obs_sharpe: float | None,
    obs_daily_rets: np.ndarray,
    n_draws: int = NULL_DRAWS,
    seed: int = NULL_SEED,
) -> dict[str, Any]:
    panel = dp.panel
    fee, lag = SCENARIOS["base"]
    final = panel.n_complete
    mask = days >= warmup_start
    d_act = days[mask]
    t_act = targets[mask]
    is_rebal, rebal_w, held_w = h5.build_rebal_schedule(final, warmup_start, d_act, t_act)
    t_active = len(is_rebal)
    shifts, sampling_mode = h5.sample_shifts(t_active, n_draws, seed)

    null_nets = np.empty(len(shifts), dtype=float)
    null_sharpes = np.full(len(shifts), np.nan, dtype=float)
    n_fail = 0
    remapped_events = 0
    total_events = 0

    for idx, k in enumerate(shifts):
        k_int = int(k) % t_active
        if k_int == 0:
            k_int = 1
        sr = np.roll(is_rebal, k_int)
        sw = np.roll(rebal_w, k_int, axis=0)
        if not sr[0]:
            seam_w = held_w[(t_active - k_int) % t_active]
            sr = sr.copy()
            sw = sw.copy()
            sr[0] = True
            sw[0] = seam_w
        ev_r = np.flatnonzero(sr)
        order_days = warmup_start + ev_r
        raw_targets = sw[ev_r]
        adj_targets = np.empty_like(raw_targets)
        for j in range(len(order_days)):
            fill_d = int(order_days[j]) + lag
            total_events += 1
            if fill_d < final:
                rw = raw_targets[j]
                nz = np.flatnonzero(np.abs(rw) > 1e-12)
                if len(nz) > 0 and not dp.tradable[fill_d, nz].all():
                    remapped_events += 1
                    adj_targets[j] = C1R._remap_unlisted_weights_row(
                        rw, dp.tradable[fill_d], long_only, k_int, fill_d,
                    )
                else:
                    adj_targets[j] = rw
            else:
                adj_targets[j] = raw_targets[j]
        path, _, _, _ = T1.simulate_weights_t1(
            dp, order_days, adj_targets, fee, lag,
            long_only=long_only, short_funding_bps_day=short_funding_bps_day,
        )
        if path.failed:
            n_fail += 1
            null_nets[idx] = -1.0
            null_sharpes[idx] = -10.0
        else:
            ns = H.nav_series(path, panel.dates)
            sh = H.daily_sharpe(ns)
            null_nets[idx] = float(path.nav[-1] - 1.0)
            null_sharpes[idx] = sh if sh is not None else -10.0

    return _summarize_null(
        obs_net, obs_sharpe, obs_daily_rets, null_nets, null_sharpes, n_fail,
        meta={
            "method": "dynamic_weights_circular_shift_with_tradable_remap",
            "short_funding_bps_day": float(short_funding_bps_day),
            "warmup_start_idx": int(warmup_start),
            "t_active": int(t_active),
            "sampling_mode": sampling_mode,
            "seed": int(seed),
            "remapped_rebal_frac": round(remapped_events / max(1, total_events), 4),
        },
    )


def run_null_i37_t1(
    dp: h10.DynamicPanel,
    aux: dict[str, Any],
    short_funding_bps_day: float,
    obs_net: float,
    obs_sharpe: float | None,
    obs_daily_rets: np.ndarray,
    n_draws: int = NULL_DRAWS,
    seed: int = NULL_SEED,
) -> dict[str, Any]:
    """1,000-draw per-symbol active-span circular-shift null for I37-05 (delisting-aware)."""
    panel = dp.panel
    fee, lag = SCENARIOS["base"]
    n_comp = panel.n_complete
    in_sig_hist = aux["in_sig_hist"]
    alt_indices = aux["alt_indices"]
    beta_hist = aux["beta_hist"]
    tradable_sub = dp.tradable[:n_comp, list(alt_indices)]
    n_alts = len(alt_indices)

    elig_spans: list[tuple[int, int]] = []
    for a in range(n_alts):
        col = alt_indices[a]
        fin = np.flatnonzero(np.isfinite(beta_hist[:, a]))
        if len(fin) == 0:
            elig_spans.append((n_comp, n_comp))
            continue
        start_a = int(fin[0])
        dd = dp.delist_day[col]
        end_a = (int(dd) + 1) if (dd is not None and dd < n_comp) else n_comp
        elig_spans.append((start_a, max(start_a, end_a)))

    t_active_ref = n_comp - lane_p.BETA_WINDOW_37
    shifts, sampling_mode = h5.sample_shifts(t_active_ref, n_draws, seed)
    null_nets = np.empty(len(shifts), dtype=float)
    null_sharpes = np.full(len(shifts), np.nan, dtype=float)
    n_fail = 0

    for idx, k in enumerate(shifts):
        k_int = int(k)
        shifted = np.zeros_like(in_sig_hist)
        for a in range(n_alts):
            s0, s1 = elig_spans[a]
            span = s1 - s0
            if span >= 2:
                shift_a = k_int % span
                if shift_a == 0:
                    shift_a = 1
                shifted[s0:s1, a] = np.roll(in_sig_hist[s0:s1, a], shift_a)
            elif span == 1:
                shifted[s0:s1, a] = in_sig_hist[s0:s1, a]

        ex_s, en_s, eb_s = C1R._state_to_transitions_i37(shifted, beta_hist, tradable_sub, lane_p.K_MAX_37)
        path, _ = T1.simulate_newi37_t1(
            dp, ex_s, en_s, eb_s, alt_indices, fee, lag, short_funding_bps_day,
        )
        if path.failed:
            n_fail += 1
            null_nets[idx] = -1.0
            null_sharpes[idx] = -10.0
        else:
            ns = H.nav_series(path, panel.dates)
            sh = H.daily_sharpe(ns)
            null_nets[idx] = float(path.nav[-1] - 1.0)
            null_sharpes[idx] = sh if sh is not None else -10.0

    return _summarize_null(
        obs_net, obs_sharpe, obs_daily_rets, null_nets, null_sharpes, n_fail,
        meta={
            "method": "per_symbol_active_span_circular_shift_delist_aware",
            "short_funding_bps_day": float(short_funding_bps_day),
            "t_active_ref": int(t_active_ref),
            "sampling_mode": sampling_mode,
            "seed": int(seed),
        },
    )


def _null_worker(args: tuple) -> tuple[str, dict[str, Any]]:
    key, candidate_id, dp, aux, short_funding_bps_day, obs_net, obs_sh, obs_rets, n_draws, seed = args
    if candidate_id == "I37-05":
        res = run_null_i37_t1(dp, aux, short_funding_bps_day, obs_net, obs_sh, obs_rets, n_draws, seed)
    else:
        res = run_null_weights_t1(
            dp, aux["warmup"], aux["days"], aux["targets"], aux["long_only"],
            short_funding_bps_day, obs_net, obs_sh, obs_rets, n_draws, seed,
        )
    return key, res


# ---------------------------------------------------------------------------
# Save NAV CSV helper
# ---------------------------------------------------------------------------
def save_nav_csv(path: Path, nav: pd.Series) -> dict[str, Any]:
    path = require_within_trading_data(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if nav.index[-1] > pd.Timestamp("2023-11-06", tz="UTC"):
        raise ValueError(f"HOLDOUT VIOLATION in NAV CSV: {nav.index[-1]}")
    if not np.isfinite(nav.to_numpy(dtype=float)).all() or (nav.to_numpy(dtype=float) <= 0).any():
        raise ValueError(f"invalid NAV values for {path}")
    rets = H.daily_returns(nav).reindex(nav.index)
    df = pd.DataFrame({
        "date": [d.strftime("%Y-%m-%d") for d in nav.index],
        "nav": nav.to_numpy(dtype=float),
        "daily_ret": rets.to_numpy(dtype=float),
    })
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, suffix=".csv", delete=False) as tf:
        tmp = Path(tf.name)
        df.to_csv(tf, index=False)
        tf.flush()
        os.fsync(tf.fileno())
    try:
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return {
        "path": str(path), "rows": int(len(df)),
        "start": df["date"].iloc[0], "end": df["date"].iloc[-1],
        "end_nav": float(df["nav"].iloc[-1]),
        "sha256_12": lane_s.digest(path)[:12],
    }


def load_existing_nav_csv(rel_name: str) -> pd.Series:
    p = require_within_trading_data(T1.trading_data_root() / "hx_nav" / rel_name)
    dates, values = [], []
    cutoff = pd.Timestamp(T1.LAST_OPEN, unit="ms", tz="UTC")
    with p.open("r", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            day = pd.Timestamp(row["date"], tz="UTC")
            if day > cutoff:
                break
            if dates and day != dates[-1] + pd.Timedelta(days=1):
                raise ValueError(f"Nonconsecutive reference NAV: {p.name}")
            dates.append(day)
            values.append(float(row["nav"]))
            if day == cutoff:
                break
    if not dates or dates[-1] != cutoff or not np.all(np.isfinite(values)) or min(values) <= 0:
        raise ValueError(f"Incomplete or invalid reference NAV: {p.name}")
    return pd.Series(values, index=pd.DatetimeIndex(dates), name=rel_name)



def nav_parity_check(computed: pd.Series, ref: pd.Series) -> dict[str, Any]:
    common = computed.index.intersection(ref.index)
    if len(common) == 0:
        raise ValueError("zero overlap in NAV parity check")
    diff = np.abs(computed.loc[common].to_numpy(dtype=float) - ref.loc[common].to_numpy(dtype=float))
    max_err = float(np.max(diff))
    r1 = H.daily_returns(computed.loc[common]).dropna()
    r2 = H.daily_returns(ref.loc[common]).dropna()
    ci = r1.index.intersection(r2.index)
    corr = float(np.corrcoef(r1.loc[ci], r2.loc[ci])[0, 1]) if len(ci) >= 10 else None
    return {
        "overlap_days": int(len(common)),
        "start": common[0].strftime("%Y-%m-%d"),
        "end": common[-1].strftime("%Y-%m-%d"),
        "max_abs_nav_err": max_err,
        "daily_ret_corr": corr,
        "parity_within_csv_rounding": bool(max_err < NAV_CSV_ATOL),
    }


def _strip_run(res: dict[str, Any], btc_nav: pd.Series | None) -> dict[str, Any]:
    return {
        "candidate_id": res["candidate_id"],
        "short_funding_bps_day": res["short_funding_bps_day"],
        "scenarios": res["scenarios"],
        "yearly_and_crash": detailed_yearly_and_crash(res["base_nav"], btc_nav),
        "delist_events_base": res["base_delist_events"],
    }


# ---------------------------------------------------------------------------
# Main orchestrator
# ---------------------------------------------------------------------------
def load_frozen_panels():
    """Require the existing bounded cache. Never fall through to raw-file hashing."""
    raw = require_within_trading_data(H._default_raw_root())
    manifest = require_within_trading_data(raw / "MANIFEST.csv")
    cache = H._cache_dir()
    meta = json.loads(require_within_trading_data(cache / "daily_panels_v1.meta.json").read_text())
    npz = require_within_trading_data(cache / "daily_panels_v1.npz")
    if (meta["last_open_ms"] != T1.LAST_OPEN
            or meta["train_cutoff_ms"] != T1.TRAIN_CUTOFF
            or meta["manifest_sha256"] != lane_s.digest(manifest)):
        raise ValueError("Frozen panel cache provenance or cutoff mismatch")
    panels = {}
    with np.load(npz, allow_pickle=False) as data:
        for key, syms in (("um", H.UM_SYMBOLS), ("spot", H.SPOT_SYMBOLS)):
            idx = data[f"{key}_index_ms"]
            if len(idx) < 2 or idx[-1] != T1.LAST_OPEN or not np.all(np.diff(idx) == T1.DAY):
                raise ValueError(f"Invalid frozen panel index: {key}")
            arrays = {name: data[f"{key}_{name}"] for name in (
                "opens", "highs", "lows", "closes", "volume", "qvol_eff", "settlements", "funding",
            )}
            panels[key] = H.CryptoPanel(
                universe=key, symbols=syms, index_ms=idx, dates=pd.to_datetime(idx, unit="ms", utc=True),
                btc_2022=meta["panels"][key]["btc_2022"], btc_2018=meta["panels"][key]["btc_2018"],
                **arrays,
            )
    return panels


def run_all(out_path: Path, n_draws: int = NULL_DRAWS, workers: int = 8) -> dict[str, Any]:
    out_path = require_within_trading_data(out_path)
    td = T1.trading_data_root()
    nav_dir = require_within_trading_data(td / "hx_nav")

    # 1. Load frozen base panels (SPOT8, UM15) + existing reference NAV CSVs
    base_panels = load_frozen_panels()
    spot8_full_dp = h10.wrap_base_panel(base_panels["spot"])
    um15_full_dp = h10.wrap_base_panel(base_panels["um"])

    ref_navs = {
        "I37-05": load_existing_nav_csv("coin_i37_05.csv"),
        "C12-08": load_existing_nav_csv("coin_c12_08.csv"),
        "C28-06": load_existing_nav_csv("coin_c28_06.csv"),
        "BTC_UM": load_existing_nav_csv("coin_btc_um.csv"),
        "BTC_SPOT": load_existing_nav_csv("coin_btc_spot.csv"),
    }

    # 2. Discover local Binance Spot 33 & audit pre-2020-11 UM availability
    univ_info = C1.discover_binance_universes()
    all_spot33 = univ_info["all_spot"]
    um_audit = T1.audit_pre_2020_11_um_availability()

    spot33_full_dp, spot33_meta = C1.build_dynamic_binance_panel(
        universe="spot", symbols=all_spot33,
        btc_2022=base_panels["spot"].btc_2022, btc_2018=base_panels["spot"].btc_2018,
        use_cache=True,
    )

    # 3. Exact NAV overlap parity checks on frozen panels + Spot-vs-UM overlap validation (2020-11 ~ 2023-11)
    parity_checks: dict[str, Any] = {}
    for cid, dp_ref in (("C28-06", spot8_full_dp), ("I37-05", um15_full_dp), ("C12-08", um15_full_dp)):
        r_chk = run_fixed_candidate_t1(cid, dp_ref, 0.0, scenarios={"base": SCENARIOS["base"]})
        parity_checks[f"{cid}_frozen_full"] = nav_parity_check(r_chk["base_nav"], ref_navs[cid])
        if not parity_checks[f"{cid}_frozen_full"]["parity_within_csv_rounding"]:
            raise RuntimeError(f"Parity check FAILED for {cid}: {parity_checks[f'{cid}_frozen_full']}")

    # Spot-vs-UM overlap validation on exact same UM15 symbols (2020-11-01 ~ 2023-11-06)
    spot_um15_full_dp = C1.subset_dynamic_panel(spot33_full_dp, T1.UM15_SYMBOLS)
    spot_um15_train_dp = T1.slice_dynamic_panel_time(spot_um15_full_dp, T1.START_UM_TRAIN, T1.LAST_OPEN)
    spot_vs_um_overlap: dict[str, Any] = {}
    for cid in ("I37-05", "C12-08"):
        spot_vs_um_overlap[cid] = {}
        for f_label, f_bps in (("fund_0bp", 0.0), ("fund_short_3bp", 3.0)):
            r_sp = run_fixed_candidate_t1(cid, spot_um15_train_dp, f_bps, scenarios={"base": SCENARIOS["base"]})
            p_cmp = nav_parity_check(r_sp["base_nav"], ref_navs[cid])
            ref_m = C1R.compute_nav_metrics(ref_navs[cid])
            sp_m = C1R.compute_nav_metrics(r_sp["base_nav"])
            spot_vs_um_overlap[cid][f_label] = {
                "spot_net": sp_m["net_return"], "um_ref_net": ref_m["net_return"],
                "net_diff": float(sp_m["net_return"] - ref_m["net_return"]),
                "spot_mdd": sp_m["mdd"], "um_ref_mdd": ref_m["mdd"],
                "spot_sharpe": sp_m["sharpe"], "um_ref_sharpe": ref_m["sharpe"],
                "daily_ret_corr": p_cmp["daily_ret_corr"],
                "overlap_days": p_cmp["overlap_days"],
            }

    # 4. Build Time-OOS Spot panels (2018-07-01 ~ 2020-10-31, terminal open 2020-11-01 00:00 UTC)
    spot8_oos_dp = T1.slice_dynamic_panel_time(spot8_full_dp, T1.START_SPOT_2018, T1.OOS_END_OPEN)
    spot33_oos_dp = T1.slice_dynamic_panel_time(spot33_full_dp, T1.START_SPOT_2018, T1.OOS_END_OPEN)
    spot8_delist_oos_dp, spot8_delist_meta = T1.load_d1_spot_delisted_panel(spot8_oos_dp, exclude_stable_fiat=False)
    spot8_delist_nostable_dp, spot8_delist_ns_meta = T1.load_d1_spot_delisted_panel(spot8_oos_dp, exclude_stable_fiat=True)
    spot33_delist_oos_dp, spot33_delist_meta = T1.load_d1_spot_delisted_panel(spot33_oos_dp, exclude_stable_fiat=False)
    spot33_delist_nostable_dp, spot33_delist_ns_meta = T1.load_d1_spot_delisted_panel(spot33_oos_dp, exclude_stable_fiat=True)

    # Verify C28-06 SPOT8 OOS slice matches coin_c28_06.csv through 2020-10-31 (10-decimal CSV rounding)
    c28_oos_check = run_fixed_candidate_t1("C28-06", spot8_oos_dp, 0.0, scenarios={"base": SCENARIOS["base"]})
    parity_checks["C28-06_spot8_oos_prefix"] = nav_parity_check(
        c28_oos_check["base_nav"].iloc[:-1], ref_navs["C28-06"],
    )

    btc_spot_oos_nav = ref_navs["BTC_SPOT"].loc[ref_navs["BTC_SPOT"].index <= pd.Timestamp("2020-11-01", tz="UTC")]
    btc_spot_oos_nav = btc_spot_oos_nav / float(btc_spot_oos_nav.iloc[0])

    # 5. Build Real UM 2020-01 ~ 2020-10 Time-OOS panels (earliest local UM = 2020-01)
    um2020_syms = tuple(sorted(um_audit["local_um_pre_2020_11"].keys()))
    um_real_2020_dp, um_real_meta = T1.build_real_um_2020_panel(
        um2020_syms, end_open_ms=T1.OOS_END_OPEN, include_d1_delisted=False, use_cache=True,
    )
    um_real_2020_delist_dp, um_real_delist_meta = T1.build_real_um_2020_panel(
        um2020_syms, end_open_ms=T1.OOS_END_OPEN, include_d1_delisted=True, use_cache=True,
    )
    # Matching Spot panel on the exact same 21 UM symbols over 2020-01-01 ~ 2020-10-31 (cross-check)
    spot_um2020_dp = T1.slice_dynamic_panel_time(
        C1.subset_dynamic_panel(spot33_full_dp, um2020_syms),
        T1.START_UM_2020, T1.OOS_END_OPEN,
    )
    btc_um2020_col = um_real_2020_dp.panel.symbols.index(T1.BTC_SYMBOL)
    btc_um2020_nav = pd.Series(
        um_real_2020_dp.panel.closes[:, btc_um2020_col] / um_real_2020_dp.panel.opens[0, btc_um2020_col],
        index=um_real_2020_dp.panel.dates,
    )

    # 6. Run all Time-OOS panels and queue 1,000-draw circular-shift null jobs
    spot_panels_map = {
        "SPOT8_OOS": spot8_oos_dp,
        "SPOT33_OOS": spot33_oos_dp,
        "SPOT8_DELIST_OOS": spot8_delist_oos_dp,
        "SPOT8_DELIST_NO_STABLE_OOS": spot8_delist_nostable_dp,
        "SPOT33_DELIST_OOS": spot33_delist_oos_dp,
        "SPOT33_DELIST_NO_STABLE_OOS": spot33_delist_nostable_dp,
    }
    null_panels_for_spot = {"SPOT8_OOS", "SPOT33_OOS", "SPOT8_DELIST_OOS", "SPOT33_DELIST_OOS"}

    spot_oos_results: dict[str, Any] = {}
    spot_oos_navs: dict[tuple[str, str, str], pd.Series] = {}
    null_jobs: list[tuple] = []
    seed_ctr = 0

    for pname, dp in spot_panels_map.items():
        spot_oos_results[pname] = {}
        for cid in CANDIDATES:
            funding_modes = (("fund_0bp", 0.0),) if cid == "C28-06" else (("fund_0bp", 0.0), ("fund_short_3bp", 3.0))
            spot_oos_results[pname][cid] = {}
            for flabel, fbps in funding_modes:
                res = run_fixed_candidate_t1(cid, dp, short_funding_bps_day=fbps)
                spot_oos_results[pname][cid][flabel] = _strip_run(res, btc_spot_oos_nav)
                spot_oos_navs[(pname, cid, flabel)] = res["base_nav"]
                if pname in null_panels_for_spot and res["base_nav"] is not None:
                    seed_ctr += 1
                    obs_net = float(res["scenarios"]["base"]["net_return"])
                    obs_sh = res["scenarios"]["base"]["sharpe"]
                    obs_rets = H.daily_returns(res["base_nav"]).dropna().to_numpy(dtype=float)
                    null_jobs.append((
                        f"{pname}|{cid}|{flabel}", cid, dp, res["aux"], fbps,
                        obs_net, obs_sh, obs_rets, n_draws, NULL_SEED + seed_ctr * 101,
                    ))

    # Real UM 2020-01 ~ 2020-10 evaluations + Spot-matched 2020-01 ~ 2020-10 comparison
    um2020_results: dict[str, Any] = {}
    for pname, dp in (
        ("UM_REAL_2020", um_real_2020_dp),
        ("UM_REAL_2020_DELIST", um_real_2020_delist_dp),
        ("SPOT_MATCHED_UM21_2020", spot_um2020_dp),
    ):
        um2020_results[pname] = {}
        is_real_um = pname.startswith("UM_REAL")
        for cid in CANDIDATES:
            if is_real_um:
                res = run_fixed_candidate_t1(cid, dp, short_funding_bps_day=0.0)
                entry = _strip_run(res, btc_um2020_nav)
                # Compute exact real funding drag on UM_REAL_2020
                if cid in ("I37-05", "C12-08"):
                    zero_p = H.CryptoPanel(
                        universe="um", symbols=dp.panel.symbols, index_ms=dp.panel.index_ms, dates=dp.panel.dates,
                        opens=dp.panel.opens, highs=dp.panel.highs, lows=dp.panel.lows, closes=dp.panel.closes,
                        volume=dp.panel.volume, qvol_eff=dp.panel.qvol_eff,
                        settlements=np.zeros_like(dp.panel.settlements), funding=dp.panel.funding,
                        btc_2022=dp.panel.btc_2022, btc_2018=None,
                    )
                    dp_z = h10.DynamicPanel(
                        panel=zero_p, tradable=dp.tradable, mark_opens=dp.mark_opens,
                        mark_closes=dp.mark_closes, delist_day=dp.delist_day,
                        injected=dp.injected, coin_meta=dp.coin_meta,
                    )
                    rz = run_fixed_candidate_t1(cid, dp_z, 0.0, scenarios={"base": SCENARIOS["base"]})
                    b_net = res["scenarios"]["base"]["net_return"]
                    z_net = rz["scenarios"]["base"]["net_return"]
                    entry["real_funding_drag"] = float(b_net - z_net) if (b_net is not None and z_net is not None) else None
                um2020_results[pname][cid] = entry
                if pname == "UM_REAL_2020" and res["base_nav"] is not None:
                    seed_ctr += 1
                    obs_net = float(res["scenarios"]["base"]["net_return"])
                    obs_sh = res["scenarios"]["base"]["sharpe"]
                    obs_rets = H.daily_returns(res["base_nav"]).dropna().to_numpy(dtype=float)
                    null_jobs.append((
                        f"{pname}|{cid}|real_um_funding", cid, dp, res["aux"], 0.0,
                        obs_net, obs_sh, obs_rets, n_draws, NULL_SEED + seed_ctr * 101,
                    ))
            else:
                um2020_results[pname][cid] = {}
                fmodes = (("fund_0bp", 0.0),) if cid == "C28-06" else (("fund_0bp", 0.0), ("fund_short_3bp", 3.0))
                for flabel, fbps in fmodes:
                    res = run_fixed_candidate_t1(cid, dp, short_funding_bps_day=fbps)
                    um2020_results[pname][cid][flabel] = _strip_run(res, btc_um2020_nav)

    # Execute all 1,000-draw circular-shift null jobs in parallel
    null_results: dict[str, Any] = {}
    if workers > 1 and len(null_jobs) > 1:
        with ProcessPoolExecutor(max_workers=min(workers, len(null_jobs))) as ex:
            for key, res_n in ex.map(_null_worker, null_jobs):
                null_results[key] = res_n
    else:
        for job in null_jobs:
            key, res_n = _null_worker(job)
            null_results[key] = res_n

    # 7. Full continuous Spot runs (2018-07-01 ~ 2023-11-06 / ~ 2023-10-31) AND Stitched OOS + UM TRAIN
    continuous_full: dict[str, Any] = {}
    spot33_d1_prefix_dp = T1.slice_dynamic_panel_time(
        spot33_full_dp, T1.START_SPOT_2018, int(pd.Timestamp("2023-11-01T00:00:00Z").value // 10**6),
    )
    spot33_delist_full_dp, _ = T1.load_d1_spot_delisted_panel(spot33_d1_prefix_dp, exclude_stable_fiat=False)
    spot8_d1_prefix_dp = T1.slice_dynamic_panel_time(
        spot8_full_dp, T1.START_SPOT_2018, int(pd.Timestamp("2023-11-01T00:00:00Z").value // 10**6),
    )
    spot8_delist_full_dp, _ = T1.load_d1_spot_delisted_panel(spot8_d1_prefix_dp, exclude_stable_fiat=False)

    saved_navs: dict[str, Any] = {}
    for pname, dp in (
        ("SPOT8_FULL", spot8_full_dp),
        ("SPOT33_FULL", spot33_full_dp),
        ("SPOT8_DELIST_FULL_TO_2310", spot8_delist_full_dp),
        ("SPOT33_DELIST_FULL_TO_2310", spot33_delist_full_dp),
    ):
        continuous_full[pname] = {}
        for cid in CANDIDATES:
            fmodes = (("fund_0bp", 0.0),) if cid == "C28-06" else (("fund_0bp", 0.0), ("fund_short_3bp", 3.0))
            continuous_full[pname][cid] = {}
            for flabel, fbps in fmodes:
                res = run_fixed_candidate_t1(cid, dp, short_funding_bps_day=fbps)
                continuous_full[pname][cid][flabel] = _strip_run(res, ref_navs["BTC_SPOT"])
                if pname in ("SPOT8_FULL", "SPOT33_FULL") and res["base_nav"] is not None:
                    slug = f"coin_t1_{pname.lower()}_{cid.lower().replace('-', '_')}_{flabel}.csv"
                    saved_navs[slug] = save_nav_csv(nav_dir / slug, res["base_nav"])

    # Stitched OOS (2018-07~2020-10 Spot) + Frozen UM TRAIN (2020-11~2023-11 existing NAV)
    stitched: dict[str, Any] = {}
    for pname in ("SPOT8_OOS", "SPOT33_OOS", "SPOT8_DELIST_OOS", "SPOT33_DELIST_OOS"):
        stitched[pname] = {}
        for cid in CANDIDATES:
            stitched[pname][cid] = {}
            for flabel in (("fund_0bp",) if cid == "C28-06" else ("fund_0bp", "fund_short_3bp")):
                s_nav = stitch_navs(spot_oos_navs[(pname, cid, flabel)], ref_navs[cid])
                stitched[pname][cid][flabel] = detailed_yearly_and_crash(s_nav, ref_navs["BTC_SPOT"])
                if pname in ("SPOT8_OOS", "SPOT33_OOS"):
                    slug = f"coin_t1_stitched_{pname.lower().replace('_oos', '')}_{cid.lower().replace('-', '_')}_{flabel}.csv"
                    saved_navs[slug] = save_nav_csv(nav_dir / slug, s_nav)

    # Also record existing frozen UM TRAIN & Spot8 BTC baselines' yearly_and_crash for direct comparison
    existing_baselines = {
        cid: detailed_yearly_and_crash(ref_navs[cid], ref_navs["BTC_SPOT"] if cid == "C28-06" else ref_navs["BTC_UM"])
        for cid in CANDIDATES
    }
    existing_baselines["BTC_SPOT"] = detailed_yearly_and_crash(ref_navs["BTC_SPOT"])
    existing_baselines["BTC_UM"] = detailed_yearly_and_crash(ref_navs["BTC_UM"])

    spot33_active_oos = sorted(
        s for s, m in spot33_meta.items()
        if m.get("present") and m.get("first_date", "9999") <= "2020-10-31"
    )

    payload = {
        "lane": "T1",
        "status": "TRAIN_ONLY_NOT_G",
        "cells_counted_in_denominator": 3,
        "new_grid_cells": 0,
        "fixed_candidates": list(CANDIDATES),
        "denom_benchmarks": DENOM_BENCHMARKS,
        "holdout_cutoff_utc": "2023-11-06T00:00:00Z",
        "post_cutoff_market_rows_used": 0,
        "funding_assumptions": {
            "fund_0bp": "Price-based synthetic short on Spot with 0 bp/day funding (6bp/12bp trading fee only).",
            "fund_short_3bp": (
                "Conservative synthetic short borrow/adverse-funding assumption: every open SHORT leg "
                "(qty < 0, including BTC hedge short in I37-05 and short alts in I37-05/C12-08) PAYS "
                "3 bp/day (1 bp per 8h slot = 10.95%/yr annualized); long legs pay 0 bp/day."
            ),
            "C28_06_note": "C28-06 is spot long-only (no short legs; funding is identically 0).",
        },
        "universe_audit": {
            "spot8_symbols": list(T1.SPOT8_SYMBOLS),
            "spot33_total": len(all_spot33),
            "spot33_active_in_2018_07_to_2020_10": len(spot33_active_oos),
            "spot33_active_oos_symbols": spot33_active_oos,
            "spot8_delist_meta": spot8_delist_meta,
            "spot8_delist_nostable_meta": spot8_delist_ns_meta,
            "spot33_delist_meta": spot33_delist_meta,
            "spot33_delist_nostable_meta": spot33_delist_ns_meta,
            "um_pre_2020_11_audit": um_audit,
            "um_real_2020_symbols": list(um2020_syms),
            "um_real_2020_delisted_added": list(um_real_2020_delist_dp.injected),
            "um_real_2020_delist_meta": {
                s: um_real_delist_meta[s] for s in um_real_2020_delist_dp.injected
            },
        },
        "parity_checks": parity_checks,
        "spot_vs_um_overlap_2020_11_to_2023_11": spot_vs_um_overlap,
        "existing_baselines": existing_baselines,
        "spot_time_oos_2018_07_to_2020_10": spot_oos_results,
        "real_um_time_oos_2020_01_to_2020_10": um2020_results,
        "circular_shift_null_1000": null_results,
        "continuous_full_2018_07_to_2023_11": continuous_full,
        "stitched_oos_plus_um_train": stitched,
        "saved_nav_csvs": saved_navs,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=out_path.parent, suffix=".json", delete=False) as tf:
        tmp = Path(tf.name)
        json.dump(payload, tf, indent=2, allow_nan=False)
        tf.write("\n")
        tf.flush()
        os.fsync(tf.fileno())
    try:
        os.replace(tmp, out_path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return payload


def main() -> None:
    ap = argparse.ArgumentParser(description="Lane T1 crypto Time-OOS runner")
    ap.add_argument("--out", required=True, help="Output JSON path inside TRADING_DATA_DIR")
    ap.add_argument("--draws", type=int, default=NULL_DRAWS)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    out = Path(args.out)
    payload = run_all(out, n_draws=args.draws, workers=args.workers)
    sha12 = lane_s.digest(out)[:12]
    print(f"WROTE {out} ({out.stat().st_size} bytes, sha256[:12]={sha12}, cells={payload['cells_counted_in_denominator']})")


if __name__ == "__main__":
    main()
