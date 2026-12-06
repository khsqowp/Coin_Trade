"""Lane C1: Cross-sectional OOS validation of 4 fixed crypto candidates (TRAIN <= 2023-11-06).

Evaluates the 4 fixed candidate rules WITHOUT parameter changes on the strictly unused
Binance local symbols (UM OOS20 = 35 - 15, Spot OOS25 = 33 - 8):
  1. I37-05 (NEWI-37, breakout_days=25, exit_days=10)       -> UM OOS20 alts (+ BTC hedge leg)
  2. I06-05 (NEWI-06, vol_accel_min=1.25, ami_ratio_max=0.85) -> UM OOS20
  3. C12-08 (CR-DISP-SHARPE-LS, lookback=30, disp_pct=0.4)  -> UM OOS20
  4. C28-06 (CR-SPOT-SHARPE-DUALMOM, lookback=21, tv=0.22)  -> Spot OOS25

Denominator accounting: cells_counted_in_denominator = 4 (4 fixed rules on OOS).
All diagnostics (1,000-draw circular-shift nulls, existing 15/8 parity & correlations,
volume top/bottom decomposition, leave-out sensitivity, 5-day local kline gap sensitivity,
strictly-disjoint Spot15 breakdown) add 0 parameter-search cells.

Usage:
  TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data \\
    .venv/bin/python -B scratchpad/strategy_bt/harness/c1_run.py \\
    --out /home/noroot/CODE/Coin_Trade/trading_data/c1_cross_section_oos_20261206.json
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import sys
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
import c1_universe as C1
import h5_coin_core as h5  # read-only import
import h10_delisted_panel as h10  # read-only import
import hx_coin as H  # read-only import
import i_crypto_lane_p_r2 as lane_p  # frozen runner, read-only import
import i_crypto_lane_s as lane_s  # frozen runner, read-only import
import plugins_coin as pc1  # read-only import
import plugins_coin_r3 as pc3  # read-only import

SCENARIOS = lane_s.SCENARIOS  # base=(0.0006, 1), cost_2x=(0.0012, 1), delay_1bar=(0.0006, 2)
NULL_DRAWS = 1000
NULL_SEED = 202612061

CANDIDATE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "I37-05",
        "family": "NEWI-37",
        "universe": "um",
        "params": {"breakout_days": 25, "exit_days": 10},
        "needs_btc_hedge": True,
    },
    {
        "id": "I06-05",
        "family": "NEWI-06",
        "universe": "um",
        "params": {"vol_accel_min": 1.25, "ami_ratio_max": 0.85},
        "needs_btc_hedge": False,
    },
    {
        "id": "C12-08",
        "family": "CR-DISP-SHARPE-LS",
        "universe": "um",
        "params": {"lookback": 30, "disp_pct": 0.4, "warmup": 105, "step": 5},
        "needs_btc_hedge": False,
    },
    {
        "id": "C28-06",
        "family": "CR-SPOT-SHARPE-DUALMOM",
        "universe": "spot",
        "params": {"lookback": 21, "target_vol": 0.22, "warmup": 50, "step": 5},
        "needs_btc_hedge": False,
    },
)

DENOM_BENCHMARKS = {
    "c1_standalone": 4,
    "sprint_recent": 551,       # H5 547 + C1 4
    "coin_cumulative": 6867,    # H5 6,863 + C1 4
}


# ---------------------------------------------------------------------------
# Metrics, yearly breakdown, sub-period, and per-symbol attribution helpers
# ---------------------------------------------------------------------------
def compute_nav_metrics(nav: pd.Series | None) -> dict[str, Any]:
    if nav is None or len(nav) < 2:
        return {"net_return": None, "mdd": None, "sharpe": None, "calmar": None}
    arr = nav.to_numpy(dtype=float)
    nav_w1 = np.concatenate([[1.0], arr])
    peaks = np.maximum.accumulate(nav_w1)
    mdd = float(np.max(1.0 - nav_w1 / peaks))
    net = float(arr[-1] - 1.0)
    sh = H.daily_sharpe(nav)
    calmar = float(net / mdd) if mdd > 1e-12 else None
    return {"net_return": net, "mdd": mdd, "sharpe": sh, "calmar": calmar}


def slice_nav_metrics(nav: pd.Series | None, start_date: str) -> dict[str, Any]:
    """Rebase NAV at start_date and compute net_return, mdd, sharpe over [start_date, end]."""
    if nav is None:
        return {"start_date": start_date, "n_days": 0, "net_return": None, "mdd": None, "sharpe": None}
    ts = pd.Timestamp(start_date, tz="UTC")
    sub = nav.loc[nav.index >= ts]
    if len(sub) < 10:
        return {"start_date": start_date, "n_days": int(len(sub)), "net_return": None, "mdd": None, "sharpe": None}
    rebased = sub / float(sub.iloc[0])
    m = compute_nav_metrics(rebased)
    return {
        "start_date": sub.index[0].strftime("%Y-%m-%d"),
        "end_date": sub.index[-1].strftime("%Y-%m-%d"),
        "n_days": int(len(sub)),
        **m,
    }


def yearly_breakdown(nav: pd.Series | None) -> dict[str, Any]:
    """Compute per-calendar-year compounded return, max-year share, and ex-2021 stats."""
    if nav is None or len(nav) < 10:
        return {"by_year": {}, "max_year": None, "max_year_log_share": None, "ex_2021": None}
    # Use complete-day closes plus LAST_OPEN
    full = nav.iloc[:-1]
    rets = H.daily_returns(nav).dropna()
    by_year: dict[str, float] = {}
    years = sorted(set(full.index.year.tolist()))
    for yr in years:
        yr_r = rets.loc[rets.index.year == yr]
        if len(yr_r) == 0:
            continue
        by_year[str(yr)] = float(np.prod(1.0 + yr_r.to_numpy(dtype=float)) - 1.0)

    total_log = float(np.log(max(float(full.iloc[-1]), 1e-12)))
    max_yr = max(by_year.items(), key=lambda kv: kv[1])[0] if by_year else None
    max_yr_log_share = None
    if max_yr is not None and total_log > 1e-9:
        max_yr_log_share = float(math.log(max(1.0 + by_year[max_yr], 1e-12)) / total_log)

    pos_sum = sum(v for v in by_year.values() if v > 0)
    max_yr_pos_share = float(by_year[max_yr] / pos_sum) if (max_yr and pos_sum > 1e-9 and by_year[max_yr] > 0) else None

    ex21_r = rets.loc[rets.index.year != 2021]
    ex21_net = float(np.prod(1.0 + ex21_r.to_numpy(dtype=float)) - 1.0) if len(ex21_r) > 0 else None
    ex21_sd = float(ex21_r.std(ddof=1)) if len(ex21_r) >= 30 else None
    ex21_sh = float(ex21_r.mean() / ex21_sd * math.sqrt(365.0)) if (ex21_sd and ex21_sd > 0) else None

    return {
        "by_year": by_year,
        "max_year": max_yr,
        "max_year_log_share": max_yr_log_share,
        "max_year_pos_share": max_yr_pos_share,
        "ex_2021": {"net_return": ex21_net, "sharpe": ex21_sh, "n_days": int(len(ex21_r))},
    }


def per_symbol_attribution(
    path: lane_s.PathResult | lane_p.PathResult,
    trade_symbols: tuple[str, ...],
    symbol_meta: dict[str, dict[str, Any]],
    vol_tier_map: dict[str, str],
) -> dict[str, Any]:
    """Compute per-symbol trade count, win rate, episode PnL, volume-tier totals, and HHI."""
    by_sym_trades: dict[str, list[float]] = defaultdict(list)
    for pnl, _, idx in path.trades:
        by_sym_trades[trade_symbols[idx]].append(float(pnl))

    total_pnl = float(sum(float(p) for p, _, _ in path.trades))
    rows: list[dict[str, Any]] = []
    tier_pnl = {"TOP_HALF": 0.0, "BOT_HALF": 0.0, "INACTIVE": 0.0}
    tier_trades = {"TOP_HALF": 0, "BOT_HALF": 0, "INACTIVE": 0}
    pos_sym_count = 0

    for sym in trade_symbols:
        pnls = by_sym_trades.get(sym, [])
        cnt = len(pnls)
        spnl = float(sum(pnls))
        wins = sum(1 for x in pnls if x > 0)
        wr = float(wins / cnt) if cnt > 0 else None
        gp = float(sum(x for x in pnls if x > 0))
        gl = float(-sum(x for x in pnls if x < 0))
        pf = float(gp / gl) if gl > 1e-12 else (None if gp <= 1e-12 else 999.0)
        tier = vol_tier_map.get(sym, "INACTIVE")
        tier_pnl[tier] = tier_pnl.get(tier, 0.0) + spnl
        tier_trades[tier] = tier_trades.get(tier, 0) + cnt
        if spnl > 0:
            pos_sym_count += 1
        meta = symbol_meta.get(sym, {})
        rows.append({
            "symbol": sym,
            "tier": tier,
            "first_date": meta.get("first_date"),
            "n_tradable_days": int(meta.get("n_tradable_complete_days", 0)),
            "median_daily_qvol_m": round(float(meta.get("median_daily_qvol_usd", 0.0)) / 1e6, 2),
            "mean_daily_qvol_m": round(float(meta.get("mean_daily_qvol_usd", 0.0)) / 1e6, 2),
            "trades": cnt,
            "win_rate": round(wr, 4) if wr is not None else None,
            "pf": round(pf, 4) if pf is not None else None,
            "episode_pnl": round(spnl, 6),
            "pnl_share": round(spnl / total_pnl, 4) if abs(total_pnl) > 1e-9 else None,
        })

    rows.sort(key=lambda r: (-r["median_daily_qvol_m"], r["symbol"]))
    by_pnl_desc = sorted(rows, key=lambda r: (-r["episode_pnl"], r["symbol"]))
    top1 = by_pnl_desc[0] if by_pnl_desc else None
    top3_sum = sum(r["episode_pnl"] for r in by_pnl_desc[:3])
    pos_vals = [r["episode_pnl"] for r in rows if r["episode_pnl"] > 0]
    pos_total = sum(pos_vals)
    hhi = float(sum((v / pos_total) ** 2 for v in pos_vals)) if pos_total > 1e-9 else None

    return {
        "total_trades": len(path.trades),
        "total_episode_pnl": round(total_pnl, 6),
        "positive_pnl_symbols": pos_sym_count,
        "traded_symbols": sum(1 for r in rows if r["trades"] > 0),
        "top1_symbol": top1["symbol"] if top1 else None,
        "top1_pnl": top1["episode_pnl"] if top1 else 0.0,
        "top1_share": round(top1["episode_pnl"] / total_pnl, 4) if (top1 and abs(total_pnl) > 1e-9) else None,
        "top3_pnl_sum": round(top3_sum, 6),
        "top3_share": round(top3_sum / total_pnl, 4) if abs(total_pnl) > 1e-9 else None,
        "positive_pnl_hhi": round(hhi, 4) if hhi is not None else None,
        "by_volume_tier": {
            k: {
                "trades": int(tier_trades[k]),
                "episode_pnl": round(float(tier_pnl[k]), 6),
                "pnl_share": round(float(tier_pnl[k]) / total_pnl, 4) if abs(total_pnl) > 1e-9 else None,
            }
            for k in ("TOP_HALF", "BOT_HALF")
        },
        "by_symbol": rows,
    }


def make_volume_tiers(
    symbols: tuple[str, ...],
    symbol_meta: dict[str, dict[str, Any]],
) -> tuple[dict[str, str], tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Split active TRAIN symbols by median daily USD quote volume into TOP_HALF and BOT_HALF."""
    active = [s for s in symbols if symbol_meta.get(s, {}).get("present", False)]
    inactive = [s for s in symbols if not symbol_meta.get(s, {}).get("present", False)]
    ranked = sorted(
        active,
        key=lambda s: (-float(symbol_meta[s].get("median_daily_qvol_usd", 0.0)), s),
    )
    mid = len(ranked) // 2
    top_half = tuple(ranked[:mid])
    bot_half = tuple(ranked[mid:])
    tier_map: dict[str, str] = {}
    for s in top_half:
        tier_map[s] = "TOP_HALF"
    for s in bot_half:
        tier_map[s] = "BOT_HALF"
    for s in inactive:
        tier_map[s] = "INACTIVE"
    return tier_map, top_half, bot_half, tuple(ranked)


