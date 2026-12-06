"""Lane M1 US Macro & VIX Term-Structure Regime Plugins (Round 1: 16 families, M101-M116).

Rules enforced:
  - Uses ONLY approved 11 US ETFs (hx_us.SYMBOLS) for portfolio allocations.
  - Uses ONLY non-revised macro / rate / credit / VIX series from m1_data.build_pit_features.
  - Every weights(ac, ao, feat, days, p0, p1) function is strictly causal:
      * ETF prices: rows <= d only (most M1 families use ZERO ETF prices in signals!)
      * External features `feat`: already PIT-lagged (lag=1 for Treasury/Cboe/VX, lag=2 for FRED H.15),
        and each weights() only reads `feat.iloc[:d+1]`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from hx_us import IDX, SYMBOLS, vec


@dataclass(frozen=True)
class M1Plugin:
    name: str
    prefix: str
    pillar: str
    pit_sources: tuple[str, ...]  # subset of ("treasury", "fred_h15", "fred_cboe", "cboe_index", "vx_futures")
    axes: tuple[tuple, tuple]
    axis_names: tuple[str, str]
    warmup: int
    step: Callable[[object, object], int]
    weights: Callable[[pd.DataFrame, pd.DataFrame, pd.DataFrame, np.ndarray, object, object], np.ndarray]


def _rows(days: np.ndarray, fn: Callable[[int], np.ndarray]) -> np.ndarray:
    out = np.array([fn(int(d)) for d in days], dtype=float)
    if out.shape != (len(days), len(SYMBOLS)):
        raise ValueError(f"bad target shape: {out.shape}")
    if not np.isfinite(out).all() or (out < -1e-12).any() or not np.allclose(out.sum(axis=1), 1.0, atol=1e-12):
        raise ValueError("invalid target weights produced")
    return np.clip(out, 0.0, 1.0)


def _vol_norm_diff(s: pd.Series, lb: int, vol_win: int = 63) -> np.ndarray:
    ds = s.diff()
    rv = ds.rolling(vol_win, min_periods=vol_win).std(ddof=1)
    chg = s - s.shift(lb)
    z = chg / (rv * np.sqrt(float(lb))).replace(0.0, np.nan)
    return z.to_numpy(dtype=float)


def _roll_z(s: pd.Series, lb: int) -> np.ndarray:
    m = s.rolling(lb, min_periods=lb).mean()
    sd = s.rolling(lb, min_periods=lb).std(ddof=1).replace(0.0, np.nan)
    return ((s - m) / sd).to_numpy(dtype=float)


# ---------------------------------------------------------------------------
# Pillar A: Treasury Yield Curve Shape, Post-Inversion & Policy Gap (M101-M104)
# ---------------------------------------------------------------------------

def yc_slope_level(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, s_low: float, lb: int) -> np.ndarray:
    """M101: 10Y-3M slope level + direction regime."""
    slope = feat["yc_10_3m"]
    s_np = slope.to_numpy(dtype=float)
    ds_np = (slope - slope.shift(lb)).to_numpy(dtype=float)
    w_exp = vec(SPY=0.60, QQQ=0.40)
    w_mid = vec(SPY=0.60, IEF=0.25, GLD=0.15)
    w_def = vec(IEF=0.70, GLD=0.20, TLT=0.10)

    def f(d: int) -> np.ndarray:
        sv, dsv = s_np[d], ds_np[d]
        if not (np.isfinite(sv) and np.isfinite(dsv)):
            raise ValueError(f"M101 non-finite at d={d}")
        if sv <= s_low:
            return w_def
        if sv >= s_low + 0.75 or dsv >= 0.0:
            return w_exp
        return w_mid

    return _rows(days, f)


def yc_post_inversion(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, mem_win: int, steep_bp: float) -> np.ndarray:
    """M102: Post-inversion bull-steepening defense (10Y-3M inverted in past mem_win & now un-inverting with falling 2Y)."""
    slope = feat["yc_10_3m"]
    y2 = feat["ty_2_yr"]
    s_np = slope.to_numpy(dtype=float)
    min_s = slope.rolling(mem_win, min_periods=mem_win).min().to_numpy(dtype=float)
    dy2 = (y2 - y2.shift(42)).to_numpy(dtype=float)

    w_exp = vec(SPY=0.60, QQQ=0.40)
    w_inv = vec(SPY=0.50, IEF=0.35, GLD=0.15)
    w_danger = vec(IEF=0.70, GLD=0.20, TLT=0.10)

    def f(d: int) -> np.ndarray:
        sv, ms, d2 = s_np[d], min_s[d], dy2[d]
        if not (np.isfinite(sv) and np.isfinite(ms) and np.isfinite(d2)):
            raise ValueError(f"M102 non-finite at d={d}")
        had_inv = ms < 0.0
        if had_inv and (sv - ms >= steep_bp) and (d2 < 0.0):
            return w_danger
        if sv < 0.0:
            return w_inv
        return w_exp

    return _rows(days, f)


def yc_curvature_fly(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, thr: float) -> np.ndarray:
    """M103: Treasury 2s5s10s butterfly curvature z-score regime."""
    z = _roll_z(feat["yc_fly_2_5_10"], lb)
    w_exp = vec(SPY=0.55, QQQ=0.30, IWM=0.15)
    w_mid = vec(SPY=0.55, IEF=0.30, GLD=0.15)
    w_def = vec(IEF=0.65, GLD=0.35)

    def f(d: int) -> np.ndarray:
        zv = z[d]
        if not np.isfinite(zv):
            raise ValueError(f"M103 non-finite at d={d}")
        if zv >= thr:
            return w_def
        if zv <= -thr:
            return w_exp
        return w_mid

    return _rows(days, f)


def fed_policy_gap(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, ma_win: int, cut_thr: float) -> np.ndarray:
    """M104: 2Y Treasury minus Effective Fed Funds (market-priced Fed easing vs hiking)."""
    gap_ma = feat["fed_gap_2y_dff"].rolling(ma_win, min_periods=ma_win).mean().to_numpy(dtype=float)
    w_exp = vec(SPY=0.60, QQQ=0.40)
    w_mid = vec(SPY=0.60, IEF=0.25, GLD=0.15)
    w_def = vec(IEF=0.50, TLT=0.30, GLD=0.20)

    def f(d: int) -> np.ndarray:
        gv = gap_ma[d]
        if not np.isfinite(gv):
            raise ValueError(f"M104 non-finite at d={d}")
        if gv <= cut_thr:
            return w_def
        if gv >= cut_thr + 0.50:
            return w_exp
        return w_mid

    return _rows(days, f)


# ---------------------------------------------------------------------------
# Pillar B: Moody's Corporate Credit Spreads (FRED H.15, PIT lag 2, M105-M107)
# ---------------------------------------------------------------------------

def credit_baa_change(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, thr_z: float) -> np.ndarray:
    """M105: Moody's BAA10Y credit spread volatility-normalized change (low-duration defense)."""
    z = _vol_norm_diff(feat["baa10y"], lb, vol_win=63)
    w_exp = vec(SPY=0.60, QQQ=0.40)
    w_mid = vec(SPY=0.60, IEF=0.25, GLD=0.15)
    w_def = vec(IEF=0.75, GLD=0.25)

    def f(d: int) -> np.ndarray:
        zv = z[d]
        if not np.isfinite(zv):
            raise ValueError(f"M105 non-finite at d={d}")
        if zv >= thr_z:
            return w_def
        if zv <= -thr_z:
            return w_exp
        return w_mid

    return _rows(days, f)


