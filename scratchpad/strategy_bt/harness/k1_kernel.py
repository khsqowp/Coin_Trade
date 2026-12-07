"""Vectorized, signed and unlevered next-open portfolio accounting."""
from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np

from k1_view import Panel
from rm4_position import MarketAdapter, MarketTerms, PositionTarget, require_supported


@dataclass(frozen=True)
class AccountingResult:
    nav: np.ndarray
    episodes: np.ndarray  # closed count, gross gain, gross loss, forced exit count
    fills: np.ndarray     # scheduled orders processed, by cell and bar


@dataclass(frozen=True)
class _DefaultTerms:
    market: str

    def terms(self, _symbol):
        coin = self.market == "coin_um"
        return MarketTerms(coin, None, "um_settlements" if coin else None, None)


def _funding(qty, settlements):
    return qty * settlements


def _retirement_price(opening, qty, forced, haircut):
    return opening * (1. - forced * haircut * np.sign(qty))


def _fees(notional, fees):
    return np.maximum(notional, 0.) * fees[0] - np.minimum(notional, 0.) * fees[1]


def _trade(qty, cash, price, target, frozen, fees):
    current = qty * price
    equity = cash + current.sum(axis=1)
    locked = np.where(frozen, current, 0.)
    # Frozen short proceeds do not increase the gross allocation budget.
    budget = np.maximum(equity - np.abs(locked).sum(axis=1), 0.)
    remaining = budget
    for _ in range(64):
        delta = locked + target * remaining[:, None] - current
        updated = np.maximum(budget - _fees(delta, fees).sum(axis=1), 0.)
        if np.all(np.abs(updated - remaining) <= 1e-13 * np.maximum(1., np.abs(equity))):
            return (locked + target * updated[:, None] - current) / price
        remaining = updated
    raise ArithmeticError("execution cost fixed point failed")


def _book(qty, pnl, cash, delta, price, fees, episode, forced):
    after = qty + delta
    flips = ((qty * after) < 0.) & (np.abs(after) >= 1e-14)
    closed = (qty != 0.) & ((np.abs(after) < 1e-14) | flips)
    closing = np.where(closed, -qty * price, 0.)
    opening = delta * price - closing
    close_flow = -closing - _fees(closing, fees)
    open_flow = -opening - _fees(opening, fees)
    pnl += close_flow
    cash += (close_flow + open_flow).sum(axis=1)
    episode[0] += closed.sum(axis=1)
    episode[1] += np.where(closed, np.maximum(pnl, 0.), 0.).sum(axis=1)
    episode[2] += np.where(closed, np.maximum(-pnl, 0.), 0.).sum(axis=1)
    episode[3] += (closed & forced).sum(axis=1)
    pnl[closed] = 0.
    pnl += open_flow
    qty[:] = np.where(closed & ~flips, 0., after)


def _fill_bar(decision, delay):
    return decision + delay


@dataclass(frozen=True)
class AccountingKernel:
    """BA3 clock with UM signed settlements and RM4 capability validation.

    Each cell maps decision-close indices to targets. Missing keys keep shares,
    while an empty PositionTarget explicitly seeks cash at the next valid open.
    """

    panel: Panel
    fees: tuple[float, float]
    delay_bars: int = 1
    cost_multiplier: int = 1
    market_adapter: MarketAdapter | None = None

    def run(self, cells: Sequence[Mapping[int, PositionTarget]]) -> AccountingResult:
        if (type(self.delay_bars) is not int or self.delay_bars not in (1, 2)
                or type(self.cost_multiplier) is not int or self.cost_multiplier not in (1, 2)
                or len(self.fees) != 2
                or any(isinstance(f, (bool, np.bool_)) or not np.isfinite(f)
                       or not 0 <= f * self.cost_multiplier < .5 for f in self.fees)):
            raise ValueError("invalid execution scenario")
        if self.panel.market not in ("coin_um", "us_equity"):
            raise NotImplementedError("market has no RM4 execution policy")
        if not cells:
            raise ValueError("at least one cell is required")
        return self._execute(self._orders(cells), len(cells),
                             tuple(f * self.cost_multiplier for f in self.fees))

    def _orders(self, cells):
        panel = self.panel
        adapter = self.market_adapter if self.market_adapter is not None else _DefaultTerms(panel.market)
        if adapter.market != panel.market:
            raise ValueError("adapter market mismatch")
        columns = {s: j for j, s in enumerate(panel.symbols)}
        orders = {}
        for cell, tape in enumerate(cells):
            for decision, target in tape.items():
                if type(decision) is not int or not 0 <= decision < len(panel.dates) - 1:
                    raise ValueError("invalid decision-close index")
                if not isinstance(target, PositionTarget) or target.weights.keys() - columns.keys():
                    raise ValueError("expected a PositionTarget on the panel's symbol axis")
                require_supported(target, adapter)
                fill = _fill_bar(decision, self.delay_bars)
                if fill < len(panel.dates) - 1:
                    row = np.zeros(len(columns))
                    for symbol, weight in target.weights.items():
                        row[columns[symbol]] = weight
                    orders.setdefault(fill, []).append((cell, row))
        return orders

    def _execute(self, orders, cells, fees):
        p = self.panel
        t, n = p.opens.shape
        nav = np.ones((cells, t))
        episodes = np.zeros((4, cells, t))
        fills = np.zeros((cells, t), dtype=bool)
        qty = np.zeros((cells, n))
        pnl = qty.copy()
        cash = np.ones(cells)
        failed = np.zeros(cells, dtype=bool)
        for day, opening in enumerate(p.opens):
            pay = _funding(qty, p.settlements[day, 0])
            cash -= pay.sum(axis=1)
            pnl -= pay
            equity = cash + (qty * opening).sum(axis=1)
            failed |= ~np.isfinite(equity) | (equity <= 0)
            qty[failed] = 0.
            forced = p.retire[day]
            final = day == t - 1
            if forced.any() or final:
                price = _retirement_price(opening, qty, forced, p.haircut)
                _book(qty, pnl, cash, -qty * (forced | final), price, fees,
                      episodes[:, :, day], forced)
                opened = cash + (qty * opening).sum(axis=1)
                failed |= ~np.isfinite(opened) | (opened <= 0)
                qty[failed] = 0.
            if not final:
                if day in orders:
                    indexes, targets = zip(*orders[day])
                    indexes = np.asarray(indexes)
                    live = ~failed[indexes]
                    scheduled = indexes[live]
                    target = np.asarray(targets)[live] * p.tradable[day]
                    delta = np.zeros_like(qty)
                    delta[scheduled] = _trade(qty[scheduled], cash[scheduled], opening,
                                              target, ~p.tradable[day], fees)
                    _book(qty, pnl, cash, delta, opening, fees, episodes[:, :, day], forced)
                    fills[scheduled, day] = True
                pay = _funding(qty, p.settlements[day, 1:].sum(axis=0))
                cash -= pay.sum(axis=1)
                pnl -= pay
            nav[:, day] = cash + (qty * p.closes[day]).sum(axis=1)
            failed |= ~np.isfinite(nav[:, day]) | (nav[:, day] <= 0)
            nav[failed, day] = np.nan
        return AccountingResult(nav, episodes, fills)
