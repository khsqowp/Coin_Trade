"""US ETF family plugins. Each weights() must be causal: uses adj_closes rows <= days[k] only."""
import numpy as np, pandas as pd
from hx_us import Plugin, vec, SYMBOLS, IDX


def _rows(days, f):
    return np.array([f(int(d)) for d in days])


def credit_switch(ac, ao, days, lb, thr):
    lr = np.log(ac["LQD"] / ac["IEF"]); dr = lr.diff(); rv = dr.rolling(63).std(ddof=1)
    c = ((lr - lr.shift(lb)) / (rv * np.sqrt(lb))).to_numpy()
    E, N, S = vec(SPY=.6, QQQ=.4), vec(SPY=.6, IEF=.2, GLD=.2), vec(IEF=.4, TLT=.4, GLD=.2)
    return _rows(days, lambda d: E if c[d] >= thr else S if c[d] <= -thr else N)


def spy_trend(ac, ao, days, L_, _):
    sma = ac["SPY"].rolling(L_).mean().to_numpy(); px = ac["SPY"].to_numpy()
    return _rows(days, lambda d: vec(SPY=1.0) if px[d] > sma[d] else vec(IEF=1.0))


def dual_mom(ac, ao, days, k, lb):
    mom = (ac / ac.shift(lb) - 1).to_numpy()
    def f(d):
        m = mom[d]; order = np.argsort(-m)[:k]; w = np.zeros(len(SYMBOLS))
        for i in order:
            w[i] = 1.0 / k if m[i] > 0 else 0.0
        w[IDX["IEF"]] += 1.0 - w.sum()
        return w
    return _rows(days, f)


def vol_target(ac, ao, days, tv, win):
    r = ac["SPY"].pct_change(); rv = (r.rolling(win).std(ddof=1) * np.sqrt(252)).to_numpy()
    def f(d):
        x = min(1.0, tv / rv[d]); return vec(SPY=x, IEF=1 - x)
    return _rows(days, f)


def tri_trend(ac, ao, days, lb, _):
    mom = (ac[["SPY", "TLT", "GLD"]] / ac[["SPY", "TLT", "GLD"]].shift(lb) - 1).to_numpy()
    def f(d):
        pos = [i for i in range(3) if mom[d][i] > 0]; names = ["SPY", "TLT", "GLD"]
        if not pos: return vec(IEF=1.0)
        return vec(**{names[i]: 1.0 / len(pos) for i in pos})
    return _rows(days, f)


def duration_switch(ac, ao, days, lb, thr):
    lr = np.log(ac["TLT"] / ac["IEF"]); rv = lr.diff().rolling(63).std(ddof=1)
    c = ((lr - lr.shift(lb)) / (rv * np.sqrt(lb))).to_numpy()
    E, N, S = vec(SPY=.6, QQQ=.4), vec(SPY=.6, IEF=.2, GLD=.2), vec(IEF=.4, TLT=.4, GLD=.2)
    # TLT outperforming IEF = flight to duration = risk-off
    return _rows(days, lambda d: S if c[d] >= thr else E if c[d] <= -thr else N)


def credit_x_trend(ac, ao, days, lb, thr):
    lr = np.log(ac["LQD"] / ac["IEF"]); rv = lr.diff().rolling(63).std(ddof=1)
    c = ((lr - lr.shift(lb)) / (rv * np.sqrt(lb))).to_numpy()
    sma = ac["SPY"].rolling(200).mean().to_numpy(); px = ac["SPY"].to_numpy()
    def f(d):
        stress = c[d] <= -thr; weak = px[d] <= sma[d]
        if stress and weak: return vec(IEF=.5, TLT=.3, GLD=.2)
        if stress or weak: return vec(SPY=.4, IEF=.3, GLD=.3)
        return vec(SPY=.6, QQQ=.4)
    return _rows(days, f)


def rel_strength(ac, ao, days, lb, _):
    mom = (ac / ac.shift(lb) - 1).to_numpy(); eq = ["SPY", "QQQ", "EFA", "EEM", "IWM", "MDY", "DIA"]
    def f(d):
        best = max(eq, key=lambda s: mom[d][IDX[s]])
        return vec(**{best: 1.0}) if mom[d][IDX[best]] > 0 else vec(IEF=1.0)
    return _rows(days, f)


def ma_cross_gold(ac, ao, days, fast, slow):
    pxs = {s: ac[s] for s in ("SPY", "TLT", "GLD")}
    sig = {s: (pxs[s].rolling(fast).mean() > pxs[s].rolling(slow).mean()).to_numpy() for s in pxs}
    def f(d):
        on = [s for s in pxs if sig[s][d]]
        return vec(**{s: 1.0 / len(on) for s in on}) if on else vec(IEF=1.0)
    return _rows(days, f)


PLUGINS = [
    Plugin("US-CREDIT-SWITCH-X", "X01", ((10, 20, 40, 60, 126, 252), (0.1, 0.25, 0.5, 0.75, 1.0, 1.5)), ("lookback", "thr"), 253, lambda a, b: 5, credit_switch),
    Plugin("US-SPY-TREND", "X02", ((50, 100, 150, 200, 250), (1, 5, 10, 21)), ("sma", "step"), 253, lambda a, b: b, spy_trend),
    Plugin("US-DUAL-MOM", "X03", ((1, 2, 3, 4), (63, 126, 189, 252)), ("k", "lookback"), 253, lambda a, b: 21, dual_mom),
    Plugin("US-VOLTARGET", "X04", ((0.08, 0.10, 0.12, 0.15), (20, 40, 60)), ("target_vol", "window"), 253, lambda a, b: 5, vol_target),
    Plugin("US-TRI-TREND", "X05", ((21, 63, 126, 189, 252), (0, 1)), ("lookback", "dummy"), 253, lambda a, b: 21, tri_trend),
    Plugin("US-DURATION-SWITCH", "X06", ((20, 60, 126), (0.25, 0.5, 0.75, 1.0)), ("lookback", "thr"), 253, lambda a, b: 5, duration_switch),
    Plugin("US-CREDIT-X-TREND", "X07", ((20, 60, 126), (0.25, 0.5, 0.75, 1.0)), ("lookback", "thr"), 253, lambda a, b: 5, credit_x_trend),
    Plugin("US-REL-STRENGTH", "X08", ((21, 63, 126, 189, 252), (0, 1)), ("lookback", "dummy"), 253, lambda a, b: 21, rel_strength),
    Plugin("US-MA-CROSS-3", "X09", ((10, 20, 50), (100, 150, 200)), ("fast", "slow"), 253, lambda a, b: 5, ma_cross_gold),
]
