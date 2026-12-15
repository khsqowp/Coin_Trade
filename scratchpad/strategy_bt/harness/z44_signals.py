"""Close-time signals for the fixed Z44 family."""
from itertools import combinations, product
from math import ceil

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import coint


def family():
    return (*(("event", cutoff, basket, hold)
              for cutoff, basket, hold in product((8, 12), ("all", "beta", "lowvol"), range(1, 11))),
            *(("pair", window, minimum)
              for window, minimum in product((60, 90), (.70, .85))))


def crash_days(spot, dates, start, cutoff, hold=10):
    previous = start - 11
    weeks = set()
    for day in range(max(start, 1), len(spot) - hold - 1):
        year, week, _ = dates[day].isocalendar()
        key = year, week
        if (spot[day] * 100 <= spot[day - 1] * (100 - cutoff)
                and key not in weeks and day - previous >= 11):
            weeks.add(key)
            previous = day
            yield day


def baskets(panel, basket):
    if basket == "all":
        return np.zeros(panel.opens[:, :-1].shape)
    closes = pd.DataFrame(np.where(panel.tradable, panel.closes, np.nan))
    returns = np.log(closes).diff().shift(1)
    assets, spot = returns.iloc[:, :-1], returns.iloc[:, -1]
    if basket == "beta":
        return (-assets.rolling(30).cov(spot).div(spot.rolling(30).var(), axis=0)).to_numpy()
    return assets.rolling(30).std().to_numpy()


def event_orders(market, allowed, cell):
    _, cutoff, basket, hold = cell
    p = market.panel
    scores = baskets(p, basket)
    orders, spans = {}, []
    for day in crash_days(p.closes[:, -1], p.dates, market.start, cutoff, hold):
        eligible = allowed & p.eligible[day, :-1] & p.tradable[day, :-1]
        indices = np.flatnonzero(eligible & np.isfinite(scores[day]))
        weights = np.zeros(len(p.symbols))
        if len(indices) >= 3:
            ranked = sorted(indices, key=lambda i: (scores[day, i], p.symbols[i]))
            keep = ranked if basket == "all" else ranked[:ceil(len(ranked) / 3)]
            weights[keep] = 1 / len(keep)
        leave = day + 1 + hold
        orders[day + 1] = weights
        orders[leave] = np.zeros_like(weights)
        spans.append((day, leave, bool(weights.any())))
    return orders, spans


def choose_pairs(history, eligible, symbols, minimum):
    indices = sorted(np.flatnonzero(eligible & np.isfinite(history).all(axis=0)),
                     key=lambda i: symbols[i])
    if len(indices) < 2:
        return []
    with np.errstate(invalid="ignore", divide="ignore"):
        corr = np.corrcoef(np.diff(history[:, indices], axis=0), rowvar=False)
    ranked = sorted((-corr[a, b], indices[a], indices[b])
                    for a, b in combinations(range(len(indices)), 2) if corr[a, b] >= minimum)
    selected, used = [], set()
    for _, a, b in ranked[:12]:
        if a in used or b in used:
            continue
        y, x = history[:, a], history[:, b]
        slope, intercept = np.linalg.lstsq(np.column_stack((x, np.ones(len(x)))), y, rcond=None)[0]
        residual = y - intercept - slope * x
        sigma = residual.std(ddof=1)
        if (slope <= 0 or sigma <= 1e-8
                or not coint(y, x, trend="c", maxlag=1, autolag=None)[1] <= .05):
            continue
        selected.append((a, b, slope, intercept, sigma))
        used.update((a, b))
        if len(selected) == 3:
            break
    return selected


def next_position(z, state, day):
    sign, entered = state
    if sign:
        return (0, day) if -sign * z <= .5 or day - entered >= 10 else state
    return (-int(np.sign(z)), day) if abs(z) >= 2 else (0, day)


def pair_orders(market, allowed, cell, delay):
    _, window, minimum = cell
    p = market.panel
    close = np.log(np.where(p.tradable[:, :-1], p.closes[:, :-1], np.nan))
    pairs, positions, orders = [], {}, {}
    for day in range(market.start, len(p.dates) - delay - 1):
        eligible = allowed & p.eligible[day, :-1] & p.tradable[day, :-1]
        fill = day + delay
        weights = np.zeros(len(p.symbols))
        if (day - market.start) % 30 == 0:
            history = close[day - window:day]
            pairs = choose_pairs(history, eligible, p.symbols[:-1], minimum) if day >= window else []
            positions = {}
        for a, b, slope, intercept, sigma in pairs:
            if (day - market.start) % 30 == 0:
                continue
            z = (close[day, a] - intercept - slope * close[day, b]) / sigma
            state = positions.get((a, b), (0, day))
            proposed = next_position(z, state, day) if eligible[a] and eligible[b] else (0, day)
            sign, entered = proposed
            if sign and p.tradable[fill, a] and p.tradable[fill, b]:
                weights[a], weights[b] = sign / 6, -sign / 6
            else:
                sign = 0
            positions[a, b] = sign, entered
        orders[fill] = weights
    return orders
