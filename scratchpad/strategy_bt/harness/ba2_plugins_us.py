"""BA2 US ETF strategy family plugins (4 distinct families with declarative parameter axes).

Operates on the frozen approved 11-ETF universe (hx_us.SYMBOLS) strictly <= 2018-10-26.
Every weights_fn is strictly causal (day d uses rows <= d only), pure, deterministic,
finite, long-only (w >= 0), and sums to 1.0.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from ba2_loaders import UsEtfUniversePanel


def _apply_us_eligibility(
    w: np.ndarray,
    eligible_row: np.ndarray | None,
    ief_idx: int,
) -> np.ndarray:
    """Redirect any weight on an ineligible non-cash symbol to IEF (cash fallback)."""
    if eligible_row is None:
        return w
    out = w.copy()
    inelig = ~eligible_row
    inelig[ief_idx] = False
    removed = float(out[inelig].sum())
    if removed > 0.0:
        out[inelig] = 0.0
        out[ief_idx] += removed
    return out


def _vec(symbols: tuple[str, ...], **alloc: float) -> np.ndarray:
    idx = {s: i for i, s in enumerate(symbols)}
    w = np.zeros(len(symbols), dtype=float)
    for k, v in alloc.items():
        w[idx[k]] = float(v)
    if not np.isclose(w.sum(), 1.0, atol=1e-9):
        raise ValueError(f"US ETF weights must sum to 1.0: {alloc}")
    return w


# ---------------------------------------------------------------------------
# US ETF Family 1: Multi-Horizon Trend & Defensive Regime Switch (BA2U01)
# ---------------------------------------------------------------------------
def us_trend_regime(panel: UsEtfUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Dual-MA trend switch on SPY & QQQ with selectable defensive sleeve."""
    fast_ma = int(params["fast_ma"])
    slow_ma = int(params["slow_ma"])
    risk_off = str(params["risk_off"])
    ac = panel.adj_closes
    syms = panel.symbols

    spy_fast = ac["SPY"].rolling(fast_ma, min_periods=fast_ma).mean().to_numpy(dtype=float)
    spy_slow = ac["SPY"].rolling(slow_ma, min_periods=slow_ma).mean().to_numpy(dtype=float)
    qqq_fast = ac["QQQ"].rolling(fast_ma, min_periods=fast_ma).mean().to_numpy(dtype=float)
    qqq_slow = ac["QQQ"].rolling(slow_ma, min_periods=slow_ma).mean().to_numpy(dtype=float)

    w_on = _vec(syms, SPY=0.6, QQQ=0.4)
    w_mid = _vec(syms, SPY=0.4, IEF=0.4, GLD=0.2)
    if risk_off == "IEF":
        w_off = _vec(syms, IEF=1.0)
    elif risk_off == "IEF_TLT_GLD":
        w_off = _vec(syms, IEF=0.5, TLT=0.3, GLD=0.2)
    else:
        raise ValueError(f"Unknown risk_off sleeve: {risk_off}")

    ief_idx = syms.index("IEF")
    out = np.zeros((len(days), len(syms)), dtype=float)
    for row_i, d in enumerate(days):
        s_on = bool(np.isfinite(spy_fast[d]) and np.isfinite(spy_slow[d]) and spy_fast[d] > spy_slow[d])
        q_on = bool(np.isfinite(qqq_fast[d]) and np.isfinite(qqq_slow[d]) and qqq_fast[d] > qqq_slow[d])
        if s_on and q_on:
            w = w_on
        elif s_on or q_on:
            w = w_mid
        else:
            w = w_off
        elig_row = None if panel.eligible is None else panel.eligible[d]
        out[row_i] = _apply_us_eligibility(w, elig_row, ief_idx)
    return out