def credit_quality_spread(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, thr_z: float) -> np.ndarray:
    """M106: Pure corporate quality spread (BAA - AAA) change (Treasury-free credit stress)."""
    z = _vol_norm_diff(feat["baa_aaa"], lb, vol_win=63)
    w_exp = vec(SPY=0.50, QQQ=0.30, IWM=0.20)
    w_mid = vec(SPY=0.60, IEF=0.30, GLD=0.10)
    w_def = vec(IEF=0.60, TLT=0.20, GLD=0.20)

    def f(d: int) -> np.ndarray:
        zv = z[d]
        if not np.isfinite(zv):
            raise ValueError(f"M106 non-finite at d={d}")
        if zv >= thr_z:
            return w_def
        if zv <= -thr_z:
            return w_exp
        return w_mid

    return _rows(days, f)


def credit_level_momentum(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, sma_win: int, high_q: float) -> np.ndarray:
    """M107: BAA10Y distress vs recovery (high & rising = crisis defense; high & falling = small-cap recovery)."""
    baa = feat["baa10y"]
    b_np = baa.to_numpy(dtype=float)
    sma_np = baa.rolling(sma_win, min_periods=sma_win).mean().to_numpy(dtype=float)
    q_np = baa.rolling(252, min_periods=252).quantile(high_q).to_numpy(dtype=float)

    w_crisis = vec(IEF=0.70, GLD=0.30)
    w_recov = vec(SPY=0.40, QQQ=0.30, IWM=0.30)
    w_calm = vec(SPY=0.60, QQQ=0.40)
    w_caut = vec(SPY=0.55, IEF=0.30, GLD=0.15)

    def f(d: int) -> np.ndarray:
        bv, sv, qv = b_np[d], sma_np[d], q_np[d]
        if not (np.isfinite(bv) and np.isfinite(sv) and np.isfinite(qv)):
            raise ValueError(f"M107 non-finite at d={d}")
        high = bv >= qv
        rising = bv > sv
        if high and rising:
            return w_crisis
        if high and not rising:
            return w_recov
        if not high and not rising:
            return w_calm
        return w_caut

    return _rows(days, f)


