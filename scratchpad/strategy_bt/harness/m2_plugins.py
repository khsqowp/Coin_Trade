"""Lane M2 US CFTC COT positioning strategy families (TRAIN <= 2018-10-26).

All Round 1 families are 100% pure-COT signals (no price-based credit/vol/corr inputs)
mapped strictly causally (Tuesday as-of -> Friday close -> Monday open fill) to the
11 approved US ETFs via frozen lane_t_us_etf.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping

import numpy as np
import pandas as pd

import hx_us
from hx_us import IDX, SYMBOLS, vec
import m2_cot_data as C


@dataclass(frozen=True)
class M2Plugin:
    name: str
    prefix: str
    axes: tuple[tuple, tuple]
    axis_names: tuple[str, str]
    warmup: int
    cadence_weeks: Callable[[object, object], int]
    weights: Callable  # (ac, ao, days, a, b, cot=None) -> (len(days), 11)
    cot_kind: str = "futures_only"
    description: str = ""


# Reusable target weight vectors (sum to 1.0, long-only)
W_GROWTH = vec(SPY=0.60, QQQ=0.40)
W_NEUTRAL = vec(SPY=0.60, IEF=0.30, GLD=0.10)
W_LOWDUR = vec(IEF=0.80, GLD=0.20)
W_BONDDEF = vec(IEF=0.40, TLT=0.40, GLD=0.20)
W_BALDEF = vec(IEF=0.60, TLT=0.20, GLD=0.20)
W_SPY = vec(SPY=1.0)
W_IEF = vec(IEF=1.0)


def _get_cot(cot: Mapping[str, pd.DataFrame] | None, kind: str = "futures_only") -> Mapping[str, pd.DataFrame]:
    return C.get_cot_weekly(kind=kind) if cot is None else cot


def _aligned_z(cot: Mapping[str, pd.DataFrame], alias: str, col: str, win: int, sessions: pd.DatetimeIndex) -> np.ndarray:
    df = cot[alias]
    z = C.rolling_zscore(df[col], int(win))
    return C.align_table_feature(df, z, sessions)


def _aligned_pct(cot: Mapping[str, pd.DataFrame], alias: str, col: str, win: int, sessions: pd.DatetimeIndex) -> np.ndarray:
    df = cot[alias]
    pct = C.rolling_pct_rank(df[col], int(win))
    return C.align_table_feature(df, pct, sessions)


def _aligned_vel(cot: Mapping[str, pd.DataFrame], alias: str, col: str, d_wk: int, sessions: pd.DatetimeIndex, norm_win: int = 52) -> np.ndarray:
    """N-week change normalized by backward-looking rolling std of N-week changes."""
    df = cot[alias]
    chg = df[col] - df[col].shift(int(d_wk))
    sd = chg.rolling(norm_win, min_periods=norm_win).std(ddof=1).replace(0.0, np.nan)
    return C.align_table_feature(df, chg / sd, sessions)


def _three_state(sig: np.ndarray, days: np.ndarray, thr: float, hi_w: np.ndarray, mid_w: np.ndarray, lo_w: np.ndarray) -> np.ndarray:
    out = np.empty((len(days), len(SYMBOLS)), dtype=float)
    for i, d in enumerate(days):
        v = sig[int(d)]
        if not np.isfinite(v):
            out[i] = mid_w
        elif v >= thr:
            out[i] = hi_w
        elif v <= -thr:
            out[i] = lo_w
        else:
            out[i] = mid_w
    return out


def _softmax_subset(scores: np.ndarray, etfs: tuple[str, ...], tau: float) -> np.ndarray:
    out = np.zeros((scores.shape[0], len(SYMBOLS)), dtype=float)
    idxs = [IDX[s] for s in etfs]
    for i in range(scores.shape[0]):
        row = scores[i]
        if not np.isfinite(row).all():
            w = np.full(len(etfs), 1.0 / len(etfs))
        else:
            logits = tau * row
            logits = logits - np.max(logits)
            ex = np.exp(logits)
            w = ex / np.sum(ex)
        for j, sym_idx in enumerate(idxs):
            out[i, sym_idx] = w[j]
    return out


# --- Round 1: 16 Pure-COT Families across Equity Index, Treasuries, Gold, USD ---

def w_es_contrarian(ac, ao, days, win, thr, cot=None):
    """M2-01: ES speculator extreme crowding contrarian reversal."""
    c = _get_cot(cot)
    z = _aligned_z(c, "ES", "spec_net", win, ac.index)
    return _three_state(z, days, float(thr), hi_w=W_LOWDUR, mid_w=W_NEUTRAL, lo_w=W_GROWTH)


def w_es_trend(ac, ao, days, win, thr, cot=None):
    """M2-02: ES speculator positioning trend following."""
    c = _get_cot(cot)
    z = _aligned_z(c, "ES", "spec_net", win, ac.index)
    return _three_state(z, days, float(thr), hi_w=W_GROWTH, mid_w=W_NEUTRAL, lo_w=W_LOWDUR)


def w_es_velocity(ac, ao, days, d_wk, thr, cot=None):
    """M2-03: ES speculator net positioning N-week velocity (flow momentum)."""
    c = _get_cot(cot)
    v = _aligned_vel(c, "ES", "spec_net", d_wk, ac.index)
    return _three_state(v, days, float(thr), hi_w=W_GROWTH, mid_w=W_NEUTRAL, lo_w=W_LOWDUR)


def w_es_comm_div(ac, ao, days, win, thr, cot=None):
    """M2-04: Equity (ES+NQ) Commercial minus Speculator divergence."""
    c = _get_cot(cot)
    z_es = _aligned_z(c, "ES", "comm_spec_div", win, ac.index)
    z_nq = _aligned_z(c, "NQ", "comm_spec_div", win, ac.index)
    z = 0.5 * (z_es + z_nq)
    return _three_state(z, days, float(thr), hi_w=W_GROWTH, mid_w=W_NEUTRAL, lo_w=W_LOWDUR)


def w_eq_index_rot(ac, ao, days, win, def_thr, cot=None):
    """M2-05: Rotate among SPY/QQQ/DIA by ES/NQ/YM commercial z-score; defend when avg < def_thr."""
    c = _get_cot(cot)
    z_es = _aligned_z(c, "ES", "comm_net", win, ac.index)
    z_nq = _aligned_z(c, "NQ", "comm_net", win, ac.index)
    z_ym = _aligned_z(c, "YM", "comm_net", win, ac.index)
    out = np.empty((len(days), len(SYMBOLS)), dtype=float)
    etfs = ("SPY", "QQQ", "DIA")
    for i, d in enumerate(days):
        vals = np.array([z_es[d], z_nq[d], z_ym[d]], dtype=float)
        if not np.isfinite(vals).all():
            out[i] = W_NEUTRAL
            continue
        if float(np.mean(vals)) <= float(def_thr):
            out[i] = W_LOWDUR
        else:
            best = etfs[int(np.argmax(vals))]
            out[i] = vec(**{best: 0.70, "IEF": 0.20, "GLD": 0.10})
    return out


def w_bond_extreme(ac, ao, days, win, thr, cot=None):
    """M2-06: Treasury (ZN+ZB) speculator extreme contrarian (crowded short bonds -> buy bonds)."""
    c = _get_cot(cot)
    z_zn = _aligned_z(c, "ZN", "spec_net", win, ac.index)
    z_zb = _aligned_z(c, "ZB", "spec_net", win, ac.index)
    z = 0.5 * (z_zn + z_zb)
    return _three_state(z, days, float(thr), hi_w=W_GROWTH, mid_w=W_NEUTRAL, lo_w=W_BONDDEF)


def w_bond_trend(ac, ao, days, win, thr, cot=None):
    """M2-07: Treasury (ZN+ZB) speculator trend (flight-to-safety flow into bonds -> defense)."""
    c = _get_cot(cot)
    z_zn = _aligned_z(c, "ZN", "spec_net", win, ac.index)
    z_zb = _aligned_z(c, "ZB", "spec_net", win, ac.index)
    z = 0.5 * (z_zn + z_zb)
    return _three_state(z, days, float(thr), hi_w=W_BALDEF, mid_w=W_NEUTRAL, lo_w=W_GROWTH)


def w_curve_spread(ac, ao, days, win, thr, cot=None):
    """M2-08: Yield-curve positioning spread: z(ZB spec) - z(ZT spec) (flattening -> defense)."""
    c = _get_cot(cot)
    z_zb = _aligned_z(c, "ZB", "spec_net", win, ac.index)
    z_zt = _aligned_z(c, "ZT", "spec_net", win, ac.index)
    s = z_zb - z_zt
    return _three_state(s, days, float(thr), hi_w=W_LOWDUR, mid_w=W_NEUTRAL, lo_w=W_GROWTH)


def w_gold_contrarian(ac, ao, days, win, thr, cot=None):
    """M2-09: Gold (GC) speculator crowding contrarian (spec washed out -> buy GLD)."""
    c = _get_cot(cot)
    z = _aligned_z(c, "GC", "spec_net", win, ac.index)
    w_no_gld = vec(SPY=0.70, IEF=0.30)
    w_mid = vec(SPY=0.60, IEF=0.25, GLD=0.15)
    w_buy_gld = vec(GLD=0.50, SPY=0.30, IEF=0.20)
    return _three_state(z, days, float(thr), hi_w=w_no_gld, mid_w=w_mid, lo_w=w_buy_gld)


def w_gold_trend_hedge(ac, ao, days, win, thr, cot=None):
    """M2-10: Gold (GC) speculator trend as macro inflation/stress hedge."""
    c = _get_cot(cot)
    z = _aligned_z(c, "GC", "spec_net", win, ac.index)
    w_hedge = vec(GLD=0.40, IEF=0.40, SPY=0.20)
    return _three_state(z, days, float(thr), hi_w=w_hedge, mid_w=W_NEUTRAL, lo_w=W_GROWTH)


def w_usd_global_rot(ac, ao, days, win, thr, cot=None):
    """M2-11: USD (DX) speculator contrarian -> rotate between Global/EM/Gold and US."""
    c = _get_cot(cot)
    z = _aligned_z(c, "DX", "spec_net", win, ac.index)
    w_global = vec(SPY=0.30, EEM=0.20, EFA=0.20, GLD=0.30)
    w_mid = vec(SPY=0.60, IEF=0.25, GLD=0.15)
    w_us_def = vec(SPY=0.50, IEF=0.50)
    return _three_state(z, days, float(thr), hi_w=w_global, mid_w=w_mid, lo_w=w_us_def)


def w_usd_riskoff(ac, ao, days, win, thr, cot=None):
    """M2-12: USD (DX) speculator inflow trend as global dollar-squeeze risk-off gate."""
    c = _get_cot(cot)
    z = _aligned_z(c, "DX", "spec_net", win, ac.index)
    return _three_state(z, days, float(thr), hi_w=W_LOWDUR, mid_w=W_NEUTRAL, lo_w=W_GROWTH)


def w_multi_riskappetite(ac, ao, days, win, thr, cot=None):
    """M2-13: 4-complex COT Risk-Appetite composite (+ES - ZN - DX - GC) / 4 trend."""
    c = _get_cot(cot)
    z_es = _aligned_z(c, "ES", "spec_net", win, ac.index)
    z_zn = _aligned_z(c, "ZN", "spec_net", win, ac.index)
    z_dx = _aligned_z(c, "DX", "spec_net", win, ac.index)
    z_gc = _aligned_z(c, "GC", "spec_net", win, ac.index)
    ra = 0.25 * (z_es - z_zn - z_dx - z_gc)
    return _three_state(ra, days, float(thr), hi_w=W_GROWTH, mid_w=W_NEUTRAL, lo_w=W_LOWDUR)


def w_multi_contrarian_softmax(ac, ao, days, win, tau, cot=None):
    """M2-14: Direct 5-ETF softmax allocation by each asset's commercial-minus-speculator percentile."""
    c = _get_cot(cot)
    p_es = _aligned_pct(c, "ES", "comm_spec_div", win, ac.index)
    p_nq = _aligned_pct(c, "NQ", "comm_spec_div", win, ac.index)
    p_zn = _aligned_pct(c, "ZN", "comm_spec_div", win, ac.index)
    p_zb = _aligned_pct(c, "ZB", "comm_spec_div", win, ac.index)
    p_gc = _aligned_pct(c, "GC", "comm_spec_div", win, ac.index)
    scores = np.column_stack([p_es[days], p_nq[days], p_zn[days], p_zb[days], p_gc[days]]) - 0.5
    return _softmax_subset(scores, ("SPY", "QQQ", "IEF", "TLT", "GLD"), float(tau))


