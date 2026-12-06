"""Lane H7 cross-market regime families (12 families, 2-axis grids).

Group (a): US credit ratio (LQD/IEF) / SPY trend / SPY vol-ratio (1-day lag, holiday-aligned)
           modulating BTC/ETH crypto exposure (6 families, 72 cells).
Group (b): BTC regime (strict T-1 UTC lag, capturing weekend crypto moves before US close)
           modulating US ETF risk exposure (SPY vs IEF/GLD, QQQ-free, 6 families, 79 cells).

All weight functions are strictly causal and verified by h7_test.py.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

import hx_coin
import hx_us
from h7_calendar import align_btc_to_us, align_us_to_crypto


# ---------------------------------------------------------------------------
# Causal indicator helpers (computed on each source market's native calendar)
# ---------------------------------------------------------------------------

def us_credit_score(us_ac: pd.DataFrame, lb: int, vol_win: int = 63) -> pd.Series:
    lr = np.log(us_ac["LQD"] / us_ac["IEF"])
    rv = lr.diff().rolling(vol_win, min_periods=vol_win).std(ddof=1)
    return (lr - lr.shift(lb)) / (rv * np.sqrt(lb))


def us_duration_score(us_ac: pd.DataFrame, lb: int, vol_win: int = 63) -> pd.Series:
    lr = np.log(us_ac["TLT"] / us_ac["IEF"])
    rv = lr.diff().rolling(vol_win, min_periods=vol_win).std(ddof=1)
    return (lr - lr.shift(lb)) / (rv * np.sqrt(lb))


def us_spy_above_sma(us_ac: pd.DataFrame, sma: int) -> pd.Series:
    m = us_ac["SPY"].rolling(sma, min_periods=sma).mean()
    out = pd.Series(np.where(m.notna(), (us_ac["SPY"] > m).astype(float), np.nan), index=us_ac.index)
    return out


def us_spy_vol_ratio(us_ac: pd.DataFrame, short_w: int, long_w: int = 126) -> pd.Series:
    r = np.log(us_ac["SPY"]).diff()
    rv_s = r.rolling(short_w, min_periods=short_w).std(ddof=1)
    rv_l = r.rolling(long_w, min_periods=long_w).std(ddof=1)
    return rv_s / rv_l


def btc_above_sma(btc_close: pd.Series, sma: int) -> pd.Series:
    m = btc_close.rolling(sma, min_periods=sma).mean()
    return pd.Series(np.where(m.notna(), (btc_close > m).astype(float), np.nan), index=btc_close.index)


def btc_trailing_drawdown(btc_close: pd.Series, win: int) -> pd.Series:
    pk = btc_close.rolling(win, min_periods=win).max()
    return btc_close / pk - 1.0


def btc_vol_ratio(btc_close: pd.Series, short_w: int, long_w: int = 120) -> pd.Series:
    r = np.log(btc_close).diff()
    rv_s = r.rolling(short_w, min_periods=short_w).std(ddof=1)
    rv_l = r.rolling(long_w, min_periods=long_w).std(ddof=1)
    return rv_s / rv_l


def btc_z_momentum(btc_close: pd.Series, lb: int, vol_win: int = 60) -> pd.Series:
    lp = np.log(btc_close)
    rv = lp.diff().rolling(vol_win, min_periods=vol_win).std(ddof=1)
    return (lp - lp.shift(lb)) / (rv * np.sqrt(lb))


# ---------------------------------------------------------------------------
# Plugin dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class UsToCryptoPlugin:
    name: str
    prefix: str
    axes: tuple[tuple, tuple]
    axis_names: tuple[str, str]
    warmup: int
    step: Callable[[object, object], int]
    fn: Callable  # (sf, us_ac, days, p0, p1, allow_synthetic) -> (len(days), N_syms)
    long_only: bool = True


@dataclass(frozen=True)
class BtcToUsPlugin:
    name: str
    prefix: str
    axes: tuple[tuple, tuple]
    axis_names: tuple[str, str]
    step: Callable[[object, object], int]
    fn: Callable  # (us_ac, btc_df, days, p0, p1, allow_synthetic) -> (len(days), 11)


# ---------------------------------------------------------------------------
# Group (a): US -> Crypto BTC/ETH exposure (6 families, 72 cells)
# ---------------------------------------------------------------------------

def _btc_eth_indices(sf: hx_coin.SignalFrame) -> tuple[int, int]:
    return sf.symbols.index("BTCUSDT"), sf.symbols.index("ETHUSDT")


def _alloc_btc_eth(n_syms: int, i_btc: int, i_eth: int, total_exp: float, btc_share: float = 0.6) -> np.ndarray:
    w = np.zeros(n_syms, dtype=float)
    exp = float(np.clip(total_exp, 0.0, 1.0))
    w[i_btc] = exp * btc_share
    w[i_eth] = exp * (1.0 - btc_share)
    return w


def fn_a1_credit_gate(
    sf: hx_coin.SignalFrame, us_ac: pd.DataFrame, days: np.ndarray, lb: int, thr: float,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """US LQD/IEF vol-normalized credit score (1d lag) gates BTC/ETH exposure."""
    feat = pd.DataFrame({"c": us_credit_score(us_ac, int(lb))})
    al = align_us_to_crypto(feat, sf.dates, lag_days=1, allow_synthetic=allow_synthetic).frame["c"].to_numpy()
    if not np.isfinite(al[days]).all():
        raise ValueError(f"non-finite aligned US credit score in H7A1 (lb={lb})")
    i_btc, i_eth = _btc_eth_indices(sf)
    n_syms = len(sf.symbols)
    out = np.zeros((len(days), n_syms), dtype=float)
    for k, d in enumerate(days):
        v = al[int(d)]
        if thr == 0.0:
            exp = 1.0 if v >= 0.0 else 0.0
        else:
            exp = 1.0 if v >= thr else (0.0 if v <= -thr else 0.5)
        out[k] = _alloc_btc_eth(n_syms, i_btc, i_eth, exp)
    return out


def fn_a2_spy_trend_gate(
    sf: hx_coin.SignalFrame, us_ac: pd.DataFrame, days: np.ndarray, sma: int, off_exp: float,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """US SPY > SMA(L) (1d lag) gates BTC/ETH risk-on vs reduced exposure."""
    feat = pd.DataFrame({"up": us_spy_above_sma(us_ac, int(sma))})
    al = align_us_to_crypto(feat, sf.dates, lag_days=1, allow_synthetic=allow_synthetic).frame["up"].to_numpy()
    if not np.isfinite(al[days]).all():
        raise ValueError(f"non-finite aligned SPY trend in H7A2 (sma={sma})")
    i_btc, i_eth = _btc_eth_indices(sf)
    n_syms = len(sf.symbols)
    out = np.zeros((len(days), n_syms), dtype=float)
    for k, d in enumerate(days):
        exp = 1.0 if al[int(d)] > 0.5 else float(off_exp)
        out[k] = _alloc_btc_eth(n_syms, i_btc, i_eth, exp)
    return out


def fn_a3_credit_x_btc(
    sf: hx_coin.SignalFrame, us_ac: pd.DataFrame, days: np.ndarray, us_lb: int, btc_sma: int,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """Joint US credit health (1d lag) + BTC own trend filter."""
    feat = pd.DataFrame({"c": us_credit_score(us_ac, int(us_lb))})
    al = align_us_to_crypto(feat, sf.dates, lag_days=1, allow_synthetic=allow_synthetic).frame["c"].to_numpy()
    i_btc, i_eth = _btc_eth_indices(sf)
    btc_c = pd.Series(sf.closes[:, i_btc])
    b_up = (btc_c > btc_c.rolling(int(btc_sma), min_periods=int(btc_sma)).mean()).to_numpy()
    if not np.isfinite(al[days]).all():
        raise ValueError(f"non-finite aligned credit score in H7A3 (us_lb={us_lb})")
    n_syms = len(sf.symbols)
    out = np.zeros((len(days), n_syms), dtype=float)
    for k, d in enumerate(days):
        di = int(d)
        us_ok = al[di] > -0.25
        cr_ok = bool(b_up[di])
        exp = 1.0 if (us_ok and cr_ok) else (0.4 if (us_ok or cr_ok) else 0.0)
        out[k] = _alloc_btc_eth(n_syms, i_btc, i_eth, exp)
    return out


def fn_a4_spy_voltarget(
    sf: hx_coin.SignalFrame, us_ac: pd.DataFrame, days: np.ndarray, spy_sma: int, target_vol: float,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """Vol-targeted BTC/ETH scaled by US SPY trend + LQD/IEF credit regime (1d lag)."""
    feat = pd.DataFrame({
        "spy_up": us_spy_above_sma(us_ac, int(spy_sma)),
        "cred": us_credit_score(us_ac, 126),
    })
    al = align_us_to_crypto(feat, sf.dates, lag_days=1, allow_synthetic=allow_synthetic).frame
    spy_up = al["spy_up"].to_numpy()
    cred = al["cred"].to_numpy()
    if not (np.isfinite(spy_up[days]).all() and np.isfinite(cred[days]).all()):
        raise ValueError(f"non-finite aligned US features in H7A4 (spy_sma={spy_sma})")
    i_btc, i_eth = _btc_eth_indices(sf)
    n_syms = len(sf.symbols)
    ret_btc = pd.Series(sf.closes[:, i_btc]).pct_change()
    ret_eth = pd.Series(sf.closes[:, i_eth]).pct_change()
    port_r = 0.6 * ret_btc + 0.4 * ret_eth
    rv20 = (port_r.rolling(20, min_periods=20).std(ddof=1) * np.sqrt(365.0)).to_numpy()
    out = np.zeros((len(days), n_syms), dtype=float)
    for k, d in enumerate(days):
        di = int(d)
        rv = rv20[di]
        if not np.isfinite(rv) or rv <= 0.0:
            continue
        base_exp = min(1.0, float(target_vol) / rv)
        s_ok = spy_up[di] > 0.5
        c_ok = cred[di] > -0.25
        mult = 1.0 if (s_ok and c_ok) else (0.35 if (s_ok or c_ok) else 0.0)
        out[k] = _alloc_btc_eth(n_syms, i_btc, i_eth, base_exp * mult)
    return out


def fn_a5_vol_ratio_gate(
    sf: hx_coin.SignalFrame, us_ac: pd.DataFrame, days: np.ndarray, short_w: int, hi_thr: float,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """US SPY short/long realized vol ratio (1d lag, H1 B01X mechanism) gates BTC/ETH."""
    feat = pd.DataFrame({"vr": us_spy_vol_ratio(us_ac, int(short_w), 126)})
    al = align_us_to_crypto(feat, sf.dates, lag_days=1, allow_synthetic=allow_synthetic).frame["vr"].to_numpy()
    if not np.isfinite(al[days]).all():
        raise ValueError(f"non-finite aligned US vol ratio in H7A5 (short_w={short_w})")
    i_btc, i_eth = _btc_eth_indices(sf)
    n_syms = len(sf.symbols)
    out = np.zeros((len(days), n_syms), dtype=float)
    for k, d in enumerate(days):
        vr = al[int(d)]
        if vr <= float(hi_thr):
            exp = 1.0
        elif vr <= float(hi_thr) + 0.30:
            exp = 0.35
        else:
            exp = 0.0
        out[k] = _alloc_btc_eth(n_syms, i_btc, i_eth, exp)
    return out


def fn_a6_macro_rotation(
    sf: hx_coin.SignalFrame, us_ac: pd.DataFrame, days: np.ndarray, us_lb: int, cr_lb: int,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """US LQD/IEF + TLT/IEF regime (1d lag) gates BTC vs ETH momentum leader."""
    feat = pd.DataFrame({
        "cred": us_credit_score(us_ac, int(us_lb)),
        "dur": us_duration_score(us_ac, int(us_lb)),
    })
    al = align_us_to_crypto(feat, sf.dates, lag_days=1, allow_synthetic=allow_synthetic).frame
    cred = al["cred"].to_numpy()
    dur = al["dur"].to_numpy()
    if not (np.isfinite(cred[days]).all() and np.isfinite(dur[days]).all()):
        raise ValueError(f"non-finite aligned macro scores in H7A6 (us_lb={us_lb})")
    i_btc, i_eth = _btc_eth_indices(sf)
    n_syms = len(sf.symbols)
    cl_b = sf.closes[:, i_btc]
    cl_e = sf.closes[:, i_eth]
    L = int(cr_lb)
    out = np.zeros((len(days), n_syms), dtype=float)
    for k, d in enumerate(days):
        di = int(d)
        # Flight-to-duration (TLT >> IEF) or credit stress -> reduce/halt crypto
        stress = (cred[di] <= -0.25) or (dur[di] >= 0.75)
        if stress:
            continue
        mb = cl_b[di] / cl_b[di - L] - 1.0
        me = cl_e[di] / cl_e[di - L] - 1.0
        if mb <= 0.0 and me <= 0.0:
            continue
        w = np.zeros(n_syms, dtype=float)
        if mb >= me:
            w[i_btc] = 0.75 if me > 0.0 else 1.0
            w[i_eth] = 0.25 if me > 0.0 else 0.0
        else:
            w[i_eth] = 0.75 if mb > 0.0 else 1.0
            w[i_btc] = 0.25 if mb > 0.0 else 0.0
        out[k] = w
    return out


PLUGINS_US_TO_CRYPTO: list[UsToCryptoPlugin] = [
    UsToCryptoPlugin(
        "H7-US2CR-CREDIT-GATE", "H7A1",
        ((63, 126, 252), (0.0, 0.25, 0.50, 0.75)),
        ("us_lookback", "credit_thr"), 35, lambda a, b: 5, fn_a1_credit_gate,
    ),
    UsToCryptoPlugin(
        "H7-US2CR-SPY-TREND-GATE", "H7A2",
        ((50, 100, 150, 200), (0.0, 0.25, 0.50)),
        ("spy_sma", "off_exposure"), 35, lambda a, b: 5, fn_a2_spy_trend_gate,
    ),
    UsToCryptoPlugin(
        "H7-US2CR-CREDIT-X-BTC", "H7A3",
        ((63, 126, 252), (20, 40, 60, 90)),
        ("us_lookback", "btc_sma"), 95, lambda a, b: 5, fn_a3_credit_x_btc,
    ),
    UsToCryptoPlugin(
        "H7-US2CR-SPY-VOLTARGET", "H7A4",
        ((100, 150, 200), (0.20, 0.35, 0.50, 0.70)),
        ("spy_sma", "target_vol"), 35, lambda a, b: 5, fn_a4_spy_voltarget,
    ),
    UsToCryptoPlugin(
        "H7-US2CR-VOL-RATIO-GATE", "H7A5",
        ((10, 15, 20), (1.10, 1.25, 1.40, 1.60)),
        ("short_w", "hi_thr"), 35, lambda a, b: 5, fn_a5_vol_ratio_gate,
    ),
    UsToCryptoPlugin(
        "H7-US2CR-MACRO-ROTATION", "H7A6",
        ((63, 126, 252), (10, 20, 30, 45)),
        ("us_lookback", "crypto_lb"), 50, lambda a, b: 5, fn_a6_macro_rotation,
    ),
]


# ---------------------------------------------------------------------------
# Group (b): BTC Regime (T-1 UTC lag) -> US ETF Exposure (6 families, 79 cells)
# Pure SPY + low-duration defensive (IEF 80% / GLD 20%), ZERO QQQ tilt.
# ---------------------------------------------------------------------------

def _us_blend(spy_w: float) -> np.ndarray:
    s = float(np.clip(spy_w, 0.0, 1.0))
    d = 1.0 - s
    return hx_us.vec(SPY=s, IEF=0.8 * d, GLD=0.2 * d)


def fn_b1_btc_trend_switch(
    us_ac: pd.DataFrame, btc_df: pd.DataFrame, days: np.ndarray, btc_sma: int, def_eq: float,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """BTC > SMA(L) (T-1 UTC lag) -> SPY 100%, else SPY=def_eq + IEF/GLD defense."""
    feat = pd.DataFrame({"up": btc_above_sma(btc_df["close"], int(btc_sma))})
    al = align_btc_to_us(feat, us_ac.index, lag_days=1, allow_synthetic=allow_synthetic).frame["up"].to_numpy()
    if not np.isfinite(al[days]).all():
        raise ValueError(f"non-finite aligned BTC trend in H7B1 (btc_sma={btc_sma})")
    w_on = _us_blend(1.0)
    w_off = _us_blend(float(def_eq))
    return np.array([w_on if al[int(d)] > 0.5 else w_off for d in days], dtype=float)


def fn_b2_btc_drawdown_def(
    us_ac: pd.DataFrame, btc_df: pd.DataFrame, days: np.ndarray, dd_win: int, dd_thr: float,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """BTC trailing peak drawdown (T-1 UTC lag) throttles US SPY risk weight."""
    feat = pd.DataFrame({"dd": btc_trailing_drawdown(btc_df["close"], int(dd_win))})
    al = align_btc_to_us(feat, us_ac.index, lag_days=1, allow_synthetic=allow_synthetic).frame["dd"].to_numpy()
    if not np.isfinite(al[days]).all():
        raise ValueError(f"non-finite aligned BTC drawdown in H7B2 (dd_win={dd_win})")
    w_full = _us_blend(1.0)
    w_mid = _us_blend(0.5)
    w_def = _us_blend(0.0)
    thr = float(dd_thr)
    out = np.empty((len(days), len(hx_us.SYMBOLS)), dtype=float)
    for k, d in enumerate(days):
        dd = al[int(d)]
        if dd <= -1.5 * thr:
            out[k] = w_def
        elif dd <= -thr:
            out[k] = w_mid
        else:
            out[k] = w_full
    return out


def fn_b3_btc_vol_regime(
    us_ac: pd.DataFrame, btc_df: pd.DataFrame, days: np.ndarray, short_w: int, ratio_thr: float,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """BTC realized volatility spike (rv_short / rv_120, T-1 UTC lag) trims US SPY."""
    feat = pd.DataFrame({"vr": btc_vol_ratio(btc_df["close"], int(short_w), 120)})
    al = align_btc_to_us(feat, us_ac.index, lag_days=1, allow_synthetic=allow_synthetic).frame["vr"].to_numpy()
    if not np.isfinite(al[days]).all():
        raise ValueError(f"non-finite aligned BTC vol ratio in H7B3 (short_w={short_w})")
    w_calm = _us_blend(1.0)
    w_mid = _us_blend(0.4)
    w_hi = _us_blend(0.0)
    thr = float(ratio_thr)
    out = np.empty((len(days), len(hx_us.SYMBOLS)), dtype=float)
    for k, d in enumerate(days):
        vr = al[int(d)]
        if vr >= thr + 0.40:
            out[k] = w_hi
        elif vr >= thr:
            out[k] = w_mid
        else:
            out[k] = w_calm
    return out


def fn_b4_btc_mom_riskpar(
    us_ac: pd.DataFrame, btc_df: pd.DataFrame, days: np.ndarray, btc_lb: int, step: int,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """Continuous BTC z-momentum (T-1 UTC lag) maps smoothly to US SPY weight [0.2, 1.0]."""
    del step
    feat = pd.DataFrame({"z": btc_z_momentum(btc_df["close"], int(btc_lb), 60)})
    al = align_btc_to_us(feat, us_ac.index, lag_days=1, allow_synthetic=allow_synthetic).frame["z"].to_numpy()
    if not np.isfinite(al[days]).all():
        raise ValueError(f"non-finite aligned BTC z-mom in H7B4 (btc_lb={btc_lb})")
    return np.array([_us_blend(float(np.clip(0.60 + 0.20 * al[int(d)], 0.20, 1.0))) for d in days], dtype=float)


def fn_b5_btc_x_spytrend(
    us_ac: pd.DataFrame, btc_df: pd.DataFrame, days: np.ndarray, btc_sma: int, spy_sma: int,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """Joint BTC trend (T-1 UTC lag) + US SPY trend confirmation."""
    feat = pd.DataFrame({"b_up": btc_above_sma(btc_df["close"], int(btc_sma))})
    b_up = align_btc_to_us(feat, us_ac.index, lag_days=1, allow_synthetic=allow_synthetic).frame["b_up"].to_numpy()
    s_up = us_spy_above_sma(us_ac, int(spy_sma)).to_numpy()
    if not (np.isfinite(b_up[days]).all() and np.isfinite(s_up[days]).all()):
        raise ValueError(f"non-finite inputs in H7B5 (btc_sma={btc_sma}, spy_sma={spy_sma})")
    w_both = _us_blend(1.0)
    w_one = _us_blend(0.6)
    w_none = _us_blend(0.0)
    out = np.empty((len(days), len(hx_us.SYMBOLS)), dtype=float)
    for k, d in enumerate(days):
        di = int(d)
        b_ok = b_up[di] > 0.5
        s_ok = s_up[di] > 0.5
        out[k] = w_both if (b_ok and s_ok) else (w_one if (b_ok or s_ok) else w_none)
    return out


def fn_b6_btc_x_credit(
    us_ac: pd.DataFrame, btc_df: pd.DataFrame, days: np.ndarray, btc_sma: int, us_lb: int,
    allow_synthetic: bool = False,
) -> np.ndarray:
    """Joint BTC trend (T-1 UTC lag) + US LQD/IEF credit ratio (H3 low-dur pure-SPY)."""
    feat = pd.DataFrame({"b_up": btc_above_sma(btc_df["close"], int(btc_sma))})
    b_up = align_btc_to_us(feat, us_ac.index, lag_days=1, allow_synthetic=allow_synthetic).frame["b_up"].to_numpy()
    cred = us_credit_score(us_ac, int(us_lb), 63).to_numpy()
    if not (np.isfinite(b_up[days]).all() and np.isfinite(cred[days]).all()):
        raise ValueError(f"non-finite inputs in H7B6 (btc_sma={btc_sma}, us_lb={us_lb})")
    w_e = _us_blend(1.0)
    w_n = _us_blend(0.6)
    w_s = _us_blend(0.0)
    out = np.empty((len(days), len(hx_us.SYMBOLS)), dtype=float)
    for k, d in enumerate(days):
        di = int(d)
        b_ok = b_up[di] > 0.5
        c_val = cred[di]
        if c_val >= 0.30 and b_ok:
            out[k] = w_e
        elif c_val <= -0.30 and (not b_ok):
            out[k] = w_s
        elif c_val <= -0.30:
            out[k] = _us_blend(0.25)
        else:
            out[k] = w_n
    return out


PLUGINS_BTC_TO_US: list[BtcToUsPlugin] = [
    BtcToUsPlugin(
        "H7-BTC2US-TREND-SWITCH", "H7B1",
        ((30, 60, 100, 150, 200), (0.0, 0.30, 0.60)),
        ("btc_sma", "def_equity"), lambda a, b: 5, fn_b1_btc_trend_switch,
    ),
    BtcToUsPlugin(
        "H7-BTC2US-DRAWDOWN-DEF", "H7B2",
        ((60, 120, 180, 250), (0.20, 0.30, 0.40, 0.50)),
        ("dd_win", "dd_thr"), lambda a, b: 5, fn_b2_btc_drawdown_def,
    ),
    BtcToUsPlugin(
        "H7-BTC2US-VOL-REGIME", "H7B3",
        ((14, 21, 30), (1.10, 1.25, 1.40, 1.60)),
        ("short_w", "ratio_thr"), lambda a, b: 5, fn_b3_btc_vol_regime,
    ),
    BtcToUsPlugin(
        "H7-BTC2US-MOM-RISKPAR", "H7B4",
        ((30, 60, 90, 180), (5, 10, 21)),
        ("btc_lb", "rebal_step"), lambda a, b: int(b), fn_b4_btc_mom_riskpar,
    ),
    BtcToUsPlugin(
        "H7-BTC2US-X-SPYTREND", "H7B5",
        ((50, 100, 150, 200), (100, 150, 200)),
        ("btc_sma", "spy_sma"), lambda a, b: 5, fn_b5_btc_x_spytrend,
    ),
    BtcToUsPlugin(
        "H7-BTC2US-X-CREDIT", "H7B6",
        ((50, 100, 200), (126, 189, 252, 315)),
        ("btc_sma", "us_lookback"), lambda a, b: 5, fn_b6_btc_x_credit,
    ),
]
