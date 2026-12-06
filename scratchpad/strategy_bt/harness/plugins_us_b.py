"""Extended US ETF exploratory plugins (Lane H1, B01-B20).

Every weights() function must be strictly causal:
  weights at day d depend ONLY on adj_closes.iloc[:d+1], adj_opens.iloc[:d+1],
  and calendar timestamps <= adj_closes.index[d] (never future sessions/holidays).
Uses ONLY the 11 approved US ETFs from hx_us.SYMBOLS.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from hx_us import IDX, SYMBOLS, Plugin, vec

EQ_SYMS = ("DIA", "EEM", "EFA", "IWM", "MDY", "QQQ", "SPY")
EQ_IDX = tuple(IDX[s] for s in EQ_SYMS)
DEF_SYMS = ("IEF", "TLT", "GLD", "LQD")
DEF_IDX = tuple(IDX[s] for s in DEF_SYMS)


def _rows(days: np.ndarray, fn) -> np.ndarray:
    return np.array([fn(int(d)) for d in days], dtype=float)


def _rsi(series: pd.Series, period: int) -> np.ndarray:
    delta = series.diff()
    gain = delta.clip(lower=0.0).rolling(period, min_periods=period).mean()
    loss = (-delta.clip(upper=0.0)).rolling(period, min_periods=period).mean()
    rs = gain / loss.replace(0.0, np.nan)
    rsi = 100.0 - 100.0 / (1.0 + rs)
    rsi = rsi.where(loss > 0.0, 100.0).where((gain > 0.0) | (loss > 0.0), 50.0)
    return rsi.to_numpy(dtype=float)


def _project_simplex(v: np.ndarray) -> np.ndarray:
    u = np.sort(v)[::-1]
    cssv = np.cumsum(u) - 1.0
    ind = np.arange(1, len(v) + 1)
    cond = u - cssv / ind > 0
    rho = ind[cond][-1]
    theta = cssv[cond][-1] / float(rho)
    return np.maximum(v - theta, 0.0)


def _minvar_simplex(ret_win: np.ndarray, shrink: float = 0.25) -> np.ndarray:
    k = ret_win.shape[1]
    if k == 1:
        return np.array([1.0], dtype=float)
    cov = np.cov(ret_win, rowvar=False, ddof=1)
    cov = np.atleast_2d(cov)
    diag = np.diag(np.diag(cov))
    c = (1.0 - shrink) * cov + shrink * diag + 1e-10 * np.eye(k)
    step = 1.0 / max(float(np.trace(c)), 1e-12)
    w = np.full(k, 1.0 / k, dtype=float)
    for _ in range(120):
        w_new = _project_simplex(w - step * (c @ w))
        if np.max(np.abs(w_new - w)) < 1e-10:
            w = w_new
            break
        w = w_new
    s = float(w.sum())
    return w / s if s > 0 else np.full(k, 1.0 / k, dtype=float)


def _adaptive_def_vec(tlt_mom: float, ief_mom: float, gld_mom: float) -> np.ndarray:
    if tlt_mom > ief_mom and tlt_mom > 0.0:
        return vec(TLT=0.5, IEF=0.3, GLD=0.2)
    if gld_mom > 0.0:
        return vec(IEF=0.55, GLD=0.45)
    return vec(IEF=0.8, GLD=0.2)


# --- Volatility Regime Switching (B01, B02) ---

def vol_ratio_regime(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, short_w: int, hi_thr: float) -> np.ndarray:
    r = ac["SPY"].pct_change()
    rv_s = r.rolling(short_w, min_periods=short_w).std(ddof=1)
    rv_l = r.rolling(126, min_periods=126).std(ddof=1)
    ratio = (rv_s / rv_l).to_numpy(dtype=float)
    lo_thr = 1.0 / hi_thr
    e_w = vec(SPY=0.6, QQQ=0.4)
    n_w = vec(SPY=0.5, IEF=0.3, GLD=0.2)
    s_w = vec(IEF=0.4, TLT=0.4, GLD=0.2)
    return _rows(days, lambda d: s_w if ratio[d] >= hi_thr else e_w if ratio[d] <= lo_thr else n_w)


def vol_asym_regime(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, win: int, thr: float) -> np.ndarray:
    r = ac["SPY"].pct_change()
    dn = np.sqrt((r.clip(upper=0.0) ** 2).rolling(win, min_periods=win).mean())
    up = np.sqrt((r.clip(lower=0.0) ** 2).rolling(win, min_periods=win).mean())
    asym = (dn / (up + 1e-12)).to_numpy(dtype=float)
    lo = 1.0 / thr
    e_w = vec(SPY=0.5, QQQ=0.5)
    n_w = vec(SPY=0.6, IEF=0.2, GLD=0.2)
    s_w = vec(IEF=0.4, TLT=0.3, GLD=0.3)
    return _rows(days, lambda d: s_w if asym[d] >= thr else e_w if asym[d] <= lo else n_w)


# --- Momentum Crash Defense (B03, B04) ---

def mom_crash_guard(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, lb: int, tv: float) -> np.ndarray:
    skip = (ac.shift(21) / ac.shift(lb) - 1.0).to_numpy(dtype=float)
    spy = ac["SPY"]
    rv20 = (spy.pct_change().rolling(20, min_periods=20).std(ddof=1) * np.sqrt(252.0)).to_numpy(dtype=float)
    dd252 = (spy / spy.rolling(252, min_periods=252).max() - 1.0).to_numpy(dtype=float)
    m63 = (ac / ac.shift(63) - 1.0).to_numpy(dtype=float)

    def f(d: int) -> np.ndarray:
        eq_scores = [(skip[d, i], i) for i in EQ_IDX if skip[d, i] > 0.0]
        eq_scores.sort(reverse=True)
        picks = [i for _, i in eq_scores[:2]]
        eq_w = min(1.0, tv / max(rv20[d], 1e-6))
        if dd252[d] < -0.10:
            eq_w *= 0.5
        if not picks:
            eq_w = 0.0
        def_w = _adaptive_def_vec(m63[d, IDX["TLT"]], m63[d, IDX["IEF"]], m63[d, IDX["GLD"]])
        w = (1.0 - eq_w) * def_w
        for i in picks:
            w[i] += eq_w / len(picks)
        return w

    return _rows(days, f)


def dd_crash_defense(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, dd_cut: float, k: int) -> np.ndarray:
    skip = (ac.shift(10) / ac.shift(126) - 1.0).to_numpy(dtype=float)
    m63 = (ac / ac.shift(63) - 1.0).to_numpy(dtype=float)
    spy = ac["SPY"]
    dd126 = (spy / spy.rolling(126, min_periods=126).max() - 1.0).to_numpy(dtype=float)

    def f(d: int) -> np.ndarray:
        if dd126[d] <= -dd_cut:
            defs = [(m63[d, i], i) for i in DEF_IDX if m63[d, i] > 0.0]
            defs.sort(reverse=True)
            if not defs:
                return vec(IEF=1.0)
            chosen = [i for _, i in defs[:2]]
            w = np.zeros(len(SYMBOLS), dtype=float)
            for i in chosen:
                w[i] = 1.0 / len(chosen)
            return w
        eqs = [(skip[d, i], i) for i in EQ_IDX if skip[d, i] > 0.0]
        eqs.sort(reverse=True)
        chosen = [i for _, i in eqs[:k]]
        if not chosen:
            return vec(IEF=1.0)
        w = np.zeros(len(SYMBOLS), dtype=float)
        for i in chosen:
            w[i] = 1.0 / len(chosen)
        return w

    return _rows(days, f)


# --- Seasonality (strictly causal calendar fields, B05, B06, B07) ---

def tom_seasonal(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, start_d: int, eq_out: float) -> np.ndarray:
    dom = ac.index.day.to_numpy()
    on_w = vec(SPY=0.5, QQQ=0.5)
    rem = 1.0 - eq_out
    off_w = vec(SPY=0.5 * eq_out, QQQ=0.5 * eq_out, IEF=0.5 * rem, TLT=0.3 * rem, GLD=0.2 * rem)
    return _rows(days, lambda d: on_w if (dom[d] >= start_d or dom[d] <= 4) else off_w)


def halfyear_seasonal(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, sma_w: int, sum_eq: float) -> np.ndarray:
    months = ac.index.month.to_numpy()
    spy = ac["SPY"].to_numpy(dtype=float)
    sma = ac["SPY"].rolling(sma_w, min_periods=sma_w).mean().to_numpy(dtype=float)
    winter_up = vec(SPY=0.5, QQQ=0.5)
    winter_dn = vec(SPY=0.3, IEF=0.4, GLD=0.3)
    rem = 1.0 - sum_eq
    summer_up = vec(SPY=0.5 * sum_eq, QQQ=0.5 * sum_eq, IEF=0.4 * rem, TLT=0.3 * rem, GLD=0.3 * rem)
    summer_dn = vec(IEF=0.5, TLT=0.25, GLD=0.25)

    def f(d: int) -> np.ndarray:
        is_winter = months[d] in (11, 12, 1, 2, 3, 4)
        up = spy[d] > sma[d]
        if is_winter:
            return winter_up if up else winter_dn
        return summer_up if up else summer_dn

    return _rows(days, f)


def monthend_rebal(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, start_d: int, thr: float) -> np.ndarray:
    idx = ac.index
    ym = (idx.year * 100 + idx.month).to_numpy()
    dom = idx.day.to_numpy()
    m_first = np.empty(len(idx), dtype=int)
    cur = 0
    for i in range(len(idx)):
        if i > 0 and ym[i] != ym[i - 1]:
            cur = i
        m_first[i] = cur
    spy = ac["SPY"].to_numpy(dtype=float)
    tlt = ac["TLT"].to_numpy(dtype=float)
    sma200 = ac["SPY"].rolling(200, min_periods=200).mean().to_numpy(dtype=float)

    def f(d: int) -> np.ndarray:
        if dom[d] >= start_d:
            m0 = m_first[d]
            mtd_spread = np.log(spy[d] / spy[m0]) - np.log(tlt[d] / tlt[m0])
            if mtd_spread >= thr:
                return vec(SPY=0.2, TLT=0.5, IEF=0.3)
            if mtd_spread <= -thr:
                return vec(SPY=0.5, QQQ=0.5)
        if spy[d] > sma200[d]:
            return vec(SPY=0.6, QQQ=0.2, IEF=0.2)
        return vec(IEF=0.5, TLT=0.3, GLD=0.2)

    return _rows(days, f)


# --- Bond-Stock Correlation Regime (B08, B09) ---

def stock_bond_corr(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, win: int, corr_thr: float) -> np.ndarray:
    r_s = ac["SPY"].pct_change()
    r_t = ac["TLT"].pct_change()
    rho = r_s.rolling(win, min_periods=win).corr(r_t).to_numpy(dtype=float)
    spy = ac["SPY"].to_numpy(dtype=float)
    sma200 = ac["SPY"].rolling(200, min_periods=200).mean().to_numpy(dtype=float)

    def f(d: int) -> np.ndarray:
        up = spy[d] > sma200[d]
        neg_corr = rho[d] <= corr_thr
        if neg_corr:
            return vec(SPY=0.5, QQQ=0.3, TLT=0.2) if up else vec(TLT=0.6, IEF=0.3, GLD=0.1)
        return vec(SPY=0.4, QQQ=0.3, GLD=0.2, IEF=0.1) if up else vec(IEF=0.6, GLD=0.4)

    return _rows(days, f)


def corr_hedge_pick(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, lb: int, w_eq: float) -> np.ndarray:
    r = ac.pct_change()
    hedges = ("TLT", "GLD", "IEF")
    corrs = {h: r["SPY"].rolling(63, min_periods=63).corr(r[h]).to_numpy(dtype=float) for h in hedges}
    moms = {h: (ac[h] / ac[h].shift(lb) - 1.0).to_numpy(dtype=float) for h in hedges}
    spy_up = (ac["SPY"] > ac["SPY"].rolling(lb, min_periods=lb).mean()).to_numpy()

    def f(d: int) -> np.ndarray:
        scores = [(float(-corrs[h][d]) + (0.5 if moms[h][d] > 0.0 else -0.5), h) for h in hedges]
        scores.sort(reverse=True)
        best_h = scores[0][1]
        eq = w_eq if spy_up[d] else 0.0
        alloc = {best_h: 1.0 - eq}
        if eq > 0.0:
            alloc["SPY"] = 0.5 * eq
            alloc["QQQ"] = 0.5 * eq
        return vec(**alloc)

    return _rows(days, f)


# --- Gold / Bond / FX-Proxy Cross (B10, B11) ---

def gold_bond_cross(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, lb: int, thr: float) -> np.ndarray:
    lr = np.log(ac["GLD"] / ac["TLT"])
    rv = lr.diff().rolling(63, min_periods=63).std(ddof=1)
    z = ((lr - lr.shift(lb)) / (rv * np.sqrt(lb))).to_numpy(dtype=float)
    spy_up = (ac["SPY"] > ac["SPY"].rolling(200, min_periods=200).mean()).to_numpy()

    def f(d: int) -> np.ndarray:
        up = bool(spy_up[d])
        if z[d] >= thr:
            return vec(SPY=0.4, QQQ=0.4, GLD=0.2) if up else vec(GLD=0.5, IEF=0.5)
        if z[d] <= -thr:
            return vec(SPY=0.5, QQQ=0.3, TLT=0.2) if up else vec(TLT=0.6, IEF=0.4)
        return vec(SPY=0.5, QQQ=0.3, IEF=0.1, GLD=0.1) if up else vec(IEF=0.5, TLT=0.25, GLD=0.25)

    return _rows(days, f)


def gold_fx_proxy(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, lb: int, thr: float) -> np.ndarray:
    g_rel = (np.log(ac["GLD"] / ac["SPY"]) - np.log(ac["GLD"] / ac["SPY"]).shift(lb)).to_numpy(dtype=float)
    e_rel = (np.log(ac["EEM"] / ac["SPY"]) - np.log(ac["EEM"] / ac["SPY"]).shift(lb)).to_numpy(dtype=float)
    spy_m = (ac["SPY"] / ac["SPY"].shift(lb) - 1.0).to_numpy(dtype=float)

    def f(d: int) -> np.ndarray:
        if g_rel[d] >= thr and e_rel[d] >= thr:
            return vec(SPY=0.3, EEM=0.3, GLD=0.4) if spy_m[d] > 0.0 else vec(GLD=0.5, IEF=0.5)
        if g_rel[d] >= thr and e_rel[d] < -thr:
            return vec(IEF=0.4, TLT=0.3, GLD=0.3)
        if spy_m[d] > 0.0:
            return vec(SPY=0.5, QQQ=0.5)
        return vec(IEF=0.6, GLD=0.4)

    return _rows(days, f)


# --- Mean Reversion Oversold Buy (B12, B13, B14) ---

def rsi_hysteresis(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, period: int, low_thr: int) -> np.ndarray:
    rsi = 0.5 * (_rsi(ac["SPY"], period) + _rsi(ac["QQQ"], period))
    hi_thr = 100.0 - float(low_thr)
    state = np.zeros(len(ac), dtype=int)  # 0=neutral, 1=long_eq, -1=defensive
    cur = 0
    for i in range(period + 1, len(ac)):
        if rsi[i] <= low_thr:
            cur = 1
        elif rsi[i] >= hi_thr:
            cur = -1
        state[i] = cur
    w_long = vec(SPY=0.4, QQQ=0.6)
    w_neut = vec(SPY=0.5, IEF=0.5)
    w_def = vec(IEF=0.6, TLT=0.2, GLD=0.2)
    return _rows(days, lambda d: w_long if state[d] == 1 else w_def if state[d] == -1 else w_neut)


def ibs_meanrev(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, win: int, thr: float) -> np.ndarray:
    ibs_vals = []
    for sym in ("SPY", "QQQ"):
        bar_lo = np.minimum(ao[sym], ac[sym])
        bar_hi = np.maximum(ao[sym], ac[sym])
        lo_w = bar_lo.rolling(win, min_periods=win).min()
        hi_w = bar_hi.rolling(win, min_periods=win).max()
        ibs_vals.append(((ac[sym] - lo_w) / (hi_w - lo_w + 1e-12)).to_numpy(dtype=float))
    ibs = 0.5 * (ibs_vals[0] + ibs_vals[1])
    state = np.zeros(len(ac), dtype=int)
    cur = 0
    for i in range(win, len(ac)):
        if ibs[i] <= thr:
            cur = 1
        elif ibs[i] >= 1.0 - thr:
            cur = -1
        state[i] = cur
    w_long = vec(SPY=0.4, QQQ=0.6)
    w_neut = vec(SPY=0.5, IEF=0.5)
    w_def = vec(IEF=0.6, TLT=0.2, GLD=0.2)
    return _rows(days, lambda d: w_long if state[d] == 1 else w_def if state[d] == -1 else w_neut)


def uptrend_pullback(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, period: int, low_thr: int) -> np.ndarray:
    rsi = _rsi(ac["SPY"], period)
    spy_up = (ac["SPY"] > ac["SPY"].rolling(200, min_periods=200).mean()).to_numpy()
    hi_thr = 100.0 - float(low_thr)

    def f(d: int) -> np.ndarray:
        if spy_up[d]:
            if rsi[d] <= low_thr:
                return vec(QQQ=0.7, SPY=0.3)
            if rsi[d] >= hi_thr:
                return vec(SPY=0.5, IEF=0.5)
            return vec(SPY=0.6, QQQ=0.4)
        if rsi[d] <= 0.5 * low_thr:
            return vec(SPY=0.3, IEF=0.5, GLD=0.2)
        return vec(IEF=0.5, TLT=0.3, GLD=0.2)

    return _rows(days, f)


# --- Corner Portfolio Weighting (B15, B16) ---

def invvol_trend(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, lb: int, vol_w: int) -> np.ndarray:
    mom = (ac / ac.shift(lb) - 1.0).to_numpy(dtype=float)
    rv = ac.pct_change().rolling(vol_w, min_periods=vol_w).std(ddof=1).to_numpy(dtype=float)

    def f(d: int) -> np.ndarray:
        pos = [i for i in range(len(SYMBOLS)) if mom[d, i] > 0.0]
        if not pos:
            return vec(IEF=1.0)
        inv = np.array([1.0 / max(rv[d, i], 1e-6) for i in pos], dtype=float)
        inv /= inv.sum()
        w = np.zeros(len(SYMBOLS), dtype=float)
        for i, wi in zip(pos, inv):
            w[i] = wi
        return w

    return _rows(days, f)


def minvar_mom(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, k: int, lb: int) -> np.ndarray:
    mom = (ac / ac.shift(lb) - 1.0).to_numpy(dtype=float)
    ret = ac.pct_change().to_numpy(dtype=float)
    cov_w = 63

    def f(d: int) -> np.ndarray:
        order = np.argsort(-mom[d])[:k]
        picks = [int(i) for i in order if mom[d, i] > 0.0]
        if len(picks) < 2 and IDX["IEF"] not in picks:
            picks.append(IDX["IEF"])
        win = ret[d - cov_w + 1:d + 1, picks]
        sub_w = _minvar_simplex(win, shrink=0.25)
        w = np.zeros(len(SYMBOLS), dtype=float)
        for i, wi in zip(picks, sub_w):
            w[i] = wi
        return w

    return _rows(days, f)


# --- Trend + Bond Duration Blend (B17, B18) ---

def trend_dur_blend(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, lb: int, eq_cap: float) -> np.ndarray:
    spy = ac["SPY"]
    s50 = (spy > spy.rolling(50, min_periods=50).mean()).to_numpy(dtype=float)
    s100 = (spy > spy.rolling(100, min_periods=100).mean()).to_numpy(dtype=float)
    s200 = (spy > spy.rolling(200, min_periods=200).mean()).to_numpy(dtype=float)
    score = (s50 + s100 + s200) / 3.0
    m = (ac / ac.shift(lb) - 1.0).to_numpy(dtype=float)

    def f(d: int) -> np.ndarray:
        w_eq = eq_cap * score[d]
        def_w = _adaptive_def_vec(m[d, IDX["TLT"]], m[d, IDX["IEF"]], m[d, IDX["GLD"]])
        w = (1.0 - w_eq) * def_w
        w[IDX["SPY"]] += 0.5 * w_eq
        w[IDX["QQQ"]] += 0.5 * w_eq
        return w

    return _rows(days, f)


def breadth_duration(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, sma_w: int, hi_b: int) -> np.ndarray:
    eq_df = ac[list(EQ_SYMS)]
    above = (eq_df > eq_df.rolling(sma_w, min_periods=sma_w).mean()).sum(axis=1).to_numpy(dtype=int)
    m63 = (ac / ac.shift(63) - 1.0).to_numpy(dtype=float)
    lo_b = max(1, hi_b - 3)

    def f(d: int) -> np.ndarray:
        if above[d] >= hi_b:
            return vec(SPY=0.5, QQQ=0.5)
        if above[d] <= lo_b:
            return _adaptive_def_vec(m63[d, IDX["TLT"]], m63[d, IDX["IEF"]], m63[d, IDX["GLD"]])
        return vec(SPY=0.4, QQQ=0.2, IEF=0.2, GLD=0.2)

    return _rows(days, f)


# --- Stock/Bond Ratio & Sharpe Rotation (B19, B20) ---

def stock_bond_ratio(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, lb: int, thr: float) -> np.ndarray:
    lr = np.log(ac["SPY"] / ac["TLT"])
    rv = lr.diff().rolling(63, min_periods=63).std(ddof=1)
    z = ((lr - lr.shift(lb)) / (rv * np.sqrt(lb))).to_numpy(dtype=float)
    m = (ac / ac.shift(lb) - 1.0).to_numpy(dtype=float)
    e_w = vec(SPY=0.5, QQQ=0.5)
    n_w = vec(SPY=0.5, IEF=0.3, GLD=0.2)

    def f(d: int) -> np.ndarray:
        if z[d] >= thr:
            return e_w
        if z[d] <= -thr:
            return _adaptive_def_vec(m[d, IDX["TLT"]], m[d, IDX["IEF"]], m[d, IDX["GLD"]])
        return n_w

    return _rows(days, f)


def sharpe_rotation(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, k: int, lb: int) -> np.ndarray:
    r = ac.pct_change()
    mu = r.rolling(lb, min_periods=lb).mean().to_numpy(dtype=float)
    sd = r.rolling(lb, min_periods=lb).std(ddof=1).to_numpy(dtype=float)
    sr = mu / (sd + 1e-12)

    def f(d: int) -> np.ndarray:
        order = np.argsort(-sr[d])[:k]
        picks = [(sr[d, i], int(i)) for i in order if sr[d, i] > 0.0]
        if not picks:
            return vec(IEF=1.0)
        tot = sum(s for s, _ in picks)
        w = np.zeros(len(SYMBOLS), dtype=float)
        for s, i in picks:
            w[i] = s / tot
        return w

    return _rows(days, f)


# --- Round 2 Refinements & Diagnostics (B21-B26) ---

def vol_ratio_hyst(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, short_w: int, hi_thr: float) -> np.ndarray:
    r = ac["SPY"].pct_change()
    rv_s = r.rolling(short_w, min_periods=short_w).std(ddof=1)
    rv_l = r.rolling(126, min_periods=126).std(ddof=1)
    ratio = (rv_s / rv_l).to_numpy(dtype=float)
    m63 = (ac / ac.shift(63) - 1.0).to_numpy(dtype=float)
    lo_thr = 1.0 / hi_thr
    state = np.zeros(len(ac), dtype=int)  # 1=risk_on, -1=risk_off
    cur = 1
    for i in range(127, len(ac)):
        if ratio[i] >= hi_thr:
            cur = -1
        elif ratio[i] <= lo_thr:
            cur = 1
        state[i] = cur
    e_w = vec(SPY=0.6, QQQ=0.4)

    def f(d: int) -> np.ndarray:
        if state[d] == 1:
            return e_w
        return _adaptive_def_vec(m63[d, IDX["TLT"]], m63[d, IDX["IEF"]], m63[d, IDX["GLD"]])

    return _rows(days, f)


def lowturn_oversold(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, period: int, low_thr: int) -> np.ndarray:
    rsi = 0.5 * (_rsi(ac["SPY"], period) + _rsi(ac["QQQ"], period))
    spy_up = (ac["SPY"] > ac["SPY"].rolling(200, min_periods=200).mean()).to_numpy()
    m63 = (ac / ac.shift(63) - 1.0).to_numpy(dtype=float)
    hi_thr = 100.0 - float(low_thr)

    def f(d: int) -> np.ndarray:
        if spy_up[d]:
            if rsi[d] <= low_thr:
                return vec(QQQ=0.8, SPY=0.2)
            if rsi[d] >= hi_thr:
                return vec(SPY=0.5, IEF=0.3, GLD=0.2)
            return vec(SPY=0.5, QQQ=0.5)
        if rsi[d] <= 15.0:
            return vec(SPY=0.4, IEF=0.4, GLD=0.2)
        return _adaptive_def_vec(m63[d, IDX["TLT"]], m63[d, IDX["IEF"]], m63[d, IDX["GLD"]])

    return _rows(days, f)


def vol_scaled_mom(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, lb: int, tv: float) -> np.ndarray:
    skip = (ac.shift(10) / ac.shift(lb) - 1.0).to_numpy(dtype=float)
    r_spy = ac["SPY"].pct_change()
    rv20 = (r_spy.rolling(20, min_periods=20).std(ddof=1) * np.sqrt(252.0)).to_numpy(dtype=float)
    rv_ratio = (r_spy.rolling(20, min_periods=20).std(ddof=1) / r_spy.rolling(126, min_periods=126).std(ddof=1)).to_numpy(dtype=float)
    m63 = (ac / ac.shift(63) - 1.0).to_numpy(dtype=float)

    def f(d: int) -> np.ndarray:
        eqs = [(skip[d, i], i) for i in EQ_IDX if skip[d, i] > 0.0]
        eqs.sort(reverse=True)
        picks = [i for _, i in eqs[:2]]
        eq_w = min(1.0, tv / max(rv20[d], 1e-6))
        if rv_ratio[d] >= 1.35:
            eq_w *= 0.5
        if not picks:
            eq_w = 0.0
        def_w = _adaptive_def_vec(m63[d, IDX["TLT"]], m63[d, IDX["IEF"]], m63[d, IDX["GLD"]])
        w = (1.0 - eq_w) * def_w
        for i in picks:
            w[i] += eq_w / len(picks)
        return w

    return _rows(days, f)


def monthend_lock(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, start_d: int, thr: float) -> np.ndarray:
    idx = ac.index
    ym = (idx.year * 100 + idx.month).to_numpy()
    dom = idx.day.to_numpy()
    spy = ac["SPY"].to_numpy(dtype=float)
    tlt = ac["TLT"].to_numpy(dtype=float)
    sma200 = ac["SPY"].rolling(200, min_periods=200).mean().to_numpy(dtype=float)
    # Strictly causal monthly lock: trigger once on first session with dom >= start_d, release after dom > 3
    tilt = np.zeros(len(idx), dtype=int)  # -1=sell eq/buy bond, +1=buy eq, 0=core
    m0 = 0
    locked_ym = -1
    cur_tilt = 0
    for i in range(len(idx)):
        if i > 0 and ym[i] != ym[i - 1]:
            m0 = i
        if dom[i] >= start_d and locked_ym != ym[i]:
            locked_ym = ym[i]
            mtd = np.log(spy[i] / spy[m0]) - np.log(tlt[i] / tlt[m0])
            cur_tilt = -1 if mtd >= thr else (1 if mtd <= -thr else 0)
        elif dom[i] > 3 and dom[i] < start_d:
            cur_tilt = 0
        tilt[i] = cur_tilt

    def f(d: int) -> np.ndarray:
        if tilt[d] == -1:
            return vec(SPY=0.2, TLT=0.5, IEF=0.3)
        if tilt[d] == 1:
            return vec(SPY=0.5, QQQ=0.5)
        if spy[d] > sma200[d]:
            return vec(SPY=0.6, QQQ=0.2, IEF=0.2)
        return vec(IEF=0.5, TLT=0.3, GLD=0.2)

    return _rows(days, f)


def pure_corr_regime(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, win: int, corr_thr: float) -> np.ndarray:
    r_s = ac["SPY"].pct_change()
    r_t = ac["TLT"].pct_change()
    rho = r_s.rolling(win, min_periods=win).corr(r_t).to_numpy(dtype=float)
    m63_spy = (ac["SPY"] / ac["SPY"].shift(63) - 1.0).to_numpy(dtype=float)

    def f(d: int) -> np.ndarray:
        if rho[d] <= corr_thr:
            return vec(SPY=0.45, QQQ=0.25, TLT=0.30)
        if m63_spy[d] > 0.0:
            return vec(SPY=0.35, QQQ=0.25, GLD=0.25, IEF=0.15)
        return vec(IEF=0.50, GLD=0.50)

    return _rows(days, f)


def pure_seasonal_diag(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, start_m: int, sum_eq: float) -> np.ndarray:
    months = ac.index.month.to_numpy()
    winter_months = {((start_m - 1 + k) % 12) + 1 for k in range(6)}
    w_win = vec(SPY=0.5, QQQ=0.5)
    rem = 1.0 - sum_eq
    w_sum = vec(SPY=0.5 * sum_eq, QQQ=0.5 * sum_eq, IEF=0.4 * rem, TLT=0.3 * rem, GLD=0.3 * rem)
    return _rows(days, lambda d: w_win if months[d] in winter_months else w_sum)


# --- Round 3 QQQ-Free Ablations (B27-B29: test pure timing alpha without QQQ beta) ---

def vol_ratio_spyonly(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, short_w: int, hi_thr: float) -> np.ndarray:
    r = ac["SPY"].pct_change()
    rv_s = r.rolling(short_w, min_periods=short_w).std(ddof=1)
    rv_l = r.rolling(126, min_periods=126).std(ddof=1)
    ratio = (rv_s / rv_l).to_numpy(dtype=float)
    lo_thr = 1.0 / hi_thr
    e_w = vec(SPY=1.0)
    n_w = vec(SPY=0.5, IEF=0.3, GLD=0.2)
    s_w = vec(IEF=0.4, TLT=0.4, GLD=0.2)
    return _rows(days, lambda d: s_w if ratio[d] >= hi_thr else e_w if ratio[d] <= lo_thr else n_w)


def gold_fx_spyonly(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, lb: int, thr: float) -> np.ndarray:
    g_rel = (np.log(ac["GLD"] / ac["SPY"]) - np.log(ac["GLD"] / ac["SPY"]).shift(lb)).to_numpy(dtype=float)
    e_rel = (np.log(ac["EEM"] / ac["SPY"]) - np.log(ac["EEM"] / ac["SPY"]).shift(lb)).to_numpy(dtype=float)
    spy_m = (ac["SPY"] / ac["SPY"].shift(lb) - 1.0).to_numpy(dtype=float)

    def f(d: int) -> np.ndarray:
        if g_rel[d] >= thr and e_rel[d] >= thr:
            return vec(SPY=0.3, EEM=0.3, GLD=0.4) if spy_m[d] > 0.0 else vec(GLD=0.5, IEF=0.5)
        if g_rel[d] >= thr and e_rel[d] < -thr:
            return vec(IEF=0.4, TLT=0.3, GLD=0.3)
        if spy_m[d] > 0.0:
            return vec(SPY=1.0)
        return vec(IEF=0.6, GLD=0.4)

    return _rows(days, f)


def breadth_dur_spyonly(ac: pd.DataFrame, ao: pd.DataFrame, days: np.ndarray, sma_w: int, hi_b: int) -> np.ndarray:
    eq_df = ac[list(EQ_SYMS)]
    above = (eq_df > eq_df.rolling(sma_w, min_periods=sma_w).mean()).sum(axis=1).to_numpy(dtype=int)
    m63 = (ac / ac.shift(63) - 1.0).to_numpy(dtype=float)
    lo_b = max(1, hi_b - 3)

    def f(d: int) -> np.ndarray:
        if above[d] >= hi_b:
            return vec(SPY=1.0)
        if above[d] <= lo_b:
            return _adaptive_def_vec(m63[d, IDX["TLT"]], m63[d, IDX["IEF"]], m63[d, IDX["GLD"]])
        return vec(SPY=0.6, IEF=0.2, GLD=0.2)

    return _rows(days, f)


PLUGINS = [
    Plugin("US-VOL-RATIO-REGIME", "B01", ((10, 15, 20, 30), (1.05, 1.20, 1.35, 1.50)), ("short_w", "hi_thr"), 253, lambda a, b: 5, vol_ratio_regime),
    Plugin("US-VOL-ASYM-REGIME", "B02", ((20, 40, 63, 126), (1.05, 1.20, 1.35, 1.50)), ("win", "thr"), 253, lambda a, b: 5, vol_asym_regime),
    Plugin("US-MOM-CRASH-GUARD", "B03", ((84, 126, 189, 252), (0.10, 0.14, 0.18, 0.22)), ("lookback", "target_vol"), 253, lambda a, b: 10, mom_crash_guard),
    Plugin("US-DD-CRASH-DEFENSE", "B04", ((0.05, 0.08, 0.12, 0.16), (1, 2, 3)), ("dd_cut", "k"), 253, lambda a, b: 5, dd_crash_defense),
    Plugin("US-TOM-SEASONAL", "B05", ((23, 25, 27, 29), (0.0, 0.3, 0.5, 0.7)), ("start_day", "eq_out"), 253, lambda a, b: 1, tom_seasonal),
    Plugin("US-HALFYEAR-SEASONAL", "B06", ((100, 150, 200, 250), (0.0, 0.25, 0.50, 0.75)), ("sma", "sum_eq"), 253, lambda a, b: 5, halfyear_seasonal),
    Plugin("US-MONTHEND-REBAL", "B07", ((20, 22, 24, 26), (0.01, 0.02, 0.03, 0.05)), ("start_day", "thr"), 253, lambda a, b: 1, monthend_rebal),
    Plugin("US-STOCK-BOND-CORR", "B08", ((42, 63, 126, 252), (-0.4, -0.2, 0.0, 0.2)), ("corr_win", "corr_thr"), 253, lambda a, b: 5, stock_bond_corr),
    Plugin("US-CORR-HEDGE-PICK", "B09", ((63, 126, 189, 252), (0.50, 0.65, 0.80, 0.90)), ("lookback", "w_eq"), 253, lambda a, b: 5, corr_hedge_pick),
    Plugin("US-GOLD-BOND-CROSS", "B10", ((21, 63, 126, 252), (0.25, 0.50, 0.75, 1.00)), ("lookback", "thr"), 253, lambda a, b: 5, gold_bond_cross),
    Plugin("US-GOLD-FX-PROXY", "B11", ((21, 42, 63, 126), (0.0, 0.02, 0.05)), ("lookback", "thr"), 253, lambda a, b: 5, gold_fx_proxy),
    Plugin("US-RSI-HYSTERESIS", "B12", ((2, 3, 5, 7), (15, 25, 35)), ("period", "low_thr"), 253, lambda a, b: 1, rsi_hysteresis),
    Plugin("US-IBS-MEANREV", "B13", ((2, 3, 5, 10), (0.15, 0.25, 0.35)), ("win", "thr"), 253, lambda a, b: 1, ibs_meanrev),
    Plugin("US-UPTREND-PULLBACK", "B14", ((2, 3, 5, 10), (20, 30, 40)), ("period", "low_thr"), 253, lambda a, b: 1, uptrend_pullback),
    Plugin("US-INVVOL-TREND", "B15", ((63, 126, 189, 252), (20, 42, 63, 126)), ("lookback", "vol_win"), 253, lambda a, b: 10, invvol_trend),
    Plugin("US-MINVAR-MOM", "B16", ((3, 4, 5, 6), (63, 126, 189, 252)), ("k", "lookback"), 253, lambda a, b: 21, minvar_mom),
    Plugin("US-TREND-DUR-BLEND", "B17", ((21, 63, 126, 252), (0.70, 0.85, 1.00)), ("dur_lb", "eq_cap"), 253, lambda a, b: 5, trend_dur_blend),
    Plugin("US-BREADTH-DURATION", "B18", ((50, 100, 150, 200), (4, 5, 6)), ("sma", "hi_breadth"), 253, lambda a, b: 5, breadth_duration),
    Plugin("US-STOCK-BOND-RATIO", "B19", ((20, 60, 126, 252), (0.25, 0.50, 0.75, 1.00)), ("lookback", "thr"), 253, lambda a, b: 5, stock_bond_ratio),
    Plugin("US-SHARPE-ROTATION", "B20", ((2, 3, 4, 5), (42, 63, 126, 189)), ("k", "lookback"), 253, lambda a, b: 10, sharpe_rotation),
    # Round 2 outer-grid expansions for Round 1 FLAG families
    Plugin("US-VOL-RATIO-REGIME-X", "B01X", ((5, 10, 15, 20, 30, 45), (0.95, 1.00, 1.05, 1.15, 1.25, 1.40, 1.60)), ("short_w", "hi_thr"), 253, lambda a, b: 5, vol_ratio_regime),
    Plugin("US-HALFYEAR-SEASONAL-X", "B06X", ((100, 150, 200, 250, 300), (0.0, 0.25, 0.50, 0.75, 0.90, 1.00)), ("sma", "sum_eq"), 301, lambda a, b: 5, halfyear_seasonal),
    Plugin("US-STOCK-BOND-CORR-X", "B08X", ((20, 30, 42, 63, 126, 252), (-0.70, -0.55, -0.40, -0.20, 0.00, 0.20)), ("corr_win", "corr_thr"), 253, lambda a, b: 5, stock_bond_corr),
    Plugin("US-GOLD-BOND-CROSS-X", "B10X", ((21, 42, 63, 126, 189, 252), (0.00, 0.15, 0.25, 0.50, 0.75, 1.00)), ("lookback", "thr"), 253, lambda a, b: 5, gold_bond_cross),
    Plugin("US-GOLD-FX-PROXY-X", "B11X", ((42, 63, 90, 126, 168, 210, 252), (-0.02, 0.00, 0.02, 0.04, 0.06, 0.09)), ("lookback", "thr"), 253, lambda a, b: 5, gold_fx_proxy),
    Plugin("US-MINVAR-MOM-X", "B16X", ((2, 3, 4, 5, 6, 7), (42, 63, 90, 126, 189, 252)), ("k", "lookback"), 253, lambda a, b: 21, minvar_mom),
    Plugin("US-BREADTH-DURATION-X", "B18X", ((50, 100, 150, 200, 250, 300), (3, 4, 5, 6, 7)), ("sma", "hi_breadth"), 301, lambda a, b: 5, breadth_duration),
    # Round 2 refinements & pure-signal diagnostics
    Plugin("US-VOL-RATIO-HYST", "B21", ((10, 15, 20, 30, 45), (1.05, 1.15, 1.25, 1.40, 1.55)), ("short_w", "hi_thr"), 253, lambda a, b: 5, vol_ratio_hyst),
    Plugin("US-LOWTURN-OVERSOLD", "B22", ((3, 5, 7, 10), (20, 30, 40, 45)), ("period", "low_thr"), 253, lambda a, b: 5, lowturn_oversold),
    Plugin("US-VOL-SCALED-MOM", "B23", ((63, 126, 189, 252), (0.16, 0.20, 0.25, 0.32)), ("lookback", "target_vol"), 253, lambda a, b: 10, vol_scaled_mom),
    Plugin("US-MONTHEND-LOCK", "B24", ((18, 21, 24, 26), (0.01, 0.02, 0.03, 0.05)), ("start_day", "thr"), 253, lambda a, b: 1, monthend_lock),
    Plugin("US-PURE-CORR-REGIME", "B25", ((20, 42, 63, 126, 252), (-0.50, -0.30, -0.10, 0.10)), ("corr_win", "corr_thr"), 253, lambda a, b: 5, pure_corr_regime),
    Plugin("US-PURE-SEASONAL-DIAG", "B26", ((10, 11, 12), (0.0, 0.25, 0.50, 0.75)), ("start_month", "sum_eq"), 253, lambda a, b: 5, pure_seasonal_diag),
    # Round 3 outer-grid followups & QQQ-free ablations
    Plugin("US-GOLD-FX-PROXY-XX", "B11XX", ((126, 168, 189, 210, 231, 252), (-0.10, -0.06, -0.04, -0.02, 0.00, 0.02, 0.04, 0.06)), ("lookback", "thr"), 253, lambda a, b: 5, gold_fx_proxy),
    Plugin("US-VOL-RATIO-HYST-X", "B21X", ((10, 15, 20, 30, 45, 63), (1.05, 1.15, 1.25, 1.40, 1.55, 1.75)), ("short_w", "hi_thr"), 253, lambda a, b: 5, vol_ratio_hyst),
    Plugin("US-PURE-CORR-REGIME-X", "B25X", ((10, 15, 20, 30, 42, 63), (-0.75, -0.60, -0.50, -0.35, -0.20, 0.00)), ("corr_win", "corr_thr"), 253, lambda a, b: 5, pure_corr_regime),
    Plugin("US-PURE-SEASONAL-X", "B26X", ((9, 10, 11, 12, 1), (0.0, 0.25, 0.50, 0.75, 1.00)), ("start_month", "sum_eq"), 253, lambda a, b: 5, pure_seasonal_diag),
    Plugin("US-VOL-RATIO-SPYONLY", "B27", ((5, 10, 15, 20, 30, 45), (0.95, 1.00, 1.05, 1.15, 1.25, 1.40, 1.60)), ("short_w", "hi_thr"), 253, lambda a, b: 5, vol_ratio_spyonly),
    Plugin("US-GOLD-FX-SPYONLY", "B28", ((63, 126, 168, 210, 252), (-0.04, -0.02, 0.00, 0.02, 0.04, 0.06)), ("lookback", "thr"), 253, lambda a, b: 5, gold_fx_spyonly),
    Plugin("US-BREADTH-DUR-SPYONLY", "B29", ((100, 150, 200, 250, 300), (3, 4, 5, 6, 7)), ("sma", "hi_breadth"), 301, lambda a, b: 5, breadth_dur_spyonly),
]
