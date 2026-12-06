"""Lane H3 US ETF credit-ratio (LQD/IEF) exploratory plugins (TRAIN <= 2018-10-26).

All weights() functions are strictly causal: day d uses adj_closes rows <= d only.
Approved 11 ETFs only; imports frozen engine via hx_us without modifying other lanes.
"""
from __future__ import annotations
import numpy as np
from hx_us import Plugin, vec, SYMBOLS


def _rows(days, fn):
    return np.array([fn(int(d)) for d in days], dtype=float)


def _credit_score(ac, lb: int, vol_win: int = 63) -> np.ndarray:
    lr = np.log(ac["LQD"] / ac["IEF"])
    dr = lr.diff()
    rv = dr.rolling(vol_win, min_periods=vol_win).std(ddof=1)
    score = ((lr - lr.shift(lb)) / (rv * np.sqrt(lb))).to_numpy(dtype=float)
    return score


def make_credit_switch(E: np.ndarray, N: np.ndarray, S: np.ndarray, vol_win: int = 63):
    def weights(ac, ao, days, lb, thr):
        del ao
        c = _credit_score(ac, int(lb), vol_win)
        if not np.isfinite(c[days]).all():
            raise ValueError(f"non-finite credit score for lb={lb}")
        if thr == 0.0:
            return _rows(days, lambda d: E if c[d] >= 0.0 else S)
        return _rows(days, lambda d: E if c[d] >= thr else S if c[d] <= -thr else N)
    return weights


def make_credit_switch_cadence(E: np.ndarray, N: np.ndarray, S: np.ndarray, thr: float = 0.25, vol_win: int = 63):
    def weights(ac, ao, days, lb, step):
        del ao, step
        c = _credit_score(ac, int(lb), vol_win)
        if not np.isfinite(c[days]).all():
            raise ValueError(f"non-finite credit score for lb={lb}")
        return _rows(days, lambda d: E if c[d] >= thr else S if c[d] <= -thr else N)
    return weights


def make_credit_x_trend(E: np.ndarray, N: np.ndarray, S: np.ndarray, sma_win: int = 200, vol_win: int = 63):
    def weights(ac, ao, days, lb, thr):
        del ao
        c = _credit_score(ac, int(lb), vol_win)
        sma = ac["SPY"].rolling(sma_win, min_periods=sma_win).mean().to_numpy(dtype=float)
        px = ac["SPY"].to_numpy(dtype=float)
        if not (np.isfinite(c[days]).all() and np.isfinite(sma[days]).all()):
            raise ValueError(f"non-finite credit_x_trend inputs for lb={lb}")
        def f(d):
            stress = c[d] <= -thr
            weak = px[d] <= sma[d]
            if stress and weak:
                return S
            if stress or weak:
                return N
            return E
        return _rows(days, f)
    return weights


# Base X01 / X07 weight profiles
W_E_BASE = vec(SPY=0.6, QQQ=0.4)
W_N_BASE = vec(SPY=0.6, IEF=0.2, GLD=0.2)
W_S_BASE = vec(IEF=0.4, TLT=0.4, GLD=0.2)

W_X7_E = vec(SPY=0.6, QQQ=0.4)
W_X7_N = vec(SPY=0.4, IEF=0.3, GLD=0.3)
W_X7_S = vec(IEF=0.5, TLT=0.3, GLD=0.2)

# Pre-fixed Round 2 allocation variants (economically motivated, few fixed profiles)
# V1: Pure SPY equity (no QQQ), low-duration Stress (IEF 80 / GLD 20, no TLT rate-hike shock)
W_E_SPY = vec(SPY=1.0)
W_N_6040 = vec(SPY=0.6, IEF=0.4)
W_S_IEF80_GLD20 = vec(IEF=0.8, GLD=0.2)
W_S_IEF100 = vec(IEF=1.0)
W_S_LOWDUR = vec(IEF=0.6, TLT=0.2, GLD=0.2)

# V2: Moderate growth tilt (SPY 70 / QQQ 30) with low-duration Stress
W_E_7030 = vec(SPY=0.7, QQQ=0.3)
W_N_503020 = vec(SPY=0.5, IEF=0.3, GLD=0.2)

# V3: Balanced Neutral (SPY 50 / IEF 50) + IEF 80 / GLD 20 Stress
W_N_5050 = vec(SPY=0.5, IEF=0.5)

