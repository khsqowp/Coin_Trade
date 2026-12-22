"""Coin L1 DEV-reuse core. Prereg: PREREG_COIN_L1_20261222.md (sha256 76be5fe2...c3278).

Weights w[t] are decided from closes <= t. Fill at open t+1 (delay=0) or t+2 (stress).
"""
import os

import numpy as np

SYMS = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "LTCUSDT", "ETCUSDT"]
START = np.datetime64("2018-07-01")
CUT = np.datetime64("2023-10-31")  # 2023-11-01 row is a settlement row, excluded
E1_START = np.datetime64("2019-01-17")
E1_END = np.datetime64("2020-10-31")
E2_START = np.datetime64("2020-11-01")
COST = 0.0006
FIN_BASE = 0.10 / 365
FIN_STRESS = 0.20 / 365
SEED = 20261222
BOOT_B = 2000
BOOT_P = 1 / 20


def load(path=None):
    path = path or os.path.join(os.environ["TRADING_DATA_DIR"], "d1_daily_panels_20261206.npz")
    z = np.load(path, allow_pickle=True)
    d = z["spot_index_ms"].astype("int64").astype("datetime64[ms]").astype("datetime64[D]")
    keep = (d >= START) & (d <= CUT)
    syms = [str(s) for s in z["spot_symbols"]]
    cols = [syms.index(s) for s in SYMS]
    close = z["spot_closes"][keep][:, cols]
    open_ = z["spot_opens"][keep][:, cols]
    dates = d[keep]
    assert np.all(np.diff(dates).astype(int) == 1), "spot axis not contiguous"
    assert np.isfinite(close).all() and np.isfinite(open_).all()
    assert (close > 0).all() and (open_ > 0).all()
    um_d = z["um_index_ms"].astype("int64").astype("datetime64[ms]").astype("datetime64[D]")
    um_syms = [str(s) for s in z["um_symbols"]]
    fcol = z["um_funding"][:, um_syms.index("BTCUSDT")]
    fund = np.full(len(dates), np.nan)
    pos = np.searchsorted(um_d, dates)
    ok = (pos < len(um_d)) & (um_d[np.minimum(pos, len(um_d) - 1)] == dates)
    fund[ok] = fcol[pos[ok]]
    return {"dates": dates, "close": close, "open": open_, "fund": fund}


def sma(x, n):
    out = np.full(len(x), np.nan)
    c = np.cumsum(np.insert(x, 0, 0.0))
    out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


def labels(btc):
    s = sma(btc, 200)
    slope = np.full(len(btc), np.nan)
    slope[20:] = s[20:] - s[:-20]
    ok = ~np.isnan(slope)
    bull = ok & (btc > s) & (slope > 0)
    bear = ok & (btc < s) & (slope < 0)
    side = ok & ~bull & ~bear
    return np.where(bull, "bull", np.where(bear, "bear", np.where(side, "side", "warm")))


def roll_mean(x, n):
    out = np.full(len(x), np.nan)
    for t in range(n - 1, len(x)):
        w = x[t - n + 1:t + 1]
        if np.isfinite(w).all():
            out[t] = w.mean()
    return out


def cells():
    out = []
    for n in (100, 200):
        for b in (0.0, 0.05):
            out.append(("H1", f"H1_n{n}_b{int(b * 100)}", {"kind": "h1", "n": n, "b": b}))
    for n in (100, 200):
        for h in (0.25, 0.5):
            out.append(("H2", f"H2_n{n}_h{h}", {"kind": "h2", "n": n, "h": h}))
    for band in (0.05, 0.10):
        for f in (0.0001, 0.0002):
            out.append(("H3", f"H3_band{band}_f{f}", {"kind": "h3", "band": band, "f": f}))
    for lb in (1.5, 2.0):
        for lr in (0.0, 0.5):
            out.append(("H4", f"H4_Lb{lb}_Lr{lr}", {"kind": "h4", "Lb": lb, "Lr": lr}))
    assert len(out) == 16
    return out


