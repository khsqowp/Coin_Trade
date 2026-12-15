"""Closed bars -> nonoverlapping fixed-unit trades -> daily log excess."""
from itertools import product
from math import erfc, sqrt

import numpy as np
import pandas as pd

COST = .0006
GRID = tuple(product((1, 4), range(3), range(5), (6, 12, 24, 48, 72, 120),
                     (24, 48, 96, 168), (0., .5, 1., 1.5), (4, 8, 12, 24)))
K = 11520


def scores(bars, width, mode, n):
    a = bars.reshape(-1, width, 4, 9)
    valid = a[..., 7].all(axis=1)
    def field(i, op):
        return pd.DataFrame(op(a[..., i], axis=1)).where(valid)
    c = field(3, lambda x, axis: x[:, -1])
    v = field(4, np.sum)
    if mode < 2:
        r = np.log(c).diff()
        s = (-1)**mode * r.rolling(n).sum() / (r*r).rolling(n).sum().pow(.5)
    elif mode == 2:
        h, l = field(1, np.max), field(2, np.min)
        s = (c - h.shift().rolling(n).max()) / (h-l).shift().rolling(n).mean()
    elif mode == 3:
        prev = v.shift().rolling(n)
        s = ((v-prev.mean()) / prev.std()).where(c > a[:, 0, :, 0])
    else:
        s = (2*field(5, np.sum).rolling(n).sum()/v.rolling(n).sum()-1)*sqrt(n)
    return s.shift().replace([np.inf, -np.inf], np.nan).to_numpy()


def orders(score, cell, subset, size):
    width, kind, _, _, hold, threshold, step = cell
    t = np.arange(0, size-hold, step)
    ids = np.array([kind] if kind < 2 else subset)
    x = score[t//width][:, ids]
    if kind == 2:
        count = np.isfinite(x).sum(axis=1)
        x = x - np.nansum(x, axis=1)[:, None]/np.maximum(count[:, None], 1)
        x[count < 2] = np.nan
    x = np.where(np.isfinite(x), x, -np.inf)
    leaders = x.argmax(axis=1)
    ready = 0
    for i in np.flatnonzero(x.max(axis=1) > threshold):
        if t[i] >= ready:
            ready = t[i]+hold
            yield t[i], ready, ids[leaders[i]]


def marks(bars):
    """Keep execution flags and signal inputs intact. Never backfill a listing."""
    valid = bars[:, :, 8] == 1
    last = np.maximum.accumulate(np.where(valid, np.arange(len(bars))[:, None], -1), axis=0)
    price = bars[:, :, 0].copy()
    i, j = np.where(~valid & (last >= 0))
    price[i, j] = bars[last[i, j], j, 3]
    price[last < 0] = 1.
    rates = np.where(valid, bars[:, :, 6], 0.)
    if not (np.isfinite(price).all() and (price > 0).all() and np.isfinite(rates).all()):
        raise ValueError("invalid valuation input")
    return price, rates


def path(bars, trades, valuation=None):
    price, rates = marks(bars) if valuation is None else valuation
    # Each interval has fixed units. Funding at the exit belongs to the old book.
    returns = np.zeros(len(bars))
    funding = 0.
    count = 0
    available = 0
    for start, end, j in trades:
        if start < available or not bars[start, j, 8]:
            continue
        while end < len(bars) and not bars[end, j, 8]:
            end += 1
        available = end
        if end == len(bars):
            raise ValueError("missing executable open")
        p = price[start:end+1, j]
        ratio = p[1:]/p[0]
        paid = ratio*rates[start+1:end+1, j]
        nav = ratio-COST-paid.cumsum()
        nav[-1] -= COST*ratio[-1]
        if not np.all(nav > 0):
            raise ArithmeticError("nonpositive NAV")
        returns[start+1:end+1] = np.diff(np.log(nav), prepend=0.)
        funding += paid.sum()
        count += 1
    return daily(returns), count, float(funding)


def daily(r):
    # Day boundaries are UTC opens. Last day stops at 23:00.
    return np.diff(np.r_[0., r.cumsum()[24::24], r.sum()])


def equal_weight(price, rates, first):
    """Daily UTC rebalance over listed symbols. Funding on current NAV, one-way COST on traded value."""
    out = np.ones(len(price))
    held = np.zeros(price.shape[1])
    nav = 1.
    for t in range(len(price)):
        if t and held.any():
            held = held*(price[t]/price[t-1])*(1-rates[t])
            nav = held.sum()
        listed = first <= t
        if listed.any() and (t % 24 == 0 or (first == t).any()):
            m = listed.sum()
            traded = np.abs(np.where(listed, nav/m, 0.) - held).sum()
            nav -= COST*traded
            held = np.where(listed, nav/m, 0.)
        out[t] = nav
    out[-1] -= COST*out[-1]
    return out


def references(bars, spot):
    ratio = spot/spot[0]
    nav = np.vstack([ratio, (1+ratio)/2])
    nav -= COST*np.array([[1.], [.5]])
    nav[:, -1] -= COST*ratio[-1]*np.array([1., .5])
    if not bars[-1, :, 8].all():
        raise ValueError("benchmark boundary")
    first = bars[:, :, 8].argmax(axis=0)
    price, rates = marks(bars)
    all_nav = np.vstack([nav, equal_weight(price, rates, first)])
    if not np.isfinite(all_nav).all():
        raise ArithmeticError("nonfinite benchmark NAV")
    if (all_nav <= 0).any():
        row, hour = np.argwhere(all_nav <= 0)[0]
        raise ArithmeticError(f"nonpositive benchmark NAV: row={row}, hour={hour}, "
                              f"count={(all_nav[row] <= 0).sum()}")
    return np.array([daily(np.diff(np.log(v), prepend=0.)) for v in all_nav])


def hac(x):
    z = x-x.mean()
    var = z@z + 2*sum((1-i/8)*(z[i:]@z[:-i]) for i in range(1, 8))
    return .5*erfc(x.sum()/sqrt(2*var)) if var > 0 else 1.


def metrics(r, refs, years):
    delta = r-refs
    yearly = {str(y): float(delta[refs.sum(1).argmax(), years == y].sum())
              for y in np.unique(years)}
    gains = np.maximum(list(yearly.values()), 0.)
    concentration = float(gains.max()/gains.sum()) if gains.sum() else 1.
    halves = np.array([x.sum(1) for x in np.array_split(delta, 2, axis=1)])
    excess = np.exp(r.sum())-np.exp(refs.sum(1))
    return dict(net=float(np.expm1(r.sum())), excess=excess.tolist(), years=yearly,
                max_share=concentration, halves=halves.tolist(), p=max(map(hac, delta)),
                positive=bool((excess > 0).all() and (halves > 0).all()))


def group(args):
    bars, refs, years, cells = args
    width, _, mode, n = cells[0][:4]
    score = scores(bars, width, mode, n)
    valuation = marks(bars)
    rows = []
    for cell in cells:
        subsets = [range(4)] if cell[1] < 2 else [range(4), (0, 2), (1, 3)]
        for part, subset in enumerate(subsets):
            r, count, funding = path(bars, orders(score, cell, subset, len(bars)), valuation)
            rows.append(dict(cell=cell, part=part, trades=count, funding=funding,
                             **metrics(r, refs, years)))
    return rows