def w_multi_flow_softmax(ac, ao, days, d_wk, tau, cot=None):
    """M2-15: Direct 5-ETF softmax allocation by each asset's N-week speculator flow velocity."""
    c = _get_cot(cot)
    v_es = _aligned_vel(c, "ES", "spec_net", d_wk, ac.index)
    v_nq = _aligned_vel(c, "NQ", "spec_net", d_wk, ac.index)
    v_zn = _aligned_vel(c, "ZN", "spec_net", d_wk, ac.index)
    v_zb = _aligned_vel(c, "ZB", "spec_net", d_wk, ac.index)
    v_gc = _aligned_vel(c, "GC", "spec_net", d_wk, ac.index)
    scores = np.clip(np.column_stack([v_es[days], v_nq[days], v_zn[days], v_zb[days], v_gc[days]]), -3.0, 3.0)
    return _softmax_subset(scores, ("SPY", "QQQ", "IEF", "TLT", "GLD"), float(tau))


def w_overlay_spy_crowd(ac, ao, days, win, pct_hi, cot=None):
    """M2-16: Pure SPY vs IEF (US-COT-OVERLAY revisit) — defend when ES spec pct >= pct_hi."""
    c = _get_cot(cot)
    pct = _aligned_pct(c, "ES", "spec_net", win, ac.index)
    out = np.empty((len(days), len(SYMBOLS)), dtype=float)
    for i, d in enumerate(days):
        v = pct[int(d)]
        out[i] = W_IEF if (np.isfinite(v) and v >= float(pct_hi)) else W_SPY
    return out