# ---------------------------------------------------------------------------
# Pillar C: TIPS Real Yields & Breakeven Inflation (FRED H.15, PIT lag 2, M108-M110)
# ---------------------------------------------------------------------------

def real_yield_direction(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, thr_bp: float) -> np.ndarray:
    """M108: 10Y TIPS Real Yield (DFII10) direction -> Gold/Duration vs Low-Duration Equity."""
    chg = (feat["dfii10"] - feat["dfii10"].shift(lb)).to_numpy(dtype=float)
    w_fall = vec(GLD=0.35, QQQ=0.35, TLT=0.30)
    w_rise = vec(SPY=0.55, IEF=0.45)
    w_mid = vec(SPY=0.50, QQQ=0.25, IEF=0.15, GLD=0.10)

    def f(d: int) -> np.ndarray:
        cv = chg[d]
        if not np.isfinite(cv):
            raise ValueError(f"M108 non-finite at d={d}")
        if cv <= -thr_bp:
            return w_fall
        if cv >= thr_bp:
            return w_rise
        return w_mid

    return _rows(days, f)


def breakeven_inflation_regime(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, thr_bp: float) -> np.ndarray:
    """M109: 10Y Breakeven Inflation (T10YIE) shock -> Deflationary bond defense vs Reflation growth."""
    chg = (feat["t10yie"] - feat["t10yie"].shift(lb)).to_numpy(dtype=float)
    w_defl = vec(IEF=0.50, TLT=0.35, GLD=0.15)
    w_refl = vec(SPY=0.45, QQQ=0.25, GLD=0.20, IWM=0.10)
    w_mid = vec(SPY=0.55, QQQ=0.25, IEF=0.20)

    def f(d: int) -> np.ndarray:
        cv = chg[d]
        if not np.isfinite(cv):
            raise ValueError(f"M109 non-finite at d={d}")
        if cv <= -thr_bp:
            return w_defl
        if cv >= thr_bp:
            return w_refl
        return w_mid

    return _rows(days, f)


def growth_infl_quadrant(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, dz: float) -> np.ndarray:
    """M110: Pure market-priced 4-quadrant macro (DFII10 real growth x T10YIE inflation)."""
    dr = (feat["dfii10"] - feat["dfii10"].shift(lb)).to_numpy(dtype=float)
    di = (feat["t10yie"] - feat["t10yie"].shift(lb)).to_numpy(dtype=float)

    w_boom = vec(SPY=0.50, QQQ=0.25, IWM=0.25)        # dr > 0, di > 0
    w_tight = vec(SPY=0.50, IEF=0.50)                 # dr > 0, di <= 0
    w_stag = vec(GLD=0.40, SPY=0.30, QQQ=0.30)        # dr <= 0, di > 0
    w_defl = vec(IEF=0.50, TLT=0.30, GLD=0.20)        # dr <= 0, di <= 0
    w_bal = vec(SPY=0.50, IEF=0.30, GLD=0.20)

    def f(d: int) -> np.ndarray:
        rv, iv = dr[d], di[d]
        if not (np.isfinite(rv) and np.isfinite(iv)):
            raise ValueError(f"M110 non-finite at d={d}")
        if abs(rv) < dz and abs(iv) < dz:
            return w_bal
        if rv >= 0.0 and iv >= 0.0:
            return w_boom
        if rv >= 0.0 and iv < 0.0:
            return w_tight
        if rv < 0.0 and iv >= 0.0:
            return w_stag
        return w_defl

    return _rows(days, f)


