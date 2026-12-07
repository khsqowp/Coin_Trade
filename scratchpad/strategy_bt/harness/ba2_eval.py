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
    if isinstance(lag, bool) or isinstance(fee, bool) or isinstance(haircut, bool):
        raise TypeError(f"bool is not allowed for lag/fee/haircut: lag={lag!r}, fee={fee!r}, haircut={haircut!r}")
    if lag < 1 and not allow_zero_lag:
        raise ValueError(f"lag must be >= 1 (next-open fill enforced); got lag={lag}")
    if (
        not math.isfinite(fee)
        or fee < 0.0
        or not math.isfinite(haircut)
        or haircut < 0.0
        or haircut >= 1.0
    ):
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
            nav_pre_delist = cash + float(np.dot(qty, m_closes[day]))
            for col in delist_map[day]:
                if abs(qty[col]) > 1e-12:
                    raw_px = float(m_closes[day, col])
                    eff_px = raw_px * (1.0 - haircut * float(np.sign(qty[col])))
                    notional = abs(qty[col]) * eff_px
                    if nav_pre_delist > 0.0 and np.isfinite(nav_pre_delist):
                        turnover += notional / nav_pre_delist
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

    # 2022 BTC relative return (guard against btc_idx == -1 altcoin aliasing)
    if 0 <= panel.btc_idx < panel.n_symbols and panel.symbols[panel.btc_idx] == "BTCUSDT":
        btc_cl = panel.mark_closes[:, panel.btc_idx]
        btc_m = _nav_metrics(btc_cl / max(float(btc_cl[0]), 1e-12), panel.dates, ann_factor=365.0)
        bear_2022_rel = (
            float(base_metrics["yearly"][2022] - btc_m["yearly"][2022])
            if 2022 in base_metrics["yearly"] and 2022 in btc_m["yearly"]
            else None
        )
    elif panel.btc_idx == -1:
        bear_2022_rel = None
    else:
        raise ValueError(f"Invalid btc_idx={panel.btc_idx} in simulate_coin_weights")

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
            "bear_2018_coverage": "not_in_train_window",
            "bear_2022_rel": bear_2022_rel,
            "bear_2022_coverage": "in_train_window" if bear_2022_rel is not None else "not_in_panel",
            "delist_settlement_proxy": "last_observed_kline_close",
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
    if isinstance(lag, bool) or isinstance(fee, bool):
        raise TypeError(f"bool is not allowed for lag/fee: lag={lag!r}, fee={fee!r}")
    if lag < 1 and not allow_zero_lag:
        raise ValueError(f"lag must be >= 1 (next-open fill enforced); got lag={lag}")
    if not math.isfinite(fee) or fee < 0.0:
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
            "bear_2018_coverage": "in_train_window" if bear_2018_rel is not None else "not_in_panel",
            "bear_2022_rel": None,
            "bear_2022_coverage": "sealed_holdout_excluded",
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


def simulate_us_static_ew(
    panel: UsEtfUniversePanel,
    warmup: int,
    *,
    fee: float = US_BASE_FEE,
    lag: int = 1,
    allowed_mask: np.ndarray | None = None,
) -> dict[str, Any]:
    """Static US equal-weight benchmark across eligible/allowed ETFs, rebalanced every 21 sessions."""
    days = np.arange(warmup, panel.n_complete - 2, 21, dtype=int)
    w = np.zeros((len(days), panel.n_symbols), dtype=float)
    ief_idx = panel.symbols.index("IEF")
    if allowed_mask is None:
        base_mask = np.ones(panel.n_symbols, dtype=bool)
    else:
        base_mask = np.asarray(allowed_mask, dtype=bool)
    for k, d in enumerate(days):
        m = base_mask if panel.eligible is None else (base_mask & panel.eligible[d])
        cnt = int(m.sum())
        if cnt > 0:
            w[k, m] = 1.0 / cnt
        else:
            w[k, ief_idx] = 1.0
    return simulate_us_weights(panel, days, w, fee=fee, lag=lag)


# ---------------------------------------------------------------------------
# Vectorized Circular-Shift Null Tests (accounting-consistent with observed simulator)
# ---------------------------------------------------------------------------
def _renormalize_null_weights_by_leg(w_batch: np.ndarray, elig_days: np.ndarray) -> np.ndarray:
    """Mask shifted weights by day eligibility while preserving each leg's long/short notional."""
    orig_pos = np.maximum(w_batch, 0.0).sum(axis=2, keepdims=True)
    orig_neg = np.maximum(-w_batch, 0.0).sum(axis=2, keepdims=True)
    masked = np.where(elig_days[:, None, :], w_batch, 0.0)
    m_pos = np.maximum(masked, 0.0)
    m_neg = np.maximum(-masked, 0.0)
    sum_pos = m_pos.sum(axis=2, keepdims=True)
    sum_neg = m_neg.sum(axis=2, keepdims=True)

    pos_scaled = np.where(sum_pos > 1e-12, m_pos * (orig_pos / np.maximum(sum_pos, 1e-12)), 0.0)
    neg_scaled = np.where(sum_neg > 1e-12, -m_neg * (orig_neg / np.maximum(sum_neg, 1e-12)), 0.0)

    # Preserve dollar-neutrality: if both legs existed originally and either became empty, stay flat
    was_two_sided = (orig_pos > 1e-12) & (orig_neg > 1e-12)
    broken_two_sided = was_two_sided & ((sum_pos <= 1e-12) | (sum_neg <= 1e-12))
    out = np.where(broken_two_sided, 0.0, pos_scaled + neg_scaled)
    gross = np.abs(out).sum(axis=2, keepdims=True)
    return np.where(gross > 1.0, out / np.maximum(gross, 1e-12), out)


def compute_circular_null_resolution(
    days: np.ndarray,
    *,
    final_bar: int,
    lag: int = 1,
    n_shifts: int = 1000,
) -> dict[str, Any]:
    """Compute exact daily signal-clock circular-shift null resolution (aligned with ba1_panel.null_scores)."""
    days_arr = np.asarray(days, dtype=int)
    end = int(final_bar) - int(lag)
    take = (days_arr >= 0) & (days_arr < end)
    act_days = days_arr[take]
    if len(act_days) > 1 and not bool(np.all(np.diff(act_days) > 0)):
        raise ValueError("Signal days must be strictly increasing for circular-shift null")
    if len(act_days) < 3 or int(n_shifts) < 1:
        span = max(0, end - int(act_days[0])) if len(act_days) > 0 else 0
        n_uniq = max(0, span - 1)
        return {
            "actionable_count": int(len(act_days)),
            "first_day": int(act_days[0]) if len(act_days) > 0 else -1,
            "end_day": int(end),
            "span_days": int(span),
            "n_shifts_requested": int(n_shifts),
            "n_shifts_evaluated": 0,
            "n_unique_possible_shifts": int(n_uniq),
            "n_unique_sampled_shifts": 0,
            "min_achievable_p": 1.0,
            "null_resolution_warning": True,
            "null_enumeration": "skipped",
            "null_axis": "daily_signal_clock",
        }
    first = int(act_days[0])
    span = int(end - first)
    n_unique_possible = max(0, span - 1)
    if n_unique_possible < 2:
        return {
            "actionable_count": int(len(act_days)),
            "first_day": first,
            "end_day": int(end),
            "span_days": span,
            "n_shifts_requested": int(n_shifts),
            "n_shifts_evaluated": 0,
            "n_unique_possible_shifts": int(n_unique_possible),
            "n_unique_sampled_shifts": 0,
            "min_achievable_p": 1.0,
            "null_resolution_warning": True,
            "null_enumeration": "skipped",
            "null_axis": "daily_signal_clock",
        }
    req = int(n_shifts)
    if n_unique_possible >= req:
        return {
            "actionable_count": int(len(act_days)),
            "first_day": first,
            "end_day": int(end),
            "span_days": span,
            "n_shifts_requested": req,
            "n_shifts_evaluated": req,
            "n_unique_possible_shifts": int(n_unique_possible),
            "n_unique_sampled_shifts": req,
            "min_achievable_p": float(1.0 / (req + 1)),
            "null_resolution_warning": False,
            "null_enumeration": "sampled_unique",
            "null_axis": "daily_signal_clock",
        }
    return {
        "actionable_count": int(len(act_days)),
        "first_day": first,
        "end_day": int(end),
        "span_days": span,
        "n_shifts_requested": req,
        "n_shifts_evaluated": int(n_unique_possible),
        "n_unique_possible_shifts": int(n_unique_possible),
        "n_unique_sampled_shifts": int(n_unique_possible),
        "min_achievable_p": float(1.0 / (n_unique_possible + 1)),
        "null_resolution_warning": True,
        "null_enumeration": "exhaustive_exact",
        "null_axis": "daily_signal_clock",
    }


