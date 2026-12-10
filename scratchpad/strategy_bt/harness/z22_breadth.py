"""Compute equal-weight market breadth from strictly completed alt observations."""
from functools import lru_cache

import numpy as np
import pandas as pd

from z21_cashweight import CashWeight


class BreadthWeight(CashWeight):
    name = "z22_breadth"
    requires_fields = ("z22_exposure",)

    def evaluate(self, view, params, inputs):
        from k2_common import history_array
        return inputs["base"] * history_array(view, self.requires_fields[0], 1)[0]


class Breadth:
    def __init__(self, closes, eligible, symbols):
        alt = np.array([symbol != "BTCUSDT" for symbol in symbols])
        price = np.asarray(closes, dtype=float)[:, alt]
        valid = np.asarray(eligible, dtype=bool)[:, alt] & np.isfinite(price) & (price > 0)
        self.completed = pd.DataFrame(np.where(valid, price, np.nan)).shift(1)
        self.state = lru_cache(maxsize=54)(self._state)

    def _state(self, family, window):
        prices = self.completed
        if family == "ma":
            reference = prices.rolling(window).mean()
        elif family == "high":
            reference = prices.shift(1).rolling(window).max()
        elif family == "dispersion":
            returns = np.log(prices / prices.shift(window))
            returns = returns.where(prices.rolling(window + 1).count() == window + 1)
            return returns.std(axis=1, ddof=0).where(returns.count(axis=1) >= 5)
        else:
            raise ValueError("unknown breadth filter")
        members = prices.notna() & reference.notna()
        count = members.sum(axis=1)
        return ((prices > reference).sum(axis=1) / count).where(count >= 5)

    def exposure(self, point):
        family, window, tick, smooth, steps = point
        state = self.state(family, window)
        signed = tick / 100 - state if family == "dispersion" else state - tick / 100
        width = .30 if family == "dispersion" else .40
        raw = (.5 + signed / width).clip(0, 1)
        out = raw.rolling(smooth).mean().fillna(0).clip(0, 1).to_numpy()
        return np.floor(out * steps + .5) / steps if steps else out