# ---------------------------------------------------------------------------
# Pillar D: VIX Term Structure & VX Futures Backwardation (PIT lag 1, M111-M114)
# ---------------------------------------------------------------------------

def vix_term_1y_level(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, ma_win: int, bw_thr: float) -> np.ndarray:
    """M111: Cboe VIX / VIX1Y term-structure backwardation (2007-2018, covers 2008 & 2018)."""
    ratio = feat["vix_1y_ratio"].rolling(ma_win, min_periods=ma_win).mean().to_numpy(dtype=float)
    w_exp = vec(SPY=0.60, QQQ=0.40)
    w_mid = vec(SPY=0.60, IEF=0.25, GLD=0.15)
    w_def = vec(IEF=0.65, GLD=0.25, TLT=0.10)

    def f(d: int) -> np.ndarray:
        rv = ratio[d]
        if not np.isfinite(rv):
            raise ValueError(f"M111 non-finite at d={d}")
        if rv >= bw_thr:
            return w_def
        if rv <= bw_thr - 0.15:
            return w_exp
        return w_mid

    return _rows(days, f)


def vix_term_1y_zscore(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, z_thr: float) -> np.ndarray:
    """M112: Cboe VIX / VIX1Y term-structure rolling z-score (2007-2018, covers 2008 & 2018)."""
    z = _roll_z(np.log(feat["vix_1y_ratio"]), lb)
    w_exp = vec(SPY=0.60, QQQ=0.40)
    w_mid = vec(SPY=0.65, IEF=0.25, GLD=0.10)
    w_def = vec(IEF=0.70, GLD=0.20, TLT=0.10)

    def f(d: int) -> np.ndarray:
        zv = z[d]
        if not np.isfinite(zv):
            raise ValueError(f"M112 non-finite at d={d}")
        if zv >= z_thr:
            return w_def
        if zv <= -0.50:
            return w_exp
        return w_mid

    return _rows(days, f)


def vx_futures_contango(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, ma_win: int, bw_thr: float) -> np.ndarray:
    """M113: Cboe VX1 / VX2 futures official settle backwardation (2013-06..2018-10; 2008 N/A)."""
    ratio = feat["vx_ratio"].rolling(ma_win, min_periods=ma_win).mean().to_numpy(dtype=float)
    w_exp = vec(SPY=0.60, QQQ=0.40)
    w_mid = vec(SPY=0.60, IEF=0.30, GLD=0.10)
    w_def = vec(IEF=0.75, GLD=0.25)

    def f(d: int) -> np.ndarray:
        rv = ratio[d]
        if not np.isfinite(rv):
            raise ValueError(f"M113 non-finite at d={d}")
        if rv >= bw_thr:
            return w_def
        if rv <= bw_thr - 0.05:
            return w_exp
        return w_mid

    return _rows(days, f)


def vx_futures_basis_oi(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, ma_win: int, basis_thr: float) -> np.ndarray:
    """M114: Cboe VIX / VX1 spot-front basis + VX open-interest stress (2013-06..2018-10; 2008 N/A)."""
    basis = feat["vix_vx1_basis"].rolling(ma_win, min_periods=ma_win).mean().to_numpy(dtype=float)
    w_exp = vec(SPY=0.60, QQQ=0.40)
    w_mid = vec(SPY=0.60, IEF=0.25, GLD=0.15)
    w_def = vec(IEF=0.75, GLD=0.25)

    def f(d: int) -> np.ndarray:
        bv = basis[d]
        if not np.isfinite(bv):
            raise ValueError(f"M114 non-finite at d={d}")
        if bv >= basis_thr:
            return w_def
        if bv <= basis_thr - 0.08:
            return w_exp
        return w_mid

    return _rows(days, f)


# ---------------------------------------------------------------------------
# Pillar E: Cross-Equity Implied Vol & 3-Pillar Macro Composite (M115-M116)
# ---------------------------------------------------------------------------