def _build_daily_clock_shift_events(
    act_days: np.ndarray,
    *,
    first: int,
    span: int,
    lag: int,
    shifts: np.ndarray,
) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """Map each fill_day to (path_indices, target_row_indices) under daily-clock circular rotation."""
    n_steps = len(act_days)
    n_paths = len(shifts)
    sh_days = first + (act_days[:, None] - first + shifts[None, :]) % span
    last_k = np.argmax(sh_days, axis=0)
    has_first = np.any(sh_days == first, axis=0)

    sig_days = sh_days.ravel()
    row_ids = np.repeat(np.arange(n_steps, dtype=np.int32), n_paths)
    path_ids = np.tile(np.arange(n_paths, dtype=np.int32), n_steps)

    miss_paths = np.flatnonzero(~has_first).astype(np.int32)
    if len(miss_paths) > 0:
        sig_days = np.concatenate([sig_days, np.full(len(miss_paths), first, dtype=sig_days.dtype)])
        path_ids = np.concatenate([path_ids, miss_paths])
        row_ids = np.concatenate([row_ids, last_k[miss_paths].astype(np.int32)])

    fill_days = sig_days + int(lag)
    order = np.argsort(fill_days, kind="mergesort")
    f_sorted = fill_days[order]
    p_sorted = path_ids[order]
    r_sorted = row_ids[order]
    uniq_days, starts = np.unique(f_sorted, return_index=True)
    ends = np.append(starts[1:], len(f_sorted))
    return {int(d): (p_sorted[s:e], r_sorted[s:e]) for d, s, e in zip(uniq_days, starts, ends)}


