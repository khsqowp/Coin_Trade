"""Closed-loop K2 decisions on K1's daily accounting clock."""
from dataclasses import dataclass
from math import fsum, nextafter, ulp
from types import MappingProxyType

import numpy as np

from k1_kernel import AccountingKernel, AccountingResult, _book, _funding, _retirement_price, _trade
from k1_view import CausalView, Panel, immutable
from k2_common import PositionState
from k2_executor import required_bars, to_weights
from rm4_position import PositionTarget


def _fields(tree):
    return set(tree.module.requires_fields).union(*(_fields(child) for _, child in tree.children))


class Views:
    """Cache bounded, immutable completed fields across cells and execution scenarios."""

    def __init__(self, panel, fields=(), max_bars=110):
        self.panel = panel
        source = dict(fields)
        signal_close = source.pop("signal_close", panel.closes)
        if any(np.shape(array) != panel.opens.shape for array in source.values()):
            raise ValueError("signal field axes must match the panel")
        self.values = {"close": immutable(signal_close), **{k: immutable(v) for k, v in source.items()}}
        self.max_bars = max_bars
        self.cache = {}

    def at(self, day, fields):
        key = day, fields
        if key not in self.cache:
            start = max(0, day + 1 - self.max_bars)
            rows = {name: self.values[name][start:day + 1] for name in fields}
            # Eligibility is observed at the decision close. Do not rank unavailable names.
            unavailable = ~self.panel.eligible[day]
            if unavailable.any():
                rows = {name: immutable(np.where(unavailable, np.nan, values))
                        for name, values in rows.items()}
            self.cache[key] = CausalView(self.panel.symbols, tuple(self.panel.dates[start:day + 1]),
                                         MappingProxyType(rows))
        return self.cache[key]


@dataclass
class Book:
    qty: np.ndarray
    pnl: np.ndarray
    cash: np.ndarray
    entry: np.ndarray
    age: np.ndarray

    @classmethod
    def flat(cls, width):
        qty = np.zeros((1, width))
        return cls(qty, qty.copy(), np.ones(1), np.full(width, np.nan), np.zeros(width, int))

    def funding(self, settlements):
        pay = _funding(self.qty, settlements)
        self.cash -= pay.sum(axis=1)
        self.pnl -= pay

    def trade(self, delta, price, fees, episodes, forced):
        held = self.qty[0] > 0
        _book(self.qty, self.pnl, self.cash, delta, price, fees, episodes, forced)
        after = self.qty[0] > 0
        self.entry = np.where(after, np.where(held, self.entry, np.ravel(price)), np.nan)
        self.age = np.where(after & held, self.age, 0)

    def position(self):
        return PositionState(self.qty[0] > 0, self.entry.copy(), self.age.copy())

    def equity(self, price):
        return float((self.cash + (self.qty * price).sum(axis=1))[0])


def unlevered(target):
    """Correct rounding at the unit gross cap while preserving RM4's leverage guard."""
    if 1.0 < target.gross <= 1.0 + 8 * ulp(1.0):
        weights = dict(target.weights)
        largest = max(weights, key=weights.get)
        other = fsum(value for symbol, value in weights.items() if symbol != largest)
        weights[largest] = nextafter(1.0 - other, 0.0)
        return PositionTarget(weights, target.hedge_symbols)
    return target


def execute(tree, panel: Panel, views: Views, fees, *, delay=1, cost=1, start=0, stop=None):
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
