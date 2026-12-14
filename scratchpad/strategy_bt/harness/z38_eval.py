"""Market adapters, paired excess returns and local confirmation rules."""
from dataclasses import dataclass
from itertools import product

import numpy as np
import pandas as pd
from scipy.special import ndtr

import KR1b_engine
import KR1b_panel
from ba3_engine import Panel, fixed_weights
from z38_data import DataUnavailable, us_atr
from z38_signals import apply_atr, scores, weights

ARMS = {"base": (1, 1), "cost2": (2, 1), "delay2": (1, 2)}
BENCHMARKS = ("SPY", "SPY_IEF_60_40", "ETF_EW")


def hac_p(values):
    centered = values - values.mean()
    n = len(centered)
    var = centered @ centered / n
    for lag in range(1, min(n, 21)):
        var += 2 * (1 - lag / 21) * (centered[lag:] @ centered[:-lag]) / n
    return float(ndtr(-values.mean() * np.sqrt(n / var))) if var > 0 else 1.


def holm(tests):
    high = 0.
    adjusted = {}
    for offset, (name, p) in enumerate(sorted(tests.items(), key=lambda item: item[1])):
        high = max(high, min(1., p * (len(tests) - offset)))
        adjusted[name] = high
    return adjusted


def paired(returns, refs, dates):
    log = np.log1p(returns)
    years = dates.year
    midpoint = len(log) // 2
    metrics = {}
    for name, ref in refs.items():
        reference = np.log1p(ref)
        diff = log - reference
        yearly = {int(y): float(diff[years == y].sum()) for y in np.unique(years)}
        strongest = max(yearly, key=yearly.get)
        metrics[name] = dict(
            excess_cagr=float(np.exp(log.mean() * 252) - np.exp(reference.mean() * 252)),
            p=hac_p(diff), first=float(diff[:midpoint].sum()), second=float(diff[midpoint:].sum()),
            year2018=yearly[2018], annual_log_excess=yearly, largest_year=strongest,
            without_largest=float(diff[years != strongest].sum()))
    return metrics


def criterion(scores, adjusted):
    if set(scores) != set(ARMS) or adjusted > .05:
        return False
    return all(m["excess_cagr"] > 0 for arm in scores.values() for m in arm.values()) and all(
        m[key] > 0 for m in scores["base"].values()
        for key in ("first", "second", "year2018", "without_largest"))


@dataclass
class US:
    source: object

    def __post_init__(self):
        src = self.source
        self.dates = src.dates
        self.start = 253
        shape = src.adj_closes.shape
        self.valid = np.ones(shape, bool)
        self.panel = Panel("us_etf", src.dates, src.symbols, src.adj_opens.to_numpy(),
                           src.adj_closes.to_numpy(), np.zeros((shape[0], 3, shape[1])),
                           self.valid, self.valid, np.zeros(shape, bool),
                           np.ones(shape[1], bool)).validate()

    def run(self, tape, cost, lag):
        nav, _ = fixed_weights(self.panel, tape[None, :, :], .0005 * cost, lag)
        path = nav[0]
        return path[self.start:] / path[self.start - 1:-1] - 1

    def benchmark(self, name):
        symbols = self.source.symbols
        plan = dict(SPY={"SPY": 1.}, SPY_IEF_60_40={"SPY": .6, "IEF": .4},
                    ETF_EW=dict.fromkeys(symbols, 1. / len(symbols)))
        tape = np.full(self.valid.shape, np.nan)
        dates = self.dates.to_period("M")
        days = [self.start - 1] if name == "SPY" else [
            i for i in range(self.start - 1, len(dates) - 2)
            if i == self.start - 1 or dates[i] != dates[i + 1]]
        tape[days] = [plan[name].get(s, 0.) for s in symbols]
        return self.run(tape, 1, 1)

    def strategy(self, candidate, arm):
        price = self.source.adj_closes
        cost, lag = ARMS[arm]
        tape = weights(price, self.valid, price["SPY"], candidate, self.start, lag)
        if candidate.name == "atr":
            atr = us_atr(self.source)
            tape = apply_atr(tape, scores(price, self.valid, candidate).to_numpy(), self.panel.opens,
                             self.panel.closes, atr, candidate.top, lag)
        return self.run(tape, cost, lag)


@dataclass
class Korea:
    source: object

    def __post_init__(self):
        self.dates = self.source.dates
        self.start = self.dates.searchsorted(pd.Timestamp("2010-01-04"))
        self.market = KR1b_panel.marks(self.source, "limit")

    def benchmark(self, name):
        if name != "KOSPI":
            raise ValueError("unknown Korean benchmark")
        close = self.source.kospi.to_numpy()
        ret = close[self.start:] / close[self.start - 1:-1] - 1
        if not np.isfinite(ret).all() or (ret <= -1).any():
            raise DataUnavailable("incomplete index closes")
        return ret

    def strategy(self, candidate, arm):
        if candidate.name == "atr" or candidate.overlay:
            raise DataUnavailable("KR1b does not supply adjusted highs/lows or cash weights")
        # KR1b's price-limit event neutralization prevents fabricated corporate-action gains.
        over, intra, _, allowed, events = self.market
        multipliers = np.where(self.source.valid & ~events, over * intra, np.nan)
        # Hold the prior level across missing marks, while disallowing absent observations.
        clean = np.log(multipliers).astype("d")
        np.cumsum(np.nan_to_num(clean, copy=False), axis=0, out=clean)
        price = pd.DataFrame(np.exp(clean), columns=self.source.codes)
        cost, lag = ARMS[arm]
        tape = weights(price, allowed, self.source.kospi, candidate, self.start, lag)
        turns = np.flatnonzero(np.isfinite(tape).all(axis=1))
        book = [np.flatnonzero(tape[day] > 0) for day in turns]
        ret, _ = KR1b_engine.simulate(self.source, self.market, self.start, len(self.dates),
                                     turns + lag, book, [0], cost=cost)
        return ret[:, 0]


def plan(roster):
    return [(market, candidate.name, arm) for market, candidate, arm in
            product(("US", "KR"), roster, ARMS)] + [("US", name, "benchmark") for name in BENCHMARKS]