PLUGINS_R1: list[M2Plugin] = [
    M2Plugin("M2-ES-CONTRARIAN", "M201", ((26, 52, 104, 156), (0.75, 1.0, 1.25, 1.5)), ("win_wk", "thr"), 253, lambda a, b: 1, w_es_contrarian, description="ES speculator crowding contrarian"),
    M2Plugin("M2-ES-TREND", "M202", ((26, 52, 104, 156), (0.25, 0.5, 0.75, 1.0)), ("win_wk", "thr"), 253, lambda a, b: 1, w_es_trend, description="ES speculator positioning trend"),
    M2Plugin("M2-ES-VELOCITY", "M203", ((4, 8, 13, 26), (0.5, 0.75, 1.0, 1.25)), ("d_wk", "thr"), 253, lambda a, b: 1, w_es_velocity, description="ES speculator N-week flow velocity"),
    M2Plugin("M2-ES-COMM-DIV", "M204", ((26, 52, 104, 156), (0.5, 0.75, 1.0, 1.25)), ("win_wk", "thr"), 253, lambda a, b: 1, w_es_comm_div, description="ES+NQ commercial minus speculator divergence"),
    M2Plugin("M2-EQ-INDEX-ROT", "M205", ((26, 52, 104, 156), (-1.25, -0.75, -0.25, 0.25)), ("win_wk", "def_thr"), 253, lambda a, b: 1, w_eq_index_rot, description="SPY/QQQ/DIA rotation by commercial COT + defense"),
    M2Plugin("M2-BOND-EXTREME", "M206", ((26, 52, 104, 156), (0.5, 0.75, 1.0, 1.25)), ("win_wk", "thr"), 253, lambda a, b: 1, w_bond_extreme, description="ZN+ZB speculator extreme contrarian"),
    M2Plugin("M2-BOND-TREND", "M207", ((26, 52, 104, 156), (0.25, 0.5, 0.75, 1.0)), ("win_wk", "thr"), 253, lambda a, b: 1, w_bond_trend, description="ZN+ZB speculator flight-to-safety trend"),
    M2Plugin("M2-CURVE-SPREAD", "M208", ((26, 52, 104, 156), (0.5, 0.75, 1.0, 1.5)), ("win_wk", "thr"), 253, lambda a, b: 1, w_curve_spread, description="ZB vs ZT positioning curve slope"),
    M2Plugin("M2-GOLD-CONTRARIAN", "M209", ((26, 52, 104, 156), (0.5, 0.75, 1.0, 1.5)), ("win_wk", "thr"), 253, lambda a, b: 1, w_gold_contrarian, description="GC speculator crowding contrarian"),
    M2Plugin("M2-GOLD-TREND", "M210", ((26, 52, 104, 156), (0.25, 0.5, 0.75, 1.0)), ("win_wk", "thr"), 253, lambda a, b: 1, w_gold_trend_hedge, description="GC speculator trend macro hedge"),
    M2Plugin("M2-USD-GLOBAL-ROT", "M211", ((26, 52, 104, 156), (0.5, 0.75, 1.0, 1.5)), ("win_wk", "thr"), 253, lambda a, b: 1, w_usd_global_rot, description="DX contrarian global/EM/gold vs US rotation"),
    M2Plugin("M2-USD-RISKOFF", "M212", ((26, 52, 104, 156), (0.25, 0.5, 0.75, 1.0)), ("win_wk", "thr"), 253, lambda a, b: 1, w_usd_riskoff, description="DX speculator trend dollar-squeeze risk-off"),
    M2Plugin("M2-MULTI-RISKAPP", "M213", ((26, 52, 104, 156), (0.20, 0.40, 0.60, 0.80)), ("win_wk", "thr"), 253, lambda a, b: 1, w_multi_riskappetite, description="4-complex COT risk appetite composite"),
    M2Plugin("M2-MULTI-COMM-SM", "M214", ((26, 52, 104, 156), (1.0, 2.0, 4.0, 6.0)), ("win_wk", "tau"), 253, lambda a, b: 1, w_multi_contrarian_softmax, description="5-ETF commercial-spec divergence softmax"),
    M2Plugin("M2-MULTI-FLOW-SM", "M215", ((4, 8, 13, 26), (0.5, 1.0, 2.0, 3.0)), ("d_wk", "tau"), 253, lambda a, b: 1, w_multi_flow_softmax, description="5-ETF speculator velocity flow softmax"),
    M2Plugin("M2-OVERLAY-SPY", "M216", ((26, 52, 104, 156), (0.75, 0.85, 0.90)), ("win_wk", "pct_hi"), 253, lambda a, b: 1, w_overlay_spy_crowd, description="US-COT-OVERLAY revisit: pure SPY vs IEF"),
]