# ---------------------------------------------------------------------------
# Candidate execution (exact fixed parameters, zero tuning)
# ---------------------------------------------------------------------------
def run_fixed_candidate(
    candidate_id: str,
    dp: h10.DynamicPanel,
    scenarios: dict[str, tuple[float, int]] | None = None,
) -> dict[str, Any]:
    """Run one of the 4 fixed candidates on a DynamicPanel and return metrics, base NAV, and state."""
    scen_map = scenarios or SCENARIOS
    panel = dp.panel
    sf = C1.make_signal_frame(panel)
    scenarios_out: dict[str, Any] = {}
    base_nav: pd.Series | None = None
    base_path = None
    aux: dict[str, Any] = {}

    if candidate_id == "I37-05":
        exits, entries, entry_betas, alt_indices, alt_symbols, in_sig_hist, beta_hist = (
            C1.signals_newi37_c1(sf, 25, 10)
        )
        aux = {
            "mode": "i37",
            "exits": exits,
            "entries": entries,
            "entry_betas": entry_betas,
            "alt_indices": alt_indices,
            "alt_symbols": alt_symbols,
            "in_sig_hist": in_sig_hist,
            "beta_hist": beta_hist,
            "trade_symbols": alt_symbols,
        }
        for name, (fee, lag) in scen_map.items():
            path, _ = h10.simulate_newi37_dynamic(dp, exits, entries, entry_betas, alt_indices, fee, lag, 0.0)
            sc = lane_p.score(path, panel.dates, alt_symbols, panel.btc_2022)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            sc["calmar"] = float(sc["net_return"] / sc["mdd"]) if (sc["net_return"] is not None and sc["mdd"] and sc["mdd"] > 1e-12) else None
            scenarios_out[name] = sc
            if name == "base":
                base_nav = ns
                base_path = path

    elif candidate_id == "I06-05":
        exits, entries, in_sig_hist = C1.signals_newi06_c1(sf, 1.25, 0.85)
        aux = {
            "mode": "i06",
            "exits": exits,
            "entries": entries,
            "in_sig_hist": in_sig_hist,
            "trade_symbols": panel.symbols,
        }
        for name, (fee, lag) in scen_map.items():
            path, _ = h10.simulate_newi06_dynamic(dp, exits, entries, fee, lag, 0.0)
            sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            sc["calmar"] = float(sc["net_return"] / sc["mdd"]) if (sc["net_return"] is not None and sc["mdd"] and sc["mdd"] > 1e-12) else None
            scenarios_out[name] = sc
            if name == "base":
                base_nav = ns
                base_path = path

    elif candidate_id == "C12-08":
        days = np.arange(105, panel.n_complete, 5, dtype=int)
        targets = pc1.c12_disp_sharpe_ls(sf, days, 30, 0.4)
        aux = {
            "mode": "weights",
            "long_only": False,
            "warmup": 105,
            "days": days,
            "targets": targets,
            "trade_symbols": panel.symbols,
        }
        for name, (fee, lag) in scen_map.items():
            path, ann_turn, active_frac, _ = h10.simulate_weights_dynamic(
                dp, days, targets, fee, lag, long_only=False, delist_long_haircut=0.0,
            )
            sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            sc["calmar"] = float(sc["net_return"] / sc["mdd"]) if (sc["net_return"] is not None and sc["mdd"] and sc["mdd"] > 1e-12) else None
            sc["annualized_turnover"] = ann_turn
            sc["active_days_frac"] = active_frac
            scenarios_out[name] = sc
            if name == "base":
                base_nav = ns
                base_path = path

    elif candidate_id == "C28-06":
        days = np.arange(50, panel.n_complete, 5, dtype=int)
        targets = pc3.c28_spot_sharpe_dualmom_vt(sf, days, 21, 0.22)
        aux = {
            "mode": "weights",
            "long_only": True,
            "warmup": 50,
            "days": days,
            "targets": targets,
            "trade_symbols": panel.symbols,
        }
        for name, (fee, lag) in scen_map.items():
            path, ann_turn, active_frac, _ = h10.simulate_weights_dynamic(
                dp, days, targets, fee, lag, long_only=True, delist_long_haircut=0.0,
            )
            sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            sc["calmar"] = float(sc["net_return"] / sc["mdd"]) if (sc["net_return"] is not None and sc["mdd"] and sc["mdd"] > 1e-12) else None
            sc["annualized_turnover"] = ann_turn
            sc["active_days_frac"] = active_frac
            scenarios_out[name] = sc
            if name == "base":
                base_nav = ns
                base_path = path
    else:
        raise ValueError(f"unsupported candidate_id: {candidate_id}")

    return {
        "candidate_id": candidate_id,
        "scenarios": scenarios_out,
        "base_nav": base_nav,
        "base_path": base_path,
        "yearly": yearly_breakdown(base_nav),
        "aux": aux,
    }


