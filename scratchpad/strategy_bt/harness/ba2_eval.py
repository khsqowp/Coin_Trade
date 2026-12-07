"""BA2 execution engine, paired survivorship comparator, and batch post-processing stats.

Imports frozen harness engines (hx_coin, hx_us, lane_t_us_etf) read-only; never modifies them.
Provides:
  - Coin simulator with 8h funding, dynamic tradability, and forced delisting liquidation
  - US ETF simulator delegating to frozen lane_t_us_etf.simulate
  - Paired survivor_only vs with_delisted comparison & SURVIVORSHIP_FLAG detection
  - Circular-shift null (vectorized), Bonferroni, Holm, and Deflated Sharpe Ratio (DSR)
  - Time OOS split (first/second half), symbol random half-split, and static benchmark comparison
"""
from __future__ import annotations

import math
from pathlib import Path
import sys
from typing import Any, Sequence

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hx_us  # read-only import
import lane_t_us_etf as L_US  # frozen runner; read-only import

from ba2_loaders import CoinUniversePanel, INTERFACE_VERSION, UsEtfUniversePanel
from ba2_registry import BatchPluginSpec, CellSpec, get_plugin, make_cell_spec

COIN_BASE_FEE = 0.0006   # 6bp per side (4bp fee + 2bp slippage, subtractive)
US_BASE_FEE = 0.0010     # 10bp per side (20bp round-trip, subtractive)
EULER_GAMMA = 0.5772156649015329

DEFAULT_SURVIVORSHIP_THRESHOLDS = {
    "net_return_gap": 0.05,       # 5%p absolute cumulative net return gap
    "sharpe_gap": 0.15,           # 0.15 annualized Sharpe gap
    "mdd_gap": 0.05,              # 5%p max drawdown gap
    "forced_exit_drop": 0.02,     # 2%p drop when forced delisting exits occur
}


# ---------------------------------------------------------------------------
# Normal distribution & multiple-testing statistics (zero external deps beyond stdlib/numpy)
# ---------------------------------------------------------------------------
def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(float(x) / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """Acklam rational approximation to standard normal inverse CDF (rel err < 1.15e-9)."""
    p = min(max(float(p), 1e-15), 1.0 - 1e-15)
    a = (-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00)
    b = (-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
         3.754408661907416e00)
    plow, phigh = 0.02425, 1.0 - 0.02425
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1.0)
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1.0)
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1.0)


def bonferroni_adjust(p_values: Sequence[float], n_total: int) -> list[float]:
    if n_total < 1:
        raise ValueError("n_total must be >= 1")
    return [float(min(1.0, max(0.0, float(p)) * n_total)) for p in p_values]


def holm_adjust(p_values: Sequence[float], n_total: int) -> list[float]:
    """Step-down Holm adjustment using total denominator N_total (consistent with H4/N1)."""
    m = len(p_values)
    if m == 0:
        return []
    if n_total < m:
        raise ValueError(f"n_total ({n_total}) must be >= len(p_values) ({m})")
    order = sorted(range(m), key=lambda i: (float(p_values[i]), i))
    adj = [1.0] * m
    running_max = 0.0
    for rank, idx in enumerate(order):
        mult = max(1, n_total - rank)
        val = min(1.0, max(0.0, float(p_values[idx])) * mult)
        running_max = max(running_max, val)
        adj[idx] = float(running_max)
    return adj


