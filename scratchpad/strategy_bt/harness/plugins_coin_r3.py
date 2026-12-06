"""Round 3 targeted refinement plugins (C25 - C28) for hx_coin.py.

Focuses on the two strongest structural findings from Rounds 1-2:
  1. Market-neutral dispersion-gated cross-sectional Sharpe L/S (c37 ~ 0.2, c06 ~ 0.25, cbtc ~ 0.0):
     - C25: Dispersion-gated BTC-residualized Sharpe L/S (combines C12 gate + C22 residual Sharpe)
     - C26: Equal-weighted dispersion-gated Sharpe L/S outer rebalance grid (lb x step)
  2. Volatility-targeted Dual Momentum with cash scaling (2018+2022 bear protection):
     - C27: UM 15-coin Sharpe-ranked Dual Momentum + Vol-Target
     - C28: Spot 8-coin Sharpe-ranked Dual Momentum + Vol-Target (2018-2023)
Every function is strictly causal: output at day d uses rows <= d only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from hx_coin import CoinPlugin, SignalFrame
from plugins_coin import (
    _dollar_neutral_ls,
    _rolling_mean,
    _rolling_std,
    _simple_returns,
)


def _disp_mask(mu: np.ndarray, disp_pct: float) -> np.ndarray:
    valid_cnt = np.isfinite(mu).sum(axis=1)
    disp = np.full(len(mu), np.nan, dtype=float)
    ok = valid_cnt >= 2
    if ok.any():
        disp[ok] = np.nanstd(mu[ok], axis=1)
    thr = pd.Series(disp).rolling(60, min_periods=60).quantile(disp_pct).to_numpy(dtype=float)
    return np.isfinite(disp) & np.isfinite(thr) & (disp >= thr)


def c25_disp_resid_sharpe_ls(sf: SignalFrame, days: np.ndarray, lb: int, disp_pct: float) -> np.ndarray:
    """C25: Dispersion-gated BTC-residualized idiosyncratic Sharpe L/S (14 UM alts, equal-weighted)."""
    r = _simple_returns(sf.closes)
    T, N = r.shape
    btc = sf.btc_idx
    alts = [i for i in range(N) if i != btc]
    mu_alt = _rolling_mean(r[:, alts], lb)
    active = _disp_mask(mu_alt, disp_pct) if disp_pct > 0 else np.ones(T, dtype=bool)
    beta_win = 60
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        if d < max(beta_win, lb) + 1 or not active[d]:
            continue
        x = r[d - beta_win + 1 : d + 1, btc]
        if not np.isfinite(x).all():
            continue
        vx = float(np.var(x, ddof=1))
        if not np.isfinite(vx) or vx <= 0:
            continue
        xc = x - x.mean()
        scores = np.full(N, np.nan, dtype=float)
        for i in alts:
            y = r[d - beta_win + 1 : d + 1, i]
            if not np.isfinite(y).all():
                continue
            beta = float(np.clip(np.dot(xc, y - y.mean()) / ((beta_win - 1) * vx), -2.0, 2.0))
            resid = r[d - lb + 1 : d + 1, i] - beta * r[d - lb + 1 : d + 1, btc]
            sd = float(np.std(resid, ddof=1))
            if np.isfinite(sd) and sd > 0:
                scores[i] = float(np.mean(resid) / sd)
        out[row_i] = _dollar_neutral_ls(scores, 3, None)
    return out


def c26_disp_sharpe_eq_ext(sf: SignalFrame, days: np.ndarray, lb: int, _step: int) -> np.ndarray:
    """C26: Equal-weighted dispersion-gated Sharpe L/S (lb x rebal_step outer grid, disp_pct=0.4)."""
    r = _simple_returns(sf.closes)
    mu = _rolling_mean(r, lb)
    sd = _rolling_std(r, lb)
    sharpe = np.where(np.isfinite(sd) & (sd > 0), mu / sd, np.nan)
    active = _disp_mask(mu, 0.4)
    out = np.zeros((len(days), sf.closes.shape[1]), dtype=float)
    for row_i, d in enumerate(days):
        if active[d]:
            out[row_i] = _dollar_neutral_ls(sharpe[d], 3, None)
    return out


def _sharpe_dualmom_vt(sf: SignalFrame, days: np.ndarray, lb: int, target_vol: float, k: int) -> np.ndarray:
    r = _simple_returns(sf.closes)
    mu = _rolling_mean(r, lb)
    sd = _rolling_std(r, lb)
    sharpe = np.where(np.isfinite(sd) & (sd > 0), mu / sd, np.nan)
    rv = _rolling_std(r, 20) * np.sqrt(365.0)
    N = sf.closes.shape[1]
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        valid = [i for i in range(N) if np.isfinite(sharpe[d, i]) and np.isfinite(rv[d, i]) and rv[d, i] > 0 and sharpe[d, i] > 0]
        if not valid:
            continue
        valid.sort(key=lambda i: (-sharpe[d, i], i))
        for i in valid[:k]:
            out[row_i, i] = min(1.0 / k, (target_vol / rv[d, i]) / k)
        s = out[row_i].sum()
        if s > 1.0:
            out[row_i] /= s
    return out


def c27_um_sharpe_dualmom_vt(sf: SignalFrame, days: np.ndarray, lb: int, target_vol: float) -> np.ndarray:
    """C27: UM 15-coin Sharpe-ranked Dual Momentum + Vol-Target cash scaling (long-only)."""
    return _sharpe_dualmom_vt(sf, days, lb, target_vol, k=4)


def c28_spot_sharpe_dualmom_vt(sf: SignalFrame, days: np.ndarray, lb: int, target_vol: float) -> np.ndarray:
    """C28: Spot 8-coin (2018-2023) Sharpe-ranked Dual Momentum + Vol-Target cash scaling (long-only)."""
    return _sharpe_dualmom_vt(sf, days, lb, target_vol, k=3)


PLUGINS = [
    CoinPlugin("CR-DISP-RESID-SHARPE", "C25", ((18, 25, 32, 45), (0.0, 0.3, 0.5)), ("lookback", "disp_pct"), 110, lambda a, b: 7, c25_disp_resid_sharpe_ls, mode="weights", universe="um"),
    CoinPlugin("CR-DISP-SHARPE-EQ-EXT", "C26", ((20, 25, 30, 35, 45), (5, 7, 10)), ("lookback", "rebal_step"), 110, lambda a, b: b, c26_disp_sharpe_eq_ext, mode="weights", universe="um"),
    CoinPlugin("CR-UM-SHARPE-DUALMOM", "C27", ((14, 21, 30, 45), (0.15, 0.22, 0.30, 0.40)), ("lookback", "target_vol"), 50, lambda a, b: 5, c27_um_sharpe_dualmom_vt, mode="weights", universe="um", long_only=True),
    CoinPlugin("CR-SPOT-SHARPE-DUALMOM", "C28", ((14, 21, 30, 45), (0.15, 0.22, 0.30, 0.40)), ("lookback", "target_vol"), 50, lambda a, b: 5, c28_spot_sharpe_dualmom_vt, mode="weights", universe="spot", long_only=True),
]
