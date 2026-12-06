"""Crypto family plugins for hx_coin.py.

Every plugin function MUST be strictly causal: output at day d uses rows <= d only.
REF_PLUGINS reproduces frozen NEWI-37 and NEWI-06 for exact parity verification.
PLUGINS contains exploratory crypto families targeting low correlation with I37-05 & I06-05.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import hx_coin as H
from hx_coin import CoinPlugin, SignalFrame, lane_p, lane_s


# ---------------------------------------------------------------------------
# Reference parity plugins (frozen NEWI-37 & NEWI-06)
# ---------------------------------------------------------------------------
def ref_newi37(sf: SignalFrame, breakout_days: int, exit_days: int):
    return lane_p.signals_newi37(sf.highs, sf.lows, sf.closes, breakout_days, exit_days)


def ref_newi06(sf: SignalFrame, vol_accel_min: float, ami_ratio_max: float):
    return lane_s.signals_newi06(sf.highs, sf.lows, sf.closes, sf.qvol_eff, vol_accel_min, ami_ratio_max)


REF_PLUGINS = [
    CoinPlugin(
        "NEWI-37", "I37", ((15, 25, 40), (5, 10, 14)), ("breakout_days", "exit_days"),
        60, lambda a, b: 1, ref_newi37, mode="um_paired", universe="um",
    ),
    CoinPlugin(
        "NEWI-06", "I06", ((1.10, 1.25, 1.50), (0.70, 0.85, 1.00)), ("vol_accel_min", "ami_ratio_max"),
        30, lambda a, b: 1, ref_newi06, mode="um_long", universe="um",
    ),
]


# ---------------------------------------------------------------------------
# Causal indicator helpers (all strictly <= t)
# ---------------------------------------------------------------------------
def _log_returns(closes: np.ndarray) -> np.ndarray:
    r = np.full_like(closes, np.nan, dtype=float)
    r[1:] = np.log(closes[1:] / closes[:-1])
    return r


def _simple_returns(closes: np.ndarray) -> np.ndarray:
    r = np.full_like(closes, np.nan, dtype=float)
    r[1:] = closes[1:] / closes[:-1] - 1.0
    return r


def _rolling_mean(arr: np.ndarray, win: int) -> np.ndarray:
    return pd.DataFrame(arr).rolling(win, min_periods=win).mean().to_numpy(dtype=float)


def _rolling_std(arr: np.ndarray, win: int) -> np.ndarray:
    return pd.DataFrame(arr).rolling(win, min_periods=win).std(ddof=1).to_numpy(dtype=float)


def _rolling_max(arr: np.ndarray, win: int) -> np.ndarray:
    return pd.DataFrame(arr).rolling(win, min_periods=win).max().to_numpy(dtype=float)


def _rolling_min(arr: np.ndarray, win: int) -> np.ndarray:
    return pd.DataFrame(arr).rolling(win, min_periods=win).min().to_numpy(dtype=float)


def _ema(arr: np.ndarray, span: int) -> np.ndarray:
    return pd.DataFrame(arr).ewm(span=span, adjust=False, min_periods=span).mean().to_numpy(dtype=float)


def _rsi(closes: np.ndarray, win: int) -> np.ndarray:
    diff = np.diff(closes, axis=0, prepend=np.nan)
    up = np.where(np.isfinite(diff), np.maximum(diff, 0.0), np.nan)
    dn = np.where(np.isfinite(diff), np.maximum(-diff, 0.0), np.nan)
    avg_up = _rolling_mean(up, win)
    avg_dn = _rolling_mean(dn, win)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = np.where(avg_dn > 0, avg_up / avg_dn, np.where(avg_up > 0, 1e9, 1.0))
    out = 100.0 - 100.0 / (1.0 + rs)
    out[~np.isfinite(avg_up) | ~np.isfinite(avg_dn)] = np.nan
    return out


def _dollar_neutral_ls(scores_row: np.ndarray, k: int, inv_vol: np.ndarray | None = None) -> np.ndarray:
    """Long top-k, short bottom-k with 0.5 long + 0.5 short = 1.0 gross exposure."""
    n = len(scores_row)
    w = np.zeros(n, dtype=float)
    valid = np.where(np.isfinite(scores_row) & (inv_vol > 0 if inv_vol is not None else True))[0]
    if len(valid) < 2 * k:
        return w
    # Stable deterministic tie-break by index
    order = sorted(valid.tolist(), key=lambda i: (scores_row[i], i))
    shorts = order[:k]
    longs = order[-k:]
    if inv_vol is None:
        w[longs] = 0.5 / k
        w[shorts] = -0.5 / k
    else:
        vl = inv_vol[longs]
        vs = inv_vol[shorts]
        w[longs] = 0.5 * vl / vl.sum()
        w[shorts] = -0.5 * vs / vs.sum()
    return w


# ---------------------------------------------------------------------------
# New exploratory crypto families (C01 - C14)
# ---------------------------------------------------------------------------
def c01_xsmom_dn(sf: SignalFrame, days: np.ndarray, lb: int, k: int) -> np.ndarray:
    """C01: Dollar-neutral cross-sectional momentum (inv-vol weighted)."""
    cl = sf.closes
    mom = np.full_like(cl, np.nan)
    mom[lb:] = cl[lb:] / cl[:-lb] - 1.0
    rv = _rolling_std(_simple_returns(cl), 20)
    inv_vol = np.where(np.isfinite(rv) & (rv > 0), 1.0 / rv, np.nan)
    return np.array([_dollar_neutral_ls(mom[d], k, inv_vol[d]) for d in days])


def c02_xsrev_dn(sf: SignalFrame, days: np.ndarray, lb: int, _step: int) -> np.ndarray:
    """C02: Dollar-neutral short-term cross-sectional reversal (long losers, short winners)."""
    cl = sf.closes
    ret = np.full_like(cl, np.nan)
    ret[lb:] = -(cl[lb:] / cl[:-lb] - 1.0)  # negate so losers rank highest
    rv = _rolling_std(_simple_returns(cl), 20)
    inv_vol = np.where(np.isfinite(rv) & (rv > 0), 1.0 / rv, np.nan)
    return np.array([_dollar_neutral_ls(ret[d], 3, inv_vol[d]) for d in days])


def c03_skipmom_dn(sf: SignalFrame, days: np.ndarray, lb: int, skip: int) -> np.ndarray:
    """C03: Skip-recent cross-sectional momentum (t-lb to t-skip, avoiding short-term reversal)."""
    cl = sf.closes
    score = np.full_like(cl, np.nan)
    score[lb:] = cl[lb - skip : len(cl) - skip] / cl[:-lb] - 1.0
    rv = _rolling_std(_simple_returns(cl), 20)
    inv_vol = np.where(np.isfinite(rv) & (rv > 0), 1.0 / rv, np.nan)
    return np.array([_dollar_neutral_ls(score[d], 3, inv_vol[d]) for d in days])


def c04_high_anchor_dn(sf: SignalFrame, days: np.ndarray, lb: int, k: int) -> np.ndarray:
    """C04: Distance-to-rolling-high anchoring (George-Hwang) dollar-neutral L/S."""
    hi = _rolling_max(sf.highs, lb)
    score = np.where(np.isfinite(hi) & (hi > 0), sf.closes / hi, np.nan)
    rv = _rolling_std(_simple_returns(sf.closes), 20)
    inv_vol = np.where(np.isfinite(rv) & (rv > 0), 1.0 / rv, np.nan)
    return np.array([_dollar_neutral_ls(score[d], k, inv_vol[d]) for d in days])


def c05_lowvol_ls(sf: SignalFrame, days: np.ndarray, vol_win: int, k: int) -> np.ndarray:
    """C05: Low-volatility vs high-volatility defensive dollar-neutral L/S (BAB)."""
    rv = _rolling_std(_simple_returns(sf.closes), vol_win)
    score = np.where(np.isfinite(rv) & (rv > 0), -rv, np.nan)
    return np.array([_dollar_neutral_ls(score[d], k, None) for d in days])


def c06_short_breakdown(sf: SignalFrame, days: np.ndarray, bd_lb: int, btc_ma: int) -> np.ndarray:
    """C06: Short-only Donchian breakdown (optional BTC bear filter), cash in bull markets."""
    T, N = sf.closes.shape
    cl, hi, lo = sf.closes, sf.highs, sf.lows
    exit_lb = max(5, bd_lb // 2)
    btc_sma = _rolling_mean(cl[:, sf.btc_idx : sf.btc_idx + 1], btc_ma)[:, 0] if btc_ma > 0 else None
    in_short = np.zeros(N, dtype=bool)
    daily_w = np.zeros((T, N), dtype=float)
    k_max = 5
    for t in range(max(bd_lb, btc_ma, 20), T):
        ex_hi = hi[t - exit_lb : t].max(axis=0)
        ch_lo = lo[t - bd_lb : t].min(axis=0)
        bear_ok = True if btc_sma is None else bool(np.isfinite(btc_sma[t]) and cl[t, sf.btc_idx] < btc_sma[t])
        # Exit first
        for i in range(N):
            if in_short[i] and (cl[t, i] > ex_hi[i] or not bear_ok):
                in_short[i] = False
        # Entry
        if bear_ok:
            slots = k_max - int(in_short.sum())
            if slots > 0:
                cands = []
                for i in range(N):
                    if not in_short[i] and cl[t, i] < ch_lo[i]:
                        strength = (ch_lo[i] - cl[t, i]) / ch_lo[i]
                        cands.append((-float(strength), i))
                cands.sort()
                for _, i in cands[:slots]:
                    in_short[i] = True
        if in_short.any():
            daily_w[t, in_short] = -1.0 / k_max
    return daily_w[days]


def c07_btc_relstr(sf: SignalFrame, days: np.ndarray, lb: int, k: int) -> np.ndarray:
    """C07: Risk-adjusted Alt-vs-BTC relative strength long-only rotation + cash filter."""
    cl = sf.closes
    N = cl.shape[1]
    ret = np.full_like(cl, np.nan)
    ret[lb:] = cl[lb:] / cl[:-lb] - 1.0
    rv = _rolling_std(_simple_returns(cl), 20)
    btc_ret = ret[:, sf.btc_idx : sf.btc_idx + 1]
    score = np.where(np.isfinite(rv) & (rv > 0), (ret - btc_ret) / rv, np.nan)
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        s = score[d]
        r = ret[d]
        valid = [i for i in range(N) if np.isfinite(s[i]) and np.isfinite(r[i]) and r[i] > 0]
        if not valid:
            continue
        valid.sort(key=lambda i: (-s[i], i))
        chosen = valid[:k]
        out[row_i, chosen] = 1.0 / k
    return out


def c08_ibs_mr(sf: SignalFrame, days: np.ndarray, ibs_win: int, k: int) -> np.ndarray:
    """C08: Internal Bar Strength (IBS) daily candle-position mean reversion (dollar-neutral)."""
    rng = sf.highs - sf.lows
    ibs = np.where(rng > 0, (sf.closes - sf.lows) / rng, 0.5)
    ibs_ma = _rolling_mean(ibs, ibs_win) if ibs_win > 1 else ibs
    score = -ibs_ma  # long low IBS, short high IBS
    return np.array([_dollar_neutral_ls(score[d], k, None) for d in days])


def c09_vol_squeeze_ls(sf: SignalFrame, days: np.ndarray, ch_days: int, sq_thr: float) -> np.ndarray:
    """C09: Volatility contraction squeeze + directional breakout L/S across all 15 UM coins."""
    T, N = sf.closes.shape
    cl, hi, lo = sf.closes, sf.highs, sf.lows
    r = _simple_returns(cl)
    rv_short = _rolling_std(r, 10)
    rv_long = _rolling_std(r, 40)
    exit_lb = max(5, ch_days // 2)
    pos = np.zeros(N, dtype=np.int8)
    daily_w = np.zeros((T, N), dtype=float)
    k_max = 6
    for t in range(max(45, ch_days), T):
        ex_lo = lo[t - exit_lb : t].min(axis=0)
        ex_hi = hi[t - exit_lb : t].max(axis=0)
        ch_hi = hi[t - ch_days : t].max(axis=0)
        ch_lo = lo[t - ch_days : t].min(axis=0)
        for i in range(N):
            if pos[i] == 1 and cl[t, i] < ex_lo[i]:
                pos[i] = 0
            elif pos[i] == -1 and cl[t, i] > ex_hi[i]:
                pos[i] = 0
        slots = k_max - int(np.count_nonzero(pos))
        if slots > 0:
            cands = []
            for i in range(N):
                if pos[i] != 0:
                    continue
                if not (np.isfinite(rv_short[t - 1, i]) and np.isfinite(rv_long[t - 1, i]) and rv_long[t - 1, i] > 0):
                    continue
                # Squeeze measured on prior day (before breakout expansion)
                if rv_short[t - 1, i] / rv_long[t - 1, i] > sq_thr:
                    continue
                if cl[t, i] > ch_hi[i]:
                    cands.append((-(cl[t, i] / ch_hi[i] - 1.0), i, 1))
                elif cl[t, i] < ch_lo[i]:
                    cands.append((-(1.0 - cl[t, i] / ch_lo[i]), i, -1))
            cands.sort()
            for _, i, d_sign in cands[:slots]:
                pos[i] = d_sign
        if np.any(pos != 0):
            daily_w[t] = pos.astype(float) / k_max
    return daily_w[days]


def c10_vol_climax_fade(sf: SignalFrame, days: np.ndarray, vol_win: int, thr: float) -> np.ndarray:
    """C10: Volume-climax exhaustion fade (short parabolic surges, long panic dumps)."""
    cl = sf.closes
    N = cl.shape[1]
    r = _simple_returns(cl)
    rv = _rolling_std(r, vol_win)
    qv_ma = _rolling_mean(sf.qvol_eff, vol_win)
    z_ret = np.where(np.isfinite(rv) & (rv > 0), r / rv, np.nan)
    vol_ratio = np.where(np.isfinite(qv_ma) & (qv_ma > 0) & np.isfinite(sf.qvol_eff), sf.qvol_eff / qv_ma, np.nan)
    climax = np.where(np.isfinite(z_ret) & np.isfinite(vol_ratio) & (vol_ratio > 1.0), z_ret * np.log(vol_ratio), 0.0)
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        c = climax[d]
        longs = [i for i in range(N) if np.isfinite(c[i]) and c[i] <= -thr]
        shorts = [i for i in range(N) if np.isfinite(c[i]) and c[i] >= thr]
        if not longs and not shorts:
            continue
        k_cap = 5
        w = np.zeros(N, dtype=float)
        if longs:
            longs.sort(key=lambda i: (c[i], i))
            sel = longs[:k_cap]
            w[sel] = 0.5 / len(sel) if shorts else min(1.0, len(sel) / k_cap) / len(sel)
        if shorts:
            shorts.sort(key=lambda i: (-c[i], i))
            sel = shorts[:k_cap]
            w[sel] = -0.5 / len(sel) if longs else -min(1.0, len(sel) / k_cap) / len(sel)
        out[row_i] = w
    return out


def c11_tsmom_voltarget(sf: SignalFrame, days: np.ndarray, fast: int, slow: int) -> np.ndarray:
    """C11: Multi-asset vol-targeted time-series momentum (EMA cross L/S across 15 UM)."""
    cl = sf.closes
    N = cl.shape[1]
    ema_f = _ema(cl, fast)
    ema_s = _ema(cl, slow)
    rv = _rolling_std(_simple_returns(cl), 20) * np.sqrt(365.0)
    target_vol = 0.40
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        w = np.zeros(N, dtype=float)
        for i in range(N):
            if np.isfinite(ema_f[d, i]) and np.isfinite(ema_s[d, i]) and np.isfinite(rv[d, i]) and rv[d, i] > 0:
                sgn = 1.0 if ema_f[d, i] > ema_s[d, i] else -1.0
                w[i] = sgn * min(1.5, target_vol / rv[d, i]) / N
        gross = float(np.abs(w).sum())
        if gross > 1.0:
            w /= gross
        out[row_i] = w
    return out


def c12_disp_sharpe_ls(sf: SignalFrame, days: np.ndarray, lb: int, disp_pct: float) -> np.ndarray:
    """C12: Dispersion-gated cross-sectional Sharpe momentum (dollar-neutral L/S, cash in low-dispersion)."""
    r = _simple_returns(sf.closes)
    mu = _rolling_mean(r, lb)
    sd = _rolling_std(r, lb)
    sharpe = np.where(np.isfinite(sd) & (sd > 0), mu / sd, np.nan)
    # Cross-sectional dispersion of rolling returns
    with np.errstate(invalid="ignore"):
        valid_cnt = np.isfinite(mu).sum(axis=1)
        disp = np.full(len(mu), np.nan, dtype=float)
        ok = valid_cnt >= 2
        if ok.any():
            disp[ok] = np.nanstd(mu[ok], axis=1)
    disp_s = pd.Series(disp)
    disp_thr = disp_s.rolling(60, min_periods=60).quantile(disp_pct).to_numpy(dtype=float) if disp_pct > 0 else np.full(len(disp), -1.0)
    out = np.zeros((len(days), sf.closes.shape[1]), dtype=float)
    for row_i, d in enumerate(days):
        if np.isfinite(disp[d]) and np.isfinite(disp_thr[d]) and disp[d] >= disp_thr[d]:
            out[row_i] = _dollar_neutral_ls(sharpe[d], 3, None)
    return out


def c13_spot_dualmom_vt(sf: SignalFrame, days: np.ndarray, lb: int, target_vol: float) -> np.ndarray:
    """C13: Spot 8-coin (2018-2023) dual momentum + vol-target cash scaling (long-only)."""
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
        chosen = valid[:k]
        for i in chosen:
            out[row_i, i] = min(1.0 / k, (target_vol / rv[d, i]) / k)
        s = out[row_i].sum()
        if s > 1.0:
            out[row_i] /= s
    return out


def c14_spot_rsi_dip(sf: SignalFrame, days: np.ndarray, oversold: float, sma_win: int) -> np.ndarray:
    """C14: Spot 8-coin (2018-2023) RSI(3) oversold dip mean reversion (long-only)."""
    T, N = sf.closes.shape
    cl, hi = sf.closes, sf.highs
    rsi3 = _rsi(cl, 3)
    sma = _rolling_mean(cl, sma_win) if sma_win > 0 else None
    in_pos = np.zeros(N, dtype=bool)
    hold_cnt = np.zeros(N, dtype=int)
    daily_w = np.zeros((T, N), dtype=float)
    k_max = 4
    warmup = max(20, sma_win)
    for t in range(warmup, T):
        ex_hi = hi[t - 5 : t].max(axis=0)
        for i in range(N):
            if in_pos[i]:
                hold_cnt[i] += 1
                if (np.isfinite(rsi3[t, i]) and rsi3[t, i] >= 60.0) or cl[t, i] > ex_hi[i] or hold_cnt[i] >= 10:
                    in_pos[i] = False
                    hold_cnt[i] = 0
        slots = k_max - int(in_pos.sum())
        if slots > 0:
            cands = []
            for i in range(N):
                if in_pos[i] or not np.isfinite(rsi3[t, i]):
                    continue
                trend_ok = True if sma is None else bool(np.isfinite(sma[t, i]) and cl[t, i] > sma[t, i])
                if trend_ok and rsi3[t, i] <= oversold:
                    cands.append((float(rsi3[t, i]), i))
            cands.sort()
            for _, i in cands[:slots]:
                in_pos[i] = True
                hold_cnt[i] = 0
        if in_pos.any():
            daily_w[t, in_pos] = 1.0 / k_max
    return daily_w[days]


PLUGINS = [
    CoinPlugin("CR-XSMOM-DN", "C01", ((7, 14, 21, 30, 60), (2, 3, 4)), ("lookback", "top_k"), 65, lambda a, b: 7, c01_xsmom_dn, mode="weights", universe="um"),
    CoinPlugin("CR-XSREV-DN", "C02", ((1, 2, 3, 5, 7), (1, 2, 3)), ("lookback", "rebal_step"), 25, lambda a, b: b, c02_xsrev_dn, mode="weights", universe="um"),
    CoinPlugin("CR-SKIPMOM-DN", "C03", ((14, 21, 30, 45, 60), (2, 4, 7)), ("lookback", "skip"), 65, lambda a, b: 5, c03_skipmom_dn, mode="weights", universe="um"),
    CoinPlugin("CR-HIGH-ANCHOR-DN", "C04", ((20, 40, 60, 90), (2, 3, 4)), ("lookback", "top_k"), 95, lambda a, b: 5, c04_high_anchor_dn, mode="weights", universe="um"),
    CoinPlugin("CR-LOWVOL-LS", "C05", ((14, 30, 60, 90), (2, 3, 4)), ("vol_win", "top_k"), 95, lambda a, b: 7, c05_lowvol_ls, mode="weights", universe="um"),
    CoinPlugin("CR-SHORT-BDOWN", "C06", ((10, 20, 30, 45), (0, 50, 100, 150)), ("bd_lb", "btc_ma"), 155, lambda a, b: 1, c06_short_breakdown, mode="weights", universe="um"),
    CoinPlugin("CR-BTC-RELSTR", "C07", ((14, 21, 30, 60), (2, 3, 5)), ("lookback", "top_k"), 65, lambda a, b: 5, c07_btc_relstr, mode="weights", universe="um", long_only=True),
    CoinPlugin("CR-IBS-MR", "C08", ((1, 2, 3, 5), (2, 3, 4)), ("ibs_win", "top_k"), 10, lambda a, b: 1, c08_ibs_mr, mode="weights", universe="um"),
    CoinPlugin("CR-VOL-SQUEEZE-LS", "C09", ((10, 20, 30), (0.60, 0.75, 0.90, 1.05)), ("ch_days", "sq_thr"), 50, lambda a, b: 1, c09_vol_squeeze_ls, mode="weights", universe="um"),
    CoinPlugin("CR-VOL-CLIMAX-FADE", "C10", ((10, 20, 30), (1.0, 1.5, 2.0, 2.5)), ("vol_win", "thr"), 35, lambda a, b: 2, c10_vol_climax_fade, mode="weights", universe="um"),
    CoinPlugin("CR-TSMOM-VOLTARGET", "C11", ((5, 10, 20), (30, 60, 90, 120)), ("fast", "slow"), 125, lambda a, b: 3, c11_tsmom_voltarget, mode="weights", universe="um"),
    CoinPlugin("CR-DISP-SHARPE-LS", "C12", ((14, 21, 30, 45), (0.0, 0.4, 0.6)), ("lookback", "disp_pct"), 105, lambda a, b: 5, c12_disp_sharpe_ls, mode="weights", universe="um"),
    CoinPlugin("CR-SPOT-DUALMOM", "C13", ((14, 21, 30, 60, 90), (0.25, 0.40, 0.60)), ("lookback", "target_vol"), 95, lambda a, b: 5, c13_spot_dualmom_vt, mode="weights", universe="spot", long_only=True),
    CoinPlugin("CR-SPOT-RSI-DIP", "C14", ((15.0, 20.0, 25.0, 30.0), (0, 50, 100, 200)), ("oversold", "sma_win"), 205, lambda a, b: 1, c14_spot_rsi_dip, mode="weights", universe="spot", long_only=True),
]