def cross_vol_rvx_vxn(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, z_thr: float) -> np.ndarray:
    """M115: Cross-equity implied vol (VIXCLS, VXNCLS, RVXCLS, 2005-2018) risk + tech/large-cap tilt."""
    z_vix = _roll_z(np.log(feat["vix_cls"]), lb)
    z_vxn_rel = _roll_z(np.log(feat["vxn_vix_ratio"]), lb)
    z_rvx_rel = _roll_z(np.log(feat["rvx_vix_ratio"]), lb)

    w_def = vec(IEF=0.75, GLD=0.25)
    w_caut = vec(SPY=0.50, IEF=0.35, GLD=0.15)
    w_tech = vec(SPY=0.45, QQQ=0.55)
    w_broad = vec(SPY=0.60, DIA=0.25, QQQ=0.15)
    w_small = vec(SPY=0.50, QQQ=0.25, IWM=0.25)

    def f(d: int) -> np.ndarray:
        zv, zt, zs = z_vix[d], z_vxn_rel[d], z_rvx_rel[d]
        if not (np.isfinite(zv) and np.isfinite(zt) and np.isfinite(zs)):
            raise ValueError(f"M115 non-finite at d={d}")
        if zv >= z_thr:
            return w_def
        if zv >= 0.25 * z_thr:
            return w_caut
        if zt <= -0.25:
            return w_tech
        if zs <= -0.50:
            return w_small
        return w_broad

    return _rows(days, f)


def macro_composite_3p(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, z_thr: float) -> np.ndarray:
    """M116: Pure non-revised 3-pillar macro stress votes (YC 10Y-3M + BAA10Y + VIX), zero ETF prices."""
    s_10_3m = feat["yc_10_3m"].to_numpy(dtype=float)
    ds_10_3m = (feat["yc_10_3m"] - feat["yc_10_3m"].shift(lb)).to_numpy(dtype=float)
    z_baa = _vol_norm_diff(feat["baa10y"], lb, vol_win=63)
    z_vix = _roll_z(np.log(feat["vix"]), lb)

    w0 = vec(SPY=0.60, QQQ=0.40)
    w1 = vec(SPY=0.55, QQQ=0.15, IEF=0.20, GLD=0.10)
    w2 = vec(SPY=0.25, IEF=0.55, GLD=0.20)
    w3 = vec(IEF=0.75, GLD=0.25)

    def f(d: int) -> np.ndarray:
        s, ds, zb, zv = s_10_3m[d], ds_10_3m[d], z_baa[d], z_vix[d]
        if not (np.isfinite(s) and np.isfinite(ds) and np.isfinite(zb) and np.isfinite(zv)):
            raise ValueError(f"M116 non-finite at d={d}")
        votes = int((s < 0.50) or (ds < -0.50)) + int(zb >= z_thr) + int(zv >= z_thr)
        return (w0, w1, w2, w3)[votes]

    return _rows(days, f)