# --- Round 2: Refinements, Outer-Grid Expansions, QQQ-Free Ablations & New COT Mechanisms ---

W_SPY_MID = vec(SPY=0.60, IEF=0.30, GLD=0.10)
W_SPY_ONLY = vec(SPY=1.0)
W_PURE_IEF_MID = vec(SPY=0.50, IEF=0.50)


def w_usd_riskoff_spyonly(ac, ao, days, win, thr, cot=None):
    """M2-17: QQQ-free ablation of M2-USD-RISKOFF (E=SPY 100%, N=SPY60/IEF30/GLD10, S=IEF80/GLD20)."""
    c = _get_cot(cot)
    z = _aligned_z(c, "DX", "spec_net", win, ac.index)
    return _three_state(z, days, float(thr), hi_w=W_LOWDUR, mid_w=W_SPY_MID, lo_w=W_SPY_ONLY)


def w_usd_riskoff_pureief(ac, ao, days, win, thr, cot=None):
    """M2-18: Strict 2-asset SPY/IEF ablation of M2-USD-RISKOFF (no QQQ, no GLD, no TLT)."""
    c = _get_cot(cot)
    z = _aligned_z(c, "DX", "spec_net", win, ac.index)
    return _three_state(z, days, float(thr), hi_w=W_IEF, mid_w=W_PURE_IEF_MID, lo_w=W_SPY_ONLY)