def deflated_sharpe_ratio(
    sharpe_ann: float,
    n_obs: int,
    skew: float,
    ex_kurt: float,
    n_trials: int,
    ann_factor: float = 365.0,
) -> dict[str, float]:
    """Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio (DSR)."""
    if n_obs < 3 or n_trials < 1 or not np.isfinite(sharpe_ann):
        return {"dsr": 0.0, "sr0_ann": 0.0, "z_dsr": 0.0}
    sr_bar = float(sharpe_ann) / math.sqrt(ann_factor)
    if n_trials <= 1:
        sr0_bar = 0.0
    else:
        z1 = _norm_ppf(1.0 - 1.0 / n_trials)
        z2 = _norm_ppf(1.0 - 1.0 / (n_trials * math.e))
        # Expected maximum daily SR under H0 with unit-variance trial dispersion scaled by 1/sqrt(T-1)
        sr0_bar = ((1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2) / math.sqrt(max(1.0, float(n_obs - 1)))
    denom_inner = 1.0 - float(skew) * sr_bar + ((float(ex_kurt) + 2.0) / 4.0) * (sr_bar ** 2)
    denom = math.sqrt(max(1e-12, denom_inner) / max(1.0, float(n_obs - 1)))
    z_val = (sr_bar - sr0_bar) / denom
    return {
        "dsr": float(_norm_cdf(z_val)),
        "sr0_ann": float(sr0_bar * math.sqrt(ann_factor)),
        "z_dsr": float(z_val),
    }


def _return_moments(rets: np.ndarray, ann_factor: float) -> dict[str, float]:
    r = np.asarray(rets, dtype=float)
    r = r[np.isfinite(r)]
    n = len(r)
    if n < 3:
        return {"sharpe": 0.0, "skew": 0.0, "ex_kurt": 0.0, "n_obs": n}
    mu = float(r.mean())
    sd = float(r.std(ddof=1))
    if sd <= 1e-12:
        return {"sharpe": 0.0, "skew": 0.0, "ex_kurt": 0.0, "n_obs": n}
    z = (r - mu) / sd
    skew = float((z ** 3).mean())
    ex_kurt = float((z ** 4).mean() - 3.0)
    return {
        "sharpe": float(math.sqrt(ann_factor) * mu / sd),
        "skew": skew,
        "ex_kurt": ex_kurt,
        "n_obs": n,
    }


def _nav_metrics(nav: np.ndarray, dates: pd.DatetimeIndex, ann_factor: float) -> dict[str, Any]:
    nav = np.asarray(nav, dtype=float)
    if len(nav) < 2 or not np.isfinite(nav).all() or (nav <= 0).any():
        return {
            "net_return": -1.0, "cagr": -1.0, "sharpe": 0.0, "mdd": 1.0,
            "calmar": 0.0, "max_year_log_share": 1.0, "skew": 0.0, "ex_kurt": 0.0,
            "n_obs": len(nav), "yearly": {},
        }
    rets = np.diff(nav) / nav[:-1]
    net_ret = float(nav[-1] / nav[0] - 1.0)
    years = max(len(rets) / ann_factor, 1e-6)
    cagr = float((nav[-1] / nav[0]) ** (1.0 / years) - 1.0) if nav[-1] > 0 else -1.0
    peaks = np.maximum.accumulate(nav)
    mdd = float(np.max(1.0 - nav / np.maximum(peaks, 1e-12)))
    calmar = float(cagr / mdd) if mdd > 1e-9 else 0.0
    mom = _return_moments(rets, ann_factor)

    # Yearly breakdown & positive log-return concentration
    s = pd.Series(nav, index=dates[: len(nav)])
    yearly: dict[int, float] = {}
    pos_logs: dict[int, float] = {}
    prev_val = float(nav[0])
    for yr, grp in s.groupby(s.index.year):
        end_val = float(grp.iloc[-1])
        yr_ret = end_val / prev_val - 1.0 if prev_val > 0 else 0.0
        yearly[int(yr)] = float(yr_ret)
        if yr_ret > 0:
            pos_logs[int(yr)] = float(math.log1p(yr_ret))
        prev_val = end_val
    tot_pos_log = sum(pos_logs.values())
    max_yr_share = float(max(pos_logs.values()) / tot_pos_log) if tot_pos_log > 1e-12 else 0.0

    return {
        "net_return": net_ret,
        "cagr": cagr,
        "sharpe": mom["sharpe"],
        "mdd": mdd,
        "calmar": calmar,
        "max_year_log_share": max_yr_share,
        "skew": mom["skew"],
        "ex_kurt": mom["ex_kurt"],
        "n_obs": mom["n_obs"],
        "yearly": yearly,
    }


def _rebalance_fixed_point(cur_w: np.ndarray, target_w: np.ndarray, good: np.ndarray, fee: float) -> np.ndarray:
    """Solve desired weight vector under subtractive fees while keeping ~good locked."""
    desired_w = cur_w.copy()
    locked = float(np.abs(cur_w[~good]).sum())
    rem = 1.0
    for _ in range(16):
        desired_w[good] = max(0.0, rem - locked) * target_w[good]
        fee_drag = fee * float(np.abs(desired_w - cur_w).sum())
        upd = 1.0 - fee_drag
        if abs(upd - rem) <= 1e-12:
            rem = upd
            break
        rem = upd
    desired_w[good] = max(0.0, rem - locked) * target_w[good]
    return desired_w


# ---------------------------------------------------------------------------
# Coin Simulator (dynamic listing/delisting + 8h funding + subtractive fees)
# ---------------------------------------------------------------------------
def simulate_coin_weights(
    panel: CoinUniversePanel,
    days: np.ndarray,
    targets: np.ndarray,
    *,
    fee: float = COIN_BASE_FEE,
    lag: int = 1,
    haircut: float = 0.0,
    allow_zero_lag: bool = False,
) -> dict[str, Any]:
    """Simulate target weight schedule on a CoinUniversePanel."""
    if lag < 1 and not allow_zero_lag:
        raise ValueError(f"lag must be >= 1 (next-open fill enforced); got lag={lag}")
    if fee < 0.0 or haircut < 0.0 or haircut >= 1.0:
        raise ValueError(f"Invalid fee={fee} or haircut={haircut}")

    targets = np.asarray(targets, dtype=float)
    n_days_tot = len(panel.opens)
    final = n_days_tot - 1
    n_syms = panel.n_symbols
    if targets.shape != (len(days), n_syms) or not np.isfinite(targets).all():
        raise ValueError("Invalid target weights shape or non-finite values")
    if (np.abs(targets).sum(axis=1) > 1.0 + 1e-9).any():
        raise ValueError("Gross weight sum(|w|) must be <= 1.0")

    orders = {int(d) + int(lag): targets[k] for k, d in enumerate(days) if 0 <= int(d) + int(lag) < final}
    delist_map: dict[int, list[int]] = {}
    for col, dd in enumerate(panel.delist_day):
        if dd is not None and 0 <= dd < final:
            delist_map.setdefault(int(dd), []).append(col)

    opens = panel.opens
    m_opens = np.nan_to_num(panel.mark_opens, nan=0.0)
    m_closes = np.nan_to_num(panel.mark_closes, nan=0.0)
    tradable = panel.tradable
    settlements = panel.settlements

    cash = 1.0
    qty = np.zeros(n_syms, dtype=float)
    nav = np.zeros(n_days_tot, dtype=float)
    turnover = 0.0
    active_days = 0
    forced_delist_exits = 0
    failed = False

    ep_active = [False] * n_syms
    ep_cf = [0.0] * n_syms
    ep_fund = [0.0] * n_syms
    ep_peak = [0.0] * n_syms
    trades: list[tuple[float, float, int]] = []

    def _close_ep(i: int, old_q: float, px: float, extra_fee_px: float) -> None:
        ep_cf[i] += old_q * px - abs(old_q) * extra_fee_px * fee
        pnl = ep_cf[i] - ep_fund[i]
        trades.append((float(pnl), float(max(ep_peak[i], 1e-12)), i))
        ep_active[i] = False
        ep_cf[i] = 0.0
        ep_fund[i] = 0.0
        ep_peak[i] = 0.0

    for day in range(final + 1):
        # 00:00 UTC funding settlement
        if np.any(qty != 0.0):
            pay0 = qty * settlements[day, 0]
            cash -= float(pay0.sum())
            for i in range(n_syms):
                if ep_active[i]:
                    ep_fund[i] += float(pay0[i])

        op = np.where(tradable[day] & np.isfinite(opens[day]) & (opens[day] > 0.0), opens[day], m_opens[day])
        if day == final:
            liq_notional = float(np.abs(qty * op).sum())
            nav_pre = cash + float(np.dot(qty, op))
            if nav_pre > 0.0:
                turnover += liq_notional / nav_pre
            nav_final = nav_pre - liq_notional * fee
            for i in range(n_syms):
                if ep_active[i]:
                    _close_ep(i, float(qty[i]), float(op[i]), float(op[i]))
            nav[day] = nav_final
            if nav_final <= 0.0 or not np.isfinite(nav_final):
                failed = True
            break

        nav_open = cash + float(np.dot(qty, op))
        if nav_open <= 0.0 or not np.isfinite(nav_open):
            failed = True
            nav[day:] = 0.0
            break

        if day in orders:
            good = tradable[day] & np.isfinite(opens[day]) & (opens[day] > 0.0)
            cur_notional = qty * op
            cur_w = cur_notional / nav_open
            target_w = np.where(good, orders[day], 0.0)
            desired_w = _rebalance_fixed_point(cur_w, target_w, good, fee)
            desired_notional = desired_w * nav_open
            delta = desired_notional - cur_notional
            traded = float(np.abs(delta).sum())
            turnover += traded / nav_open
            new_qty = qty.copy()
            new_qty[good] = desired_notional[good] / op[good]

            for i in np.flatnonzero(good):
                oq, nq, px = float(qty[i]), float(new_qty[i]), float(op[i])
                if not ep_active[i]:
                    if abs(nq) > 1e-12:
                        ep_active[i] = True
                        ep_cf[i] = -nq * px - abs(nq) * px * fee
                        ep_fund[i] = 0.0
                        ep_peak[i] = abs(nq) * px
                else:
                    if abs(nq) <= 1e-12:
                        _close_ep(i, oq, px, px)
                    elif oq * nq < 0.0:
                        _close_ep(i, oq, px, px)
                        ep_active[i] = True
                        ep_cf[i] = -nq * px - abs(nq) * px * fee
                        ep_fund[i] = 0.0
                        ep_peak[i] = abs(nq) * px
                    elif abs(nq - oq) > 1e-12:
                        ep_cf[i] += (oq - nq) * px - abs(nq - oq) * px * fee
                        ep_peak[i] = max(ep_peak[i], abs(nq) * px)

            cash -= float(delta.sum()) + traded * fee
            qty = new_qty

        # 08:00 & 16:00 UTC funding settlements
        if np.any(qty != 0.0):
            active_days += 1
            pay_intra = qty * (settlements[day, 1] + settlements[day, 2])
            cash -= float(pay_intra.sum())
            for i in range(n_syms):
                if ep_active[i]:
                    ep_fund[i] += float(pay_intra[i])

        # Forced liquidation on delisting day close
        if day in delist_map:
            for col in delist_map[day]:
                if abs(qty[col]) > 1e-12:
                    raw_px = float(m_closes[day, col])
                    eff_px = raw_px * (1.0 - haircut * float(np.sign(qty[col])))
                    notional = abs(qty[col]) * eff_px
                    cash += float(qty[col]) * eff_px - notional * fee
                    if ep_active[col]:
                        _close_ep(col, float(qty[col]), eff_px, eff_px)
                    qty[col] = 0.0
                    forced_delist_exits += 1

        nav_close = cash + float(np.dot(qty, m_closes[day]))
        nav[day] = nav_close
        if nav_close <= 0.0 or not np.isfinite(nav_close):
            failed = True
            nav[day:] = 0.0
            break

    base_metrics = _nav_metrics(nav, panel.dates, ann_factor=365.0)
    wins = sum(p for p, _, _ in trades if p > 0)
    losses = sum(-p for p, _, _ in trades if p < 0)
    pf = float(wins / losses) if losses > 1e-12 else (99.0 if wins > 0 else 0.0)
    ev_bp = float(10_000.0 * np.mean([p / m for p, m, _ in trades])) if trades else 0.0

    # 2022 BTC relative return
    btc_cl = panel.mark_closes[:, panel.btc_idx]
    btc_m = _nav_metrics(btc_cl / max(float(btc_cl[0]), 1e-12), panel.dates, ann_factor=365.0)
    bear_2022_rel = (
        float(base_metrics["yearly"][2022] - btc_m["yearly"][2022])
        if 2022 in base_metrics["yearly"] and 2022 in btc_m["yearly"]
        else None
    )

    years = max(final / 365.0, 1e-6)
    return {
        "failed": failed,
        "nav": nav,
        "metrics": {
            "net_return": base_metrics["net_return"],
            "cagr": base_metrics["cagr"],
            "sharpe": base_metrics["sharpe"],
            "mdd": base_metrics["mdd"],
            "calmar": base_metrics["calmar"],
            "trades": len(trades),
            "profit_factor": pf,
            "ev_bp": ev_bp,
            "annual_turnover": float(turnover / years),
            "active_frac": float(active_days / max(final, 1)),
            "forced_delist_exits": int(forced_delist_exits),
            "max_year_log_share": base_metrics["max_year_log_share"],
            "bear_2018_rel": None,
            "bear_2022_rel": bear_2022_rel,
            "skew": base_metrics["skew"],
            "ex_kurt": base_metrics["ex_kurt"],
            "n_obs": base_metrics["n_obs"],
        },
    }


def simulate_coin_static_ew(
    panel: CoinUniversePanel,
    warmup: int,
    *,
    fee: float = COIN_BASE_FEE,
    lag: int = 1,
    haircut: float = 0.0,
) -> dict[str, Any]:
    """Static benchmark: equal-weight all PIT-eligible coins, rebalanced every 7 days."""
    days = np.arange(warmup, panel.n_complete, 7, dtype=int)
    w = np.zeros((len(days), panel.n_symbols), dtype=float)
    for k, d in enumerate(days):
        elig = panel.eligible[d]
        cnt = int(elig.sum())
        if cnt > 0:
            w[k, elig] = 1.0 / cnt
    return simulate_coin_weights(panel, days, w, fee=fee, lag=lag, haircut=haircut)


# ---------------------------------------------------------------------------
# US ETF Simulator (delegates to frozen lane_t_us_etf.simulate for lag >= 1)
# ---------------------------------------------------------------------------
def simulate_us_weights(
    panel: UsEtfUniversePanel,
    days: np.ndarray,
    targets: np.ndarray,
    *,
    fee: float = US_BASE_FEE,
    lag: int = 1,
    allow_zero_lag: bool = False,
) -> dict[str, Any]:
    """Simulate US ETF target weight schedule (reuses frozen lane_t_us_etf.simulate)."""
    if lag < 1 and not allow_zero_lag:
        raise ValueError(f"lag must be >= 1 (next-open fill enforced); got lag={lag}")
    if fee < 0.0:
        raise ValueError(f"Invalid fee={fee}")
    targets = np.asarray(targets, dtype=float)
    n_sessions, n_syms = panel.adj_closes.shape
    if targets.shape != (len(days), n_syms) or not np.isfinite(targets).all():
        raise ValueError("Invalid US target weights shape or non-finite values")

    o = panel.adj_opens.to_numpy(dtype=float)
    c = panel.adj_closes.to_numpy(dtype=float)
    if lag >= 1 and (targets >= -1e-12).all() and np.allclose(targets.sum(axis=1), 1.0, atol=1e-6):
        nav, _first, reallocs, ann_turn = L_US.simulate(o, c, days, targets, fee, lag)
        nav = np.asarray(nav, dtype=float)
        n_fills = int(reallocs) + 1
    else:
        # Fallback path ONLY used for mutation tests (lag=0 or sign-flipped weights)
        orders = {int(d) + int(lag): targets[k] for k, d in enumerate(days) if 0 <= int(d) + int(lag) < n_sessions - 1}
        cash = 1.0
        qty = np.zeros(n_syms, dtype=float)
        nav = np.ones(n_sessions, dtype=float)
        turn = 0.0
        n_fills = 0
        for day in range(n_sessions):
            nav_open = cash + float(np.dot(qty, o[day]))
            if nav_open <= 0.0 or not np.isfinite(nav_open):
                nav[day:] = 0.0
                break
            if day == n_sessions - 1:
                liq = float(np.abs(qty * o[day]).sum())
                nav[day] = nav_open - liq * fee
                break
            if day in orders:
                tw = orders[day]
                cur = qty * o[day]
                des = nav_open * tw
                traded = float(np.abs(des - cur).sum())
                cost = traded * fee
                des = (nav_open - cost) * tw
                traded = float(np.abs(des - cur).sum())
                cash = nav_open - float(des.sum()) - traded * fee
                qty = des / o[day]
                turn += traded / nav_open
                n_fills += 1
            nav[day] = cash + float(np.dot(qty, c[day]))
        ann_turn = float(turn / max((n_sessions - 1) / 252.0, 1e-6))

    base_metrics = _nav_metrics(nav, panel.dates, ann_factor=252.0)
    spy = panel.adj_closes["SPY"].to_numpy(dtype=float)
    spy_m = _nav_metrics(spy / spy[0], panel.dates, ann_factor=252.0)
    bear_2018_rel = (
        float(base_metrics["yearly"][2018] - spy_m["yearly"][2018])
        if 2018 in base_metrics["yearly"] and 2018 in spy_m["yearly"]
        else None
    )
    return {
        "failed": bool(not np.isfinite(nav).all() or (nav <= 0).any()),
        "nav": nav,
        "metrics": {
            "net_return": base_metrics["net_return"],
            "cagr": base_metrics["cagr"],
            "sharpe": base_metrics["sharpe"],
            "mdd": base_metrics["mdd"],
            "calmar": base_metrics["calmar"],
            "trades": n_fills,
            "profit_factor": None,
            "ev_bp": None,
            "annual_turnover": float(ann_turn),
            "active_frac": 1.0,
            "forced_delist_exits": 0,
            "max_year_log_share": base_metrics["max_year_log_share"],
            "bear_2018_rel": bear_2018_rel,
            "bear_2022_rel": None,
            "skew": base_metrics["skew"],
            "ex_kurt": base_metrics["ex_kurt"],
            "n_obs": base_metrics["n_obs"],
        },
    }


def simulate_us_60_40(panel: UsEtfUniversePanel, warmup: int, *, fee: float = US_BASE_FEE, lag: int = 1) -> dict[str, Any]:
    """Static US benchmark: 60% SPY / 40% IEF rebalanced every 21 sessions."""
    days = np.arange(warmup, panel.n_complete - 2, 21, dtype=int)
    w = np.zeros((len(days), panel.n_symbols), dtype=float)
    w[:, panel.symbols.index("SPY")] = 0.6
    w[:, panel.symbols.index("IEF")] = 0.4
    return simulate_us_weights(panel, days, w, fee=fee, lag=lag)


# ---------------------------------------------------------------------------
# Vectorized Circular-Shift Null Tests (1,000 shifts ready for batch & smoke)
# ---------------------------------------------------------------------------
def circular_shift_null_coin(
    panel: CoinUniversePanel,
    days: np.ndarray,
    targets: np.ndarray,
    *,
    fee: float = COIN_BASE_FEE,
    lag: int = 1,
    n_shifts: int = 1000,
    seed: int = 20261207,
    haircut: float = 0.0,
) -> dict[str, Any]:
    """Vectorized circular-shift null test preserving exposure/rebalance cadence."""
    obs = simulate_coin_weights(panel, days, targets, fee=fee, lag=lag, haircut=haircut)
    obs_net = float(obs["metrics"]["net_return"])
    obs_sh = float(obs["metrics"]["sharpe"])

    n_steps = len(days)
    if n_steps < 3 or n_shifts < 1:
        return {
            "n_shifts": 0, "emp_p_net": 1.0, "emp_p_sharpe": 1.0,
            "null_sharpe_mean": 0.0, "null_sharpe_p95": 0.0, "z_sharpe": 0.0,
        }

    rng = np.random.default_rng(seed)
    shifts = rng.integers(1, n_steps, size=n_shifts)
    n_days_tot = len(panel.opens)
    final = n_days_tot - 1
    n_syms = panel.n_symbols

    # Build shifted target cube: (n_steps, n_shifts, n_syms)
    idx_grid = (np.arange(n_steps)[:, None] - shifts[None, :]) % n_steps
    w_batch = targets[idx_grid]  # (n_steps, n_shifts, n_syms)

    # Mask shifted targets by actual PIT eligibility on each target day, re-normalizing if > 1
    elig_days = panel.eligible[days]  # (n_steps, n_syms)
    w_batch = np.where(elig_days[:, None, :], w_batch, 0.0)
    gross = np.abs(w_batch).sum(axis=2, keepdims=True)
    w_batch = np.where(gross > 1.0, w_batch / np.maximum(gross, 1e-12), w_batch)

    ii = {int(d) + int(lag): k for k, d in enumerate(days) if 0 <= int(d) + int(lag) < final}
    delist_map: dict[int, list[int]] = {}
    for col, dd in enumerate(panel.delist_day):
        if dd is not None and 0 <= dd < final:
            delist_map.setdefault(int(dd), []).append(col)

    opens = panel.opens
    m_opens = np.nan_to_num(panel.mark_opens, nan=0.0)
    m_closes = np.nan_to_num(panel.mark_closes, nan=0.0)
    tradable = panel.tradable
    settlements = panel.settlements

    cash = np.ones(n_shifts, dtype=float)
    qty = np.zeros((n_shifts, n_syms), dtype=float)
    nav = np.empty((n_days_tot, n_shifts), dtype=float)
    failed = np.zeros(n_shifts, dtype=bool)

    for day in range(final + 1):
        cash -= (qty * settlements[day, 0]).sum(axis=1)
        op = np.where(tradable[day] & np.isfinite(opens[day]) & (opens[day] > 0.0), opens[day], m_opens[day])
        if day == final:
            notional = qty * op
            nav[day] = cash + (notional - fee * np.abs(notional)).sum(axis=1)
            nav[day, failed] = 0.0
            break
        if day in ii:
            good = tradable[day] & np.isfinite(opens[day]) & (opens[day] > 0.0)
            if good.any():
                cur = qty * op
                eq = np.maximum(cash + cur.sum(axis=1), 0.0)
                old_g = cur[:, good]
                locked = np.abs(cur[:, ~good]).sum(axis=1)
                tw_g = w_batch[ii[day], :, :][:, good]
                des_g = np.maximum(eq - locked, 0.0)[:, None] * tw_g
                for _ in range(5):
                    fp = fee * np.abs(des_g - old_g).sum(axis=1)
                    des_g = np.maximum(eq - fp - locked, 0.0)[:, None] * tw_g
                traded = np.abs(des_g - old_g).sum(axis=1)
                cash += (old_g - des_g).sum(axis=1) - fee * traded
                qty[:, good] = des_g / op[good]
        cash -= (qty * (settlements[day, 1] + settlements[day, 2])).sum(axis=1)
        if day in delist_map:
            cols = delist_map[day]
            raw_px = m_closes[day, cols]
            eff_px = raw_px[None, :] * (1.0 - haircut * np.sign(qty[:, cols]))
            proceeds = qty[:, cols] * eff_px
            cash += (proceeds - fee * np.abs(proceeds)).sum(axis=1)
            qty[:, cols] = 0.0
        nav[day] = cash + (qty * m_closes[day]).sum(axis=1)
        failed |= ~np.isfinite(nav[day]) | (nav[day] <= 0.0)
        cash[failed] = 0.0
        qty[failed] = 0.0
        nav[day, failed] = 0.0

    null_nets = np.where(nav[-1] > 0.0, nav[-1] / np.maximum(nav[0], 1e-12) - 1.0, -1.0)
    prev = nav[:-1]
    rets = np.divide(nav[1:], prev, out=np.ones_like(nav[1:]), where=prev > 0.0) - 1.0
    sd = rets.std(axis=0, ddof=1)
    null_sh = np.divide(math.sqrt(365.0) * rets.mean(axis=0), sd, out=np.zeros_like(sd), where=sd > 1e-12)
    null_sh[failed] = -10.0

    emp_p_net = float((int((null_nets >= obs_net - 1e-12).sum()) + 1) / (n_shifts + 1))
    emp_p_sh = float((int((null_sh >= obs_sh - 1e-12).sum()) + 1) / (n_shifts + 1))
    sh_mean = float(null_sh.mean())
    sh_sd = float(null_sh.std(ddof=1)) if n_shifts > 1 else 0.0
    z_sh = float((obs_sh - sh_mean) / sh_sd) if sh_sd > 1e-12 else 0.0
    return {
        "n_shifts": int(n_shifts),
        "emp_p_net": emp_p_net,
        "emp_p_sharpe": emp_p_sh,
        "null_net_median": float(np.median(null_nets)),
        "null_sharpe_mean": sh_mean,
        "null_sharpe_p95": float(np.quantile(null_sh, 0.95)),
        "z_sharpe": z_sh,
    }


def circular_shift_null_us(
    panel: UsEtfUniversePanel,
    days: np.ndarray,
    targets: np.ndarray,
    *,
    fee: float = US_BASE_FEE,
    lag: int = 1,
    n_shifts: int = 1000,
    seed: int = 20261207,
) -> dict[str, Any]:
    """Vectorized circular-shift null test on US ETF panel."""
    obs = simulate_us_weights(panel, days, targets, fee=fee, lag=lag)
    obs_net = float(obs["metrics"]["net_return"])
    obs_sh = float(obs["metrics"]["sharpe"])

    n_steps = len(days)
    if n_steps < 3 or n_shifts < 1:
        return {
            "n_shifts": 0, "emp_p_net": 1.0, "emp_p_sharpe": 1.0,
            "null_sharpe_mean": 0.0, "null_sharpe_p95": 0.0, "z_sharpe": 0.0,
        }

    rng = np.random.default_rng(seed)
    shifts = rng.integers(1, n_steps, size=n_shifts)
    idx_grid = (np.arange(n_steps)[:, None] - shifts[None, :]) % n_steps
    w_batch = targets[idx_grid]  # (n_steps, n_shifts, N)

    o = panel.adj_opens.to_numpy(dtype=float)
    c = panel.adj_closes.to_numpy(dtype=float)
    n_sessions, n_syms = c.shape
    ii = {int(d) + int(lag): k for k, d in enumerate(days) if 0 <= int(d) + int(lag) < n_sessions - 1}

    cash = np.ones(n_shifts, dtype=float)
    qty = np.zeros((n_shifts, n_syms), dtype=float)
    nav = np.empty((n_sessions, n_shifts), dtype=float)

    for day in range(n_sessions):
        if day == n_sessions - 1:
            notional = qty * o[day]
            nav[day] = cash + (notional - fee * np.abs(notional)).sum(axis=1)
            break
        if day in ii:
            cur = qty * o[day]
            eq = np.maximum(cash + cur.sum(axis=1), 0.0)
            tw = w_batch[ii[day]]
            des = eq[:, None] * tw
            for _ in range(4):
                fp = fee * np.abs(des - cur).sum(axis=1)
                des = np.maximum(eq - fp, 0.0)[:, None] * tw
            traded = np.abs(des - cur).sum(axis=1)
            cash += (cur - des).sum(axis=1) - fee * traded
            qty = des / o[day]
        nav[day] = cash + (qty * c[day]).sum(axis=1)

    null_nets = nav[-1] / np.maximum(nav[0], 1e-12) - 1.0
    prev = nav[:-1]
    rets = np.divide(nav[1:], prev, out=np.ones_like(nav[1:]), where=prev > 0.0) - 1.0
    sd = rets.std(axis=0, ddof=1)
    null_sh = np.divide(math.sqrt(252.0) * rets.mean(axis=0), sd, out=np.zeros_like(sd), where=sd > 1e-12)

    emp_p_net = float((int((null_nets >= obs_net - 1e-12).sum()) + 1) / (n_shifts + 1))
    emp_p_sh = float((int((null_sh >= obs_sh - 1e-12).sum()) + 1) / (n_shifts + 1))
    sh_mean = float(null_sh.mean())
    sh_sd = float(null_sh.std(ddof=1)) if n_shifts > 1 else 0.0
    z_sh = float((obs_sh - sh_mean) / sh_sd) if sh_sd > 1e-12 else 0.0
    return {
        "n_shifts": int(n_shifts),
        "emp_p_net": emp_p_net,
        "emp_p_sharpe": emp_p_sh,
        "null_net_median": float(np.median(null_nets)),
        "null_sharpe_mean": sh_mean,
        "null_sharpe_p95": float(np.quantile(null_sh, 0.95)),
        "z_sharpe": z_sh,
    }


# ---------------------------------------------------------------------------
# Time OOS Split, Symbol Half-Split, and Paired Survivorship Comparison
# ---------------------------------------------------------------------------
def time_oos_split(nav: np.ndarray, ann_factor: float) -> dict[str, Any]:
    """Evaluate first-half vs second-half time OOS stability."""
    nav = np.asarray(nav, dtype=float)
    mid = len(nav) // 2
    if mid < 10 or (nav <= 0).any():
        return {"first_half_sharpe": 0.0, "second_half_sharpe": 0.0, "time_oos_pass": False}
    r1 = np.diff(nav[:mid]) / nav[: mid - 1]
    r2 = np.diff(nav[mid:]) / nav[mid:-1]
    sh1 = _return_moments(r1, ann_factor)["sharpe"]
    sh2 = _return_moments(r2, ann_factor)["sharpe"]
    return {
        "first_half_net": float(nav[mid - 1] / nav[0] - 1.0),
        "second_half_net": float(nav[-1] / nav[mid] - 1.0),
        "first_half_sharpe": float(sh1),
        "second_half_sharpe": float(sh2),
        "time_oos_pass": bool(sh1 > 0.0 and sh2 > 0.0),
    }


def _subset_coin_panel(panel: CoinUniversePanel, keep_mask: np.ndarray) -> CoinUniversePanel:
    """Create a panel view where non-member non-BTC symbols are masked ineligible."""
    elig = panel.eligible.copy()
    elig[:, ~keep_mask] = False
    return CoinUniversePanel(
        mode=panel.mode,
        symbols=panel.symbols,
        index_ms=panel.index_ms,
        dates=panel.dates,
        opens=panel.opens,
        highs=panel.highs,
        lows=panel.lows,
        closes=panel.closes,
        volume=panel.volume,
        qvol_eff=panel.qvol_eff,
        settlements=panel.settlements,
        funding=panel.funding,
        tradable=panel.tradable,
        mark_opens=panel.mark_opens,
        mark_closes=panel.mark_closes,
        delist_day=panel.delist_day,
        is_delisted_symbol=panel.is_delisted_symbol,
        spot_closes=panel.spot_closes,
        eligible=elig,
        btc_idx=panel.btc_idx,
        min_qvol_usd=panel.min_qvol_usd,
        provenance=dict(panel.provenance),
    )


def symbol_half_split_coin(
    panel: CoinUniversePanel,
    spec: BatchPluginSpec,
    params: dict[str, Any],
    *,
    fee: float = COIN_BASE_FEE,
    lag: int = 1,
    haircut: float = 0.0,
    seed: int = 20261207,
) -> dict[str, Any]:
    """Random deterministic 50/50 symbol half-split OOS check on coin panel."""
    non_btc = [i for i in range(panel.n_symbols) if i != panel.btc_idx]
    rng = np.random.default_rng(seed)
    perm = rng.permutation(non_btc)
    half = len(perm) // 2
    mask_a = np.zeros(panel.n_symbols, dtype=bool)
    mask_b = np.zeros(panel.n_symbols, dtype=bool)
    mask_a[perm[:half]] = True
    mask_b[perm[half:]] = True
    mask_a[panel.btc_idx] = True
    mask_b[panel.btc_idx] = True

    step = spec.step_fn(params)
    days = np.arange(spec.warmup, panel.n_complete, step, dtype=int)
    pa = _subset_coin_panel(panel, mask_a)
    pb = _subset_coin_panel(panel, mask_b)
    ra = simulate_coin_weights(pa, days, spec.weights_fn(pa, days, params), fee=fee, lag=lag, haircut=haircut)
    rb = simulate_coin_weights(pb, days, spec.weights_fn(pb, days, params), fee=fee, lag=lag, haircut=haircut)
    sh_a = float(ra["metrics"]["sharpe"])
    sh_b = float(rb["metrics"]["sharpe"])
    return {
        "symbol_half_a_sharpe": sh_a,
        "symbol_half_b_sharpe": sh_b,
        "symbol_half_a_net": float(ra["metrics"]["net_return"]),
        "symbol_half_b_net": float(rb["metrics"]["net_return"]),
        "symbol_oos_pass": bool(sh_a > 0.0 and sh_b > 0.0),
    }


def compare_survivorship_pair(
    surv_res: dict[str, Any],
    delist_res: dict[str, Any],
    thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compare paired survivor_only vs with_delisted results and emit SURVIVORSHIP_FLAG."""
    if surv_res.get("pair_key") != delist_res.get("pair_key"):
        raise ValueError("Mismatched pair_key in survivorship comparison")
    if surv_res.get("universe_mode") != "survivor_only" or delist_res.get("universe_mode") != "with_delisted":
        raise ValueError("Expected (survivor_only, with_delisted) pair")

    th = dict(DEFAULT_SURVIVORSHIP_THRESHOLDS)
    if thresholds:
        th.update(thresholds)

    sm = surv_res["metrics"]
    dm = delist_res["metrics"]
    delta_net = float(sm["net_return"] - dm["net_return"])
    delta_sh = float(sm["sharpe"] - dm["sharpe"])
    delta_mdd = float(dm["mdd"] - sm["mdd"])
    forced_exits = int(dm.get("forced_delist_exits", 0))

    reasons: list[str] = []
    if abs(delta_net) >= th["net_return_gap"]:
        reasons.append(f"abs(delta_net)={abs(delta_net):.4f}>={th['net_return_gap']}")
    if abs(delta_sh) >= th["sharpe_gap"]:
        reasons.append(f"abs(delta_sharpe)={abs(delta_sh):.4f}>={th['sharpe_gap']}")
    if abs(delta_mdd) >= th["mdd_gap"]:
        reasons.append(f"abs(delta_mdd)={abs(delta_mdd):.4f}>={th['mdd_gap']}")
    if forced_exits > 0 and dm["net_return"] < sm["net_return"] - th["forced_exit_drop"]:
        reasons.append(f"forced_delist_exits={forced_exits}_and_drop={delta_net:.4f}")

    return {
        "pair_key": surv_res["pair_key"],
        "plugin": surv_res["plugin"],
        "params": surv_res["params"],
        "cost_mult": surv_res["cost_mult"],
        "lag": surv_res["lag"],
        "survivor_cell_id": surv_res["cell_id"],
        "with_delisted_cell_id": delist_res["cell_id"],
        "survivor_net_return": float(sm["net_return"]),
        "with_delisted_net_return": float(dm["net_return"]),
        "delta_net_return": delta_net,
        "survivor_sharpe": float(sm["sharpe"]),
        "with_delisted_sharpe": float(dm["sharpe"]),
        "delta_sharpe": delta_sh,
        "survivor_mdd": float(sm["mdd"]),
        "with_delisted_mdd": float(dm["mdd"]),
        "delta_mdd": delta_mdd,
        "forced_delist_exits": forced_exits,
        "SURVIVORSHIP_FLAG": bool(len(reasons) > 0),
        "flag_reasons": reasons,
        "survivor_scope_label": "TRAIN_ONLY_NOT_G",
        "survivor_g_eligible": False,
        "with_delisted_scope_label": "TRAIN_ONLY_NOT_G",
        "with_delisted_g_eligible": False,
    }


def evaluate_cell(
    cell: CellSpec,
    panel: CoinUniversePanel | UsEtfUniversePanel,
    *,
    n_null_shifts: int = 1000,
    seed: int = 20261207,
    run_oos_checks: bool = True,
) -> dict[str, Any]:
    """Canonical BA1/BA2 cell evaluator matching BA_INTERFACE.md JSONL/Parquet schema."""
    spec = get_plugin(cell.plugin)
    if spec.market != cell.market:
        raise ValueError(f"Market mismatch for {cell.plugin}: {spec.market} != {cell.market}")

    step = int(spec.step_fn(cell.params))
    if cell.market == "coin":
        assert isinstance(panel, CoinUniversePanel)
        if panel.mode != cell.universe_mode:
            raise ValueError(f"Panel mode {panel.mode} != cell mode {cell.universe_mode}")
        fee = COIN_BASE_FEE * float(cell.cost_mult)
        days = np.arange(spec.warmup, panel.n_complete, step, dtype=int)
        weights = spec.weights_fn(panel, days, cell.params)
        sim = simulate_coin_weights(panel, days, weights, fee=fee, lag=cell.lag, haircut=cell.delist_haircut)
        bench = simulate_coin_static_ew(panel, spec.warmup, fee=fee, lag=cell.lag, haircut=cell.delist_haircut)
        btc_cl = panel.mark_closes[:, panel.btc_idx]
        btc_net = float(btc_cl[-1] / btc_cl[0] - 1.0)
        null_stats = (
            circular_shift_null_coin(
                panel, days, weights, fee=fee, lag=cell.lag,
                n_shifts=n_null_shifts, seed=seed, haircut=cell.delist_haircut,
            )
            if n_null_shifts > 0 else {"n_shifts": 0}
        )
        t_oos = time_oos_split(sim["nav"], ann_factor=365.0) if run_oos_checks else {}
        s_oos = (
            symbol_half_split_coin(
                panel, spec, cell.params, fee=fee, lag=cell.lag, haircut=cell.delist_haircut, seed=seed,
            )
            if run_oos_checks else {}
        )
        benchmarks = {
            "static_ew_net": float(bench["metrics"]["net_return"]),
            "static_ew_sharpe": float(bench["metrics"]["sharpe"]),
            "btc_or_spy_net": btc_net,
            "beats_static_benchmark": bool(
                sim["metrics"]["net_return"] > bench["metrics"]["net_return"]
                and sim["metrics"]["sharpe"] > bench["metrics"]["sharpe"]
            ),
        }
        oos_checks = {**t_oos, **s_oos}
    else:
        assert isinstance(panel, UsEtfUniversePanel)
        fee = US_BASE_FEE * float(cell.cost_mult)
        days = np.arange(spec.warmup, panel.n_complete - 2, step, dtype=int)
        weights = spec.weights_fn(panel, days, cell.params)
        sim = simulate_us_weights(panel, days, weights, fee=fee, lag=cell.lag)
        bench = simulate_us_60_40(panel, spec.warmup, fee=fee, lag=cell.lag)
        spy_cl = panel.adj_closes["SPY"].to_numpy(dtype=float)
        spy_net = float(spy_cl[-1] / spy_cl[0] - 1.0)
        null_stats = (
            circular_shift_null_us(panel, days, weights, fee=fee, lag=cell.lag, n_shifts=n_null_shifts, seed=seed)
            if n_null_shifts > 0 else {"n_shifts": 0}
        )
        t_oos = time_oos_split(sim["nav"], ann_factor=252.0) if run_oos_checks else {}
        benchmarks = {
            "static_60_40_net": float(bench["metrics"]["net_return"]),
            "static_60_40_sharpe": float(bench["metrics"]["sharpe"]),
            "btc_or_spy_net": spy_net,
            "beats_static_benchmark": bool(
                sim["metrics"]["net_return"] > bench["metrics"]["net_return"]
                and sim["metrics"]["sharpe"] > bench["metrics"]["sharpe"]
            ),
        }
        oos_checks = t_oos

    record = {
        "interface_version": INTERFACE_VERSION,
        "cell_id": cell.cell_id,
        "pair_key": cell.pair_key,
        "market": cell.market,
        "plugin": cell.plugin,
        "family_id": spec.family_id,
        "category": spec.category,
        "universe_mode": cell.universe_mode,
        "scope_label": "TRAIN_ONLY_NOT_G",
        "g_eligible": False,
        "survivorship_warning": (
            "SURVIVOR_ONLY_EXPLORATORY_ONLY" if cell.universe_mode == "survivor_only" else None
        ),
        "params": dict(cell.params),
        "cost_mult": float(cell.cost_mult),
        "fee_bps": float(fee * 10_000.0),
        "lag": int(cell.lag),
        "min_qvol_usd": float(cell.min_qvol_usd),
        "delist_haircut": float(cell.delist_haircut),
        "status": "FAILED" if sim["failed"] else "OK",
        "metrics": sim["metrics"],
        "benchmarks": benchmarks,
        "oos_checks": oos_checks,
        "null_stats": null_stats,
        "counts_in_denominator": True,
    }
    return record