# ---------------------------------------------------------------------------
# US ETF Family 2: Volatility Targeting & Short/Long Vol Ratio (BA2U02)
# ---------------------------------------------------------------------------
def us_vol_scaling(panel: UsEtfUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Volatility-targeted SPY/QQQ allocation damped by short/long vol expansion."""
    short_win = int(params["short_win"])
    long_win = int(params["long_win"])
    target_vol = float(params["target_vol"])
    ac = panel.adj_closes
    syms = panel.symbols

    spy_r = ac["SPY"].pct_change()
    rv_s = (spy_r.rolling(short_win, min_periods=short_win).std(ddof=1) * np.sqrt(252.0)).to_numpy(dtype=float)
    rv_l = (spy_r.rolling(long_win, min_periods=long_win).std(ddof=1) * np.sqrt(252.0)).to_numpy(dtype=float)

    ief_idx = syms.index("IEF")
    out = np.zeros((len(days), len(syms)), dtype=float)
    for row_i, d in enumerate(days):
        if not (np.isfinite(rv_s[d]) and np.isfinite(rv_l[d]) and rv_s[d] > 1e-8 and rv_l[d] > 1e-8):
            out[row_i] = _vec(syms, IEF=1.0)
            continue
        eq = min(1.0, target_vol / rv_s[d])
        ratio = rv_s[d] / rv_l[d]
        if ratio > 1.15:
            eq *= 0.65
            gld = 0.15 * (1.0 - eq)
        else:
            gld = 0.0
        ief = max(0.0, 1.0 - eq - gld)
        elig_row = None if panel.eligible is None else panel.eligible[d]
        out[row_i] = _apply_us_eligibility(_vec(syms, SPY=eq, GLD=gld, IEF=ief), elig_row, ief_idx)
    return out


# ---------------------------------------------------------------------------
# US ETF Family 3: Cross-Asset Dual Relative Momentum (BA2U03)
# ---------------------------------------------------------------------------
def us_cross_asset_mom(panel: UsEtfUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Top-k cross-asset dual momentum (raw or vol-adjusted) with IEF cash fallback."""
    lb = int(params["lb"])
    top_k = int(params["top_k"])
    vol_adj = bool(params["vol_adj"])
    ac = panel.adj_closes
    syms = panel.symbols
    ief_idx = syms.index("IEF")

    mom = (ac / ac.shift(lb) - 1.0).to_numpy(dtype=float)
    if vol_adj:
        rv = (ac.pct_change().rolling(63, min_periods=21).std(ddof=1) * np.sqrt(252.0)).to_numpy(dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            rank_score = mom / rv
    else:
        rank_score = mom

    out = np.zeros((len(days), len(syms)), dtype=float)
    for row_i, d in enumerate(days):
        m_d = mom[d]
        s_d = rank_score[d]
        elig_row = None if panel.eligible is None else panel.eligible[d]
        valid = [
            i for i in range(len(syms))
            if np.isfinite(m_d[i]) and np.isfinite(s_d[i])
            and (elig_row is None or bool(elig_row[i]))
        ]
        if not valid:
            out[row_i, ief_idx] = 1.0
            continue
        # Deterministic descending score, tie-break ascending column index
        valid.sort(key=lambda i: (-float(s_d[i]), i))
        w = np.zeros(len(syms), dtype=float)
        for i in valid[:top_k]:
            if m_d[i] > 0.0:
                w[i] = 1.0 / top_k
        w[ief_idx] += max(0.0, 1.0 - float(w.sum()))
        out[row_i] = w
    return out


# ---------------------------------------------------------------------------
# US ETF Family 4: Credit Momentum x Stock-Bond Correlation Regime (BA2U04)
# ---------------------------------------------------------------------------
def us_credit_corr_macro(panel: UsEtfUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """LQD/IEF credit momentum gated by trailing SPY-TLT correlation regime."""
    credit_lb = int(params["credit_lb"])
    credit_thr = float(params["credit_thr"])
    corr_win = int(params["corr_win"])
    ac = panel.adj_closes
    syms = panel.symbols

    lr = np.log(ac["LQD"] / ac["IEF"])
    rv = lr.diff().rolling(63, min_periods=21).std(ddof=1)
    c_score = ((lr - lr.shift(credit_lb)) / (rv * np.sqrt(credit_lb))).to_numpy(dtype=float)

    spy_r = ac["SPY"].pct_change()
    tlt_r = ac["TLT"].pct_change()
    corr = spy_r.rolling(corr_win, min_periods=max(10, corr_win // 2)).corr(tlt_r).to_numpy(dtype=float)

    w_on = _vec(syms, SPY=0.6, QQQ=0.4)
    w_mid = _vec(syms, SPY=0.5, IEF=0.3, GLD=0.2)
    w_off_neg = _vec(syms, IEF=0.4, TLT=0.4, GLD=0.2)   # negative stock-bond corr: duration works
    w_off_pos = _vec(syms, IEF=0.7, GLD=0.3)            # positive stock-bond corr: avoid long duration

    ief_idx = syms.index("IEF")
    out = np.zeros((len(days), len(syms)), dtype=float)
    for row_i, d in enumerate(days):
        cd = c_score[d]
        cr = corr[d]
        if not np.isfinite(cd):
            w = w_mid
        elif cd >= credit_thr:
            w = w_on
        elif cd <= -credit_thr:
            w = w_off_pos if (np.isfinite(cr) and cr > 0.15) else w_off_neg
        else:
            w = w_mid
        elig_row = None if panel.eligible is None else panel.eligible[d]
        out[row_i] = _apply_us_eligibility(w, elig_row, ief_idx)
    return out


US_PLUGIN_DEFS: tuple[dict[str, Any], ...] = (
    {
        "name": "ba2_us_trend_regime",
        "family_id": "BA2U01",
        "category": "us_trend_regime",
        "market": "us_etf",
        "supported_universe_modes": ("survivor_only",),
        "axes": {
            "fast_ma": (20, 50),
            "slow_ma": (100, 150, 200),
            "risk_off": ("IEF", "IEF_TLT_GLD"),
            "rebal_step": (5, 10, 21),
        },
        "default_params": {"fast_ma": 50, "slow_ma": 200, "risk_off": "IEF_TLT_GLD", "rebal_step": 5},
        "warmup": 253,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": True,
        "required_fields": ("adj_closes",),
        "weights_fn": us_trend_regime,
        "description": "Dual-MA equity trend regime switch with selectable defensive bond/gold sleeve.",
    },
    {
        "name": "ba2_us_vol_scaling",
        "family_id": "BA2U02",
        "category": "us_vol_scaling",
        "market": "us_etf",
        "supported_universe_modes": ("survivor_only",),
        "axes": {
            "short_win": (10, 20),
            "long_win": (63, 126),
            "target_vol": (0.08, 0.10, 0.12, 0.15),
            "rebal_step": (5, 10),
        },
        "default_params": {"short_win": 20, "long_win": 126, "target_vol": 0.10, "rebal_step": 5},
        "warmup": 253,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": True,
        "required_fields": ("adj_closes",),
        "weights_fn": us_vol_scaling,
        "description": "Realized-volatility targeting on SPY damped by short/long volatility expansion ratio.",
    },
    {
        "name": "ba2_us_cross_asset_mom",
        "family_id": "BA2U03",
        "category": "us_cross_asset_mom",
        "market": "us_etf",
        "supported_universe_modes": ("survivor_only",),
        "axes": {
            "lb": (42, 63, 126, 189, 252),
            "top_k": (1, 2, 3, 4),
            "vol_adj": (False, True),
            "rebal_step": (10, 21),
        },
        "default_params": {"lb": 126, "top_k": 3, "vol_adj": True, "rebal_step": 21},
        "warmup": 253,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": True,
        "required_fields": ("adj_closes",),
        "weights_fn": us_cross_asset_mom,
        "description": "Cross-asset top-k dual relative momentum across 11 ETFs with IEF cash fallback.",
    },
    {
        "name": "ba2_us_credit_corr_macro",
        "family_id": "BA2U04",
        "category": "us_credit_corr_macro",
        "market": "us_etf",
        "supported_universe_modes": ("survivor_only",),
        "axes": {
            "credit_lb": (20, 60, 126),
            "credit_thr": (0.25, 0.5, 0.75, 1.0),
            "corr_win": (20, 63),
            "rebal_step": (5, 10),
        },
        "default_params": {"credit_lb": 60, "credit_thr": 0.5, "corr_win": 63, "rebal_step": 5},
        "warmup": 253,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": True,
        "required_fields": ("adj_closes",),
        "weights_fn": us_credit_corr_macro,
        "description": "LQD/IEF credit momentum combined with SPY-TLT correlation regime hedge selection.",
    },
)