# Start indices in ETF TRAIN panel (2004-11-18 = 0, 2007-01-03 = 535, 2013-05-20 = 2139)
PLUGINS_R1: tuple[M1Plugin, ...] = (
    # Pillar A: Yield Curve & Fed Policy
    M1Plugin("M1-YC-SLOPE-LEVEL", "M101", "yield_curve", ("treasury",),
             ((0.0, 0.25, 0.50, 0.75), (21, 63, 126, 252)), ("s_low", "lb"),
             260, lambda a, b: 10, yc_slope_level),
    M1Plugin("M1-YC-POST-INVERSION", "M102", "yield_curve", ("treasury",),
             ((126, 189, 252, 378), (0.15, 0.30, 0.50, 0.75)), ("mem_win", "steep_bp"),
             385, lambda a, b: 10, yc_post_inversion),
    M1Plugin("M1-YC-CURVATURE-FLY", "M103", "yield_curve", ("treasury",),
             ((63, 126, 252, 378), (0.25, 0.50, 1.00, 1.50)), ("lb", "thr"),
             385, lambda a, b: 10, yc_curvature_fly),
    M1Plugin("M1-FED-POLICY-GAP", "M104", "yield_curve", ("treasury", "fred_h15"),
             ((5, 21, 63, 126), (-0.25, 0.0, 0.25, 0.50)), ("ma_win", "cut_thr"),
             260, lambda a, b: 10, fed_policy_gap),
    # Pillar B: Moody's Credit Spreads
    M1Plugin("M1-CREDIT-BAA-CHG", "M105", "credit_spread", ("fred_h15",),
             ((21, 42, 63, 126, 252), (0.25, 0.50, 1.00, 1.50)), ("lb", "thr_z"),
             260, lambda a, b: 10, credit_baa_change),
    M1Plugin("M1-CREDIT-QUALITY-SPR", "M106", "credit_spread", ("fred_h15",),
             ((21, 63, 126, 252), (0.25, 0.50, 1.00, 1.50)), ("lb", "thr_z"),
             260, lambda a, b: 10, credit_quality_spread),
    M1Plugin("M1-CREDIT-LVL-MOM", "M107", "credit_spread", ("fred_h15",),
             ((42, 63, 126, 252), (0.50, 0.65, 0.75, 0.85)), ("sma_win", "high_q"),
             260, lambda a, b: 10, credit_level_momentum),
    # Pillar C: TIPS Real Yields & Breakeven Inflation
    M1Plugin("M1-REALYIELD-DIR", "M108", "real_yield", ("fred_h15",),
             ((21, 63, 126, 252), (0.10, 0.25, 0.40, 0.60)), ("lb", "thr_bp"),
             260, lambda a, b: 10, real_yield_direction),
    M1Plugin("M1-BREAKEVEN-INFL", "M109", "inflation", ("fred_h15",),
             ((21, 63, 126, 252), (0.10, 0.20, 0.35, 0.50)), ("lb", "thr_bp"),
             260, lambda a, b: 10, breakeven_inflation_regime),
    M1Plugin("M1-GROWTH-INFL-QUAD", "M110", "macro_quad", ("fred_h15",),
             ((42, 63, 126, 252), (0.0, 0.05, 0.15, 0.30)), ("lb", "dz"),
             260, lambda a, b: 10, growth_infl_quadrant),
    # Pillar D: VIX Term Structure & VX Futures
    M1Plugin("M1-VIX-TERM-1Y", "M111", "vix_term", ("cboe_index",),
             ((1, 5, 10, 21), (0.90, 0.95, 1.00, 1.05)), ("ma_win", "bw_thr"),
             565, lambda a, b: 5, vix_term_1y_level),
    M1Plugin("M1-VIX-TERM-MOM", "M112", "vix_term", ("cboe_index",),
             ((42, 63, 126, 189), (0.50, 1.00, 1.50, 2.00)), ("lb", "z_thr"),
             735, lambda a, b: 5, vix_term_1y_zscore),
    M1Plugin("M1-VX-FUTURES-CONTANGO", "M113", "vx_futures", ("vx_futures",),
             ((1, 5, 10, 21), (0.95, 0.98, 1.00, 1.03)), ("ma_win", "bw_thr"),
             2165, lambda a, b: 5, vx_futures_contango),
    M1Plugin("M1-VX-FUTURES-BASIS", "M114", "vx_futures", ("cboe_index", "vx_futures"),
             ((1, 5, 10, 21), (0.95, 1.00, 1.05, 1.10)), ("ma_win", "basis_thr"),
             2165, lambda a, b: 5, vx_futures_basis_oi),
    # Pillar E: Cross-Equity Vol & Multi-Macro Composite
    M1Plugin("M1-CROSSVOL-RVX-VXN", "M115", "cross_vol", ("fred_cboe",),
             ((42, 63, 126, 252), (0.50, 0.75, 1.00, 1.50)), ("lb", "z_thr"),
             260, lambda a, b: 10, cross_vol_rvx_vxn),
    M1Plugin("M1-MACRO-COMPOSITE-3P", "M116", "macro_composite", ("treasury", "fred_h15", "cboe_index"),
             ((42, 63, 126, 252), (0.25, 0.50, 0.75, 1.00)), ("lb", "z_thr"),
             260, lambda a, b: 10, macro_composite_3p),
)


# ---------------------------------------------------------------------------
# Round 2: Interior Grid Expansions & QQQ=0% / TLT=0% Ablations (M117-M123)
# ---------------------------------------------------------------------------