def _simulate_coin_batch(
    panel: CoinUniversePanel,
    days: np.ndarray,
    w_batch: np.ndarray | None,
    *,
    fee: float,
    lag: int,
    haircut: float,
    day_events: dict[int, tuple[np.ndarray, np.ndarray]] | None = None,
    base_targets: np.ndarray | None = None,
    n_paths_override: int | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized coin path simulator matching simulate_coin_weights open/close bankruptcy & 16-iter solver."""
    n_days_tot = len(panel.opens)
    final = n_days_tot - 1
    n_syms = panel.n_symbols
    if day_events is not None:
        if base_targets is None or n_paths_override is None:
            raise ValueError("day_events requires base_targets and n_paths_override")
        n_paths = int(n_paths_override)
        ii: dict[int, int] = {}
    else:
        assert w_batch is not None
        n_paths = int(w_batch.shape[1])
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

    cash = np.ones(n_paths, dtype=float)
    qty = np.zeros((n_paths, n_syms), dtype=float)
    nav = np.zeros((n_days_tot, n_paths), dtype=float)
    failed = np.zeros(n_paths, dtype=bool)

    for day in range(final + 1):
        alive = ~failed
        if not alive.any():
            break

        # 00:00 UTC funding settlement (alive paths only)
        cash[alive] -= (qty[alive] * settlements[day, 0]).sum(axis=1)
        op = np.where(tradable[day] & np.isfinite(opens[day]) & (opens[day] > 0.0), opens[day], m_opens[day])

        if day == final:
            notional = qty[alive] * op
            nav_final = cash[alive] + (notional - fee * np.abs(notional)).sum(axis=1)
            fin_fail = ~np.isfinite(nav_final) | (nav_final <= 0.0)
            alive_idx = np.flatnonzero(alive)
            failed[alive_idx[fin_fail]] = True
            nav[day, alive] = np.where(fin_fail, 0.0, nav_final)
            break

        # Daily open-NAV solvency check (matches simulate_coin_weights on ALL days, including non-order days)
        nav_open = cash[alive] + (qty[alive] * op).sum(axis=1)
        open_fail = ~np.isfinite(nav_open) | (nav_open <= 0.0)
        if open_fail.any():
            alive_idx = np.flatnonzero(alive)
            bad_idx = alive_idx[open_fail]
            failed[bad_idx] = True
            cash[bad_idx] = 0.0
            qty[bad_idx] = 0.0
            alive = ~failed
            if not alive.any():
                break
            nav_open = nav_open[~open_fail]

        if day_events is not None:
            if day in day_events:
                good = tradable[day] & np.isfinite(opens[day]) & (opens[day] > 0.0)
                if good.any():
                    ev_paths, ev_rows = day_events[day]
                    live_mask = alive[ev_paths]
                    if live_mask.any():
                        p_idx = ev_paths[live_mask]
                        r_idx = ev_rows[live_mask]
                        sig_day = day - int(lag)
                        assert base_targets is not None
                        tw_norm = _renormalize_null_weights_by_leg(
                            base_targets[r_idx][None, :, :], panel.eligible[sig_day : sig_day + 1]
                        )[0]
                        cur_a = qty[p_idx] * op
                        nav_o = cash[p_idx] + cur_a.sum(axis=1)
                        cur_w = cur_a / nav_o[:, None]
                        locked_w = np.abs(cur_w[:, ~good]).sum(axis=1)
                        tw_g = tw_norm[:, good]
                        desired_w = cur_w.copy()
                        rem = np.ones(len(nav_o), dtype=float)
                        for _ in range(16):
                            desired_w[:, good] = np.maximum(0.0, rem - locked_w)[:, None] * tw_g
                            fee_drag = fee * np.abs(desired_w - cur_w).sum(axis=1)
                            upd = 1.0 - fee_drag
                            if np.all(np.abs(upd - rem) <= 1e-12):
                                rem = upd
                                break
                            rem = upd
                        desired_w[:, good] = np.maximum(0.0, rem - locked_w)[:, None] * tw_g
                        desired_notional = desired_w * nav_o[:, None]
                        delta = desired_notional - cur_a
                        traded = np.abs(delta).sum(axis=1)
                        cash[p_idx] -= delta.sum(axis=1) + fee * traded
                        new_q = qty[p_idx].copy()
                        new_q[:, good] = desired_notional[:, good] / op[good]
                        qty[p_idx] = new_q
        elif day in ii:
            good = tradable[day] & np.isfinite(opens[day]) & (opens[day] > 0.0)
            if good.any():
                cur_a = qty[alive] * op
                cur_w = cur_a / nav_open[:, None]
                locked_w = np.abs(cur_w[:, ~good]).sum(axis=1)
                assert w_batch is not None
                tw_g = w_batch[ii[day], alive][:, good]
                desired_w = cur_w.copy()
                rem = np.ones(len(nav_open), dtype=float)
                for _ in range(16):
                    desired_w[:, good] = np.maximum(0.0, rem - locked_w)[:, None] * tw_g
                    fee_drag = fee * np.abs(desired_w - cur_w).sum(axis=1)
                    upd = 1.0 - fee_drag
                    if np.all(np.abs(upd - rem) <= 1e-12):
                        rem = upd
                        break
                    rem = upd
                desired_w[:, good] = np.maximum(0.0, rem - locked_w)[:, None] * tw_g
                desired_notional = desired_w * nav_open[:, None]
                delta = desired_notional - cur_a
                traded = np.abs(delta).sum(axis=1)
                cash[alive] -= delta.sum(axis=1) + fee * traded
                new_q = qty[alive].copy()
                new_q[:, good] = desired_notional[:, good] / op[good]
                qty[alive] = new_q

        # 08:00 & 16:00 UTC funding settlements (alive paths only)
        cash[alive] -= (qty[alive] * (settlements[day, 1] + settlements[day, 2])).sum(axis=1)

        # Forced delisting liquidation at close (alive paths only)
        if day in delist_map:
            cols = delist_map[day]
            raw_px = m_closes[day, cols]
            q_del = qty[alive][:, cols]
            eff_px = raw_px[None, :] * (1.0 - haircut * np.sign(q_del))
            proceeds = q_del * eff_px
            cash[alive] += (proceeds - fee * np.abs(proceeds)).sum(axis=1)
            q_upd = qty[alive]
            q_upd[:, cols] = 0.0
            qty[alive] = q_upd

        nav_close = cash[alive] + (qty[alive] * m_closes[day]).sum(axis=1)
        close_fail = ~np.isfinite(nav_close) | (nav_close <= 0.0)
        alive_idx = np.flatnonzero(alive)
        if close_fail.any():
            bad_idx = alive_idx[close_fail]
            failed[bad_idx] = True
            cash[bad_idx] = 0.0
            qty[bad_idx] = 0.0
        nav[day, alive] = np.where(close_fail, 0.0, nav_close)

    return nav, failed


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
    """Vectorized daily signal-clock circular-shift null test matching observed bankruptcy & leg exposures."""
    obs = simulate_coin_weights(panel, days, targets, fee=fee, lag=lag, haircut=haircut)
    obs_failed = bool(obs["failed"])
    obs_net = -1.0 if obs_failed else float(obs["metrics"]["net_return"])
    obs_sh = -10.0 if obs_failed else float(obs["metrics"]["sharpe"])

    final_bar = len(panel.opens) - 1
    res_info = compute_circular_null_resolution(days, final_bar=final_bar, lag=lag, n_shifts=n_shifts)
    if res_info["null_enumeration"] == "skipped":
        return {
            "n_shifts": 0,
            "n_shifts_requested": int(n_shifts),
            "n_unique_possible_shifts": int(res_info["n_unique_possible_shifts"]),
            "n_unique_sampled_shifts": 0,
            "min_achievable_p": 1.0,
            "null_resolution_warning": True,
            "null_enumeration": "skipped",
            "null_axis": "daily_signal_clock",
            "null_skipped": True,
            "emp_p_net": 1.0,
            "emp_p_sharpe": 1.0,
            "null_net_median": 0.0,
            "null_sharpe_mean": 0.0,
            "null_sharpe_p95": 0.0,
            "z_sharpe": 0.0,
        }

    days_arr = np.asarray(days, dtype=int)
    targets_arr = np.asarray(targets, dtype=float)
    end = int(res_info["end_day"])
    take = (days_arr >= 0) & (days_arr < end)
    act_days = days_arr[take]
    act_targets = targets_arr[take]
    first = int(res_info["first_day"])
    span = int(res_info["span_days"])
    n_unique_possible = int(res_info["n_unique_possible_shifts"])

    rng = np.random.default_rng(seed)
    if res_info["null_enumeration"] == "sampled_unique":
        shifts = rng.choice(np.arange(1, span, dtype=int), size=int(n_shifts), replace=False)
    else:
        shifts = np.arange(1, span, dtype=int)
    n_eval = int(len(shifts))
    min_achievable_p = float(res_info["min_achievable_p"])
    resolution_warning = bool(res_info["null_resolution_warning"])

    day_events = _build_daily_clock_shift_events(act_days, first=first, span=span, lag=lag, shifts=shifts)
    nav, failed = _simulate_coin_batch(
        panel,
        act_days,
        None,
        fee=fee,
        lag=lag,
        haircut=haircut,
        day_events=day_events,
        base_targets=act_targets,
        n_paths_override=n_eval,
    )

    null_nets = np.where((~failed) & (nav[-1] > 0.0), nav[-1] / np.maximum(nav[0], 1e-12) - 1.0, -1.0)
    prev = nav[:-1]
    rets = np.divide(nav[1:], prev, out=np.ones_like(nav[1:]), where=prev > 0.0) - 1.0
    sd = rets.std(axis=0, ddof=1)
    null_sh = np.divide(math.sqrt(365.0) * rets.mean(axis=0), sd, out=np.zeros_like(sd), where=sd > 1e-12)
    null_sh[failed] = -10.0

    # An unscorable shift cannot improve the evidence against the null.
    failed = failed | ~np.isfinite(nav).all(axis=0) | (nav <= 0).any(axis=0)
    raw_emp_p_net = float((int((failed | (null_nets >= obs_net - 1e-12)).sum()) + 1) / (n_eval + 1))
    raw_emp_p_sh = float((int((failed | (null_sh >= obs_sh - 1e-12)).sum()) + 1) / (n_eval + 1))
    emp_p_net = float(max(raw_emp_p_net, min_achievable_p))
    emp_p_sh = float(max(raw_emp_p_sh, min_achievable_p))
    sh_mean = float(null_sh.mean())
    sh_sd = float(null_sh.std(ddof=1)) if n_eval > 1 else 0.0
    z_sh = float((obs_sh - sh_mean) / sh_sd) if sh_sd > 1e-12 else 0.0
    return {
        "n_shifts": n_eval,
        "n_shifts_requested": int(n_shifts),
        "n_unique_possible_shifts": n_unique_possible,
        "n_unique_sampled_shifts": n_eval,
        "min_achievable_p": min_achievable_p,
        "null_resolution_warning": resolution_warning,
        "null_enumeration": str(res_info["null_enumeration"]),
        "null_axis": "daily_signal_clock",
        "null_skipped": False,
        "n_failed_shifts": int(failed.sum()),
        "emp_p_net": emp_p_net,
        "emp_p_sharpe": emp_p_sh,
        "null_net_median": float(np.median(null_nets)),
        "null_sharpe_mean": sh_mean,
        "null_sharpe_p95": float(np.quantile(null_sh, 0.95)),
        "z_sharpe": z_sh,
    }


def _simulate_us_batch(
    panel: UsEtfUniversePanel,
    days: np.ndarray,
    w_batch: np.ndarray | None,
    *,
    fee: float,
    lag: int,
    day_events: dict[int, tuple[np.ndarray, np.ndarray]] | None = None,
    base_targets: np.ndarray | None = None,
    n_paths_override: int | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized US ETF path simulator matching frozen lane_t_us_etf.simulate accounting & open-NAV solvency."""
    o = panel.adj_opens.to_numpy(dtype=float)
    c = panel.adj_closes.to_numpy(dtype=float)
    n_sessions, n_syms = c.shape
    if day_events is not None:
        if base_targets is None or n_paths_override is None:
            raise ValueError("day_events requires base_targets and n_paths_override")
        n_paths = int(n_paths_override)
        ii: dict[int, int] = {}
    else:
        assert w_batch is not None
        n_paths = int(w_batch.shape[1])
        ii = {int(d) + int(lag): k for k, d in enumerate(days) if 0 <= int(d) + int(lag) < n_sessions - 1}

    cash = np.ones(n_paths, dtype=float)
    qty = np.zeros((n_paths, n_syms), dtype=float)
    started = np.zeros(n_paths, dtype=bool)
    nav = np.ones((n_sessions, n_paths), dtype=float)
    failed = np.zeros(n_paths, dtype=bool)

    for day in range(n_sessions):
        alive = ~failed
        if not alive.any():
            nav[day:] = 0.0
            break
        if day == n_sessions - 1:
            notional = qty[alive] * o[day]
            nav_final = cash[alive] + (notional - fee * np.abs(notional)).sum(axis=1)
            fin_fail = ~np.isfinite(nav_final) | (nav_final <= 0.0)
            alive_idx = np.flatnonzero(alive)
            failed[alive_idx[fin_fail]] = True
            nav[day, alive] = np.where(fin_fail, 0.0, nav_final)
            nav[day, ~alive] = 0.0
            break

        nav_open = cash[alive] + (qty[alive] * o[day]).sum(axis=1)
        open_fail = ~np.isfinite(nav_open) | (nav_open <= 0.0)
        if open_fail.any():
            alive_idx = np.flatnonzero(alive)
            bad = alive_idx[open_fail]
            failed[bad] = True
            cash[bad] = 0.0
            qty[bad] = 0.0
            alive = ~failed
            if not alive.any():
                nav[day:] = 0.0
                break
            nav_open = nav_open[~open_fail]

        if day_events is not None:
            if day in day_events:
                ev_paths, ev_rows = day_events[day]
                live_mask = alive[ev_paths]
                if live_mask.any():
                    p_idx = ev_paths[live_mask]
                    r_idx = ev_rows[live_mask]
                    assert base_targets is not None
                    tw = base_targets[r_idx]
                    cur = qty[p_idx] * o[day]
                    nav_o = cash[p_idx] + cur.sum(axis=1)
                    cur_w = cur / nav_o[:, None]
                    is_first = ~started[p_idx]
                    rem = np.ones(len(nav_o), dtype=float)
                    for _ in range(32):
                        upd = 1.0 - fee * np.abs(rem[:, None] * tw - cur_w).sum(axis=1)
                        if np.all(np.abs(upd - rem) <= 1e-13):
                            rem = upd
                            break
                        rem = upd
                    des = tw * (rem * nav_o)[:, None]
                    if is_first.any():
                        des[is_first] = tw[is_first] * (nav_o[is_first] / (1.0 + fee))[:, None]
                    traded = np.abs(des - cur).sum(axis=1)
                    cash[p_idx] = nav_o - des.sum(axis=1) - fee * traded
                    qty[p_idx] = des / o[day]
                    started[p_idx] = True
        elif day in ii:
            assert w_batch is not None
            tw = w_batch[ii[day], alive]
            cur = qty[alive] * o[day]
            cur_w = cur / nav_open[:, None]
            is_first = ~started[alive]
            rem = np.ones(len(nav_open), dtype=float)
            for _ in range(32):
                upd = 1.0 - fee * np.abs(rem[:, None] * tw - cur_w).sum(axis=1)
                if np.all(np.abs(upd - rem) <= 1e-13):
                    rem = upd
                    break
                rem = upd
            des = tw * (rem * nav_open)[:, None]
            if is_first.any():
                des[is_first] = tw[is_first] * (nav_open[is_first] / (1.0 + fee))[:, None]
            traded = np.abs(des - cur).sum(axis=1)
            cash[alive] = nav_open - des.sum(axis=1) - fee * traded
            qty[alive] = des / o[day]
            started[alive] = True

        nav_close = cash[alive] + (qty[alive] * c[day]).sum(axis=1)
        close_fail = ~np.isfinite(nav_close) | (nav_close <= 0.0)
        if close_fail.any():
            alive_idx = np.flatnonzero(alive)
            bad = alive_idx[close_fail]
            failed[bad] = True
            cash[bad] = 0.0
            qty[bad] = 0.0
        nav[day, alive] = np.where(close_fail, 0.0, nav_close)
        nav[day, ~alive] = 0.0

    return nav, failed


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
    """Vectorized daily signal-clock circular-shift null test on US ETF panel."""
    obs = simulate_us_weights(panel, days, targets, fee=fee, lag=lag)
    obs_failed = bool(obs["failed"])
    obs_net = -1.0 if obs_failed else float(obs["metrics"]["net_return"])
    obs_sh = -10.0 if obs_failed else float(obs["metrics"]["sharpe"])

    final_bar = int(panel.adj_closes.shape[0]) - 1
    res_info = compute_circular_null_resolution(days, final_bar=final_bar, lag=lag, n_shifts=n_shifts)
    if res_info["null_enumeration"] == "skipped":
        return {
            "n_shifts": 0,
            "n_shifts_requested": int(n_shifts),
            "n_unique_possible_shifts": int(res_info["n_unique_possible_shifts"]),
            "n_unique_sampled_shifts": 0,
            "min_achievable_p": 1.0,
            "null_resolution_warning": True,
            "null_enumeration": "skipped",
            "null_axis": "daily_signal_clock",
            "null_skipped": True,
            "emp_p_net": 1.0,
            "emp_p_sharpe": 1.0,
            "null_net_median": 0.0,
            "null_sharpe_mean": 0.0,
            "null_sharpe_p95": 0.0,
            "z_sharpe": 0.0,
        }

    days_arr = np.asarray(days, dtype=int)
    targets_arr = np.asarray(targets, dtype=float)
    end = int(res_info["end_day"])
    take = (days_arr >= 0) & (days_arr < end)
    act_days = days_arr[take]
    act_targets = targets_arr[take]
    first = int(res_info["first_day"])
    span = int(res_info["span_days"])
    n_unique_possible = int(res_info["n_unique_possible_shifts"])

    rng = np.random.default_rng(seed)
    if res_info["null_enumeration"] == "sampled_unique":
        shifts = rng.choice(np.arange(1, span, dtype=int), size=int(n_shifts), replace=False)
    else:
        shifts = np.arange(1, span, dtype=int)
    n_eval = int(len(shifts))
    min_achievable_p = float(res_info["min_achievable_p"])
    resolution_warning = bool(res_info["null_resolution_warning"])

    day_events = _build_daily_clock_shift_events(act_days, first=first, span=span, lag=lag, shifts=shifts)
    nav, failed = _simulate_us_batch(
        panel,
        act_days,
        None,
        fee=fee,
        lag=lag,
        day_events=day_events,
        base_targets=act_targets,
        n_paths_override=n_eval,
    )

    null_nets = np.where((~failed) & (nav[-1] > 0.0), nav[-1] / np.maximum(nav[0], 1e-12) - 1.0, -1.0)
    prev = nav[:-1]
    rets = np.divide(nav[1:], prev, out=np.ones_like(nav[1:]), where=prev > 0.0) - 1.0
    sd = rets.std(axis=0, ddof=1)
    null_sh = np.divide(math.sqrt(252.0) * rets.mean(axis=0), sd, out=np.zeros_like(sd), where=sd > 1e-12)
    null_sh[failed] = -10.0

    # An unscorable shift cannot improve the evidence against the null.
    failed = failed | ~np.isfinite(nav).all(axis=0) | (nav <= 0).any(axis=0)
    raw_emp_p_net = float((int((failed | (null_nets >= obs_net - 1e-12)).sum()) + 1) / (n_eval + 1))
    raw_emp_p_sh = float((int((failed | (null_sh >= obs_sh - 1e-12)).sum()) + 1) / (n_eval + 1))
    emp_p_net = float(max(raw_emp_p_net, min_achievable_p))
    emp_p_sh = float(max(raw_emp_p_sh, min_achievable_p))
    sh_mean = float(null_sh.mean())
    sh_sd = float(null_sh.std(ddof=1)) if n_eval > 1 else 0.0
    z_sh = float((obs_sh - sh_mean) / sh_sd) if sh_sd > 1e-12 else 0.0
    return {
        "n_shifts": n_eval,
        "n_shifts_requested": int(n_shifts),
        "n_unique_possible_shifts": n_unique_possible,
        "n_unique_sampled_shifts": n_eval,
        "min_achievable_p": min_achievable_p,
        "null_resolution_warning": resolution_warning,
        "null_enumeration": str(res_info["null_enumeration"]),
        "null_axis": "daily_signal_clock",
        "null_skipped": False,
        "n_failed_shifts": int(failed.sum()),
        "emp_p_net": emp_p_net,
        "emp_p_sharpe": emp_p_sh,
        "null_net_median": float(np.median(null_nets)),
        "null_sharpe_mean": sh_mean,
        "null_sharpe_p95": float(np.quantile(null_sh, 0.95)),
        "z_sharpe": z_sh,
    }


# ---------------------------------------------------------------------------
# Time OOS Split, Symbol Half-Split (Coin & US), Stress Gate, Paired Survivorship
# ---------------------------------------------------------------------------
def time_oos_split(
    nav: np.ndarray,
    ann_factor: float,
    *,
    bench_nav: np.ndarray | None = None,
    dates: pd.DatetimeIndex | None = None,
    event_year: int | None = None,
) -> dict[str, Any]:
    """Evaluate boundary-preserving first-half vs second-half time OOS + benchmark & ex-event gates."""
    nav = np.asarray(nav, dtype=float)
    n_rets = len(nav) - 1
    mid = n_rets // 2
    if mid < 10 or not np.isfinite(nav).all() or (nav <= 0).any():
        return {
            "time_first_half_net": -1.0,
            "time_second_half_net": -1.0,
            "time_first_half_sharpe": 0.0,
            "time_second_half_sharpe": 0.0,
            "time_first_half_excess": -1.0,
            "time_second_half_excess": -1.0,
            "ex_event_year": event_year,
            "ex_event_net": -1.0,
            "ex_event_sharpe": 0.0,
            "ex_event_pass": False,
            "time_oos_pass": False,
        }

    # Split return series cleanly at mid so ZERO boundary returns are dropped:
    # (1 + net1) * (1 + net2) == nav[-1] / nav[0] exactly.
    rets = np.diff(nav) / nav[:-1]
    r1 = rets[:mid]
    r2 = rets[mid:]
    net1 = float(nav[mid] / nav[0] - 1.0)
    net2 = float(nav[-1] / nav[mid] - 1.0)
    sh1 = float(_return_moments(r1, ann_factor)["sharpe"])
    sh2 = float(_return_moments(r2, ann_factor)["sharpe"])

    if bench_nav is not None:
        b = np.asarray(bench_nav, dtype=float)
        if len(b) == len(nav) and np.isfinite(b).all() and (b > 0).all():
            b_net1 = float(b[mid] / b[0] - 1.0)
            b_net2 = float(b[-1] / b[mid] - 1.0)
            exc1 = float(net1 - b_net1)
            exc2 = float(net2 - b_net2)
            beats_both = bool(exc1 > 0.0 and exc2 > 0.0)
        else:
            exc1, exc2, beats_both = float("nan"), float("nan"), False
    else:
        exc1, exc2, beats_both = net1, net2, True

    # Single-event exclusion gate (2021 for coin, 2008 for US by default)
    ev_yr = event_year if event_year is not None else (2021 if ann_factor >= 300.0 else 2008)
    ex_event_in_panel = False
    ex_event_net = float(nav[-1] / nav[0] - 1.0)
    ex_event_sh = float(_return_moments(rets, ann_factor)["sharpe"])
    ex_event_pass = bool(ex_event_net > 0.0 and ex_event_sh > 0.0)
    if dates is not None and len(dates) >= len(nav):
        ret_years = np.asarray(dates[1 : len(nav)].year, dtype=int)
        if (ret_years == ev_yr).any():
            ex_event_in_panel = True
            keep = ret_years != ev_yr
            if keep.sum() >= 10:
                r_ex = rets[keep]
                ex_event_net = float(np.prod(1.0 + r_ex) - 1.0)
                ex_event_sh = float(_return_moments(r_ex, ann_factor)["sharpe"])
                ex_event_pass = bool(ex_event_net > 0.0 and ex_event_sh > 0.0)
            else:
                ex_event_net = 0.0
                ex_event_sh = 0.0
                ex_event_pass = False

    return {
        "time_first_half_net": net1,
        "time_second_half_net": net2,
        "time_first_half_sharpe": sh1,
        "time_second_half_sharpe": sh2,
        "time_first_half_excess": exc1,
        "time_second_half_excess": exc2,
        "ex_event_year": int(ev_yr),
        "ex_event_year_in_panel": ex_event_in_panel,
        "ex_event_net": ex_event_net,
        "ex_event_sharpe": ex_event_sh,
        "ex_event_pass": ex_event_pass,
        "time_oos_pass": bool(sh1 > 0.0 and sh2 > 0.0 and beats_both and ex_event_pass),
    }


def _subset_coin_panel(panel: CoinUniversePanel, keep_mask: np.ndarray) -> CoinUniversePanel:
    """Create a panel view where non-member symbols are masked ineligible (reference prices kept read-only)."""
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


def _subset_us_panel(panel: UsEtfUniversePanel, keep_mask: np.ndarray) -> UsEtfUniversePanel:
    """Create a US ETF panel view where only keep_mask symbols are eligible for risk allocation."""
    elig = np.broadcast_to(keep_mask[None, :], (panel.n_complete, panel.n_symbols)).copy()
    if panel.eligible is not None:
        elig &= panel.eligible
    return UsEtfUniversePanel(
        mode=panel.mode,
        symbols=panel.symbols,
        dates=panel.dates,
        adj_opens=panel.adj_opens,
        adj_closes=panel.adj_closes,
        raw_opens=panel.raw_opens,
        raw_closes=panel.raw_closes,
        delisted_panel_available=panel.delisted_panel_available,
        provenance=dict(panel.provenance),
        eligible=elig,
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
    """Strictly disjoint deterministic 50/50 symbol half-split OOS check on coin panel (no BTC overlap)."""
    rng = np.random.default_rng(seed)
    perm = rng.permutation(panel.n_symbols)
    half = len(perm) // 2
    mask_a = np.zeros(panel.n_symbols, dtype=bool)
    mask_b = np.zeros(panel.n_symbols, dtype=bool)
    mask_a[perm[:half]] = True
    mask_b[perm[half:]] = True

    step = spec.step_fn(params)
    days = np.arange(spec.warmup, panel.n_complete, step, dtype=int)
    pa = _subset_coin_panel(panel, mask_a)
    pb = _subset_coin_panel(panel, mask_b)
    wa = spec.weights_fn(pa, days, params)
    wb = spec.weights_fn(pb, days, params)
    ra = simulate_coin_weights(pa, days, wa, fee=fee, lag=lag, haircut=haircut)
    rb = simulate_coin_weights(pb, days, wb, fee=fee, lag=lag, haircut=haircut)
    ba = simulate_coin_static_ew(pa, spec.warmup, fee=fee, lag=lag, haircut=haircut)
    bb = simulate_coin_static_ew(pb, spec.warmup, fee=fee, lag=lag, haircut=haircut)

    sh_a = float(ra["metrics"]["sharpe"])
    sh_b = float(rb["metrics"]["sharpe"])
    net_a = float(ra["metrics"]["net_return"])
    net_b = float(rb["metrics"]["net_return"])
    exc_a = float(net_a - float(ba["metrics"]["net_return"]))
    exc_b = float(net_b - float(bb["metrics"]["net_return"]))
    valid = bool(ra["metrics"]["active_frac"] > 0.0 and rb["metrics"]["active_frac"] > 0.0)
    return {
        "symbol_half_a_symbols": [panel.symbols[i] for i in np.flatnonzero(mask_a)],
        "symbol_half_b_symbols": [panel.symbols[i] for i in np.flatnonzero(mask_b)],
        "symbol_half_a_sharpe": sh_a,
        "symbol_half_b_sharpe": sh_b,
        "symbol_half_a_net": net_a,
        "symbol_half_b_net": net_b,
        "symbol_half_a_excess": exc_a,
        "symbol_half_b_excess": exc_b,
        "symbol_split_valid": valid,
        "symbol_oos_pass": bool(valid and sh_a > 0.0 and sh_b > 0.0 and exc_a > 0.0 and exc_b > 0.0),
    }


def symbol_half_split_us(
    panel: UsEtfUniversePanel,
    spec: BatchPluginSpec,
    params: dict[str, Any],
    *,
    fee: float = US_BASE_FEE,
    lag: int = 1,
    seed: int = 20261207,
) -> dict[str, Any]:
    """Strictly disjoint deterministic 50/50 non-cash symbol half-split OOS check on US ETF panel."""
    ief_idx = panel.symbols.index("IEF")
    risk_idx = [i for i in range(panel.n_symbols) if i != ief_idx]
    rng = np.random.default_rng(seed)
    perm = rng.permutation(risk_idx)
    half = len(perm) // 2
    mask_a = np.zeros(panel.n_symbols, dtype=bool)
    mask_b = np.zeros(panel.n_symbols, dtype=bool)
    mask_a[perm[:half]] = True
    mask_b[perm[half:]] = True

    step = spec.step_fn(params)
    days = np.arange(spec.warmup, panel.n_complete - 2, step, dtype=int)
    pa = _subset_us_panel(panel, mask_a)
    pb = _subset_us_panel(panel, mask_b)
    wa = spec.weights_fn(pa, days, params)
    wb = spec.weights_fn(pb, days, params)
    ra = simulate_us_weights(pa, days, wa, fee=fee, lag=lag)
    rb = simulate_us_weights(pb, days, wb, fee=fee, lag=lag)
    ba = simulate_us_static_ew(pa, spec.warmup, fee=fee, lag=lag, allowed_mask=mask_a)
    bb = simulate_us_static_ew(pb, spec.warmup, fee=fee, lag=lag, allowed_mask=mask_b)

    # Active non-cash risk allocation check: single-ticker fixed plugins go 100% IEF in the other half
    risk_exp_a = float(np.mean(1.0 - wa[:, ief_idx])) if len(wa) > 0 else 0.0
    risk_exp_b = float(np.mean(1.0 - wb[:, ief_idx])) if len(wb) > 0 else 0.0
    valid = bool(risk_exp_a > 0.05 and risk_exp_b > 0.05)

    sh_a = float(ra["metrics"]["sharpe"])
    sh_b = float(rb["metrics"]["sharpe"])
    net_a = float(ra["metrics"]["net_return"])
    net_b = float(rb["metrics"]["net_return"])
    exc_a = float(net_a - float(ba["metrics"]["net_return"]))
    exc_b = float(net_b - float(bb["metrics"]["net_return"]))
    return {
        "symbol_half_a_symbols": [panel.symbols[i] for i in np.flatnonzero(mask_a)],
        "symbol_half_b_symbols": [panel.symbols[i] for i in np.flatnonzero(mask_b)],
        "symbol_half_a_risk_exposure": risk_exp_a,
        "symbol_half_b_risk_exposure": risk_exp_b,
        "symbol_half_a_sharpe": sh_a,
        "symbol_half_b_sharpe": sh_b,
        "symbol_half_a_net": net_a,
        "symbol_half_b_net": net_b,
        "symbol_half_a_excess": exc_a,
        "symbol_half_b_excess": exc_b,
        "symbol_split_valid": valid,
        "symbol_oos_pass": bool(valid and sh_a > 0.0 and sh_b > 0.0 and exc_a > 0.0 and exc_b > 0.0),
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


def _verify_cell_contract(
    cell: CellSpec,
    spec: BatchPluginSpec,
    panel: CoinUniversePanel | UsEtfUniversePanel,
) -> None:
    """Fail-closed validation guaranteeing cell_id matches evaluated panel mode, liquidity, and params."""
    if spec.market != cell.market:
        raise ValueError(f"Market mismatch for {cell.plugin}: {spec.market} != {cell.market}")
    if cell.universe_mode not in spec.supported_universe_modes:
        raise ValueError(f"Unsupported universe_mode {cell.universe_mode!r} for {cell.plugin}")
    for _field_name, _field_val in (
        ("cost_mult", cell.cost_mult),
        ("lag", cell.lag),
        ("min_qvol_usd", cell.min_qvol_usd),
        ("delist_haircut", cell.delist_haircut),
    ):
        if isinstance(_field_val, bool):
            raise TypeError(f"bool is not allowed for cell.{_field_name}: {_field_val!r}")
        if not isinstance(_field_val, (int, float, np.integer, np.floating)):
            raise TypeError(f"Non-numeric value for cell.{_field_name}: {_field_val!r}")
    if cell.cost_mult <= 0.0 or not math.isfinite(cell.cost_mult):
        raise ValueError(f"Invalid cost_mult={cell.cost_mult}")
    if cell.lag < 1 or not math.isfinite(float(cell.lag)) or float(int(cell.lag)) != float(cell.lag):
        raise ValueError(f"lag must be an integer >= 1; got {cell.lag}")
    if cell.delist_haircut < 0.0 or cell.delist_haircut >= 1.0 or not math.isfinite(cell.delist_haircut):
        raise ValueError(f"Invalid delist_haircut={cell.delist_haircut}")
    if cell.min_qvol_usd < 0.0 or not math.isfinite(cell.min_qvol_usd):
        raise ValueError(f"Invalid min_qvol_usd={cell.min_qvol_usd}")
    if not isinstance(cell.params, dict):
        raise TypeError(f"cell.params must be a dict, got {type(cell.params).__name__}")
    for req_key in spec.axes:
        if req_key not in cell.params:
            raise KeyError(f"Missing required parameter {req_key!r} for plugin {spec.name}")
        if cell.params[req_key] is None:
            raise TypeError(f"Parameter {req_key!r} for plugin {spec.name} cannot be None")
    step_val = int(spec.step_fn(cell.params))
    if step_val < 1:
        raise ValueError(f"Invalid rebalance step {step_val} for plugin {spec.name}")

    canonical = make_cell_spec(
        market=cell.market,
        plugin=cell.plugin,
        universe_mode=cell.universe_mode,
        params=cell.params,
        cost_mult=cell.cost_mult,
        lag=cell.lag,
        min_qvol_usd=cell.min_qvol_usd,
        delist_haircut=cell.delist_haircut,
    )
    if cell.cell_id != canonical.cell_id or cell.pair_key != canonical.pair_key:
        raise ValueError(
            f"Cell identity mismatch: got ({cell.cell_id}, {cell.pair_key}) "
            f"!= canonical ({canonical.cell_id}, {canonical.pair_key})"
        )

    if cell.market == "coin":
        if not isinstance(panel, CoinUniversePanel):
            raise TypeError(f"Expected CoinUniversePanel for coin cell, got {type(panel)!r}")
        if panel.mode != cell.universe_mode:
            raise ValueError(f"Panel mode {panel.mode} != cell mode {cell.universe_mode}")
        if not math.isclose(float(panel.min_qvol_usd), float(cell.min_qvol_usd), rel_tol=1e-12, abs_tol=1e-9):
            raise ValueError(
                f"Panel min_qvol_usd ({panel.min_qvol_usd}) != cell min_qvol_usd ({cell.min_qvol_usd})"
            )
        prov_liq = panel.provenance.get("min_qvol_usd")
        if prov_liq is not None and not math.isclose(float(prov_liq), float(cell.min_qvol_usd), rel_tol=1e-12, abs_tol=1e-9):
            raise ValueError(
                f"Panel provenance min_qvol_usd ({prov_liq}) != cell min_qvol_usd ({cell.min_qvol_usd})"
            )
    else:
        if not isinstance(panel, UsEtfUniversePanel):
            raise TypeError(f"Expected UsEtfUniversePanel for us_etf cell, got {type(panel)!r}")
        if panel.mode != cell.universe_mode:
            raise ValueError(f"Panel mode {panel.mode} != cell mode {cell.universe_mode}")
        if not math.isclose(float(cell.min_qvol_usd), 0.0, abs_tol=1e-12):
            raise ValueError(f"US ETF cell requires min_qvol_usd == 0.0; got {cell.min_qvol_usd}")
        if not math.isclose(float(cell.delist_haircut), 0.0, abs_tol=1e-12):
            raise ValueError(f"US ETF cell requires delist_haircut == 0.0; got {cell.delist_haircut}")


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
    _verify_cell_contract(cell, spec, panel)

    step = int(spec.step_fn(cell.params))
    if cell.market == "coin":
        assert isinstance(panel, CoinUniversePanel)
        fee = COIN_BASE_FEE * float(cell.cost_mult)
        days = np.arange(spec.warmup, panel.n_complete, step, dtype=int)
        weights = spec.weights_fn(panel, days, cell.params)
        sim = simulate_coin_weights(panel, days, weights, fee=fee, lag=cell.lag, haircut=cell.delist_haircut)
        bench = simulate_coin_static_ew(panel, spec.warmup, fee=fee, lag=cell.lag, haircut=cell.delist_haircut)
        if 0 <= panel.btc_idx < panel.n_symbols and panel.symbols[panel.btc_idx] == "BTCUSDT":
            btc_cl = panel.mark_closes[:, panel.btc_idx]
            btc_net: float | None = float(btc_cl[-1] / btc_cl[0] - 1.0)
        elif panel.btc_idx == -1:
            btc_net = None
        else:
            raise ValueError(f"Invalid btc_idx={panel.btc_idx} in evaluate_cell")
        null_stats = (
            circular_shift_null_coin(
                panel, days, weights, fee=fee, lag=cell.lag,
                n_shifts=n_null_shifts, seed=seed, haircut=cell.delist_haircut,
            )
            if n_null_shifts > 0
            else {"n_shifts": 0, "null_skipped": True, "emp_p_net": 1.0, "emp_p_sharpe": 1.0}
        )
        t_oos = (
            time_oos_split(sim["nav"], ann_factor=365.0, bench_nav=bench["nav"], dates=panel.dates, event_year=2021)
            if run_oos_checks else {}
        )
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
        oos_checks = {
            **t_oos,
            **s_oos,
            "concentration_pass": bool(sim["metrics"]["max_year_log_share"] <= 0.70),
        }
    else:
        assert isinstance(panel, UsEtfUniversePanel)
        fee = US_BASE_FEE * float(cell.cost_mult)
        days = np.arange(spec.warmup, panel.n_complete - 2, step, dtype=int)
        weights = spec.weights_fn(panel, days, cell.params)
        sim = simulate_us_weights(panel, days, weights, fee=fee, lag=cell.lag)
        bench_60_40 = simulate_us_60_40(panel, spec.warmup, fee=fee, lag=cell.lag)
        bench_ew = simulate_us_static_ew(panel, spec.warmup, fee=fee, lag=cell.lag)
        spy_cl = panel.adj_closes["SPY"].to_numpy(dtype=float)
        spy_net = float(spy_cl[-1] / spy_cl[0] - 1.0)
        null_stats = (
            circular_shift_null_us(panel, days, weights, fee=fee, lag=cell.lag, n_shifts=n_null_shifts, seed=seed)
            if n_null_shifts > 0
            else {"n_shifts": 0, "null_skipped": True, "emp_p_net": 1.0, "emp_p_sharpe": 1.0}
        )
        t_oos = (
            time_oos_split(sim["nav"], ann_factor=252.0, bench_nav=bench_60_40["nav"], dates=panel.dates, event_year=2008)
            if run_oos_checks else {}
        )
        s_oos = (
            symbol_half_split_us(panel, spec, cell.params, fee=fee, lag=cell.lag, seed=seed)
            if run_oos_checks else {}
        )
        benchmarks = {
            "static_ew_net": float(bench_ew["metrics"]["net_return"]),
            "static_ew_sharpe": float(bench_ew["metrics"]["sharpe"]),
            "static_60_40_net": float(bench_60_40["metrics"]["net_return"]),
            "static_60_40_sharpe": float(bench_60_40["metrics"]["sharpe"]),
            "btc_or_spy_net": spy_net,
            "beats_static_benchmark": bool(
                sim["metrics"]["net_return"] > bench_60_40["metrics"]["net_return"]
                and sim["metrics"]["sharpe"] > bench_60_40["metrics"]["sharpe"]
                and sim["metrics"]["net_return"] > bench_ew["metrics"]["net_return"]
                and sim["metrics"]["sharpe"] > bench_ew["metrics"]["sharpe"]
            ),
        }
        oos_checks = {
            **t_oos,
            **s_oos,
            "concentration_pass": bool(sim["metrics"]["max_year_log_share"] <= 0.70),
        }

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


def _safe_json_float(val: Any, default: float = 0.0) -> float:
    """Coerce numeric value to a finite JSON-safe float (never NaN/Inf/bool)."""
    if isinstance(val, bool):
        return default
    try:
        fval = float(val)
    except (TypeError, ValueError):
        return default
    return fval if math.isfinite(fval) else default


def _safe_json_int(val: Any, default: int = 0) -> int:
    """Coerce numeric value to a JSON-safe int (never NaN/Inf/bool)."""
    if isinstance(val, bool):
        return default
    try:
        fval = float(val)
        if not math.isfinite(fval):
            return default
        return int(val)
    except (TypeError, ValueError):
        return default


def _sanitize_json_params(params: Any) -> dict[str, Any]:
    """Return a JSON-safe dict copy of params with non-finite floats normalized to None."""
    if not isinstance(params, dict):
        return {}
    clean: dict[str, Any] = {}
    for k, v in params.items():
        if isinstance(v, (float, np.floating)) and not math.isfinite(float(v)):
            clean[str(k)] = None
        else:
            clean[str(k)] = v
    return clean


def _build_error_record(
    cell: CellSpec,
    spec: BatchPluginSpec | None,
    fee: float,
    exc: Exception,
    error_stage: str,
) -> dict[str, Any]:
    """Emit a canonical denominator-counted ERROR record safe for json.dumps(allow_nan=False)."""
    safe_fee = _safe_json_float(fee, default=0.0)
    return {
        "interface_version": INTERFACE_VERSION,
        "cell_id": str(cell.cell_id),
        "pair_key": str(cell.pair_key),
        "market": str(cell.market),
        "plugin": str(cell.plugin),
        "family_id": "" if spec is None else spec.family_id,
        "category": "" if spec is None else spec.category,
        "universe_mode": str(cell.universe_mode),
        "scope_label": "TRAIN_ONLY_NOT_G",
        "g_eligible": False,
        "survivorship_warning": (
            "SURVIVOR_ONLY_EXPLORATORY_ONLY" if cell.universe_mode == "survivor_only" else None
        ),
        "params": _sanitize_json_params(cell.params),
        "cost_mult": _safe_json_float(cell.cost_mult, default=0.0),
        "fee_bps": float(safe_fee * 10_000.0),
        "lag": _safe_json_int(cell.lag, default=0),
        "min_qvol_usd": _safe_json_float(cell.min_qvol_usd, default=0.0),
        "delist_haircut": _safe_json_float(cell.delist_haircut, default=0.0),
        "status": "ERROR",
        "error_stage": error_stage,
        "error_type": type(exc).__name__,
        "error": str(exc),
        "metrics": {
            "net_return": -1.0,
            "cagr": -1.0,
            "sharpe": 0.0,
            "mdd": 1.0,
            "calmar": 0.0,
            "trades": 0,
            "profit_factor": 0.0,
            "ev_bp": 0.0,
            "annual_turnover": 0.0,
            "active_frac": 0.0,
            "forced_delist_exits": 0,
            "max_year_log_share": 1.0,
            "skew": 0.0,
            "ex_kurt": 0.0,
            "n_obs": 0,
        },
        "benchmarks": {"beats_static_benchmark": False},
        "oos_checks": {"time_oos_pass": False, "symbol_oos_pass": False, "concentration_pass": False},
        "null_stats": {
            "n_shifts": 0,
            "n_shifts_requested": 0,
            "n_unique_possible_shifts": 0,
            "n_unique_sampled_shifts": 0,
            "min_achievable_p": 1.0,
            "null_resolution_warning": True,
            "null_enumeration": "skipped",
            "null_axis": "daily_signal_clock",
            "null_skipped": True,
            "emp_p_net": 1.0,
            "emp_p_sharpe": 1.0,
        },
        "counts_in_denominator": True,
    }


def evaluate_cell_safe(
    cell: CellSpec,
    panel: CoinUniversePanel | UsEtfUniversePanel,
    *,
    n_null_shifts: int = 1000,
    seed: int = 20261207,
    run_oos_checks: bool = True,
) -> dict[str, Any]:
    """Denominator-preserving cell wrapper capturing BOTH pre-validation and execution failures.

    Direct evaluate_cell() remains strictly fail-closed (raises on contract mismatch).
    Batch/smoke runs via evaluate_cell_safe() record every attempted cell in the denominator.
    """
    base_fee = COIN_BASE_FEE if cell.market == "coin" else US_BASE_FEE
    fee = base_fee * _safe_json_float(cell.cost_mult, default=1.0)
    spec: BatchPluginSpec | None = None
    try:
        spec = get_plugin(cell.plugin)
        _verify_cell_contract(cell, spec, panel)
        fee = base_fee * float(cell.cost_mult)
    except (KeyError, TypeError, ValueError) as exc:
        return _build_error_record(cell, spec, fee, exc, error_stage="pre_validation")
    try:
        return evaluate_cell(cell, panel, n_null_shifts=n_null_shifts, seed=seed, run_oos_checks=run_oos_checks)
    except (KeyError, TypeError, ValueError, ArithmeticError, FloatingPointError, RuntimeError) as exc:
        return _build_error_record(cell, spec, fee, exc, error_stage="execution")


def evaluate_cell_with_stress(
    base_cell: CellSpec,
    panel: CoinUniversePanel | UsEtfUniversePanel,
    *,
    n_null_shifts: int = 1000,
    seed: int = 20261207,
    run_oos_checks: bool = True,
) -> dict[str, Any]:
    """Evaluate base cell (1x cost, lag=1) together with 2x-cost and +1-bar-delay stress cells.

    All 3 evaluated cells carry counts_in_denominator=True and are returned in all_records.
    """
    if isinstance(base_cell.cost_mult, bool) or isinstance(base_cell.lag, bool):
        raise TypeError(
            f"bool is not allowed for base_cell.cost_mult/lag: "
            f"cost_mult={base_cell.cost_mult!r}, lag={base_cell.lag!r}"
        )
    if not math.isclose(base_cell.cost_mult, 1.0, abs_tol=1e-12) or int(base_cell.lag) != 1:
        raise ValueError("evaluate_cell_with_stress expects a base cell with cost_mult=1.0, lag=1")
    cost2_cell = make_cell_spec(
        market=base_cell.market,
        plugin=base_cell.plugin,
        universe_mode=base_cell.universe_mode,
        params=base_cell.params,
        cost_mult=2.0,
        lag=1,
        min_qvol_usd=base_cell.min_qvol_usd,
        delist_haircut=base_cell.delist_haircut,
    )
    lag2_cell = make_cell_spec(
        market=base_cell.market,
        plugin=base_cell.plugin,
        universe_mode=base_cell.universe_mode,
        params=base_cell.params,
        cost_mult=1.0,
        lag=2,
        min_qvol_usd=base_cell.min_qvol_usd,
        delist_haircut=base_cell.delist_haircut,
    )
    base_rec = evaluate_cell_safe(base_cell, panel, n_null_shifts=n_null_shifts, seed=seed, run_oos_checks=run_oos_checks)
    c2_rec = evaluate_cell_safe(cost2_cell, panel, n_null_shifts=n_null_shifts, seed=seed, run_oos_checks=False)
    l2_rec = evaluate_cell_safe(lag2_cell, panel, n_null_shifts=n_null_shifts, seed=seed, run_oos_checks=False)

    c2_ok = bool(
        c2_rec["status"] == "OK"
        and c2_rec["metrics"]["net_return"] > 0.0
        and c2_rec["metrics"]["sharpe"] > 0.0
        and c2_rec["benchmarks"].get("beats_static_benchmark", False)
    )
    l2_ok = bool(
        l2_rec["status"] == "OK"
        and l2_rec["metrics"]["net_return"] > 0.0
        and l2_rec["metrics"]["sharpe"] > 0.0
        and l2_rec["benchmarks"].get("beats_static_benchmark", False)
    )
    stress_retention = {
        "cost_2x_cell_id": c2_rec["cell_id"],
        "cost_2x_status": c2_rec["status"],
        "cost_2x_net": float(c2_rec["metrics"]["net_return"]),
        "cost_2x_sharpe": float(c2_rec["metrics"]["sharpe"]),
        "cost_2x_beats_static": bool(c2_rec["benchmarks"].get("beats_static_benchmark", False)),
        "cost_2x_pass": c2_ok,
        "lag_2_cell_id": l2_rec["cell_id"],
        "lag_2_status": l2_rec["status"],
        "lag_2_net": float(l2_rec["metrics"]["net_return"]),
        "lag_2_sharpe": float(l2_rec["metrics"]["sharpe"]),
        "lag_2_beats_static": bool(l2_rec["benchmarks"].get("beats_static_benchmark", False)),
        "lag_2_pass": l2_ok,
        "stress_pass": bool(c2_ok and l2_ok),
    }
    base_rec["stress_retention"] = stress_retention
    return {
        "base_record": base_rec,
        "cost_2x_record": c2_rec,
        "lag_2_record": l2_rec,
        "all_records": [base_rec, c2_rec, l2_rec],
    }
