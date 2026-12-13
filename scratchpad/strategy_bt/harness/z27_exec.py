"""Settle aggregate close targets with the K3 opening-fill accounting loop."""

import numpy as np

from k1_kernel import AccountingResult, _retirement_price, _trade
from k1_view import Panel
from k3_exec import Book


def execute(targets, panel: Panel, fees, *, delay=1, cost=1, start=0, stop=None):
    """Charge portfolio net orders at scheduled opens using K3 book operations."""
    if (panel.market not in ("coin_um", "us_equity") or type(delay) is not int or delay not in (1, 2)
            or type(cost) is not int or cost not in (1, 2) or len(fees) != 2
            or any(isinstance(f, (bool, np.bool_)) or not 0 <= f * cost < .5 for f in fees)):
        raise ValueError("invalid execution scenario")
    if (targets.shape != panel.opens.shape or not np.isfinite(targets).all()
            or (targets < 0).any() or (targets.sum(axis=1) > 1 + 1e-12).any()
            or np.any(targets * ~panel.eligible)):
        raise ValueError("invalid long-only target path")
    fees = tuple(f * cost for f in fees)
    end = len(panel.dates) - 1 if stop is None else stop
    if not 0 <= start < end < len(panel.dates):
        raise ValueError("invalid execution window")
    book = Book.flat(len(panel.symbols))
    nav = np.ones((1, len(panel.dates)))
    episodes = np.zeros((4, 1, len(panel.dates)))
    fills = np.zeros(nav.shape, dtype=bool)
    pending = {}
    for day in range(start, end + 1):
        opening = panel.opens[day]
        forced = panel.retire[day]
        daily = episodes[:, :, day]
        book.funding(panel.settlements[day, 0])
        if not book.equity(opening) > 0:
            raise ArithmeticError("nonpositive opening equity")
        if forced.any() or day == end:
            price = _retirement_price(opening, book.qty, forced, panel.haircut)
            book.trade(-book.qty * (forced | (day == end)), price, fees, daily, forced)
        if day < end:
            if day in pending:
                target = pending.pop(day)
                tradable = panel.tradable[day]
                delta = _trade(book.qty, book.cash, opening, target * tradable, ~tradable, fees)
                book.trade(delta, opening, fees, daily, forced)
                fills[0, day] = True
            book.funding(panel.settlements[day, 1:].sum(axis=0))
            if day + delay < end:
                pending[day + delay] = targets[day]
        nav[0, day] = book.equity(panel.closes[day])
        if not nav[0, day] > 0:
            raise ArithmeticError("nonpositive closing equity")
    return AccountingResult(nav, episodes, fills)