def w_usd_riskoff_ext(ac, ao, days, win, thr, cot=None):
    """M2-19: Expanded grid for M2-USD-RISKOFF (win 39..156 x thr 0.0..1.25)."""
    c = _get_cot(cot)
    z = _aligned_z(c, "DX", "spec_net", win, ac.index)
    return _three_state(z, days, float(thr), hi_w=W_LOWDUR, mid_w=W_NEUTRAL, lo_w=W_GROWTH)


def w_usd_cadence(ac, ao, days, win, cad_wk, cot=None):
    """M2-20: Rebalance cadence sensitivity (1/2/4 weeks) for M2-USD-RISKOFF at thr=0.50."""
    c = _get_cot(cot)
    z = _aligned_z(c, "DX", "spec_net", win, ac.index)
    return _three_state(z, days, 0.50, hi_w=W_LOWDUR, mid_w=W_NEUTRAL, lo_w=W_GROWTH)


def w_usd_comm_div(ac, ao, days, win, thr, cot=None):
    """M2-21: USD Commercial-minus-Speculator divergence (high comm vs spec -> risk-on)."""
    c = _get_cot(cot)
    z = _aligned_z(c, "DX", "comm_spec_div", win, ac.index)
    return _three_state(z, days, float(thr), hi_w=W_GROWTH, mid_w=W_NEUTRAL, lo_w=W_LOWDUR)


