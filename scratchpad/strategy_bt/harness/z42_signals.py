"""Fixed monthly tactical allocation rules for the US ETF panel."""
from math import fsum, sqrt

import numpy as np

RULES = ("gem", "absolute", "sma", "vol", "inverse", "balanced", "top2", "top3")
COHORTS = {
    "A": ("DIA", "EFA", "GLD", "IEF", "IWM"),
    "B": ("EEM", "LQD", "MDY", "QQQ", "SPY", "TLT"),
}
ANCHORS = {"full": ("SPY", "EFA", "IEF"), "A": ("DIA", "EFA", "IEF"),
           "B": ("SPY", "EEM", "TLT")}


def month_starts(dates):
    months = dates.to_period("M")
    return np.flatnonzero(months[1:] != months[:-1]) + 1


def allocation(history, month_ends, rule, cohort, symbols):
    """Return an unlevered target from a decision-close prefix."""
    roster = symbols if cohort == "full" else COHORTS[cohort]
    domestic, foreign, bond = ANCHORS[cohort]
    if rule == "SPY":
        return {"SPY": 1.}
    if rule == "balanced":
        return {domestic: .6, bond: .4}
    if rule == "equal":
        return dict.fromkeys(roster, 1. / len(roster))

    prices = history.loc[:, list(roster)]
    if rule in ("vol", "inverse"):
        window = prices.to_numpy()[-64:]
        returns = window[1:] / window[:-1] - 1.
        if rule == "vol":
            annual = float(np.std(returns.mean(axis=1), ddof=1) * sqrt(252.))
            return dict.fromkeys(roster, min(1., .10 / annual if annual else 1.) / len(roster))
        vols = returns.std(axis=0, ddof=1)
        if np.any(vols <= 0):
            raise ValueError("inverse volatility undefined for a flat sleeve")
        weights = 1. / vols
        normalized = (weights / weights.sum()).tolist()
        # Remove only floating-point overshoot before the strict cash-only check.
        if fsum(normalized) > 1.:
            normalized[int(np.argmax(weights))] -= fsum(normalized) - 1.
        return dict(zip(roster, normalized))

    monthly = prices.iloc[month_ends[-13:]]
    end = monthly.iloc[-1]
    if rule == "sma":
        return dict.fromkeys(end.index[end > monthly.iloc[-10:].mean()], 1. / len(roster))
    momentum = end / monthly.iloc[0] - 1.
    if rule == "absolute":
        return dict.fromkeys(momentum.index[momentum > 0.], 1. / len(roster))
    if rule == "gem":
        leader = min((domestic, foreign), key=lambda symbol: (-momentum[symbol], symbol))
        return {leader if momentum[domestic] > 0. else bond: 1.}
    if rule in ("top2", "top3"):
        count = int(rule[-1])
        leaders = sorted(roster, key=lambda symbol: (-momentum[symbol], symbol))[:count]
        return dict.fromkeys(leaders, 1. / count)
    raise ValueError(f"unknown rule {rule}")


def target_tape(close, decisions, rule, cohort="full"):
    starts = month_starts(close.index)
    tape = {}
    for day in decisions:
        completed_ends = starts[starts <= day] - 1
        if len(completed_ends) < 14:
            raise ValueError("insufficient full-month history")
        tape[int(day)] = allocation(close.iloc[:day + 1], completed_ends, rule,
                                    cohort, tuple(close.columns))
        if rule == "SPY":
            break
    return tape
