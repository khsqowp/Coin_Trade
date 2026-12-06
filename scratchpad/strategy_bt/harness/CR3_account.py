"""CR2 fill-equivalent attribution with signed positions and actual funding."""
import numpy as np

from hx_coin import _rebalance_fixed_point


def trace(dp, days, weights, fee=0.0006, lag=1, short_extra=0):
    """Return NAV and per-leg arrays of direction, carry, costs, and orders."""
    p = dp.panel
    opening = np.nan_to_num(dp.mark_opens)
    closing = np.nan_to_num(dp.mark_closes)
    nav = np.zeros(len(opening))
    shape = opening.shape + (2,)
    direction, carry, cost, orders = (np.zeros(shape) for _ in range(4))
    exits = {}
    schedule = dict(zip(days + lag, weights))
    qty = np.zeros(len(p.symbols))
    previous = opening[0]
    cash = 1.
    long_qty = lambda q: np.stack((q.clip(min=0), q.clip(max=0)), axis=-1)
    for day, op in enumerate(opening):
        old = long_qty(qty)
        direction[day] = old * (op - previous)[:, None]
        carry[day] = -old * p.settlements[day, 0, :, None]
        cash += carry[day].sum()
        equity = cash + qty @ op
        if equity <= 0:
            raise ValueError("Strategy NAV exhausted at open")
        last = day == len(nav) - 1
        if day in schedule and not last:
            good = dp.tradable[day]
            target = np.where(good, schedule[day], qty * op / equity)
            remaining = _rebalance_fixed_point(qty * op / equity, target, fee)
            new = qty.copy()
            new[good] = equity * remaining * target[good] / p.opens[day, good]
            orders[day] = abs(long_qty(new) - old) * op[:, None]
            cash += (qty - new) @ op
            qty = new
        held = long_qty(qty)
        price = op if last else closing[day]
        if not last:
            direction[day] += held * (price - op)[:, None]
            intra = -held * p.settlements[day, 1:].sum(axis=0)[:, None]
            carry[day] += intra
            cash += intra.sum()
        for j, expiry in enumerate(dp.delist_day):
            if not last and expiry != day:
                continue
            if qty[j] and not last:
                exits[(day, j)] = float(qty[j] * price[j])
            orders[day, j] += abs(held[j]) * price[j]
            cash += qty[j] * price[j]
            qty[j] = 0
        cost[day] = orders[day] * [fee, fee + short_extra]
        cash -= cost[day].sum()
        nav[day] = cash + qty @ price
        previous = price
    np.testing.assert_allclose(np.diff(np.r_[1., nav]), (direction + carry - cost).sum(axis=(1, 2)),
                               atol=1e-12, rtol=1e-9)
    return nav, direction, carry, cost, orders, exits
