"""Matched next-open portfolios and benchmark-relative diagnostics."""
from itertools import product

import numpy as np

from k1_kernel import AccountingKernel
from k1_view import Panel
from rm4_position import PositionTarget
from z29_stats import hac_p
from z37_portfolio import ranks
from z43_model import GRID, HORIZONS

FAMILY = tuple(product(GRID, HORIZONS, ("long", "spread"), (6, 12)))
REFERENCES = ("btc", "btc_cash", "equal")


def window(panel, start, end):
    """Use observed closes through end-1, then liquidate at that last close."""
    segment = slice(start, end)
    mark = panel.closes[end - 1:end]
    mask = np.zeros((1, len(panel.symbols)), dtype=bool)
    return Panel(panel.market, panel.dates[start:end+1], panel.symbols,
                 np.concatenate((panel.opens[segment], mark)),
                 np.concatenate((panel.closes[segment], mark)),
                 np.concatenate((panel.settlements[segment], np.zeros_like(panel.settlements[:1]))),
                 *(np.concatenate((getattr(panel, name)[segment], mask))
                   for name in ("tradable", "eligible", "retire")), panel.haircut)


def targets(panel, scores, allowed, start, end, horizon, rule):
    symbols = np.array(panel.symbols)
    tape = {}
    for day in range(start, end - 1, horizon):
        valid = panel.eligible[day] & panel.tradable[day] & allowed & np.isfinite(scores[day])
        indices = np.flatnonzero(valid)
        weights = {}
        if len(indices) >= 10 and np.ptp(scores[day, indices]) > 0:
            top = ranks(scores[day], valid, symbols, 1, .2)
            if rule == "spread":
                # Exclude the long side even under tied percentile scores.
                valid[top] = False
                bottom = ranks(scores[day], valid, symbols, -1, 1.)[:len(top)]
                weights.update({symbols[j]: -.5 / len(bottom) for j in bottom})
            weights.update({symbols[j]: (1. if rule == "long" else .5) / len(top) for j in top})
        tape[day-start] = PositionTarget(weights)
    return tape


def benchmark(panel, allowed, start, end, name):
    if name == "btc":
        return {0: PositionTarget({panel.symbols[0]: 1.})}
    if name == "btc_cash":
        return {day: PositionTarget({panel.symbols[0]: .5}) for day in range(0, end-start-1, 7)}
    tape = {}
    for day in range(start, end-1, 7):
        eligible = np.flatnonzero(panel.eligible[day] & panel.tradable[day] & allowed)
        tape[day-start] = PositionTarget({panel.symbols[j]: 1. / len(eligible) for j in eligible})
    return tape


def account(panel, tape, cost, delay=1):
    result = AccountingKernel(panel, (cost / 10000,) * 2, delay_bars=delay).run([tape])
    nav = result.nav[0]
    if not np.isfinite(nav).all() or np.any(nav <= 0.):
        raise ArithmeticError("non-positive or invalid NAV")
    return np.diff(np.log(nav)), float(np.min(nav / np.maximum.accumulate(nav) - 1)), {
        "closed": int(result.episodes[0].sum()), "forced_exits": int(result.episodes[3].sum()),
        "fill_days": int(result.fills.sum())}


def metrics(logs, refs, years, drawdown, extras):
    def segment(index):
        return {"net": float(np.expm1(logs[index].sum())),
                "excess": {name: float(np.expm1((logs - ref)[index].sum()))
                           for name, ref in refs.items()}}

    indexes = np.arange(len(logs))
    annual = {str(y): logs[years == y].sum() for y in sorted(set(years))}
    total = sum(max(0., value) for value in annual.values())
    return dict(full=segment(indexes), halves=[segment(i) for i in np.array_split(indexes, 2)],
                annual={str(y): segment(years == y) for y in sorted(set(years))},
                without_2021=segment(years != 2021), mdd=drawdown, **extras,
                positive_log_year_share={y: float(max(0., value) / total)
                                         for y, value in annual.items()} if total > 0 else {},
                p=max(hac_p(series) for series in (logs, *(logs - ref for ref in refs.values()))))
