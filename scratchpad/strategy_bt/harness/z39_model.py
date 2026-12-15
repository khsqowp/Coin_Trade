"""Fixed carry targets and signed K3 bookkeeping for Z39."""
from itertools import product
from math import ceil

import numpy as np
import pandas as pd

from k1_kernel import _retirement_price, _trade
from k3_exec import Book
from z29_exec import check_margin


def family():
    return tuple((model, lookback, hold, (10, 20, 30)[(i + j + m) % 3], cost)
                 for (m, model), (i, lookback), (j, hold), cost in product(
                     enumerate("ABC"), enumerate((1, 2, 3, 7)), enumerate((1, 3, 7)), (6, 12)))


def score(funding, model, lookback):
    rolling = pd.DataFrame(funding).rolling(lookback)
    average = rolling.mean()
    if model == "C":
        baseline = pd.DataFrame(funding).rolling(max(2, lookback))
        deviation = baseline.std(ddof=0).shift(lookback)
        average = (average - baseline.mean().shift(lookback)) / deviation.where(deviation > 0)
    return average.to_numpy()


def allocation(scores, eligible, symbols, model, percent):
    weights = np.zeros(len(symbols) + 1)
    available = np.flatnonzero(eligible & np.isfinite(scores))
    ranks = sorted(available, key=lambda i: (scores[i], symbols[i]))
    count = ceil(len(ranks) * percent / 100)
    if count == 0:
        return weights
    upper = ranks[-count:]
    lower = ranks[:min(count, len(ranks) - count)]
    if model in ("A", "C"):
        upper = [i for i in upper if scores[i] > 0]
    if model == "A":
        lower = [len(symbols)]
    if model == "C":
        lower = [i for i in lower if scores[i] < 0]
        upper, lower = lower, upper
    if upper and lower:
        weights[upper] = -.5 / len(upper)
        weights[lower] = .5 / len(lower)
    return weights


def groups(symbols):
    ordered = sorted(symbols)
    return {"full": np.ones(len(symbols), dtype=bool),
            "symbol_0": np.isin(symbols, ordered[::2]),
            "symbol_1": np.isin(symbols, ordered[1::2])}


def schedule(panel, funding, start, allowed, cell):
    final = len(funding) - 1
    if cell is None:
        eligible = panel.eligible[:, :-1] & allowed
        return {day + 1: np.r_[eligible[day] / max(1, eligible[day].sum()), 0.]
                for day in range(start, final)}
    model, lookback, hold, percent, _ = cell
    values = score(funding, model, lookback)
    symbols = panel.symbols[:-1]
    return {day + 1: allocation(values[day], panel.eligible[day, :-1] & allowed,
                                symbols, model, percent)
            for day in range(start, final, hold)}


def matched(target, tradable, neutral):
    weights = target * tradable
    if neutral:
        long, short = weights > 0, weights < 0
        if not long.any() or not short.any():
            return np.zeros_like(weights)
        weights[long] *= .5 / weights[long].sum()
        weights[short] *= -.5 / weights[short].sum()
    return weights


def execute(panel, high, low, orders, start, bps, neutral):
    """Run next-open orders, then liquidate at the final completed close."""
    book = Book.flat(len(panel.symbols))
    episodes = np.zeros((4, 1))
    nav = [1.]
    funding = 0.
    fees = (bps / 10_000,) * 2
    last = len(panel.dates) - 1
    for day in range(start + 1, last + 1):
        opening, closing = panel.opens[day], panel.closes[day]
        forced = panel.retire[day]
        funding += settle(book, panel.settlements[day, 0])
        check_margin(book, opening)
        if forced.any():
            price = _retirement_price(opening, book.qty, forced, panel.haircut)
            book.trade(-book.qty * forced, price, fees, episodes, forced)
        if day in orders:
            tradable = panel.tradable[day]
            target = matched(orders[day], tradable, neutral)
            delta = _trade(book.qty, book.cash, opening, target, ~tradable, fees)
            book.trade(delta, opening, fees, episodes, forced)
        adverse = np.where(book.qty[0] < 0, high[day], low[day])
        check_margin(book, adverse)
        funding += settle(book, panel.settlements[day, 1:].sum(axis=0))
        check_margin(book, adverse)
        if day == last:
            book.trade(-book.qty, closing, fees, episodes, forced)
        equity = book.equity(closing)
        if not np.isfinite(equity) or equity <= 0:
            raise ArithmeticError("nonpositive closing equity")
        nav.append(equity)
    return np.diff(np.log(nav)), float(funding), int(episodes[0, 0])


def settle(book, cashflow):
    before = book.cash[0]
    book.funding(cashflow)
    return float(book.cash[0] - before)
