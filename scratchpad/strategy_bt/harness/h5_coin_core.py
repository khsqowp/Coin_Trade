"""Core statistical verification, survivorship, and sleeve-combo helpers for Lane H5.

Strictly TRAIN-only (<= 2023-11-06), imports frozen runners via hx_coin without
modifying any other lane's files. All output paths enforced within TRADING_DATA_DIR.
"""
from __future__ import annotations

import math
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import hx_coin as H
from hx_coin import CoinPlugin, CryptoPanel, SCENARIOS, lane_p, lane_s


# ---------------------------------------------------------------------------
# Normal CDF / quantile & Bailey-Lopez de Prado Deflated Sharpe Ratio (DSR)
# ---------------------------------------------------------------------------
def norm_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def norm_ppf(p: float) -> float:
    """Acklam rational approximation to standard normal inverse CDF (error < 1.2e-9)."""
    if not (0.0 < p < 1.0):
        raise ValueError(f"p must be in (0, 1), got {p}")
    a = (
        -3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
        1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
        6.680131188771972e01, -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
        -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03, 3.224671290700398e-01,
        2.445134137142996e00, 3.754408661907416e00,
    )
    pl, ph = 0.02425, 1.0 - 0.02425
    if p < pl:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q) + 1.0
        )
    if p <= ph:
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (
            (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r) + 1.0
        )
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q) + 1.0
    )


def deflated_sharpe_ratio(daily_rets: np.ndarray, n_trials: int) -> dict[str, float | None]:
    """Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio on daily returns.

    Computes non-annualized daily SR_hat, skewness gamma_3, excess kurtosis,
    expected maximum daily SR under N independent zero-mean trials, and DSR = P(SR* > 0).
    """
    r = np.asarray(daily_rets, dtype=float)
    r = r[np.isfinite(r)]
    t = len(r)
    if t < 30 or n_trials < 1:
        return {"sr_daily": None, "sr_ann": None, "sr0_ann": None, "dsr": None, "dsr_p": None}
    mu = float(r.mean())
    sd = float(r.std(ddof=1))
    if sd <= 0 or not np.isfinite(sd):
        return {"sr_daily": None, "sr_ann": None, "sr0_ann": None, "dsr": None, "dsr_p": None}
    sr_d = mu / sd
    z = (r - mu) / sd
    skew = float(np.mean(z ** 3))
    kurt = float(np.mean(z ** 4))  # raw kurtosis (normal = 3.0)
    # Standard error of daily SR under non-normal i.i.d. returns (Lo 2002 / Bailey-LdP 2014)
    denom_var = max(1e-12, 1.0 - skew * sr_d + 0.25 * (kurt - 1.0) * sr_d * sr_d)
    se_sr = math.sqrt(denom_var / (t - 1.0))
    # Expected max SR across N_trials with null variance 1/(t-1)
    euler_gamma = 0.5772156649015329
    if n_trials <= 1:
        sr0_d = 0.0
    else:
        z1 = norm_ppf(1.0 - 1.0 / n_trials)
        z2 = norm_ppf(1.0 - 1.0 / (n_trials * math.e))
        sr0_d = math.sqrt(1.0 / (t - 1.0)) * ((1.0 - euler_gamma) * z1 + euler_gamma * z2)
    z_dsr = (sr_d - sr0_d) / se_sr
    dsr = norm_cdf(z_dsr)
    return {
        "n_obs": int(t),
        "skew": skew,
        "kurt": kurt,
        "sr_daily": sr_d,
        "sr_ann": sr_d * math.sqrt(365.0),
        "sr0_ann": sr0_d * math.sqrt(365.0),
        "z_dsr": z_dsr,
        "dsr": dsr,
        "dsr_p": 1.0 - dsr,
    }