def w_usd_pct(ac, ao, days, win, band, cot=None):
    """M2-22: USD speculator rolling percentile rank (non-parametric alternative to z-score)."""
    c = _get_cot(cot)
    pct = _aligned_pct(c, "DX", "spec_net", win, ac.index) - 0.5
    return _three_state(pct, days, float(band), hi_w=W_LOWDUR, mid_w=W_NEUTRAL, lo_w=W_GROWTH)


def w_usd_fo(ac, ao, days, win, thr, cot=None):
    """M2-23: Legacy Futures+Options Combined (deahistfo) USD risk-off verification."""
    c = _get_cot(cot, kind="futures_options")
    z = _aligned_z(c, "DX", "spec_net", win, ac.index)
    return _three_state(z, days, float(thr), hi_w=W_LOWDUR, mid_w=W_NEUTRAL, lo_w=W_GROWTH)


def w_bond_lowdur(ac, ao, days, win, thr, cot=None):
    """M2-24: Treasury (ZN+ZB) speculator contrarian with low-duration defense (no TLT)."""
    c = _get_cot(cot)
    z_zn = _aligned_z(c, "ZN", "spec_net", win, ac.index)
    z_zb = _aligned_z(c, "ZB", "spec_net", win, ac.index)
    z = 0.5 * (z_zn + z_zb)
    return _three_state(z, days, float(thr), hi_w=W_GROWTH, mid_w=W_NEUTRAL, lo_w=W_LOWDUR)


def w_multi_comm_lowdur(ac, ao, days, win, tau, cot=None):
    """M2-25: 4-ETF (no TLT) commercial-minus-speculator percentile softmax (SPY/QQQ/IEF/GLD)."""
    c = _get_cot(cot)
    p_es = _aligned_pct(c, "ES", "comm_spec_div", win, ac.index)
    p_nq = _aligned_pct(c, "NQ", "comm_spec_div", win, ac.index)
    p_zn = _aligned_pct(c, "ZN", "comm_spec_div", win, ac.index)
    p_gc = _aligned_pct(c, "GC", "comm_spec_div", win, ac.index)
    scores = np.column_stack([p_es[days], p_nq[days], p_zn[days], p_gc[days]]) - 0.5
    return _softmax_subset(scores, ("SPY", "QQQ", "IEF", "GLD"), float(tau))


def w_usd_bond_combo(ac, ao, days, win, thr, cot=None):
    """M2-26: Two-pillar macro COT: USD squeeze (-z_DX) + Treasury contrarian (+z_ZN/ZB)."""
    c = _get_cot(cot)
    z_dx = _aligned_z(c, "DX", "spec_net", win, ac.index)
    z_zn = _aligned_z(c, "ZN", "spec_net", win, ac.index)
    z_zb = _aligned_z(c, "ZB", "spec_net", win, ac.index)
    score = 0.5 * (-z_dx) + 0.25 * (z_zn + z_zb)
    return _three_state(score, days, float(thr), hi_w=W_GROWTH, mid_w=W_NEUTRAL, lo_w=W_LOWDUR)


