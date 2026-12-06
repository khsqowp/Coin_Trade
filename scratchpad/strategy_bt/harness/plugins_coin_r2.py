"""Round 2 iterative crypto plugins (C15 - C24) for hx_coin.py.

Builds on Round 1 findings:
  - Expands CR-SPOT-DUALMOM (C13) outer grid (target_vol down to 0.12) & tests UM transfer (C16)
  - Expands CR-DISP-SHARPE-LS (C12) with inv-vol weighting & slower rebalance (C17), hysteresis (C18),
    BTC-residualized idiosyncratic Sharpe (C22), and funding-crowding filter (C23)
  - Tests long-only vol-targeted TSMOM on UM (C19) and Spot (C20), vol-targeted L/S breakout (C21),
    and Spot vol-targeted channel breakout (C24).
Every function is strictly causal: output at day d uses rows <= d only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from hx_coin import CoinPlugin, SignalFrame
from plugins_coin import (
    _dollar_neutral_ls,
    _ema,
    _rolling_mean,
    _rolling_std,
    _simple_returns,
)


def c15_spot_dualmom_ext(sf: SignalFrame, days: np.ndarray, lb: int, target_vol: float) -> np.ndarray:
    """C15: Outer-grid expansion of CR-SPOT-DUALMOM (target_vol 0.12..0.50, Spot 8, 2018-2023)."""
    cl = sf.closes
    N = cl.shape[1]
    mom = np.full_like(cl, np.nan)
    mom[lb:] = cl[lb:] / cl[:-lb] - 1.0
    rv = _rolling_std(_simple_returns(cl), 20) * np.sqrt(365.0)
    k = 3
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        valid = [i for i in range(N) if np.isfinite(mom[d, i]) and np.isfinite(rv[d, i]) and rv[d, i] > 0 and mom[d, i] > 0]
        if not valid:
            continue
        valid.sort(key=lambda i: (-mom[d, i], i))
        for i in valid[:k]:
            out[row_i, i] = min(1.0 / k, (target_vol / rv[d, i]) / k)
        s = out[row_i].sum()
        if s > 1.0:
            out[row_i] /= s
    return out


def c16_um_dualmom_vt(sf: SignalFrame, days: np.ndarray, lb: int, target_vol: float) -> np.ndarray:
    """C16: Dual Momentum + Vol-Target cash scaling transferred to 15 UM (long-only)."""
    cl = sf.closes
    N = cl.shape[1]
    mom = np.full_like(cl, np.nan)
    mom[lb:] = cl[lb:] / cl[:-lb] - 1.0
    rv = _rolling_std(_simple_returns(cl), 20) * np.sqrt(365.0)
    k = 4
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        valid = [i for i in range(N) if np.isfinite(mom[d, i]) and np.isfinite(rv[d, i]) and rv[d, i] > 0 and mom[d, i] > 0]
        if not valid:
            continue
        valid.sort(key=lambda i: (-mom[d, i], i))
        for i in valid[:k]:
            out[row_i, i] = min(1.0 / k, (target_vol / rv[d, i]) / k)
        s = out[row_i].sum()
        if s > 1.0:
            out[row_i] /= s
    return out


def c17_disp_sharpe_ext(sf: SignalFrame, days: np.ndarray, lb: int, _step: int) -> np.ndarray:
    """C17: Dispersion-gated cross-sectional Sharpe L/S with inv-vol weighting & slower rebalance."""
    r = _simple_returns(sf.closes)
    mu = _rolling_mean(r, lb)
    sd = _rolling_std(r, lb)
    rv20 = _rolling_std(r, 20)
    inv_vol = np.where(np.isfinite(rv20) & (rv20 > 0), 1.0 / rv20, np.nan)
    sharpe = np.where(np.isfinite(sd) & (sd > 0), mu / sd, np.nan)
    valid_cnt = np.isfinite(mu).sum(axis=1)
    disp = np.full(len(mu), np.nan, dtype=float)
    ok = valid_cnt >= 2
    if ok.any():
        disp[ok] = np.nanstd(mu[ok], axis=1)
    disp_thr = pd.Series(disp).rolling(60, min_periods=60).quantile(0.4).to_numpy(dtype=float)
    out = np.zeros((len(days), sf.closes.shape[1]), dtype=float)
    for row_i, d in enumerate(days):
        if np.isfinite(disp[d]) and np.isfinite(disp_thr[d]) and disp[d] >= disp_thr[d]:
            out[row_i] = _dollar_neutral_ls(sharpe[d], 3, inv_vol[d])
    return out


def c18_sharpe_hyst_ls(sf: SignalFrame, days: np.ndarray, lb: int, step: int) -> np.ndarray:
    """C18: Cross-sectional Sharpe L/S with rank hysteresis buffer (enter top/bot 3, hold within 5)."""
    r = _simple_returns(sf.closes)
    mu = _rolling_mean(r, lb)
    sd = _rolling_std(r, lb)
    rv20 = _rolling_std(r, 20)
    inv_vol = np.where(np.isfinite(rv20) & (rv20 > 0), 1.0 / rv20, np.nan)
    sharpe = np.where(np.isfinite(sd) & (sd > 0), mu / sd, np.nan)
    T, N = sf.closes.shape
    k_in, k_out = 3, 5
    longs: list[int] = []
    shorts: list[int] = []
    daily_w = np.zeros((T, N), dtype=float)
    rebal_days = set(range(50, T, step))
    last_w = np.zeros(N, dtype=float)
    for d in range(50, T):
        if d in rebal_days:
            s = sharpe[d]
            iv = inv_vol[d]
            valid = [i for i in range(N) if np.isfinite(s[i]) and np.isfinite(iv[i]) and iv[i] > 0]
            if len(valid) < 2 * k_in:
                longs, shorts = [], []
                last_w = np.zeros(N, dtype=float)
            else:
                order_desc = sorted(valid, key=lambda i: (-s[i], i))
                top_out = set(order_desc[:k_out])
                bot_out = set(order_desc[-k_out:])
                longs = [i for i in longs if i in top_out]
                shorts = [i for i in shorts if i in bot_out]
                for i in order_desc:
                    if len(longs) >= k_in:
                        break
                    if i not in longs and i not in shorts:
                        longs.append(i)
                for i in reversed(order_desc):
                    if len(shorts) >= k_in:
                        break
                    if i not in shorts and i not in longs:
                        shorts.append(i)
                w = np.zeros(N, dtype=float)
                if longs and shorts:
                    vl = iv[longs]
                    vs = iv[shorts]
                    w[longs] = 0.5 * vl / vl.sum()
                    w[shorts] = -0.5 * vs / vs.sum()
                last_w = w
        daily_w[d] = last_w
    return daily_w[days]


def c19_um_tsmom_vt_lo(sf: SignalFrame, days: np.ndarray, fast: int, slow: int) -> np.ndarray:
    """C19: Long-only multi-asset vol-targeted EMA trend on 15 UM (cash when EMA_fast <= EMA_slow)."""
    cl = sf.closes
    N = cl.shape[1]
    ema_f = _ema(cl, fast)
    ema_s = _ema(cl, slow)
    rv = _rolling_std(_simple_returns(cl), 20) * np.sqrt(365.0)
    target_vol = 0.25
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        w = np.zeros(N, dtype=float)
        for i in range(N):
            if np.isfinite(ema_f[d, i]) and np.isfinite(ema_s[d, i]) and np.isfinite(rv[d, i]) and rv[d, i] > 0:
                if ema_f[d, i] > ema_s[d, i]:
                    w[i] = min(1.0 / N, (target_vol / rv[d, i]) / N)
        s = w.sum()
        if s > 1.0:
            w /= s
        out[row_i] = w
    return out


def c20_spot_tsmom_vt(sf: SignalFrame, days: np.ndarray, ma_len: int, target_vol: float) -> np.ndarray:
    """C20: Spot 8-coin (2018-2023) pure time-series SMA trend + vol-target cash scaling (long-only)."""
    cl = sf.closes
    N = cl.shape[1]
    sma = _rolling_mean(cl, ma_len)
    rv = _rolling_std(_simple_returns(cl), 20) * np.sqrt(365.0)
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        w = np.zeros(N, dtype=float)
        for i in range(N):
            if np.isfinite(sma[d, i]) and np.isfinite(rv[d, i]) and rv[d, i] > 0 and cl[d, i] > sma[d, i]:
                w[i] = min(1.0 / N, (target_vol / rv[d, i]) / N)
        s = w.sum()
        if s > 1.0:
            w /= s
        out[row_i] = w
    return out


def c21_vol_breakout_vt(sf: SignalFrame, days: np.ndarray, entry_lb: int, exit_lb: int) -> np.ndarray:
    """C21: Vol-targeted L/S Donchian channel breakout across all 15 UM (no BTC hedge leg)."""
    T, N = sf.closes.shape
    cl, hi, lo = sf.closes, sf.highs, sf.lows
    rv = _rolling_std(_simple_returns(cl), 20) * np.sqrt(365.0)
    target_vol = 0.25
    pos = np.zeros(N, dtype=np.int8)
    daily_w = np.zeros((T, N), dtype=float)
    start = max(entry_lb, exit_lb, 25)
    for t in range(start, T):
        ex_lo = lo[t - exit_lb : t].min(axis=0)
        ex_hi = hi[t - exit_lb : t].max(axis=0)
        ch_hi = hi[t - entry_lb : t].max(axis=0)
        ch_lo = lo[t - entry_lb : t].min(axis=0)
        for i in range(N):
            if pos[i] == 1 and cl[t, i] < ex_lo[i]:
                pos[i] = 0
            elif pos[i] == -1 and cl[t, i] > ex_hi[i]:
                pos[i] = 0
            if pos[i] == 0:
                if cl[t, i] > ch_hi[i]:
                    pos[i] = 1
                elif cl[t, i] < ch_lo[i]:
                    pos[i] = -1
        w = np.zeros(N, dtype=float)
        for i in range(N):
            if pos[i] != 0 and np.isfinite(rv[t, i]) and rv[t, i] > 0:
                w[i] = pos[i] * min(1.0 / 6.0, (target_vol / rv[t, i]) / N)
        gross = float(np.abs(w).sum())
        if gross > 1.0:
            w /= gross
        daily_w[t] = w
    return daily_w[days]


def c22_resid_sharpe_ls(sf: SignalFrame, days: np.ndarray, lb: int, _step: int) -> np.ndarray:
    """C22: BTC-residualized idiosyncratic Sharpe cross-sectional L/S on 14 UM alts."""
    r = _simple_returns(sf.closes)
    T, N = r.shape
    btc = sf.btc_idx
    alts = [i for i in range(N) if i != btc]
    rv20 = _rolling_std(r, 20)
    inv_vol = np.where(np.isfinite(rv20) & (rv20 > 0), 1.0 / rv20, np.nan)
    beta_win = 60
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        if d < max(beta_win, lb) + 1:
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
        out[row_i] = _dollar_neutral_ls(scores, 3, inv_vol[d])
    return out


def c23_fund_filtered_sharpe_ls(sf: SignalFrame, days: np.ndarray, lb: int, _step: int) -> np.ndarray:
    """C23: Cross-sectional Sharpe L/S excluding crowded funding extremes (top/bottom 3 by 7d funding)."""
    r = _simple_returns(sf.closes)
    mu = _rolling_mean(r, lb)
    sd = _rolling_std(r, lb)
    rv20 = _rolling_std(r, 20)
    inv_vol = np.where(np.isfinite(rv20) & (rv20 > 0), 1.0 / rv20, np.nan)
    sharpe = np.where(np.isfinite(sd) & (sd > 0), mu / sd, np.nan)
    f7 = _rolling_mean(sf.funding, 7)
    N = sf.closes.shape[1]
    k = 3
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        s = sharpe[d]
        iv = inv_vol[d]
        f = f7[d]
        valid = [i for i in range(N) if np.isfinite(s[i]) and np.isfinite(iv[i]) and iv[i] > 0 and np.isfinite(f[i])]
        if len(valid) < 2 * k + 4:
            continue
        f_order = sorted(valid, key=lambda i: (f[i], i))
        crowded_short = set(f_order[:3])
        crowded_long = set(f_order[-3:])
        long_pool = sorted([i for i in valid if i not in crowded_long], key=lambda i: (-s[i], i))
        short_pool = sorted([i for i in valid if i not in crowded_short], key=lambda i: (s[i], i))
        longs = long_pool[:k]
        shorts = [i for i in short_pool if i not in longs][:k]
        if len(longs) == k and len(shorts) == k:
            w = np.zeros(N, dtype=float)
            vl, vs = iv[longs], iv[shorts]
            w[longs] = 0.5 * vl / vl.sum()
            w[shorts] = -0.5 * vs / vs.sum()
            out[row_i] = w
    return out


def c24_spot_breakout_vt(sf: SignalFrame, days: np.ndarray, entry_lb: int, target_vol: float) -> np.ndarray:
    """C24: Spot 8-coin (2018-2023) Donchian breakout + vol-target sizing (long-only)."""
    T, N = sf.closes.shape
    cl, hi, lo = sf.closes, sf.highs, sf.lows
    rv = _rolling_std(_simple_returns(cl), 20) * np.sqrt(365.0)
    exit_lb = max(7, entry_lb // 2)
    in_pos = np.zeros(N, dtype=bool)
    daily_w = np.zeros((T, N), dtype=float)
    start = max(entry_lb, 25)
    for t in range(start, T):
        ex_lo = lo[t - exit_lb : t].min(axis=0)
        ch_hi = hi[t - entry_lb : t].max(axis=0)
        for i in range(N):
            if in_pos[i] and cl[t, i] < ex_lo[i]:
                in_pos[i] = False
            elif not in_pos[i] and cl[t, i] > ch_hi[i]:
                in_pos[i] = True
        w = np.zeros(N, dtype=float)
        for i in range(N):
            if in_pos[i] and np.isfinite(rv[t, i]) and rv[t, i] > 0:
                w[i] = min(1.0 / 4.0, (target_vol / rv[t, i]) / N)
        s = w.sum()
        if s > 1.0:
            w /= s
        daily_w[t] = w
    return daily_w[days]


PLUGINS = [
    CoinPlugin("CR-SPOT-DUALMOM-EXT", "C15", ((10, 14, 21, 30, 45), (0.12, 0.18, 0.25, 0.35, 0.50)), ("lookback", "target_vol"), 50, lambda a, b: 5, c15_spot_dualmom_ext, mode="weights", universe="spot", long_only=True),
    CoinPlugin("CR-UM-DUALMOM-VT", "C16", ((14, 21, 30, 45), (0.15, 0.22, 0.30, 0.45)), ("lookback", "target_vol"), 50, lambda a, b: 5, c16_um_dualmom_vt, mode="weights", universe="um", long_only=True),
    CoinPlugin("CR-DISP-SHARPE-EXT", "C17", ((18, 24, 30, 40, 50), (5, 7, 10, 14)), ("lookback", "rebal_step"), 115, lambda a, b: b, c17_disp_sharpe_ext, mode="weights", universe="um"),
    CoinPlugin("CR-SHARPE-HYST-LS", "C18", ((14, 21, 30, 45), (3, 5, 7, 10)), ("lookback", "rebal_step"), 50, lambda a, b: b, c18_sharpe_hyst_ls, mode="weights", universe="um"),
    CoinPlugin("CR-UM-TSMOM-VT-LO", "C19", ((5, 10, 20), (25, 45, 75, 110)), ("fast", "slow"), 115, lambda a, b: 3, c19_um_tsmom_vt_lo, mode="weights", universe="um", long_only=True),
    CoinPlugin("CR-SPOT-TSMOM-VT", "C20", ((15, 25, 40, 60, 90), (0.15, 0.25, 0.40)), ("ma_len", "target_vol"), 95, lambda a, b: 3, c20_spot_tsmom_vt, mode="weights", universe="spot", long_only=True),
    CoinPlugin("CR-VOL-BREAKOUT-VT", "C21", ((15, 25, 40, 60), (7, 14, 21)), ("entry_lb", "exit_lb"), 65, lambda a, b: 1, c21_vol_breakout_vt, mode="weights", universe="um"),
    CoinPlugin("CR-RESID-SHARPE-LS", "C22", ((14, 21, 30, 45), (5, 7, 10)), ("lookback", "rebal_step"), 65, lambda a, b: b, c22_resid_sharpe_ls, mode="weights", universe="um"),
    CoinPlugin("CR-FUND-FILT-SHARPE", "C23", ((14, 21, 30, 45), (5, 7, 10)), ("lookback", "rebal_step"), 50, lambda a, b: b, c23_fund_filtered_sharpe_ls, mode="weights", universe="um"),
    CoinPlugin("CR-SPOT-BREAKOUT-VT", "C24", ((14, 21, 30, 45), (0.15, 0.25, 0.35)), ("entry_lb", "target_vol"), 50, lambda a, b: 1, c24_spot_breakout_vt, mode="weights", universe="spot", long_only=True),
]