# ---------------------------------------------------------------------------
# Fast weight simulator (numerically bit-compatible with hx_coin.simulate_weights)
# ---------------------------------------------------------------------------
def simulate_weights_fast(
    opens: np.ndarray,
    closes: np.ndarray,
    settlements: np.ndarray,
    order_days: np.ndarray,
    order_targets: np.ndarray,
    fee: float,
    lag: int,
) -> tuple[bool, float, float | None, float]:
    """Fast segment-vectorized next-open NAV simulator matching hx_coin.simulate_weights.

    Vectorizes across consecutive days between rebalance events where qty is constant.
    Returns (failed, net_return, daily_sharpe, mdd). Exact parity (< 1e-11) with
    hx_coin.simulate_weights is verified in test_h5_coin.py.
    """
    final = opens.shape[0] - 1
    n_syms = opens.shape[1]
    settle0 = settlements[:, 0, :]
    settle12 = settlements[:, 1, :] + settlements[:, 2, :]
    has_funding = bool(np.any(settlements != 0.0))

    # Extract valid sorted fill days < final
    fill_days_raw = np.asarray(order_days, dtype=np.int32) + lag
    valid_mask = (fill_days_raw >= 0) & (fill_days_raw < final)
    fill_days = fill_days_raw[valid_mask]
    fill_targets = order_targets[valid_mask]

    realized_equity = 1.0
    qty = np.zeros(n_syms, dtype=float)
    nav = np.empty(final + 1, dtype=float)
    cur_day = 0

    def _advance_constant_qty(start_d: int, end_d: int) -> bool:
        """Advance complete days [start_d, end_d) with constant qty; updates nav and realized_equity."""
        nonlocal realized_equity
        if end_d <= start_d:
            return True
        if not np.any(qty != 0.0):
            if realized_equity <= 0.0 or not np.isfinite(realized_equity):
                return False
            nav[start_d:end_d] = realized_equity
            return True
        if not has_funding:
            # Check opening NAV > 0 on every day in [start_d, end_d)
            open_navs = realized_equity + opens[start_d:end_d] @ qty
            if np.any(open_navs <= 0.0) or not np.all(np.isfinite(open_navs)):
                return False
            close_navs = realized_equity + closes[start_d:end_d] @ qty
            if np.any(close_navs <= 0.0) or not np.all(np.isfinite(close_navs)):
                return False
            nav[start_d:end_d] = close_navs
            return True
        # With 8h funding: on each day d in [start_d, end_d):
        # 1) 00:00 settlement (except start_d if already settled before rebalance? handled by caller!)
        # Caller guarantees 00:00 settlement on start_d has NOT been applied yet unless called after rebalance.
        p0 = settle0[start_d:end_d] @ qty
        p12 = settle12[start_d:end_d] @ qty
        cum_p0 = np.cumsum(p0)
        cum_p12 = np.cumsum(p12)
        cum_p12_prev = np.empty_like(cum_p12)
        cum_p12_prev[0] = 0.0
        cum_p12_prev[1:] = cum_p12[:-1]
        eq_open = realized_equity - cum_p0 - cum_p12_prev
        open_navs = eq_open + opens[start_d:end_d] @ qty
        if np.any(open_navs <= 0.0) or not np.all(np.isfinite(open_navs)):
            return False
        eq_close = eq_open - p12
        close_navs = eq_close + closes[start_d:end_d] @ qty
        if np.any(close_navs <= 0.0) or not np.all(np.isfinite(close_navs)):
            return False
        nav[start_d:end_d] = close_navs
        realized_equity = float(eq_close[-1])
        return True

    for idx_f in range(len(fill_days)):
        fd = int(fill_days[idx_f])
        if fd > cur_day:
            if not _advance_constant_qty(cur_day, fd):
                return True, -1.0, None, 1.0
        # Process rebalance day fd: 00:00 funding -> open -> rebalance -> 08/16 funding -> close
        if has_funding and np.any(qty != 0.0):
            realized_equity -= float(np.dot(qty, settle0[fd]))
        opening = opens[fd]
        nav_open = realized_equity + float(np.dot(qty, opening))
        if nav_open <= 0.0 or not np.isfinite(nav_open):
            return True, -1.0, None, 1.0
        target_w = fill_targets[idx_f]
        cur_notional = qty * opening
        cur_w = cur_notional / nav_open
        rem = 1.0
        for _ in range(32):
            upd = 1.0 - fee * float(np.abs(rem * target_w - cur_w).sum())
            if abs(upd - rem) <= 1e-13:
                rem = upd
                break
            rem = upd
        if rem <= 0.0 or not np.isfinite(rem):
            return True, -1.0, None, 1.0
        desired_notional = (rem * nav_open) * target_w
        traded = float(np.abs(desired_notional - cur_notional).sum())
        qty = desired_notional / opening
        realized_equity = (nav_open - fee * traded) - float(np.dot(qty, opening))
        if has_funding and np.any(qty != 0.0):
            realized_equity -= float(np.dot(qty, settle12[fd]))
        closing = realized_equity + float(np.dot(qty, closes[fd]))
        if closing <= 0.0 or not np.isfinite(closing):
            return True, -1.0, None, 1.0
        nav[fd] = closing
        cur_day = fd + 1

    # Advance remaining days [cur_day, final)
    if cur_day < final:
        if not _advance_constant_qty(cur_day, final):
            return True, -1.0, None, 1.0

    # Final day liquidation at LAST_OPEN
    if has_funding and np.any(qty != 0.0):
        realized_equity -= float(np.dot(qty, settle0[final]))
    opening = opens[final]
    liq_notional = float(np.abs(qty * opening).sum())
    nav_final = realized_equity + float(np.dot(qty, opening)) - liq_notional * fee
    if nav_final <= 0.0 or not np.isfinite(nav_final):
        return True, -1.0, None, 1.0
    nav[final] = nav_final

    # Compute MDD (matching lane_s.score: prepend 1.0) and daily Sharpe (matching hx_coin.daily_sharpe)
    nav_with_1 = np.empty(final + 2, dtype=float)
    nav_with_1[0] = 1.0
    nav_with_1[1:] = nav
    peaks = np.maximum.accumulate(nav_with_1)
    mdd = float(np.max(1.0 - nav_with_1 / peaks))

    full = nav[:-1]
    rets = full[1:] / full[:-1] - 1.0
    sd = float(np.std(rets, ddof=1))
    sharpe = float(np.mean(rets) / sd * math.sqrt(365.0)) if (np.isfinite(sd) and sd > 0.0) else None
    return False, float(nav_final - 1.0), sharpe, mdd