def breakeven_infl_ext(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, thr_bp: float) -> np.ndarray:
    """M117: Extended T10YIE breakeven inflation regime with low-duration defense (TLT=0%)."""
    chg = (feat["t10yie"] - feat["t10yie"].shift(lb)).to_numpy(dtype=float)
    w_defl = vec(IEF=0.75, GLD=0.25)
    w_refl = vec(SPY=0.50, QQQ=0.30, GLD=0.20)
    w_mid = vec(SPY=0.55, QQQ=0.25, IEF=0.20)

    def f(d: int) -> np.ndarray:
        cv = chg[d]
        if not np.isfinite(cv):
            raise ValueError(f"M117 non-finite at d={d}")
        if cv <= -thr_bp:
            return w_defl
        if cv >= thr_bp:
            return w_refl
        return w_mid

    return _rows(days, f)


def breakeven_infl_spyonly(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, thr_bp: float) -> np.ndarray:
    """M118: Strict QQQ=0%, TLT=0% ablation of T10YIE breakeven inflation (SPY/IEF/GLD only)."""
    chg = (feat["t10yie"] - feat["t10yie"].shift(lb)).to_numpy(dtype=float)
    w_defl = vec(IEF=0.80, GLD=0.20)
    w_refl = vec(SPY=0.80, GLD=0.20)
    w_mid = vec(SPY=0.75, IEF=0.25)

    def f(d: int) -> np.ndarray:
        cv = chg[d]
        if not np.isfinite(cv):
            raise ValueError(f"M118 non-finite at d={d}")
        if cv <= -thr_bp:
            return w_defl
        if cv >= thr_bp:
            return w_refl
        return w_mid

    return _rows(days, f)


def yc_post_inversion_spyonly(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, mem_win: int, steep_bp: float) -> np.ndarray:
    """M119: Extended post-inversion bull-steepening with QQQ=0%, TLT=0% (SPY/IEF/GLD only)."""
    slope = feat["yc_10_3m"]
    y2 = feat["ty_2_yr"]
    s_np = slope.to_numpy(dtype=float)
    min_s = slope.rolling(mem_win, min_periods=mem_win).min().to_numpy(dtype=float)
    dy2 = (y2 - y2.shift(42)).to_numpy(dtype=float)

    w_exp = vec(SPY=1.00)
    w_inv = vec(SPY=0.50, IEF=0.35, GLD=0.15)
    w_danger = vec(IEF=0.80, GLD=0.20)

    def f(d: int) -> np.ndarray:
        sv, ms, d2 = s_np[d], min_s[d], dy2[d]
        if not (np.isfinite(sv) and np.isfinite(ms) and np.isfinite(d2)):
            raise ValueError(f"M119 non-finite at d={d}")
        if (ms < 0.0) and (sv - ms >= steep_bp) and (d2 < 0.0):
            return w_danger
        if sv < 0.0:
            return w_inv
        return w_exp

    return _rows(days, f)


def vix_term_1y_lowdur(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, ma_win: int, bw_thr: float) -> np.ndarray:
    """M120: Expanded VIX / VIX1Y backwardation with low-duration defense (TLT=0%)."""
    ratio = feat["vix_1y_ratio"].rolling(ma_win, min_periods=ma_win).mean().to_numpy(dtype=float)
    w_exp = vec(SPY=0.60, QQQ=0.40)
    w_mid = vec(SPY=0.60, IEF=0.25, GLD=0.15)
    w_def = vec(IEF=0.80, GLD=0.20)

    def f(d: int) -> np.ndarray:
        rv = ratio[d]
        if not np.isfinite(rv):
            raise ValueError(f"M120 non-finite at d={d}")
        if rv >= bw_thr:
            return w_def
        if rv <= bw_thr - 0.12:
            return w_exp
        return w_mid

    return _rows(days, f)


def vix_term_1y_spyonly(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, ma_win: int, bw_thr: float) -> np.ndarray:
    """M121: Strict QQQ=0%, TLT=0% ablation of VIX / VIX1Y backwardation (SPY/IEF/GLD only)."""
    ratio = feat["vix_1y_ratio"].rolling(ma_win, min_periods=ma_win).mean().to_numpy(dtype=float)
    w_exp = vec(SPY=1.00)
    w_mid = vec(SPY=0.60, IEF=0.25, GLD=0.15)
    w_def = vec(IEF=0.80, GLD=0.20)

    def f(d: int) -> np.ndarray:
        rv = ratio[d]
        if not np.isfinite(rv):
            raise ValueError(f"M121 non-finite at d={d}")
        if rv >= bw_thr:
            return w_def
        if rv <= bw_thr - 0.12:
            return w_exp
        return w_mid

    return _rows(days, f)


