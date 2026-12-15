"""Z55 daily replay. All assets share each segment's stationary block indices."""
import numpy as np
import pandas as pd

COST = .0006
PANELS, OBS = (), None
FAMILY = [(s, a, b) for s in ("mean", "mom", "channel")
          for a, b in (("BTC", "cash"), ("ETH", "cash"), ("ETH", "BTC"))]
FAMILY += [("vol", a, "cash") for a in ("BTC", "ETH")]
FAMILY += [("rank", "all", "cash"), ("quiet", "all", "cash")]
GRID = [(n, *x) for n in (20, 60) for x in FAMILY]
K = 26
XS = [i for i, x in enumerate(GRID) if x[2] == "all"]
KEYS = GRID + [(i, half) for i in XS for half in (0, 1)] + ["ew", "btc", "cash50"]


def blocks(n, rng):
    start = rng.random(n) < .05
    start[0] = True
    t = np.arange(n)
    base = np.maximum.accumulate(np.where(start, t, 0))
    return (rng.integers(n, size=n)[base] + t-base) % n


def returns(d):
    ok = d["ok"] & ~d["retire"]
    o, c = d["o"], d["c"]
    if not (np.isfinite(o[ok]) & np.isfinite(c[ok]) & (o[ok] > 0) & (c[ok] > 0)).all():
        raise ValueError("active prices")
    prev = pd.DataFrame(np.where(ok, c, np.nan)).ffill().shift().to_numpy()
    gap = np.where(ok & np.isfinite(prev), o/prev, 1.)
    intra = np.divide(c, o, out=np.ones_like(o), where=ok)
    f = np.divide(d["fund"], o[:, None], out=np.zeros_like(d["fund"]), where=ok[:, None])
    spot = d["spot"]
    if not (np.isfinite(spot) & (spot > 0)).all() or not np.isfinite(f).all():
        raise ValueError("spot/funding")
    btc = spot[:, 1]/np.r_[spot[0, 0], spot[:-1, 1]]
    return gap, intra, ok, d["eligible"], d["retire"], f, btc, spot[:, 1]/spot[:, 0]


def leaders(score, mask):
    rank = np.argsort(np.argsort(np.where(mask, -score, np.inf), kind="stable"), kind="stable")
    chosen = (rank < 3) & mask
    return chosen / np.maximum(1, chosen.sum(1, keepdims=True))


def targets(close, ok, eligible, names, halves):
    c = pd.DataFrame(np.where(ok, close, np.nan))
    daily = c.pct_change(fill_method=None)
    col = {a: names.index(a+"USDT") for a in ("BTC", "ETH")}
    out, split = [], []
    for n in (20, 60):
        window = c.rolling(n)
        vol = daily.rolling(n).std(ddof=0)*np.sqrt(365)
        mom = c/c.shift(n)-1
        hi, lo = window.max().shift(), window.min().shift()
        state = pd.DataFrame(np.where(c > hi, 1., np.where(c < lo, 0., np.nan)))
        state[vol.isna()] = 0.
        flags = {"mean": c > window.mean(), "mom": mom > 0, "channel": state.ffill() > 0}
        for mode, asset, alt in FAMILY:
            if asset == "all":
                score = (mom if mode == "rank" else -vol).to_numpy()
                mask = eligible & np.isfinite(score) & vol.notna().to_numpy()
                out.append(leaders(score, mask))
                if halves:
                    split.extend(leaders(score, mask & (np.arange(len(names)) % 2 == j)) for j in (0, 1))
                continue
            j = col[asset]
            w = np.zeros_like(close)
            ready = vol.iloc[:, j].notna().to_numpy()
            if mode == "vol":
                w[:, j] = (.4/vol.iloc[:, j]).clip(upper=1).fillna(0)
            else:
                w[:, j] = flags[mode].iloc[:, j].to_numpy() & ready
            if alt == "BTC":
                w[:, col[alt]] = (ready & ok[:, col[alt]])*(1-w[:, j])
            out.append(w)
    weights = np.stack(out+split, axis=1)
    weights[1:] = weights[:-1].copy()
    weights[0] = 0
    return weights


def replay(panel, names, idx=None):
    observed = idx is None
    gap, intra, ok, eligible, retire, f, btc, day = panel if observed else (a[idx] for a in panel)
    close = np.cumprod(gap*intra, axis=0)
    w = targets(close, ok, eligible, names, observed)
    # Last row of holdings is the daily equal-weight portfolio.
    held = np.zeros((w.shape[1]+1, len(names)))
    nav = np.ones(len(held))
    r = np.empty((len(w), len(held)))
    for t in range(len(w)):
        opening = held*gap[t]
        equity = nav + (opening-held-opening*f[t, 0]).sum(1)
        locked = ~(ok[t] | retire[t])
        free = np.maximum(0., equity - (opening*locked).sum(1))
        target = np.vstack((w[t]*ok[t], ok[t]/max(1, ok[t].sum())))
        new = opening*locked + target*free[:, None]
        fees = COST*np.abs(new-opening).sum(1)
        held = new*intra[t]
        end = equity + (held-new-new*(f[t, 1]+f[t, 2])).sum(1)-fees
        if t == len(w)-1:
            if observed and (held[:, locked] > 0).any():
                raise ValueError("terminal gap")
            end -= COST*held.sum(1)
        r[t] = end/nav-1
        nav = end
    btc = btc.copy()
    btc[0] = day[0]
    ratio = btc.cumprod()
    buy = np.array([1., .5])
    wealth = 1+(ratio[:, None]-1-COST)*buy
    wealth[-1] -= COST*ratio[-1]*buy
    refs = wealth/np.vstack((np.ones(2), wealth[:-1]))-1
    result = np.column_stack((r, refs))
    if not np.isfinite(result).all() or (result <= -1).any():
        raise ArithmeticError("invalid NAV")
    return result


def difference(r):
    sd = r.std(0)
    sharpe = np.divide(r.mean(0)*np.sqrt(365), sd, out=np.zeros_like(sd), where=sd > 0)
    # Positive constant volatility scaling leaves BTC Sharpe unchanged.
    return sharpe[:K, None]-sharpe[[-2, -2, -1]]


def minimum(centered):
    return centered.min(axis=(0, 2))


def init_worker(panels, observed):
    global PANELS, OBS
    PANELS, OBS = panels, observed


def draw(seed):
    rng = np.random.default_rng(5513+seed)
    samples = [difference(replay(p, names, blocks(len(p[0]), rng))) for p, names in PANELS]
    return minimum(np.stack(samples)-OBS)