def w_usd_bond_spyonly(ac, ao, days, win, thr, cot=None):
    """M2-27: QQQ-free two-pillar macro COT (USD squeeze + Treasury contrarian, pure SPY vs IEF/GLD)."""
    c = _get_cot(cot)
    z_dx = _aligned_z(c, "DX", "spec_net", win, ac.index)
    z_zn = _aligned_z(c, "ZN", "spec_net", win, ac.index)
    z_zb = _aligned_z(c, "ZB", "spec_net", win, ac.index)
    score = 0.5 * (-z_dx) + 0.25 * (z_zn + z_zb)
    return _three_state(score, days, float(thr), hi_w=W_SPY_ONLY, mid_w=W_SPY_MID, lo_w=W_LOWDUR)


def w_small_trader_fade(ac, ao, days, win, thr, cot=None):
    """M2-28: Fade Nonreportable (small trader) extremes on ES & DX."""
    c = _get_cot(cot)
    z_es = _aligned_z(c, "ES", "small_net", win, ac.index)
    z_dx = _aligned_z(c, "DX", "small_net", win, ac.index)
    # Small traders crowded long ES or short DX -> defensive; opposite -> growth
    score = 0.5 * (-z_es + z_dx)
    return _three_state(score, days, float(thr), hi_w=W_GROWTH, mid_w=W_NEUTRAL, lo_w=W_LOWDUR)


def w_oi_pressure(ac, ao, days, win, thr, cot=None):
    """M2-29: Open-interest weighted DX positioning surge (z(DX spec_net) * clip(1 + z(DX oi), 0.2, 2.0))."""
    c = _get_cot(cot)
    z_dx = _aligned_z(c, "DX", "spec_net", win, ac.index)
    z_oi = _aligned_z(c, "DX", "oi", win, ac.index)
    mult = np.clip(1.0 + 0.5 * z_oi, 0.25, 2.0)
    score = z_dx * mult
    return _three_state(score, days, float(thr), hi_w=W_LOWDUR, mid_w=W_NEUTRAL, lo_w=W_GROWTH)