def credit_quality_spr_spyonly(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, thr_z: float) -> np.ndarray:
    """M122: Pure corporate quality spread (BAA - AAA) with QQQ=0%, TLT=0% (SPY/IEF/GLD only)."""
    z = _vol_norm_diff(feat["baa_aaa"], lb, vol_win=63)
    w_exp = vec(SPY=1.00)
    w_mid = vec(SPY=0.60, IEF=0.30, GLD=0.10)
    w_def = vec(IEF=0.80, GLD=0.20)

    def f(d: int) -> np.ndarray:
        zv = z[d]
        if not np.isfinite(zv):
            raise ValueError(f"M122 non-finite at d={d}")
        if zv >= thr_z:
            return w_def
        if zv <= -thr_z:
            return w_exp
        return w_mid

    return _rows(days, f)


def realyield_breakeven_spyonly(ac: pd.DataFrame, ao: pd.DataFrame, feat: pd.DataFrame, days: np.ndarray, lb: int, thr_bp: float) -> np.ndarray:
    """M123: Pure TIPS Real Yield (DFII10) + Breakeven (T10YIE) rotation, QQQ=0%, TLT=0% (SPY/IEF/GLD)."""
    d_be = (feat["t10yie"] - feat["t10yie"].shift(lb)).to_numpy(dtype=float)
    d_ry = (feat["dfii10"] - feat["dfii10"].shift(lb)).to_numpy(dtype=float)

    w_defl = vec(IEF=0.80, GLD=0.20)
    w_gold_eq = vec(SPY=0.50, GLD=0.50)
    w_eq = vec(SPY=1.00)

    def f(d: int) -> np.ndarray:
        be, ry = d_be[d], d_ry[d]
        if not (np.isfinite(be) and np.isfinite(ry)):
            raise ValueError(f"M123 non-finite at d={d}")
        if be <= -thr_bp:
            return w_defl
        if ry <= -thr_bp:
            return w_gold_eq
        return w_eq

    return _rows(days, f)


PLUGINS_R2: tuple[M1Plugin, ...] = (
    M1Plugin("M1-BREAKEVEN-INFL-EXT", "M117", "inflation", ("fred_h15",),
             ((10, 21, 42, 63, 126, 252), (0.10, 0.20, 0.35, 0.50, 0.70)), ("lb", "thr_bp"),
             260, lambda a, b: 10, breakeven_infl_ext),
    M1Plugin("M1-BREAKEVEN-SPYONLY", "M118", "inflation", ("fred_h15",),
             ((21, 42, 63, 126, 252), (0.15, 0.25, 0.35, 0.50)), ("lb", "thr_bp"),
             260, lambda a, b: 10, breakeven_infl_spyonly),
    M1Plugin("M1-POSTINV-EXT-SPYONLY", "M119", "yield_curve", ("treasury",),
             ((189, 252, 378, 504, 630), (0.15, 0.30, 0.50, 0.75)), ("mem_win", "steep_bp"),
             640, lambda a, b: 10, yc_post_inversion_spyonly),
    M1Plugin("M1-VIX-TERM-1Y-LOWDUR", "M120", "vix_term", ("cboe_index",),
             ((5, 10, 21, 42), (0.90, 0.95, 1.00, 1.05, 1.10)), ("ma_win", "bw_thr"),
             585, lambda a, b: 5, vix_term_1y_lowdur),
    M1Plugin("M1-VIX-TERM-1Y-SPYONLY", "M121", "vix_term", ("cboe_index",),
             ((5, 10, 21, 42), (0.95, 1.00, 1.05, 1.10)), ("ma_win", "bw_thr"),
             585, lambda a, b: 5, vix_term_1y_spyonly),
    M1Plugin("M1-QUALITY-SPR-SPYONLY", "M122", "credit_spread", ("fred_h15",),
             ((42, 63, 126, 189, 252), (0.25, 0.50, 0.75, 1.00)), ("lb", "thr_z"),
             260, lambda a, b: 10, credit_quality_spr_spyonly),
    M1Plugin("M1-REALYIELD-BE-SPYONLY", "M123", "real_yield", ("fred_h15",),
             ((21, 42, 63, 126), (0.15, 0.25, 0.35, 0.50)), ("lb", "thr_bp"),
             260, lambda a, b: 10, realyield_breakeven_spyonly),
)
