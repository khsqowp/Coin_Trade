"""Batched cash-flow engine for null paths, checked against the frozen simulator."""
import numpy as np


def simulate_batch(dynamic, days, weights, fee, lag=1):
    panel = dynamic.panel
    opening = np.nan_to_num(dynamic.mark_opens)
    closing = np.nan_to_num(dynamic.mark_closes)
    fills = dynamic.tradable & np.isfinite(panel.opens) & (panel.opens > 0)
    ii = {day + lag: i for i, day in enumerate(days)}
    exits = {}
    for col, day in enumerate(dynamic.delist_day):
        if day is not None:
            exits.setdefault(day, []).append(col)
    cash = np.ones(weights.shape[1])
    qty = np.zeros((cash.size, opening.shape[1]))
    nav = np.empty((len(opening), cash.size))
    failed = np.zeros(cash.size, dtype=bool)
    for day, price in enumerate(opening):
        cash -= (qty * panel.settlements[day, 0]).sum(axis=1)
        if day == len(opening) - 1:
            notional = qty * price
            nav[day] = cash + (notional - fee * abs(notional)).sum(axis=1)
            break
        if day in ii:
            good = fills[day]
            current = qty * price
            equity = cash + current.sum(axis=1)
            target = weights[ii[day], :, good].T
            old = current[:, good]
            desired = equity[:, None] * target
            for _ in range(5):
                fee_paid = fee * abs(desired - old).sum(axis=1)
                desired = (equity - fee_paid)[:, None] * target
            traded = abs(desired - old).sum(axis=1)
            cash += (old - desired).sum(axis=1) - fee * traded
            qty[:, good] = desired / price[good]
        cash -= (qty * panel.settlements[day, 1:].sum(axis=0)).sum(axis=1)
        if day in exits:
            cols = exits[day]
            notional = qty[:, cols] * closing[day, cols]
            cash += (notional - fee * abs(notional)).sum(axis=1)
            qty[:, cols] = 0
        nav[day] = cash + (qty * closing[day]).sum(axis=1)
        failed |= ~np.isfinite(nav[day]) | (nav[day] <= 0)
        cash[failed] = 0
        qty[failed] = 0
        nav[day, failed] = 0
    return nav


def daily_ret(nav):
    previous = np.concatenate((np.ones_like(nav[:1]), nav[:-1]), axis=0)
    return np.divide(nav, previous, out=np.ones_like(nav), where=previous > 0) - 1


def sharpe(ret):
    std = ret.std(axis=0)
    return np.divide(np.sqrt(365) * ret.mean(axis=0), std, out=np.zeros_like(std), where=std > 0)