def compute_funding_drag(candidate_id: str, dp: h10.DynamicPanel, base_net: float | None) -> float | None:
    """Measure base net_return minus zero-funding net_return for UM candidates."""
    if dp.panel.universe != "um" or base_net is None:
        return None
    p = dp.panel
    zero_panel = H.CryptoPanel(
        universe=p.universe, symbols=p.symbols, index_ms=p.index_ms, dates=p.dates,
        opens=p.opens, highs=p.highs, lows=p.lows, closes=p.closes,
        volume=p.volume, qvol_eff=p.qvol_eff,
        settlements=np.zeros_like(p.settlements), funding=p.funding,
        btc_2022=p.btc_2022, btc_2018=p.btc_2018,
    )
    dp_zero = h10.DynamicPanel(
        panel=zero_panel, tradable=dp.tradable, mark_opens=dp.mark_opens,
        mark_closes=dp.mark_closes, delist_day=dp.delist_day,
        injected=dp.injected, coin_meta=dp.coin_meta,
    )
    res_z = run_fixed_candidate(candidate_id, dp_zero, scenarios={"base": SCENARIOS["base"]})
    z_net = res_z["scenarios"]["base"]["net_return"]
    return float(base_net - z_net) if z_net is not None else None


# ---------------------------------------------------------------------------
# Circular-shift null (1,000 draws) for ALL 4 candidates on dynamic panels
# ---------------------------------------------------------------------------
def _remap_unlisted_weights_row(
    raw_w: np.ndarray,
    tradable_row: np.ndarray,
    long_only: bool,
    shift_k: int,
    day_idx: int,
) -> np.ndarray:
    """Deterministically remap any non-zero target weight on an unlisted coin to a tradable coin.

    Preserves exact sign, exact weight magnitude, exact gross exposure sum|w|, and exact
    dollar neutrality (sum(w)=0 for L/S) whenever enough tradable coins exist on fill day.
    On full-span panels where tradable_row is all True, returns raw_w unchanged.
    """
    nz = np.flatnonzero(np.abs(raw_w) > 1e-12)
    if len(nz) == 0:
        return np.zeros_like(raw_w)
    if tradable_row[nz].all():
        return raw_w.copy()

    out = np.zeros_like(raw_w)
    trad_idx = np.flatnonzero(tradable_row)
    if len(trad_idx) == 0:
        return out

    used: set[int] = set()
    to_remap: list[tuple[int, float]] = []
    for i in nz:
        if tradable_row[i]:
            out[i] = raw_w[i]
            used.add(int(i))
        else:
            to_remap.append((int(i), float(raw_w[i])))

    avail = [int(j) for j in trad_idx if int(j) not in used]
    if to_remap and avail:
        # Deterministic rotation keyed by (shift_k, day_idx)
        rot = (shift_k * 131 + day_idx * 17) % len(avail)
        avail_rot = avail[rot:] + avail[:rot]
        pos_rem = [(i, w) for i, w in to_remap if w > 0]
        neg_rem = [(i, w) for i, w in to_remap if w < 0]
        if not long_only:
            # Maintain dollar neutrality if both sides exist; drop matched pairs if insufficient avail
            if len(avail_rot) >= len(to_remap):
                for (_, w), target_j in zip(to_remap, avail_rot):
                    out[target_j] = w
            else:
                # Re-normalize remaining tradable longs & shorts to preserve exact gross & dollar neutrality
                for (_, w), target_j in zip(pos_rem + neg_rem, avail_rot):
                    out[target_j] = w
                pos_sum = float(out[out > 0].sum())
                neg_sum = float(-out[out < 0].sum())
                if pos_sum > 1e-12 and neg_sum > 1e-12:
                    raw_pos = float(raw_w[raw_w > 0].sum())
                    raw_neg = float(-raw_w[raw_w < 0].sum())
                    out[out > 0] *= raw_pos / pos_sum
                    out[out < 0] *= raw_neg / neg_sum
                else:
                    out[:] = 0.0
        else:
            for (_, w), target_j in zip(to_remap, avail_rot):
                out[target_j] = w
    elif to_remap and not avail and not long_only:
        # Preserve dollar neutrality across already-assigned tradable legs
        pos_sum = float(out[out > 0].sum())
        neg_sum = float(-out[out < 0].sum())
        if pos_sum > 1e-12 and neg_sum > 1e-12:
            raw_pos = float(raw_w[raw_w > 0].sum())
            raw_neg = float(-raw_w[raw_w < 0].sum())
            out[out > 0] *= raw_pos / pos_sum
            out[out < 0] *= raw_neg / neg_sum
        else:
            out[:] = 0.0
    return out


