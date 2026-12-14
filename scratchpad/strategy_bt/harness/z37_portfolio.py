"""Causal target construction and matched benchmark tapes."""
from dataclasses import dataclass
from itertools import product

import numpy as np
import pandas as pd

from rm4_position import PositionTarget
from z33_signal_ic import FAMILY as Z33_FAMILY, scores

SIGNALS = (("low_vol", 22), ("reversal", 7), ("momentum", 28), ("volume_change", 14))
PERIODS = (1, 3, 7, 14)
COSTS = (6, 12)


@dataclass(frozen=True)
class Profile:
    name: str
    span: int
    hold: int
    keep: float
    short: bool


PROFILES = (Profile("A", 3, 3, .30, False), Profile("B", 7, 7, .40, True))
FAMILY = tuple(product(SIGNALS, PERIODS, PROFILES, COSTS))


def smooth(values, span):
    smoothed = pd.DataFrame(values).ewm(span=span, adjust=False, ignore_na=True).mean().to_numpy()
    return np.where(np.isfinite(values), smoothed, np.nan)


def score_grid(source):
    raw = {key: value for key, value in zip(Z33_FAMILY, scores(source), strict=True)
           if key in SIGNALS}
    return {(signal, profile.name): smooth(raw[signal], profile.span)
            for signal, profile in product(SIGNALS, PROFILES)}


def ranks(daily, allowed, symbols, sign, fraction):
    valid = np.flatnonzero(allowed & np.isfinite(daily))
    score = sign * daily[valid]
    order = valid[np.lexsort((symbols[valid], -score))]
    return order[:int(len(order) * fraction)]


def target_book(scores, panel, allowed, start, period, profile):
    symbols = np.asarray(panel.symbols)
    membership = np.zeros(len(symbols), dtype=int)
    entered = np.zeros(len(symbols), dtype=int)
    weights = np.zeros(len(symbols))
    orders = {}
    turnover = 0.
    for day in range(start, len(panel.dates) - 2, period):
        eligible = panel.eligible[day] & panel.tradable[day] & allowed
        daily = scores[day]
        count = np.count_nonzero(eligible & np.isfinite(daily))
        enough = count >= 10 and np.ptp(daily[eligible & np.isfinite(daily)]) > 0
        sides = (1, -1) if profile.short else (1,)
        for sign in sides:
            keep = ranks(daily, eligible, symbols, sign, profile.keep)
            exits = ((membership == sign) & (~eligible |
                     ((day - entered >= profile.hold) & ~np.isin(np.arange(len(symbols)), keep))))
            membership[exits] = 0
        if enough:
            for sign in sides:
                proposed = ranks(daily, eligible, symbols, sign, .20)
                new = proposed[membership[proposed] == 0]
                membership[new] = sign
                entered[new] = day
        new_weights = np.zeros_like(weights)
        if all(np.any(membership == sign) for sign in sides):
            for sign in sides:
                leg = membership == sign
                new_weights[leg] = sign / (len(sides) * leg.sum())
        else:
            membership.fill(0)
        orders[day] = PositionTarget({symbol: float(w) for symbol, w in zip(panel.symbols, new_weights)
                                      if w})
        turnover += np.abs(new_weights - weights).sum()
        weights = new_weights
    return orders, float(turnover + np.abs(weights).sum())


def benchmarks(panel, allowed, start):
    btc = {start: PositionTarget({"BTCUSDT": 1.})}
    equal = {}
    for day in range(start, len(panel.dates) - 2, 7):
        members = np.flatnonzero(panel.eligible[day] & panel.tradable[day] & allowed)
        equal[day] = PositionTarget({panel.symbols[j]: 1. / len(members) for j in members})
    return btc, equal


def symbol_groups(symbols, seed=20261207):
    order = np.argsort(symbols)
    halves = np.array_split(np.random.default_rng(seed).permutation(order), 2)
    return {"full": np.ones(len(symbols), dtype=bool),
            **{f"symbol_{i}": np.isin(np.arange(len(symbols)), cols)
               for i, cols in enumerate(halves)}}