# ---------------------------------------------------------------------------
# Circular-shift null generator for weight-based strategies
# ---------------------------------------------------------------------------
def build_rebal_schedule(
    n_complete: int, warmup: int, days: np.ndarray, targets: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build active-window arrays of length T_active = n_complete - warmup:
      - is_rebal[r]: True on rebalance days
      - rebal_w[r]: target weights at rebalance days
      - held_w[r]: most recent target weights (for clean wrap-around seam init at r=0)
    """
    t_active = n_complete - warmup
    n_syms = targets.shape[1]
    is_rebal = np.zeros(t_active, dtype=bool)
    rebal_w = np.zeros((t_active, n_syms), dtype=float)
    for k, d in enumerate(days):
        r = int(d) - warmup
        if 0 <= r < t_active:
            is_rebal[r] = True
            rebal_w[r] = targets[k]
    held_w = np.zeros((t_active, n_syms), dtype=float)
    cur = np.zeros(n_syms, dtype=float)
    for r in range(t_active):
        if is_rebal[r]:
            cur = rebal_w[r]
        held_w[r] = cur
    return is_rebal, rebal_w, held_w


def sample_shifts(t_active: int, n_draws: int, seed: int) -> tuple[np.ndarray, str]:
    """Sample n_draws non-zero circular shift offsets in [1, t_active - 1]."""
    rng = np.random.default_rng(seed)
    max_unique = t_active - 1
    if max_unique < 1:
        raise ValueError("active window too short for circular shift")
    if max_unique >= n_draws:
        shifts = rng.choice(np.arange(1, t_active, dtype=np.int32), size=n_draws, replace=False)
        return shifts, "unique_without_replacement"
    # Exhaustive unique shifts + remainder sampled uniformly without replacement
    all_unique = np.arange(1, t_active, dtype=np.int32)
    extra = rng.choice(all_unique, size=n_draws - max_unique, replace=(n_draws - max_unique > max_unique))
    shifts = np.concatenate([all_unique, extra])
    return shifts, f"exhaustive_{max_unique}_plus_{n_draws - max_unique}"


def run_circular_shift_null_weights(
    panel: CryptoPanel,
    warmup: int,
    days: np.ndarray,
    targets: np.ndarray,
    obs_net: float,
    obs_sharpe: float | None,
    obs_daily_rets: np.ndarray,
    denoms: dict[str, int],
    n_draws: int = 1000,
    seed: int = 202612065,
    shifts_override: np.ndarray | None = None,
) -> tuple[dict[str, Any], np.ndarray, np.ndarray]:
    """Run B=1,000 circular-shift null draws on base scenario (fee=6bp, lag=1).

    Returns (summary_dict, null_nets_array, null_sharpes_array).
    """
    fee, lag = SCENARIOS["base"]
    is_rebal, rebal_w, held_w = build_rebal_schedule(panel.n_complete, warmup, days, targets)
    t_active = len(is_rebal)
    if shifts_override is not None:
        shifts = np.asarray(shifts_override, dtype=np.int32)
        sampling_mode = "shared_shifts"
    else:
        shifts, sampling_mode = sample_shifts(t_active, n_draws, seed)

    b_draws = len(shifts)
    null_nets = np.empty(b_draws, dtype=float)
    null_sharpes = np.full(b_draws, np.nan, dtype=float)
    n_fail = 0

    for idx, k in enumerate(shifts):
        k_int = int(k) % t_active
        if k_int == 0:
            k_int = 1
        sr = np.roll(is_rebal, k_int)
        sw = np.roll(rebal_w, k_int, axis=0)
        if not sr[0]:
            # Seam initialization so initial segment [0..first_rebal) holds wrapped weights
            seam_w = held_w[(t_active - k_int) % t_active]
            sr = sr.copy()
            sw = sw.copy()
            sr[0] = True
            sw[0] = seam_w
        ev_r = np.flatnonzero(sr)
        order_days = warmup + ev_r
        order_targets = sw[ev_r]
        failed, net_r, sh_r, _ = simulate_weights_fast(
            panel.opens, panel.closes, panel.settlements, order_days, order_targets, fee, lag
        )
        if failed:
            n_fail += 1
            null_nets[idx] = -1.0
            null_sharpes[idx] = -10.0
        else:
            null_nets[idx] = net_r
            null_sharpes[idx] = sh_r if sh_r is not None else -10.0

    emp_p_net = float((int(np.sum(null_nets >= obs_net)) + 1) / (b_draws + 1))
    pct_net = float(np.mean(null_nets < obs_net) * 100.0)
    p95_net = float(np.quantile(null_nets, 0.95, method="linear"))
    mean_net = float(np.mean(null_nets))
    sd_net = float(np.std(null_nets, ddof=1))
    z_net = float((obs_net - mean_net) / sd_net) if sd_net > 0 else None
    p_z_net = float(norm_sf(z_net)) if z_net is not None else None

    valid_sh = null_sharpes[np.isfinite(null_sharpes)]
    if obs_sharpe is not None and len(valid_sh) == b_draws:
        emp_p_sh = float((int(np.sum(valid_sh >= obs_sharpe)) + 1) / (b_draws + 1))
        pct_sh = float(np.mean(valid_sh < obs_sharpe) * 100.0)
        p95_sh = float(np.quantile(valid_sh, 0.95, method="linear"))
        mean_sh = float(np.mean(valid_sh))
        sd_sh = float(np.std(valid_sh, ddof=1))
        z_sh = float((obs_sharpe - mean_sh) / sd_sh) if sd_sh > 0 else None
        p_z_sh = float(norm_sf(z_sh)) if z_sh is not None else None
    else:
        emp_p_sh = pct_sh = p95_sh = mean_sh = sd_sh = z_sh = p_z_sh = None

    bonf: dict[str, dict[str, Any]] = {}
    for label, n_denom in denoms.items():
        dsr_info = deflated_sharpe_ratio(obs_daily_rets, n_denom)
        bonf[label] = {
            "n_denom": int(n_denom),
            "alpha_bonf": 0.05 / n_denom,
            "emp_p_net_bonf": min(1.0, emp_p_net * n_denom),
            "emp_p_sharpe_bonf": min(1.0, emp_p_sh * n_denom) if emp_p_sh is not None else None,
            "shift_z_p_sharpe_bonf": min(1.0, p_z_sh * n_denom) if p_z_sh is not None else None,
            "shift_z_p_net_bonf": min(1.0, p_z_net * n_denom) if p_z_net is not None else None,
            "dsr": dsr_info["dsr"],
            "dsr_p": dsr_info["dsr_p"],
            "sr0_ann": dsr_info["sr0_ann"],
            "pass_bonf_shift_z_sharpe": bool(p_z_sh is not None and p_z_sh * n_denom < 0.05),
            "pass_dsr_95": bool(dsr_info["dsr"] is not None and dsr_info["dsr"] >= 0.95),
        }

    summary = {
        "n_draws": int(b_draws),
        "seed": int(seed),
        "t_active": int(t_active),
        "sampling_mode": sampling_mode,
        "n_nav_fail": int(n_fail),
        "emp_p_resolution_floor": 1.0 / (b_draws + 1),
        "obs_net": float(obs_net),
        "null_net_mean": mean_net,
        "null_net_median": float(np.median(null_nets)),
        "null_net_p95": p95_net,
        "pct_net": pct_net,
        "emp_p_net": emp_p_net,
        "pass_p95_net": bool(obs_net > p95_net),
        "z_net": z_net,
        "shift_z_p_net": p_z_net,
        "obs_sharpe": float(obs_sharpe) if obs_sharpe is not None else None,
        "null_sharpe_mean": mean_sh,
        "null_sharpe_median": float(np.median(valid_sh)) if len(valid_sh) else None,
        "null_sharpe_p95": p95_sh,
        "pct_sharpe": pct_sh,
        "emp_p_sharpe": emp_p_sh,
        "pass_p95_sharpe": bool(obs_sharpe is not None and p95_sh is not None and obs_sharpe > p95_sh),
        "z_sharpe": z_sh,
        "shift_z_p_sharpe": p_z_sh,
        "multi_testing": bonf,
    }
    return summary, null_nets, null_sharpes


# ---------------------------------------------------------------------------
# Survivorship sensitivity: panel subsetting & symbol contribution breakdown
# ---------------------------------------------------------------------------
def rank_symbols_by_qvol(panel: CryptoPanel, metric: str = "mean") -> list[tuple[str, float]]:
    """Return [(symbol, daily_qvol)] sorted ascending (lowest volume first)."""
    vals = []
    for i, sym in enumerate(panel.symbols):
        col = panel.qvol_eff[:, i]
        v = float(np.mean(col)) if metric == "mean" else float(np.median(col))
        vals.append((sym, v))
    vals.sort(key=lambda x: (x[1], x[0]))
    return vals


def subset_panel(panel: CryptoPanel, drop_symbols: set[str]) -> CryptoPanel:
    """Create a genuine reduced CryptoPanel excluding drop_symbols before signals/fills."""
    keep_idx = [i for i, s in enumerate(panel.symbols) if s not in drop_symbols]
    if not keep_idx:
        raise ValueError("cannot drop all symbols from panel")
    keep_syms = tuple(panel.symbols[i] for i in keep_idx)
    idx_arr = np.asarray(keep_idx, dtype=int)
    return CryptoPanel(
        universe=panel.universe,
        symbols=keep_syms,
        index_ms=panel.index_ms,
        dates=panel.dates,
        opens=panel.opens[:, idx_arr],
        highs=panel.highs[:, idx_arr],
        lows=panel.lows[:, idx_arr],
        closes=panel.closes[:, idx_arr],
        volume=panel.volume[:, idx_arr],
        qvol_eff=panel.qvol_eff[:, idx_arr],
        settlements=panel.settlements[:, :, idx_arr],
        funding=panel.funding[:, idx_arr],
        btc_2022=panel.btc_2022,
        btc_2018=panel.btc_2018,
    )


def eval_single_cell(
    plugin: CoinPlugin,
    panel: CryptoPanel,
    axis_a: Any,
    axis_b: Any,
    drop_symbols: set[str] | None = None,
) -> tuple[dict[str, dict], dict[str, pd.Series | None], lane_s.PathResult | lane_p.PathResult]:
    """Evaluate one (plugin, axis_a, axis_b) across all 3 scenarios, optionally dropping symbols.

    Returns (scenarios_dict, nav_series_by_scenario, base_path).
    """
    drop = set(drop_symbols or ())
    if plugin.mode == "weights":
        sub = subset_panel(panel, drop) if drop else panel
        btc_idx = sub.symbols.index(H.BTC_SYMBOL) if H.BTC_SYMBOL in sub.symbols else -1
        sf = H.SignalFrame(
            universe=sub.universe,
            symbols=sub.symbols,
            dates=sub.dates[:-1],
            opens=sub.opens[:-1],
            highs=sub.highs,
            lows=sub.lows,
            closes=sub.closes[:-1],
            volume=sub.volume,
            qvol_eff=sub.qvol_eff,
            funding=sub.funding,
            btc_idx=btc_idx,
        )
        step = int(plugin.step(axis_a, axis_b))
        days = np.arange(plugin.warmup, sub.n_complete, step, dtype=int)
        targets = plugin.fn(sf, days, axis_a, axis_b)
        scenarios, navs, base_path = {}, {}, None
        for name, (fee, lag) in SCENARIOS.items():
            path, ann_turn, active_frac = H.simulate_weights(
                sub, days, targets, fee, lag, long_only=plugin.long_only
            )
            sc = lane_s.score(path, sub.dates, sub.symbols, sub.btc_2022, sub.btc_2018)
            ns = H.nav_series(path, sub.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            sc["annualized_turnover"] = ann_turn
            sc["active_days_frac"] = active_frac
            scenarios[name] = sc
            navs[name] = ns
            if name == "base":
                base_path = path
        return scenarios, navs, base_path

    if plugin.mode == "um_long":
        sf = panel.signal_frame().copy()
        for s in drop:
            if s in panel.symbols:
                sf.qvol_eff[:, panel.symbols.index(s)] = np.nan
        sig = plugin.fn(sf, axis_a, axis_b)
        scenarios, navs, base_path = {}, {}, None
        for name, (fee, lag) in SCENARIOS.items():
            path = lane_s.simulate_newi06(panel.opens, panel.closes, *sig, panel.settlements, fee, lag)
            sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            scenarios[name] = sc
            navs[name] = ns
            if name == "base":
                base_path = path
        return scenarios, navs, base_path

    if plugin.mode == "um_paired":
        sf = panel.signal_frame().copy()
        for s in drop:
            if s == H.BTC_SYMBOL:
                raise ValueError("cannot drop BTC from BTC-beta-neutral paired strategy NEWI-37")
            if s in panel.symbols:
                ci = panel.symbols.index(s)
                sf.highs[:, ci] = np.nan
                sf.lows[:, ci] = np.nan
                sf.closes[:, ci] = np.nan
        sig = plugin.fn(sf, axis_a, axis_b)
        scenarios, navs, base_path = {}, {}, None
        for name, (fee, lag) in SCENARIOS.items():
            path = lane_p.simulate_newi37(panel.opens, panel.closes, *sig, panel.settlements, fee, lag)
            sc = lane_p.score(path, panel.dates, H.ALT_SYMBOLS, panel.btc_2022)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            scenarios[name] = sc
            navs[name] = ns
            if name == "base":
                base_path = path
        return scenarios, navs, base_path

    raise ValueError(f"unsupported mode: {plugin.mode}")


def symbol_contribution_breakdown(
    path: lane_s.PathResult | lane_p.PathResult, symbols: tuple[str, ...]
) -> dict[str, Any]:
    """Exact additive closed-episode PnL decomposition by symbol."""
    by_sym: dict[str, list[float]] = {s: [] for s in symbols}
    for pnl, _margin, idx in path.trades:
        by_sym[symbols[int(idx)]].append(float(pnl))
    total_pnl = float(sum(p for p, _, _ in path.trades))
    rows = []
    pos_sum = 0.0
    for s in symbols:
        pnls = np.asarray(by_sym[s], dtype=float)
        s_pnl = float(pnls.sum()) if len(pnls) else 0.0
        if s_pnl > 0:
            pos_sum += s_pnl
        wins = float(pnls[pnls > 0].sum()) if len(pnls) else 0.0
        losses = float(-pnls[pnls < 0].sum()) if len(pnls) else 0.0
        pf = float(wins / losses) if losses > 0 else (None if wins == 0 else float("inf"))
        wr = float(np.mean(pnls > 0)) if len(pnls) else None
        rows.append({
            "symbol": s,
            "trades": int(len(pnls)),
            "pnl": s_pnl,
            "share_of_net": float(s_pnl / total_pnl) if abs(total_pnl) > 1e-12 else None,
            "win_rate": wr,
            "pf": None if (pf is None or not np.isfinite(pf)) else pf,
        })
    rows.sort(key=lambda r: (-r["pnl"], r["symbol"]))
    for r in rows:
        r["share_of_pos_sym_pnl"] = float(max(0.0, r["pnl"]) / pos_sum) if pos_sum > 0 else None
    pos_shares = [r["share_of_pos_sym_pnl"] for r in rows if (r["share_of_pos_sym_pnl"] or 0.0) > 0]
    hhi = float(sum(x * x for x in pos_shares)) if pos_shares else None
    top1_sym = rows[0]["symbol"] if rows else None
    top1_share = rows[0]["share_of_net"] if rows else None
    top3_share = (
        float(sum(r["pnl"] for r in rows[:3]) / total_pnl) if abs(total_pnl) > 1e-12 else None
    )
    n_pos_syms = int(sum(1 for r in rows if r["pnl"] > 0))
    return {
        "total_episode_pnl": total_pnl,
        "nav_net_return": float(path.nav[-1] - 1.0) if (not path.failed and path.nav) else None,
        "n_symbols": len(symbols),
        "n_positive_symbols": n_pos_syms,
        "top1_symbol": top1_sym,
        "top1_share_of_net": top1_share,
        "top3_share_of_net": top3_share,
        "pos_pnl_hhi": hhi,
        "by_symbol": rows,
    }


# ---------------------------------------------------------------------------
# Top-year dependency & plateau enrichment
# ---------------------------------------------------------------------------
def year_dependency_metrics(nav: pd.Series | None, annual_returns: dict[str, float] | None) -> dict[str, Any]:
    """Compute top-year concentration, log-return share, and ex-best-year return/Sharpe."""
    if nav is None or not annual_returns:
        return {}
    net_total = float(nav.iloc[-1] - 1.0)
    pos_years = {y: r for y, r in annual_returns.items() if r > 0}
    best_year = max(annual_returns, key=lambda y: annual_returns[y])
    best_ret = float(annual_returns[best_year])
    worst_year = min(annual_returns, key=lambda y: annual_returns[y])
    worst_ret = float(annual_returns[worst_year])
    net_ex_best = float((1.0 + net_total) / (1.0 + best_ret) - 1.0) if (1.0 + best_ret) > 0 else None

    # Log-return positive share (scale-invariant compounding contribution)
    log_pos = {y: math.log(1.0 + r) for y, r in pos_years.items()}
    log_pos_sum = sum(log_pos.values())
    top_year_log_share = float(log_pos[best_year] / log_pos_sum) if (best_year in log_pos and log_pos_sum > 0) else 0.0

    # Daily Sharpe excluding the best calendar year
    dr = H.daily_returns(nav).dropna()
    dr_ex = dr[dr.index.year != int(best_year)]
    sd_ex = float(dr_ex.std(ddof=1)) if len(dr_ex) >= 30 else 0.0
    sh_ex_best = float(dr_ex.mean() / sd_ex * math.sqrt(365.0)) if (np.isfinite(sd_ex) and sd_ex > 0) else None
    n_pos_years = int(sum(1 for r in annual_returns.values() if r > 0))
    return {
        "n_years": len(annual_returns),
        "n_positive_years": n_pos_years,
        "best_year": best_year,
        "best_year_return": best_ret,
        "worst_year": worst_year,
        "worst_year_return": worst_ret,
        "top_year_log_share": top_year_log_share,
        "net_excl_best_year": net_ex_best,
        "sharpe_excl_best_year": sh_ex_best,
    }


# ---------------------------------------------------------------------------
# Strictly causal sleeve combination engine (EW & Inverse-Volatility)
# ---------------------------------------------------------------------------
def combine_sleeves_causal(
    sleeve_navs: dict[str, pd.Series],
    mode: str = "ew",
    vol_win: int = 60,
    rebal_step: int = 21,
    vol_floor: float = 0.005,
    start_date: str | None = None,
) -> tuple[pd.Series, pd.DataFrame, dict[str, Any]]:
    """Strictly causal portfolio combination of daily sleeve NAVs.

    - Aligns all sleeves on inner UTC complete-day dates (excluding final LAST_OPEN partial row
      only after extracting daily close-to-close returns, or aligning full NAV series cleanly).
    - mode == 'ew': fixed 1/K weights, rebalanced every rebal_step days (drift between rebalances).
    - mode == 'iv': trailing vol_win-day realized volatility strictly from returns < t (t-vol_win..t-1),
      floored at vol_floor; falls back to equal weight while any sleeve has < vol_win obs or zero vol.
      Rebalanced every rebal_step days (monthly ~21d).
    Note: sleeve NAVs already embed per-sleeve trading costs & 8h funding; portfolio weights
    sum to 1.0 (unlevered).
    """
    names = list(sleeve_navs.keys())
    if len(names) < 2:
        raise ValueError("need at least 2 sleeves to combine")
    df = pd.concat({k: v for k, v in sleeve_navs.items()}, axis=1, join="inner").dropna()
    # Drop final liquidation row (LAST_OPEN) for complete-day return stream, or keep consistent index
    if start_date is not None:
        df = df.loc[df.index >= pd.Timestamp(start_date, tz="UTC")]
    if len(df) < 100:
        raise ValueError(f"insufficient common dates: {len(df)}")

    rets = df.pct_change().iloc[1:]  # index = dates[1:]
    dates = df.index
    t_len = len(rets)
    k_cnt = len(names)
    ret_mat = rets.to_numpy(dtype=float)

    # Track daily portfolio NAV starting at 1.0 on dates[0]
    nav_vals = np.empty(len(dates), dtype=float)
    nav_vals[0] = 1.0
    w_hist = np.empty((t_len, k_cnt), dtype=float)
    cur_w = np.full(k_cnt, 1.0 / k_cnt, dtype=float)
    target_w = cur_w.copy()

    for t in range(t_len):
        # Strictly causal rebalance decision at start of day t using returns strictly < t (0..t-1)
        if t % rebal_step == 0:
            if mode == "ew":
                target_w = np.full(k_cnt, 1.0 / k_cnt, dtype=float)
            elif mode == "iv":
                if t >= vol_win:
                    window = ret_mat[t - vol_win : t]
                    sds = np.std(window, axis=0, ddof=1)
                    # Require non-trivial activity (>0 vol) across sleeves; otherwise fallback to EW
                    if np.all(np.isfinite(sds)) and np.all(sds > 1e-6):
                        eff_sd = np.maximum(sds, vol_floor)
                        inv_v = 1.0 / eff_sd
                        target_w = inv_v / inv_v.sum()
                    else:
                        target_w = np.full(k_cnt, 1.0 / k_cnt, dtype=float)
                else:
                    target_w = np.full(k_cnt, 1.0 / k_cnt, dtype=float)
            else:
                raise ValueError(f"unknown combo mode: {mode}")
            cur_w = target_w.copy()

        w_hist[t] = cur_w
        day_r = float(np.dot(cur_w, ret_mat[t]))
        nav_vals[t + 1] = nav_vals[t] * (1.0 + day_r)
        # Drift weights after day t return
        if 1.0 + day_r > 0:
            cur_w = cur_w * (1.0 + ret_mat[t]) / (1.0 + day_r)

    combo_nav = pd.Series(nav_vals, index=dates, dtype=float)
    weights_df = pd.DataFrame(w_hist, index=rets.index, columns=names)

    # Metrics on combo_nav
    combo_rets = combo_nav.pct_change().dropna()
    sd = float(combo_rets.std(ddof=1))
    sharpe = float(combo_rets.mean() / sd * math.sqrt(365.0)) if (np.isfinite(sd) and sd > 0) else None
    peaks = combo_nav.cummax()
    dd = 1.0 - combo_nav / peaks
    mdd = float(dd.max())
    net_ret = float(combo_nav.iloc[-1] - 1.0)
    calmar = float(net_ret / mdd) if mdd > 0 else None

    # Annual returns
    ann = combo_nav.groupby(combo_nav.index.year).last()
    prev = ann.shift(fill_value=1.0)
    ann_ret = {str(int(y)): float(v) for y, v in (ann / prev - 1.0).items()}

    # Mean weights & co-drawdown >= 10% across constituent sleeves
    sleeve_dds = pd.DataFrame({n: 1.0 - df[n] / df[n].cummax() for n in names})
    all_dd10_days = int((sleeve_dds.min(axis=1) >= 0.10).sum())
    any2_dd10_days = int(((sleeve_dds >= 0.10).sum(axis=1) >= 2).sum())

    stats = {
        "sleeves": names,
        "mode": mode,
        "start_date": str(dates[0].date()),
        "end_date": str(dates[-1].date()),
        "n_days": int(t_len),
        "net_return": net_ret,
        "mdd": mdd,
        "sharpe": sharpe,
        "calmar_net_over_mdd": calmar,
        "annual_returns": ann_ret,
        "mean_weights": {n: float(weights_df[n].mean()) for n in names},
        "all_sleeves_dd10_days": all_dd10_days,
        "any2_sleeves_dd10_days": any2_dd10_days,
    }
    return combo_nav, weights_df, stats


def export_nav_csv(nav: pd.Series, out_path: Path, cutoff_date: str = "2023-11-06") -> dict[str, Any]:
    """Save validated daily NAV series to CSV (date,nav,daily_ret) inside TRADING_DATA_DIR."""
    safe_path = H.require_within_trading_data(out_path)
    if nav is None or len(nav) == 0:
        raise ValueError(f"empty NAV series for {safe_path}")
    s = nav.copy()
    if not np.isfinite(s.to_numpy(dtype=float)).all() or (s.to_numpy(dtype=float) <= 0).any():
        raise ValueError(f"non-finite or non-positive NAV in {safe_path}")
    if s.index.has_duplicates:
        raise ValueError(f"duplicate timestamps in {safe_path}")
    max_dt = s.index.max().tz_localize(None) if s.index.tz is not None else s.index.max()
    if max_dt > pd.Timestamp(cutoff_date):
        raise ValueError(f"NAV exceeds TRAIN cutoff {cutoff_date}: {max_dt}")

    df = pd.DataFrame({
        "date": [d.strftime("%Y-%m-%d") for d in s.index],
        "nav": s.to_numpy(dtype=float),
        "daily_ret": s.pct_change().fillna(0.0).to_numpy(dtype=float),
    })
    safe_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = safe_path.with_suffix(".csv.tmp")
    df.to_csv(tmp, index=False, float_format="%.10f")
    tmp.replace(safe_path)
    return {
        "path": str(safe_path),
        "rows": int(len(df)),
        "start_date": df["date"].iloc[0],
        "end_date": df["date"].iloc[-1],
        "final_nav": float(df["nav"].iloc[-1]),
    }