def _summarize_null_draws(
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
        "n_draws": int(b_draws),
        "n_failed_draws": int(n_fail),
        "obs_net": float(obs_net),
        "obs_sharpe": float(obs_sharpe) if obs_sharpe is not None else None,
        "null_net_mean": mean_net,
        "null_net_median": med_net,
        "null_net_sd": sd_net,
        "null_net_p95": p95_net,
        "emp_p_net": emp_p_net,
        "pct_net": pct_net,
        "z_net": z_net,
        "p_z_net": p_z_net,
        "null_sharpe_mean": mean_sh,
        "null_sharpe_median": med_sh,
        "null_sharpe_sd": sd_sh,
        "null_sharpe_p95": p95_sh,
        "emp_p_sharpe": emp_p_sh,
        "pct_sharpe": pct_sh,
        "z_sharpe": z_sh,
        "p_z_sharpe": p_z_sh,
        "pass_single_p95_both": bool(emp_p_net <= 0.05 and emp_p_sh is not None and emp_p_sh <= 0.05),
        "pass_single_p95_sharpe": bool(emp_p_sh is not None and emp_p_sh <= 0.05),
        "bonferroni_and_dsr": bonf,
    }


def run_circular_shift_null_weights_dynamic(
    dp: h10.DynamicPanel,
    warmup_start: int,
    days: np.ndarray,
    targets: np.ndarray,
    long_only: bool,
    obs_net: float,
    obs_sharpe: float | None,
    obs_daily_rets: np.ndarray,
    n_draws: int = NULL_DRAWS,
    seed: int = NULL_SEED,
) -> dict[str, Any]:
    """1,000-draw circular-shift null for weight strategies on dynamic-listing panels."""
    panel = dp.panel
    fee, lag = SCENARIOS["base"]
    final = panel.n_complete
    # Keep only rebalance events inside [warmup_start, final)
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
                    adj_targets[j] = _remap_unlisted_weights_row(
                        rw, dp.tradable[fill_d], long_only, k_int, fill_d,
                    )
                else:
                    adj_targets[j] = rw
            else:
                adj_targets[j] = raw_targets[j]
        path, _, _, _ = h10.simulate_weights_dynamic(
            dp, order_days, adj_targets, fee, lag, long_only=long_only, delist_long_haircut=0.0,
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

    return _summarize_null_draws(
        obs_net, obs_sharpe, obs_daily_rets, null_nets, null_sharpes, n_fail,
        meta={
            "method": "dynamic_weights_circular_shift_with_tradable_remap",
            "warmup_start_idx": int(warmup_start),
            "warmup_start_date": panel.dates[warmup_start].strftime("%Y-%m-%d"),
            "t_active": int(t_active),
            "sampling_mode": sampling_mode,
            "seed": int(seed),
            "remapped_rebal_frac": round(remapped_events / max(1, total_events), 4),
        },
    )


def _state_to_transitions_i06(
    in_sig_shifted: np.ndarray,
    tradable_comp: np.ndarray,
    k_max: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Convert shifted boolean state matrix (T, N) into (exits, entries) respecting K_MAX & tradability."""
    n_days, n_syms = in_sig_shifted.shape
    exits = np.zeros((n_days, n_syms), dtype=bool)
    entries = np.zeros((n_days, n_syms), dtype=bool)
    active = np.zeros(n_syms, dtype=bool)
    for t in range(n_days):
        want = in_sig_shifted[t]
        for i in range(n_syms):
            if active[i] and not want[i]:
                exits[t, i] = True
                active[i] = False
        slots = k_max - int(active.sum())
        if slots > 0:
            for i in range(n_syms):
                if slots <= 0:
                    break
                if want[i] and not active[i] and tradable_comp[t, i]:
                    entries[t, i] = True
                    active[i] = True
                    slots -= 1
    return exits, entries


def _state_to_transitions_i37(
    in_sig_shifted: np.ndarray,
    beta_hist: np.ndarray,
    tradable_alts: np.ndarray,
    k_max: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Convert shifted int8 state matrix (T, n_alts) into (exits, entries, entry_betas)."""
    n_days, n_alts = in_sig_shifted.shape
    exits = np.zeros((n_days, n_alts), dtype=bool)
    entries = np.zeros((n_days, n_alts), dtype=np.int8)
    entry_betas = np.full((n_days, n_alts), np.nan, dtype=float)
    active = np.zeros(n_alts, dtype=np.int8)
    for t in range(n_days):
        want = in_sig_shifted[t]
        for a in range(n_alts):
            if active[a] != 0 and want[a] != active[a]:
                exits[t, a] = True
                active[a] = 0
        slots = k_max - int(np.count_nonzero(active))
        if slots > 0:
            for a in range(n_alts):
                if slots <= 0:
                    break
                if want[a] != 0 and active[a] == 0 and tradable_alts[t, a] and np.isfinite(beta_hist[t, a]):
                    entries[t, a] = want[a]
                    entry_betas[t, a] = float(beta_hist[t, a])
                    active[a] = want[a]
                    slots -= 1
    return exits, entries, entry_betas


def run_circular_shift_null_state(
    candidate_id: str,
    dp: h10.DynamicPanel,
    aux: dict[str, Any],
    obs_net: float,
    obs_sharpe: float | None,
    obs_daily_rets: np.ndarray,
    n_draws: int = NULL_DRAWS,
    seed: int = NULL_SEED,
) -> dict[str, Any]:
    """1,000-draw per-symbol active-span circular-shift null for state-machine strategies (I37-05, I06-05).

    Shifts each symbol's observed daily holding state strictly within that symbol's own post-warmup
    active span [elig_start_i, n_complete) using shared draw shift k (modulo span_i).
    Full-span symbols shift in exact lockstep; staggered newer symbols stay 100% inside their
    real tradable spans. Re-runs the exact frozen-equivalent simulator with real 6bp fees & funding.
    """
    panel = dp.panel
    fee, lag = SCENARIOS["base"]
    n_comp = panel.n_complete
    in_sig_hist = aux["in_sig_hist"]

    if candidate_id == "I37-05":
        alt_indices = aux["alt_indices"]
        beta_hist = aux["beta_hist"]
        tradable_sub = dp.tradable[:n_comp, list(alt_indices)]
        n_cols = len(alt_indices)
        elig_starts = []
        for a in range(n_cols):
            fin = np.flatnonzero(np.isfinite(beta_hist[:, a]))
            elig_starts.append(int(fin[0]) if len(fin) > 0 else n_comp)
        min_warmup = lane_p.BETA_WINDOW_37
        k_max = lane_p.K_MAX_37
    elif candidate_id == "I06-05":
        tradable_sub = dp.tradable[:n_comp]
        n_cols = panel.opens.shape[1]
        elig_starts = []
        for i in range(n_cols):
            tr_idx = np.flatnonzero(tradable_sub[:, i])
            if len(tr_idx) > lane_s.SLOW_WINDOW_06:
                elig_starts.append(max(lane_s.SLOW_WINDOW_06, int(tr_idx[0]) + lane_s.SLOW_WINDOW_06))
            else:
                elig_starts.append(n_comp)
        min_warmup = lane_s.SLOW_WINDOW_06
        k_max = lane_s.K_MAX_06
    else:
        raise ValueError(f"unsupported state null candidate: {candidate_id}")

    t_active_full = n_comp - min_warmup
    shifts, sampling_mode = h5.sample_shifts(t_active_full, n_draws, seed)
    null_nets = np.empty(len(shifts), dtype=float)
    null_sharpes = np.full(len(shifts), np.nan, dtype=float)
    n_fail = 0

    for idx, k in enumerate(shifts):
        k_int = int(k)
        shifted = np.zeros_like(in_sig_hist)
        for col in range(n_cols):
            s0 = elig_starts[col]
            span = n_comp - s0
            if span <= 1 or not np.any(in_sig_hist[s0:, col] != 0):
                continue
            rk = k_int % span
            if rk == 0:
                rk = 1
            shifted[s0:, col] = np.roll(in_sig_hist[s0:, col], rk)

        if candidate_id == "I37-05":
            ex_s, en_s, eb_s = _state_to_transitions_i37(shifted, beta_hist, tradable_sub, k_max)
            path, _ = h10.simulate_newi37_dynamic(dp, ex_s, en_s, eb_s, alt_indices, fee, lag, 0.0)
        else:
            ex_s, en_s = _state_to_transitions_i06(shifted, tradable_sub, k_max)
            path, _ = h10.simulate_newi06_dynamic(dp, ex_s, en_s, fee, lag, 0.0)

        if path.failed:
            n_fail += 1
            null_nets[idx] = -1.0
            null_sharpes[idx] = -10.0
        else:
            ns = H.nav_series(path, panel.dates)
            sh = H.daily_sharpe(ns)
            null_nets[idx] = float(path.nav[-1] - 1.0)
            null_sharpes[idx] = sh if sh is not None else -10.0

    return _summarize_null_draws(
        obs_net, obs_sharpe, obs_daily_rets, null_nets, null_sharpes, n_fail,
        meta={
            "method": "per_symbol_active_span_state_circular_shift",
            "t_active_full": int(t_active_full),
            "sampling_mode": sampling_mode,
            "seed": int(seed),
            "n_active_signal_symbols": int(sum(1 for col in range(n_cols) if np.any(in_sig_hist[:, col] != 0))),
        },
    )


def save_nav_csv(nav: pd.Series, out_path: Path) -> dict[str, Any]:
    out_path = require_within_trading_data(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    full = nav.iloc[:-1]
    if (full <= 0).any() or not np.isfinite(full).all():
        raise ValueError(f"invalid NAV values for {out_path.name}")
    if full.index.max() > pd.Timestamp("2023-11-06", tz="UTC"):
        raise ValueError(f"holdout date in NAV {out_path.name}")
    df = pd.DataFrame({
        "date": full.index.strftime("%Y-%m-%d"),
        "nav": full.to_numpy(dtype=float),
        "daily_ret": full.pct_change(fill_method=None).to_numpy(dtype=float),
    })
    df.to_csv(out_path, index=False)
    return {
        "path": str(out_path),
        "rows": int(len(df)),
        "first_date": str(df["date"].iloc[0]),
        "last_date": str(df["date"].iloc[-1]),
    }


def _compact_scen(sc: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "trades", "pf", "ev_bp", "mdd", "net_return", "sharpe", "calmar",
        "win_rate", "top3_excluded_pf", "top3_excluded_ev_bp",
        "btc_relative_2022", "btc_relative_2018", "annualized_turnover", "active_days_frac",
    )
    return {k: sc[k] for k in keys if k in sc}


def run_lane_c1(save_navs: bool = True) -> dict[str, Any]:
    """Execute complete Lane C1 cross-sectional OOS evaluation (denominator +4)."""
    uni = C1.discover_binance_universes()
    base_panels, _ = H.load_panels(use_cache=True)
    um_base = base_panels["um"]
    spot_base = base_panels["spot"]

    # 1. Build primary OOS DynamicPanels (strict no-imputation)
    dp_um_oos, um_oos_meta = C1.build_dynamic_binance_panel(
        "um", uni["oos_um"], btc_2022=um_base.btc_2022, btc_2018=None,
        bridge_kline_gaps_with_mark=False, use_cache=True,
    )
    dp_um_oos_with_btc = C1.attach_btc_hedge_column(dp_um_oos, um_base)
    dp_spot_oos, spot_oos_meta = C1.build_dynamic_binance_panel(
        "spot", uni["oos_spot"], btc_2022=spot_base.btc_2022, btc_2018=spot_base.btc_2018,
        bridge_kline_gaps_with_mark=False, use_cache=True,
    )

    # 2. Build 5-day gap-bridged sensitivity UM panel (diagnostic only, +0 denominator)
    dp_um_oos_bridge, _ = C1.build_dynamic_binance_panel(
        "um", uni["oos_um"], btc_2022=um_base.btc_2022, btc_2018=None,
        bridge_kline_gaps_with_mark=True, use_cache=True,
    )
    dp_um_oos_bridge_btc = C1.attach_btc_hedge_column(dp_um_oos_bridge, um_base)

    # 3. Wrap frozen USED15 / Spot8 base panels for exact parity & correlation baseline
    dp_um_used = h10.wrap_base_panel(um_base)
    dp_spot_used = h10.wrap_base_panel(spot_base)
    btc_idx_um = um_base.symbols.index(C1.BTC_SYMBOL)
    btc_um_nav = pd.Series(um_base.closes[:, btc_idx_um] / um_base.opens[0, btc_idx_um], index=um_base.dates)
    btc_idx_sp = spot_base.symbols.index(C1.BTC_SYMBOL)
    btc_spot_nav = pd.Series(spot_base.closes[:, btc_idx_sp] / spot_base.opens[0, btc_idx_sp], index=spot_base.dates)

    # Volume tier maps for OOS universes
    um_tier_map, um_top_half, um_bot_half, um_vol_ranked = make_volume_tiers(uni["oos_um"], um_oos_meta)
    sp_tier_map, sp_top_half, sp_bot_half, sp_vol_ranked = make_volume_tiers(uni["oos_spot"], spot_oos_meta)

    used_results: dict[str, dict[str, Any]] = {}
    oos_results: dict[str, dict[str, Any]] = {}
    used_navs: dict[str, pd.Series] = {}
    oos_navs: dict[str, pd.Series] = {}
    saved_nav_files: dict[str, Any] = {}

    # Evaluate USED15 / Spot8 references (exact parity)
    for spec in CANDIDATE_SPECS:
        cid = spec["id"]
        dp_u = dp_um_used if spec["universe"] == "um" else dp_spot_used
        res_u = run_fixed_candidate(cid, dp_u)
        used_results[cid] = res_u
        if res_u["base_nav"] is not None:
            used_navs[cid] = res_u["base_nav"]

    # Evaluate the 4 fixed candidates on OOS universes (denominator = +4)
    nav_dir = require_within_trading_data(C1.trading_data_root() / "hx_nav")
    for spec_i, spec in enumerate(CANDIDATE_SPECS):
        cid = spec["id"]
        is_um = spec["universe"] == "um"
        dp_o = dp_um_oos_with_btc if spec["needs_btc_hedge"] else (dp_um_oos if is_um else dp_spot_oos)
        meta_map = um_oos_meta if is_um else spot_oos_meta
        tier_map = um_tier_map if is_um else sp_tier_map

        res_o = run_fixed_candidate(cid, dp_o)
        obs_net = res_o["scenarios"]["base"]["net_return"]
        obs_sh = res_o["scenarios"]["base"]["sharpe"]
        obs_nav = res_o["base_nav"]
        obs_rets = H.daily_returns(obs_nav).dropna().to_numpy(dtype=float) if obs_nav is not None else np.array([])
        if obs_nav is not None:
            oos_navs[cid] = obs_nav
            if save_navs:
                slug = cid.lower().replace("-", "_")
                saved_nav_files[cid] = save_nav_csv(obs_nav, nav_dir / f"coin_c1_oos_{slug}.csv")

        # 1,000-draw circular-shift null test
        aux = res_o["aux"]
        seed_i = NULL_SEED + spec_i
        if aux["mode"] == "weights":
            # Start active null window at first day where strategy can actually hold weights
            if cid == "C28-06":
                nz_rows = np.flatnonzero(np.abs(aux["targets"]).sum(axis=1) > 1e-12)
                w_start = int(aux["days"][nz_rows[0]]) if len(nz_rows) > 0 else aux["warmup"]
            else:
                w_start = int(aux["warmup"])
            null_res = run_circular_shift_null_weights_dynamic(
                dp_o, w_start, aux["days"], aux["targets"], aux["long_only"],
                obs_net, obs_sh, obs_rets, n_draws=NULL_DRAWS, seed=seed_i,
            )
        else:
            null_res = run_circular_shift_null_state(
                cid, dp_o, aux, obs_net, obs_sh, obs_rets, n_draws=NULL_DRAWS, seed=seed_i,
            )

        # Per-symbol attribution & volume-tier PnL decomposition
        attrib = per_symbol_attribution(res_o["base_path"], aux["trade_symbols"], meta_map, tier_map)

        # True sub-universe re-simulations (Top-Half volume vs Bot-Half volume, Leave-Out Bot3 & Top1)
        top_syms = um_top_half if is_um else sp_top_half
        bot_syms = um_bot_half if is_um else sp_bot_half
        vol_ranked = um_vol_ranked if is_um else sp_vol_ranked
        excl_bot3 = tuple(vol_ranked[:-3]) if len(vol_ranked) > 3 else vol_ranked
        top1_sym = attrib["top1_symbol"]
        excl_top1 = tuple(s for s in (uni["oos_um"] if is_um else uni["oos_spot"]) if s != top1_sym)

        sub_universe_diag: dict[str, Any] = {}
        diag_sets = {
            "vol_top_half": top_syms,
            "vol_bot_half": bot_syms,
            "leave_out_vol_bot3": excl_bot3,
            "leave_out_top1_pnl": excl_top1,
        }
        if not is_um:
            # Also test strictly-disjoint Spot OOS15 (excludes the 10 symbols present in UM15)
            diag_sets["spot_strict_disjoint_15"] = uni["oos_spot_strict_disjoint"]
            # And active-overlap period comparison for Spot8 vs Spot OOS25
        for d_label, keep_syms in diag_sets.items():
            base_dp_src = dp_um_oos if is_um else dp_spot_oos
            dp_sub = C1.subset_dynamic_panel(base_dp_src, keep_syms)
            if spec["needs_btc_hedge"]:
                dp_sub = C1.attach_btc_hedge_column(dp_sub, um_base)
            r_sub = run_fixed_candidate(cid, dp_sub)
            sub_universe_diag[d_label] = {
                "n_symbols": len(keep_syms),
                "symbols": list(keep_syms),
                "base": _compact_scen(r_sub["scenarios"]["base"]),
                "cost_2x": _compact_scen(r_sub["scenarios"]["cost_2x"]),
                "delay_1bar": _compact_scen(r_sub["scenarios"]["delay_1bar"]),
            }

        # Funding drag (UM only)
        fund_drag = compute_funding_drag(cid, dp_o, obs_net)

        # 5-day local kline gap sensitivity (UM only)
        gap_sens = None
        if is_um:
            dp_br = dp_um_oos_bridge_btc if spec["needs_btc_hedge"] else dp_um_oos_bridge
            r_br = run_fixed_candidate(cid, dp_br)
            gap_sens = {
                "base": _compact_scen(r_br["scenarios"]["base"]),
                "cost_2x": _compact_scen(r_br["scenarios"]["cost_2x"]),
                "delay_1bar": _compact_scen(r_br["scenarios"]["delay_1bar"]),
                "delta_net_vs_strict": round(
                    float(r_br["scenarios"]["base"]["net_return"] - obs_net), 6
                ) if (r_br["scenarios"]["base"]["net_return"] is not None and obs_net is not None) else None,
            }

        # Comparison against existing USED15 / Spot8
        u_base = used_results[cid]["scenarios"]["base"]
        u_nav = used_navs.get(cid)
        sub_periods = None
        if cid == "C28-06":
            sub_periods = {
                "active_2019_02_20": {
                    "oos25": slice_nav_metrics(obs_nav, "2019-02-20"),
                    "used_spot8": slice_nav_metrics(u_nav, "2019-02-20"),
                },
                "um_common_2020_11_01": {
                    "oos25": slice_nav_metrics(obs_nav, "2020-11-01"),
                    "used_spot8": slice_nav_metrics(u_nav, "2020-11-01"),
                },
            }

        comparison = {
            "used_universe": "UM_15" if is_um else "SPOT_8",
            "used_base": _compact_scen(u_base),
            "used_cost_2x": _compact_scen(used_results[cid]["scenarios"]["cost_2x"]),
            "used_delay_1bar": _compact_scen(used_results[cid]["scenarios"]["delay_1bar"]),
            "delta_net_oos_minus_used": round(float(obs_net - u_base["net_return"]), 6) if (obs_net is not None and u_base["net_return"] is not None) else None,
            "ratio_net_oos_over_used": round(float(obs_net / u_base["net_return"]), 4) if (obs_net is not None and u_base["net_return"] and abs(u_base["net_return"]) > 1e-9) else None,
            "delta_mdd_oos_minus_used": round(float(res_o["scenarios"]["base"]["mdd"] - u_base["mdd"]), 6) if (res_o["scenarios"]["base"]["mdd"] is not None and u_base["mdd"] is not None) else None,
            "delta_pf_oos_minus_used": round(float(res_o["scenarios"]["base"]["pf"] - u_base["pf"]), 4) if (res_o["scenarios"]["base"]["pf"] is not None and u_base["pf"] is not None) else None,
            "delta_sharpe_oos_minus_used": round(float(obs_sh - u_base["sharpe"]), 4) if (obs_sh is not None and u_base["sharpe"] is not None) else None,
            "corr_same_rule_oos_vs_used": H.nav_correlation(obs_nav, u_nav),
            "corr_with_btc": H.nav_correlation(obs_nav, btc_um_nav if is_um else btc_spot_nav),
            "sub_periods": sub_periods,
        }

        oos_results[cid] = {
            "spec": spec,
            "n_universe_symbols": len(uni["oos_um"] if is_um else uni["oos_spot"]),
            "n_active_in_train": sum(1 for v in meta_map.values() if v.get("present")),
            "base": _compact_scen(res_o["scenarios"]["base"]),
            "cost_2x": _compact_scen(res_o["scenarios"]["cost_2x"]),
            "delay_1bar": _compact_scen(res_o["scenarios"]["delay_1bar"]),
            "funding_drag_net": round(fund_drag, 6) if fund_drag is not None else None,
            "yearly": res_o["yearly"],
            "circular_shift_null_1000": null_res,
            "comparison_vs_used": comparison,
            "symbol_and_volume_breakdown": attrib,
            "sub_universe_diagnostics": sub_universe_diag,
            "gap_bridge_5d_sensitivity": gap_sens,
        }

    # Full cross-correlation matrix (OOS 4 x USED 4 + BTC + OOS internal 4x4)
    all_series: dict[str, pd.Series] = {}
    for cid, ns in oos_navs.items():
        all_series[f"OOS_{cid}"] = ns
    for cid, ns in used_navs.items():
        all_series[f"USED_{cid}"] = ns
    all_series["BTC_UM"] = btc_um_nav
    all_series["BTC_SPOT"] = btc_spot_nav

    corr_matrix: dict[str, dict[str, float | None]] = {}
    for k1, s1 in all_series.items():
        corr_matrix[k1] = {}
        for k2, s2 in all_series.items():
            c = H.nav_correlation(s1, s2)
            corr_matrix[k1][k2] = round(c, 4) if c is not None else None

    # Delisted symbol audit across all local Binance UM 35 & Spot 33
    delisted_audit = {
        "um_total_local": len(uni["all_um"]),
        "um_used15": list(uni["used_um"]),
        "um_oos20": list(uni["oos_um"]),
        "um_oos20_active_in_train": [s for s in uni["oos_um"] if um_oos_meta[s].get("present")],
        "um_oos20_post_cutoff_no_train_data": [s for s in uni["oos_um"] if not um_oos_meta[s].get("present")],
        "um_oos20_delisted_before_cutoff": [s for s in uni["oos_um"] if um_oos_meta[s].get("delisted_before_cutoff")],
        "spot_total_local": len(uni["all_spot"]),
        "spot_used8": list(uni["used_spot"]),
        "spot_oos25": list(uni["oos_spot"]),
        "spot_oos25_active_in_train": [s for s in uni["oos_spot"] if spot_oos_meta[s].get("present")],
        "spot_oos25_post_cutoff_no_train_data": [s for s in uni["oos_spot"] if not spot_oos_meta[s].get("present")],
        "spot_oos25_delisted_before_cutoff": [s for s in uni["oos_spot"] if spot_oos_meta[s].get("delisted_before_cutoff")],
        "spot_oos25_overlap_with_um_used15": sorted(set(uni["oos_spot"]) & set(uni["used_um"])),
        "spot_oos15_strictly_disjoint_from_both_used": list(uni["oos_spot_strict_disjoint"]),
        "survivor_bias_warning": (
            "Local Binance UM 35 and Spot 33 contain 0 delisted coins before 2023-11-06; "
            "all 17 active UM OOS and 22 active Spot OOS symbols survived through 2023-11-06 "
            "and were still listed at snapshot time. ENAUSDT, POLUSDT (MATIC->POL 2024 rebrand), "
            "and TONUSDT have 0 pre-cutoff files (listed post-2023-11-06)."
        ),
    }

    return {
        "lane": "C1",
        "description": "Cross-sectional OOS validation of 4 fixed crypto candidates on unused local Binance symbols",
        "scope": "TRAIN_ONLY_NOT_G",
        "train_cutoff_ms": C1.TRAIN_CUTOFF,
        "last_open_ms": C1.LAST_OPEN,
        "last_open_utc": "2023-11-06T00:00:00Z",
        "cells_counted_in_denominator": 4,
        "null_draws": NULL_DRAWS,
        "null_seed": NULL_SEED,
        "delisted_and_universe_audit": delisted_audit,
        "volume_tiers": {
            "um_oos": {"top_half": list(um_top_half), "bot_half": list(um_bot_half)},
            "spot_oos": {"top_half": list(sp_top_half), "bot_half": list(sp_bot_half)},
        },
        "symbol_metadata": {
            "um_oos20": um_oos_meta,
            "spot_oos25": spot_oos_meta,
        },
        "candidates": oos_results,
        "correlation_matrix": corr_matrix,
        "saved_nav_files": saved_nav_files,
    }


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--no-save-nav", action="store_true")
    args = ap.parse_args(argv)

    out_path = require_within_trading_data(args.out)
    if out_path.exists():
        raise SystemExit(f"refusing to overwrite existing output: {out_path}")

    payload = run_lane_c1(save_navs=not args.no_save_nav)
    text = json.dumps(payload, indent=2, allow_nan=False) + "\n"
    lane_s.write_output(out_path, text)
    sha = hashlib.sha256(out_path.read_bytes()).hexdigest()
    print(f"lane=C1 cells={payload['cells_counted_in_denominator']} bytes={out_path.stat().st_size} sha256={sha[:12]} out={out_path}")
    for cid, rec in payload["candidates"].items():
        b = rec["base"]
        u = rec["comparison_vs_used"]["used_base"]
        nl = rec["circular_shift_null_1000"]
        print(
            f"  {cid:6s}: OOS net={b['net_return']:+.4f} (2x={rec['cost_2x']['net_return']:+.4f}, "
            f"d1={rec['delay_1bar']['net_return']:+.4f}) MDD={b['mdd']:.4f} PF={b['pf']:.3f} "
            f"Sh={b['sharpe']:.3f} trades={b['trades']} | "
            f"USED net={u['net_return']:+.4f} MDD={u['mdd']:.4f} PF={u['pf']:.3f} Sh={u['sharpe']:.3f} | "
            f"corr={rec['comparison_vs_used']['corr_same_rule_oos_vs_used']:.3f} | "
            f"null p_net={nl['emp_p_net']:.4f} p_sh={nl['emp_p_sharpe']:.4f}"
        )


if __name__ == "__main__":
    main()