def weights(p, D):
    close, fund, lab = D["close"], D["fund"], D["lab"]
    kind = p["kind"]
    T = len(close)
    if kind == "h1":
        s = sma(close, p["n"])
        w = np.zeros(T)
        st = 0.0
        for t in range(T):
            if np.isnan(s[t]):
                continue
            if close[t] > s[t] * (1 + p["b"]):
                st = 1.0
            elif close[t] < s[t] * (1 - p["b"]):
                st = 0.0
            w[t] = st
        return w
    if kind == "h2":
        s = sma(close, p["n"])
        return np.where(np.isnan(s), 0.0, np.where(close >= s, 1.0, p["h"]))
    if kind == "h3":
        s200 = sma(close, 200)
        dev = np.abs(close / s200 - 1)
        fm = roll_mean(fund, 30)
        active = (dev < p["band"]) & (fm > p["f"])
        return np.where(np.isfinite(active) & active, 1.0, 0.0)
    if kind == "h4":
        return np.where(lab == "bull", p["Lb"], np.where(lab == "bear", p["Lr"],
                        np.where(lab == "side", 1.0, 0.0)))
    raise ValueError(kind)


def held(w, k0, delay):
    """Position held during day k: decided at close k-1-delay; flat before k0."""
    T = len(w)
    H = np.zeros(T)
    H[k0:] = w[k0 - 1 - delay:T - 1 - delay]
    return H


def engine(H, close, open_, k0, c=COST, fin=FIN_BASE):
    """Daily simple returns on [k0, T). Overnight gap held H[k-1], intraday H[k]."""
    T = len(close)
    a = open_[k0:] / close[k0 - 1:T - 1] - 1
    b = close[k0:] / open_[k0:] - 1
    Hk, Hp = H[k0:], H[k0 - 1:T - 1]
    cost = c * np.abs(Hk - Hp)
    cost[-1] += c * Hk[-1]
    finc = np.maximum(Hk - 1, 0) * fin
    return (1 + Hp * a) * (1 + Hk * b) * (1 - cost) * (1 - finc) - 1


def carry_engine(H, fund, k0, c=COST):
    """Delta-neutral spot long + perp short: earns funding on held weight; two legs cost."""
    T = len(fund)
    Hk, Hp = H[k0:], H[k0 - 1:T - 1]
    cost = 2 * c * np.abs(Hk - Hp)
    cost[-1] += 2 * c * Hk[-1]
    return (1 + Hk * fund[k0:]) * (1 - cost) - 1


def ew7(close, open_, k0, c=COST):
    """EW7 spot, daily rebalanced, open fill; drift-based turnover cost."""
    T = len(close)
    out = np.zeros(T - k0)
    n = close.shape[1]
    x = None
    for i, k in enumerate(range(k0, T)):
        b = close[k] / open_[k] - 1
        if x is None:
            mult = (1 - c) * np.sum((1 / n) * (1 + b))
        else:
            a = open_[k] / close[k - 1] - 1
            val = x * (1 + a)
            G = val.sum()
            p = val / G
            cost = c * np.abs(1 / n - p).sum() * G
            mult = G * (1 - cost) * np.sum((1 / n) * (1 + b))
        post = (1 / n) * (1 + b)
        x = post / post.sum()
        out[i] = mult - 1
    out[-1] = (1 + out[-1]) * (1 - c) - 1
    return out


def stationary_idx(n, B, p, rng):
    new = rng.random((B, n)) < p
    new[:, 0] = True
    starts = rng.integers(0, n, (B, n))
    pos = np.where(new, np.arange(n)[None, :], 0)
    last = np.maximum.accumulate(pos, axis=1)
    sv = np.take_along_axis(starts, last, axis=1)
    return (sv + (np.arange(n)[None, :] - last)) % n


def boot_p(d, seed=SEED, B=BOOT_B, p=BOOT_P):
    rng = np.random.default_rng(seed)
    idx = stationary_idx(len(d), B, p, rng)
    means = d[idx].mean(axis=1)
    return float(np.mean(means <= 0))


def holm(p):
    p = np.asarray(p, float)
    m = len(p)
    adj = np.empty(m)
    run = 0.0
    for rank, i in enumerate(np.argsort(p)):
        run = max(run, (m - rank) * p[i])
        adj[i] = min(run, 1.0)
    return adj


def cagr(r):
    return float(np.prod(1 + r) ** (365.25 / len(r)) - 1)


def mdd(r):
    eq = np.cumprod(1 + r)
    return float(np.min(eq / np.maximum.accumulate(eq) - 1))
