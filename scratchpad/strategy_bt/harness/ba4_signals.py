"""Trailing daily features and portfolio weights for BA4."""
from __future__ import annotations

from functools import cached_property

import numpy as np
import pandas as pd

EQUITIES = ("DIA", "EEM", "EFA", "IWM", "MDY", "QQQ", "SPY")
BONDS = ("IEF", "TLT", "LQD")


def positive(values):
    return np.where(np.isfinite(values) & (values > 0), values, np.nan)


def rolling(values, window, method):
    return getattr(pd.DataFrame(values).rolling(window), method)().to_numpy()


def lag(values, periods=1):
    return pd.DataFrame(values).shift(periods).to_numpy()


def change(values, periods=1):
    return values - lag(values, periods)


def ratio(numerator, denominator):
    with np.errstate(divide="ignore", invalid="ignore"):
        value = numerator / denominator
    return np.where(np.isfinite(value), value, np.nan)


def zscore(values, window):
    return ratio(values - rolling(values, window, "mean"), rolling(values, window, "std"))


def correlation(left, right, window):
    left = np.asarray(left)
    right = np.broadcast_to(right, left.shape)
    return pd.DataFrame(left).rolling(window).corr(pd.DataFrame(right)).to_numpy()


def basket(values, mask):
    valid = np.isfinite(values) & mask
    return ratio(np.where(valid, values, 0).sum(axis=1, keepdims=True),
                 valid.sum(axis=1, keepdims=True))


class Features:
    def __init__(self, panel, coin):
        self.panel = panel
        self.coin = coin
        self.n = panel.n_complete
        source = panel.closes[:self.n] if coin else panel.adj_closes.to_numpy()
        self.tradable = panel.tradable[:self.n] if coin else None
        self.close = positive(self.signal_input(source))
        self.eligible = np.isfinite(self.close)
        if panel.eligible is not None:
            self.eligible &= panel.eligible
        self.equity = np.isin(panel.symbols, EQUITIES)
        self.bond = np.isin(panel.symbols, BONDS)

    def signal_input(self, values):
        return np.where(self.tradable, values, np.nan) if self.coin else values

    @cached_property
    def log_close(self):
        return np.log(self.close)

    @cached_property
    def returns(self):
        return change(self.log_close)

    @cached_property
    def basis(self):
        return ratio(self.close, positive(self.signal_input(self.panel.spot_closes))) - 1

    @cached_property
    def qvol(self):
        return np.log(positive(self.signal_input(self.panel.qvol_eff)))

    @cached_property
    def market(self):
        # Relative factors use the currently eligible basket, including in symbol halves.
        return basket(self.returns, self.eligible)

    @cached_property
    def equity_market(self):
        return basket(self.returns, self.eligible & self.equity)

    @cached_property
    def bond_market(self):
        # IEF is a shared cash proxy in BA2; TLT/LQD enter only when allocated to the half.
        return basket(self.returns, (self.eligible & self.bond) | self.cash_mask)

    @cached_property
    def cash_mask(self):
        return self.eligible & np.equal(self.panel.symbols, "IEF")

    def momentum(self, window):
        return change(self.log_close, window)

    def vol(self, window):
        return rolling(self.returns, window, "std")

    def beta(self, window):
        return correlation(self.returns, self.market, window) * ratio(
            self.vol(window), rolling(self.market, window, "std"))

    def market_corr(self, window):
        return correlation(self.returns, self.market, window)

    def relative_momentum(self, window):
        return self.momentum(window) - rolling(self.market, window, "sum")

    def efficiency(self, window):
        return ratio(self.momentum(window), rolling(np.abs(self.returns), window, "sum"))

    def breakout(self, window):
        return self.log_close - lag(rolling(self.log_close, window, "max"))

    def gap(self):
        return np.log(positive(self.signal_input(self.panel.opens[:self.n]))) - lag(self.log_close)

    def intraday(self):
        return self.log_close - np.log(positive(self.signal_input(self.panel.opens[:self.n])))

    def weekday(self, window):
        score = np.full_like(self.close, np.nan)
        weekday = self.panel.dates[:self.n].day_of_week.to_numpy()
        for day in range(7):
            rows = np.flatnonzero(weekday == day)
            score[rows] = lag(rolling(self.returns[rows], window, "mean"))
        return score

    def equity_bond_corr(self, window):
        return correlation(self.equity_market, self.bond_market, window)


def ranked_weights(feature, days, params, score, *, long_only, scale=None):
    scores = score(feature, params["lb"])[days]
    eligible = feature.eligible[days] & np.isfinite(scores)
    weights = np.zeros_like(scores, dtype=np.float64)
    budget = np.ones(len(days)) if scale is None else scale(feature, params)[days, 0]
    k = params["k"]
    for row, (values, valid) in enumerate(zip(scores, eligible, strict=True)):
        columns = np.flatnonzero(valid)
        order = columns[np.argsort(-values[columns], kind="stable")]
        if long_only:
            longs = order[values[order] > 0][:k]
            if longs.size:
                weights[row, longs] = budget[row] / longs.size
        else:
            size = min(k, len(order) // 2)
            if size:
                remaining = np.sort(order[size:])
                shorts = remaining[np.argsort(values[remaining], kind="stable")[:size]]
                weights[row, order[:size]] = 0.5 / size
                weights[row, shorts] = -0.5 / size
    if not feature.coin and "IEF" in feature.panel.symbols:
        cash = feature.panel.symbols.index("IEF")
        weights[:, cash] += np.where(feature.cash_mask[days, cash], 1 - weights.sum(axis=1), 0)
    return weights