# Round 1: Plateau extension, QQQ ablation, X07 extension, cadence sensitivity
PLUGINS_R1 = [
    Plugin(
        "H3-CREDIT-WIDE", "H3A",
        ((63, 95, 126, 160, 189, 252, 315), (0.0, 0.15, 0.30, 0.50, 0.75, 1.00)),
        ("lookback", "thr"), 380, lambda a, b: 5,
        make_credit_switch(W_E_BASE, W_N_BASE, W_S_BASE),
    ),
    Plugin(
        "H3-CREDIT-SPYONLY", "H3B",
        ((63, 126, 160, 189, 252, 315), (0.10, 0.25, 0.50, 0.75, 1.00)),
        ("lookback", "thr"), 380, lambda a, b: 5,
        make_credit_switch(W_E_SPY, W_N_BASE, W_S_BASE),
    ),
    Plugin(
        "H3-CREDIT-XTREND-WIDE", "H3C",
        ((40, 63, 126, 189, 252, 315), (0.15, 0.35, 0.50, 0.75, 1.00)),
        ("lookback", "thr"), 380, lambda a, b: 5,
        make_credit_x_trend(W_X7_E, W_X7_N, W_X7_S),
    ),
    Plugin(
        "H3-CREDIT-CADENCE", "H3D",
        ((63, 126, 160, 189, 252, 315), (5, 10, 21, 42)),
        ("lookback", "step"), 380, lambda a, b: int(b),
        make_credit_switch_cadence(W_E_BASE, W_N_BASE, W_S_BASE, thr=0.25),
    ),
]

# Round 2: Pre-fixed 3-regime allocation variants + upper-lookback rollover check
W_N_LOWGOLD = vec(SPY=0.6, IEF=0.3, GLD=0.1)
W_N_X7_LOW = vec(SPY=0.5, IEF=0.4, GLD=0.1)

PLUGINS_R2 = [
    Plugin(
        "H3-ALLOC-LOWDUR", "H3E",
        ((126, 160, 189, 252, 315, 378), (0.15, 0.30, 0.50, 0.75)),
        ("lookback", "thr"), 385, lambda a, b: 5,
        make_credit_switch(W_E_BASE, W_N_LOWGOLD, W_S_IEF80_GLD20),
    ),
    Plugin(
        "H3-ALLOC-PUREIEF", "H3F",
        ((126, 160, 189, 252, 315, 378), (0.15, 0.30, 0.50, 0.75)),
        ("lookback", "thr"), 385, lambda a, b: 5,
        make_credit_switch(W_E_SPY, W_N_5050, W_S_IEF100),
    ),
    Plugin(
        "H3-ALLOC-BALDEF", "H3G",
        ((126, 160, 189, 252, 315, 378), (0.15, 0.30, 0.50, 0.75)),
        ("lookback", "thr"), 385, lambda a, b: 5,
        make_credit_switch(W_E_7030, W_N_503020, W_S_LOWDUR),
    ),
    Plugin(
        "H3-XTREND-LOWDUR", "H3H",
        ((126, 160, 189, 252, 315, 378), (0.15, 0.30, 0.50, 0.75)),
        ("lookback", "thr"), 385, lambda a, b: 5,
        make_credit_x_trend(W_E_SPY, W_N_X7_LOW, W_S_IEF80_GLD20),
    ),
    Plugin(
        "H3-CREDIT-UPPER", "H3I",
        ((252, 315, 378, 440, 504), (0.15, 0.30, 0.50, 0.75)),
        ("lookback", "thr"), 510, lambda a, b: 5,
        make_credit_switch(W_E_BASE, W_N_BASE, W_S_BASE),
    ),
]

def make_credit_switch_volwin(E: np.ndarray, N: np.ndarray, S: np.ndarray, thr: float = 0.30):
    def weights(ac, ao, days, lb, vol_win):
        del ao
        c = _credit_score(ac, int(lb), int(vol_win))
        if not np.isfinite(c[days]).all():
            raise ValueError(f"non-finite credit score for lb={lb}, vol_win={vol_win}")
        return _rows(days, lambda d: E if c[d] >= thr else S if c[d] <= -thr else N)
    return weights


PLUGINS_R3 = [
    Plugin(
        "H3-LOWDUR-CADENCE", "H3J",
        ((160, 189, 252, 315, 378), (5, 10, 21, 42)),
        ("lookback", "step"), 385, lambda a, b: int(b),
        make_credit_switch_cadence(W_E_BASE, W_N_LOWGOLD, W_S_IEF80_GLD20, thr=0.30),
    ),
    Plugin(
        "H3-PUREIEF-CADENCE", "H3K",
        ((160, 189, 252, 315, 378), (5, 10, 21, 42)),
        ("lookback", "step"), 385, lambda a, b: int(b),
        make_credit_switch_cadence(W_E_SPY, W_N_5050, W_S_IEF100, thr=0.30),
    ),
    Plugin(
        "H3-LOWDUR-VOLWIN", "H3L",
        ((189, 252, 315, 378), (42, 63, 126, 252)),
        ("lookback", "vol_win"), 385, lambda a, b: 10,
        make_credit_switch_volwin(W_E_BASE, W_N_LOWGOLD, W_S_IEF80_GLD20, thr=0.30),
    ),
]

ALL_PLUGINS = list(PLUGINS_R1) + list(PLUGINS_R2) + list(PLUGINS_R3)
