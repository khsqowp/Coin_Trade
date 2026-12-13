"""Signed UM next-open accounting with a pessimistic daily margin screen."""
import numpy as np

from k1_kernel import AccountingResult, _retirement_price, _trade
from k3_exec import Book

MARGIN_FLOOR = .05


def check_margin(book, price):
    notionals = book.qty * price
    equity = (book.cash + notionals.sum(axis=1))[0]
    if not np.isfinite(equity) or equity <= MARGIN_FLOOR * np.abs(notionals).sum():
        raise ArithmeticError("UM margin stress floor breached")


def overlay(targets, mask, btc, haircut, hedge, eligible):
    active = mask.astype(float)[:, None]
    weights = targets * (1 - active * haircut) * (1 - active * hedge)
    weights[:, btc] -= mask * hedge * targets.sum(axis=1)
    weights *= eligible
    return weights / np.maximum(1., np.abs(weights).sum(axis=1, keepdims=True))


def execute(targets, panel, low, high, fees, *, delay, cost, start, stop):
    if (panel.market != "coin_um" or (delay, cost) not in {(1, 1), (1, 2), (2, 1)}
            or not 0 <= start < stop < len(panel.dates)
            or targets.shape != panel.opens.shape or not np.isfinite(targets).all()
            or np.any(np.abs(targets).sum(axis=1) > 1 + 1e-12)
            or np.any(targets * ~panel.eligible)):
        raise ValueError("invalid signed UM target path")
    fees = tuple(f * cost for f in fees)
    book = Book.flat(len(panel.symbols))
    nav = np.ones((1, len(panel.dates)))
    episodes = np.zeros((4, 1, len(panel.dates)))
    fills = np.zeros(nav.shape, dtype=bool)
    for day in range(start, stop + 1):
        opening, closing = panel.opens[day], panel.closes[day]
        forced = panel.retire[day]
        daily = episodes[:, :, day]
        book.funding(panel.settlements[day, 0])
        check_margin(book, opening)
        if forced.any() or day == stop:
            price = _retirement_price(opening, book.qty, forced, panel.haircut)
            book.trade(-book.qty * (forced | (day == stop)), price, fees, daily, forced)
            check_margin(book, opening)
        if day < stop:
            decision = day - delay
            if decision >= start:
                tradable = panel.tradable[day]
                delta = _trade(book.qty, book.cash, opening, targets[decision] * tradable,
                               ~tradable, fees)
                book.trade(delta, opening, fees, daily, forced)
                fills[0, day] = True
            intraday = panel.settlements[day, 1:].sum(axis=0)
            adverse = np.where(book.qty[0] < 0, high[day], low[day])
            check_margin(book, adverse)
            book.funding(intraday)
            check_margin(book, adverse)
        nav[0, day] = book.equity(closing)
    return AccountingResult(nav, episodes, fills)
