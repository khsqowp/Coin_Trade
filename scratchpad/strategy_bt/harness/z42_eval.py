"""Z42 execution, matched statistics and fixed evidence gates."""
import numpy as np
from scipy.special import ndtr

from k1_kernel import AccountingKernel
from k1_view import Panel
from rm4_position import PositionTarget
from z42_signals import RULES, month_starts, target_tape

BENCHMARKS = ("SPY", "balanced", "equal")
ARMS = {"base": (1, 1, "full"), "cost2": (2, 1, "full"),
        "delay2": (1, 2, "full"), "A": (1, 1, "A"), "B": (1, 1, "B")}
PERIODS = ("early", "late", "full")


def coordinates():
    refs = [(rule, "base") for rule in BENCHMARKS]
    return refs + [(rule, arm) for rule in RULES for arm in ARMS
                   if (rule, arm) not in refs]


def windows(dates):
    decisions = month_starts(dates)
    start = int(decisions[13])
    midpoint = (start + len(dates)) // 2
    split = int(decisions[np.searchsorted(decisions, midpoint)])
    return {"early": (start, split), "late": (split, len(dates)),
            "full": (start, len(dates))}


class Execution:
    def __init__(self, opening, close, start, stop):
        if not opening.index.equals(close.index) or not opening.columns.equals(close.columns):
            raise ValueError("mismatched ETF axes")
        self.close = close.iloc[:stop]
        self.start = start
        part = self.close.iloc[start:]
        self.dates = part.index[1:]
        mask = np.ones(part.shape, dtype=bool)
        self.panel = Panel("us_equity", part.index, tuple(part.columns),
                           opening.iloc[start:stop].to_numpy(), part.to_numpy(),
                           np.zeros((len(part), 3, part.shape[1])), mask, mask,
                           np.zeros_like(mask))
        days = month_starts(self.close.index)
        self.decisions = days[(days >= start) & (days < stop - 1)]

    def returns(self, rule, arm):
        cost, lag, cohort = ARMS[arm]
        tape = target_tape(self.close, self.decisions, rule, cohort)
        targets = {day - self.start: PositionTarget(weights) for day, weights in tape.items()}
        nav = AccountingKernel(self.panel, (.0005, .0005), lag, cost).run([targets]).nav[0]
        if not np.isfinite(nav).all() or np.any(nav <= 0.):
            raise ArithmeticError("invalid NAV from accounting")
        return nav[1:] / nav[:-1] - 1.


def stats(returns):
    log = np.log1p(returns)
    nav = np.exp(np.r_[0., np.cumsum(log)])
    return {"cagr": float(np.expm1(log.mean() * 252)),
            "net": float(nav[-1] - 1.),
            "mdd": float(np.min(nav / np.maximum.accumulate(nav) - 1.))}


def hac_p(diff):
    centered = diff - diff.mean()
    size = len(diff)
    variance = centered @ centered / size
    for lag in range(1, min(size, 21)):
        variance += 2. * (1. - lag / 21.) * (centered[lag:] @ centered[:-lag]) / size
    return float(ndtr(-diff.mean() * np.sqrt(size / variance))) if variance > 0. else 1.


def paired(returns, refs, dates):
    row = stats(returns)
    comparisons = {}
    for name, ref in refs.items():
        ref_stats = stats(ref)
        diff = np.log1p(returns) - np.log1p(ref)
        yearly = {int(y): float(diff[dates.year == y].sum()) for y in sorted(set(dates.year))}
        peak = max(yearly, key=yearly.get)
        positive = sum(max(value, 0.) for value in yearly.values())
        comparisons[name] = dict(
            excess_cagr=row["cagr"] - ref_stats["cagr"],
            mdd_gain=row["mdd"] - ref_stats["mdd"], p=hac_p(diff), annual=yearly,
            peak=peak, peak_share=yearly[peak] / positive if positive else None,
            without_peak=float(diff[dates.year != peak].sum()))
    return dict(**row, comparisons=comparisons)


def holm(pvalues):
    ordered = sorted(pvalues, key=pvalues.get)
    adjusted = {}
    floor = 0.
    for rank, name in enumerate(ordered):
        floor = max(floor, min(1., pvalues[name] * (len(ordered) - rank)))
        adjusted[name] = floor
    return adjusted


def selection(results):
    raw = {rule: max(row["p"] for row in results[rule, "base"]["comparisons"].values())
           for rule in RULES}
    adjusted = holm(raw)
    outcomes = {}
    for rule in RULES:
        base = results[rule, "base"]["comparisons"].values()
        excess = all(row["excess_cagr"] > 0. for arm in ARMS
                     for row in results[rule, arm]["comparisons"].values())
        drawdown = all(row["mdd_gain"] > 0. for row in base)
        concentration = all(row["without_peak"] > 0. for row in base)
        outcomes[rule] = dict(raw=raw[rule], holm=adjusted[rule], excess=excess,
                              drawdown=drawdown, concentration=concentration,
                              passed=excess and drawdown and concentration and adjusted[rule] <= .05)
    return outcomes