PLUGINS_R2: list[M2Plugin] = [
    M2Plugin("M2-USD-SPYONLY", "M217", ((39, 52, 78, 104, 156), (0.25, 0.50, 0.75, 1.00)), ("win_wk", "thr"), 253, lambda a, b: 1, w_usd_riskoff_spyonly, description="QQQ-free DX risk-off (SPY vs IEF80/GLD20)"),
    M2Plugin("M2-USD-PUREIEF", "M218", ((39, 52, 78, 104, 156), (0.25, 0.50, 0.75, 1.00)), ("win_wk", "thr"), 253, lambda a, b: 1, w_usd_riskoff_pureief, description="2-asset DX risk-off (SPY vs IEF 100%)"),
    M2Plugin("M2-USD-RISKOFF-EXT", "M219", ((39, 52, 78, 104, 130, 156), (0.0, 0.25, 0.50, 0.75, 1.00, 1.25)), ("win_wk", "thr"), 253, lambda a, b: 1, w_usd_riskoff_ext, description="Expanded grid for DX risk-off"),
    M2Plugin("M2-USD-CADENCE", "M220", ((52, 78, 104, 130, 156), (1, 2, 4)), ("win_wk", "cad_wk"), 253, lambda a, b: int(b), w_usd_cadence, description="Cadence sensitivity (1/2/4w) for DX risk-off"),
    M2Plugin("M2-USD-COMM-DIV", "M221", ((39, 52, 78, 104, 156), (0.25, 0.50, 0.75, 1.00)), ("win_wk", "thr"), 253, lambda a, b: 1, w_usd_comm_div, description="DX commercial-minus-speculator divergence"),
    M2Plugin("M2-USD-PCT", "M222", ((39, 52, 78, 104, 156), (0.10, 0.20, 0.30, 0.35)), ("win_wk", "band"), 253, lambda a, b: 1, w_usd_pct, description="DX speculator rolling percentile rank"),
    M2Plugin("M2-USD-FUTOPT", "M223", ((52, 78, 104, 156), (0.25, 0.50, 0.75, 1.00)), ("win_wk", "thr"), 253, lambda a, b: 1, w_usd_fo, cot_kind="futures_options", description="Legacy Futures+Options Combined DX risk-off"),
    M2Plugin("M2-BOND-LOWDUR", "M224", ((39, 52, 78, 104, 156), (0.50, 0.75, 1.00, 1.25)), ("win_wk", "thr"), 253, lambda a, b: 1, w_bond_lowdur, description="Treasury (ZN+ZB) contrarian with low-duration defense"),
    M2Plugin("M2-MULTI-COMM-LD", "M225", ((26, 52, 104, 156), (1.0, 2.0, 4.0, 6.0)), ("win_wk", "tau"), 253, lambda a, b: 1, w_multi_comm_lowdur, description="4-ETF (no TLT) commercial-spec divergence softmax"),
    M2Plugin("M2-USD-BOND-COMBO", "M226", ((39, 52, 78, 104, 156), (0.25, 0.50, 0.75, 1.00)), ("win_wk", "thr"), 253, lambda a, b: 1, w_usd_bond_combo, description="2-pillar COT: USD squeeze + Treasury contrarian"),
    M2Plugin("M2-USDBOND-SPYONLY", "M227", ((39, 52, 78, 104, 156), (0.25, 0.50, 0.75, 1.00)), ("win_wk", "thr"), 253, lambda a, b: 1, w_usd_bond_spyonly, description="QQQ-free 2-pillar COT (USD + Treasury)"),
    M2Plugin("M2-SMALL-FADE", "M228", ((26, 52, 104, 156), (0.25, 0.50, 0.75, 1.00)), ("win_wk", "thr"), 253, lambda a, b: 1, w_small_trader_fade, description="Fade Nonreportable small-trader ES+DX extremes"),
    M2Plugin("M2-USD-OI-SURGE", "M229", ((39, 52, 78, 104, 156), (0.25, 0.50, 0.75, 1.00)), ("win_wk", "thr"), 253, lambda a, b: 1, w_oi_pressure, description="Open-interest weighted DX positioning pressure"),
]


# --- Round 3: Outer-Grid Interiority Checks (Pure SPY / QQQ=0%) ---

def w_usd_pct_spyonly(ac, ao, days, win, band, cot=None):
    """M2-32: QQQ-free non-parametric percentile rank DX risk-off."""
    c = _get_cot(cot)
    pct = _aligned_pct(c, "DX", "spec_net", win, ac.index) - 0.5
    return _three_state(pct, days, float(band), hi_w=W_LOWDUR, mid_w=W_SPY_MID, lo_w=W_SPY_ONLY)


PLUGINS_R3: list[M2Plugin] = [
    M2Plugin("M2-USD-SPYONLY-OUTER", "M230", ((20, 26, 39, 52, 78, 104), (0.25, 0.50, 0.75, 1.00, 1.25)), ("win_wk", "thr"), 253, lambda a, b: 1, w_usd_riskoff_spyonly, description="Outer-grid interior check: QQQ-free DX risk-off"),
    M2Plugin("M2-USDBOND-OUTER", "M231", ((39, 52, 78, 104, 156), (0.50, 0.75, 1.00, 1.25, 1.50)), ("win_wk", "thr"), 253, lambda a, b: 1, w_usd_bond_spyonly, description="Outer-grid interior check: QQQ-free USD+Bond 2-pillar"),
    M2Plugin("M2-USD-PCT-SPYONLY", "M232", ((26, 39, 52, 78, 104, 156), (0.15, 0.25, 0.30, 0.35, 0.40)), ("win_wk", "band"), 253, lambda a, b: 1, w_usd_pct_spyonly, description="Outer-grid QQQ-free DX percentile rank"),
]

ALL_PLUGINS: list[M2Plugin] = list(PLUGINS_R1) + list(PLUGINS_R2) + list(PLUGINS_R3)
