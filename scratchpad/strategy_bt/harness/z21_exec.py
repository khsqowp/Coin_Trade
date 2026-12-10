"""K3 accounting with one target exposure hook before order scheduling."""

import numpy as np

from k1_kernel import AccountingKernel, AccountingResult, _retirement_price, _trade
from k1_view import Panel
from k2_executor import required_bars, to_weights
from k3_exec import Book, Views, _fields, unlevered
from z21_cashweight import CashWeight


def execute(tree, panel: Panel, views: Views, fees, *, delay=1, cost=1, start=0, stop=None, exposure=None):
    """Run one long-only tree with episode entry prices from actual opening fills.

    A stop is determined at a completed close and executed at a scheduled open.
    Positions held through partial rebalances retain their initial episode entry.
    """
    if views.panel is not panel:
        raise ValueError("views and execution panel must share an axis")
    kernel = AccountingKernel(panel, fees, delay, cost)
    if (panel.market not in ("coin_um", "us_equity") or type(delay) is not int or delay not in (1, 2)
            or type(cost) is not int or cost not in (1, 2) or len(fees) != 2
            or any(isinstance(f, (bool, np.bool_)) or not 0 <= f * cost < .5 for f in fees)):
        raise ValueError("invalid execution scenario")
    fees = tuple(f * cost for f in fees)
    end = len(panel.dates) - 1 if stop is None else stop
    warmup = required_bars(tree)
    if not 0 <= start < end < len(panel.dates) or views.max_bars < warmup:
        raise ValueError("invalid execution window or view depth")
    fields = tuple(sorted(_fields(tree)))
    book = Book.flat(len(panel.symbols))
    nav = np.ones((1, len(panel.dates)))
    episodes = np.zeros((4, 1, len(panel.dates)))
    fills = np.zeros(nav.shape, dtype=bool)
    pending, tape = {}, {}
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
            book.age += book.qty[0] > 0
            if day + 1 >= warmup and day + delay < end:
                target = to_weights(tree, views.at(day, fields), book.position())
                if exposure is not None:
                    target = CashWeight.apply(target, exposure[day])
                if target.hedge_symbols or any(weight < 0 for weight in target.weights.values()):
                    raise ValueError("K3 supports long allocations and residual cash only")
                orders = kernel._orders([{day: unlevered(target)}])
                weights = orders[day + delay][0][1]
                weights *= panel.eligible[day]
                pending[day + delay] = weights
                tape[day] = weights
        nav[0, day] = book.equity(panel.closes[day])
        if not nav[0, day] > 0:
            raise ArithmeticError("nonpositive closing equity")
    return AccountingResult(nav, episodes, fills), tape
