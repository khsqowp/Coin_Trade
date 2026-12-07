"""K2 atomic indicators: causal per-symbol features from completed bars.

Each feature uses rows strictly before the cursor. `lookback` is the exact number of
bars requested. `warmup` is the largest lookback on the declared grid, and tests check it.
"""
from __future__ import annotations

from types import MappingProxyType

import numpy as np

from k2_common import Declared, clean, history_array, safe_div
from rm0_contract import ParamAxis, Slot

SIGN = ParamAxis(-1, 1, 2, int, (0,))


def _axes(**axes):
    return MappingProxyType({**axes, "sign": SIGN})


def _log(values):
    with np.errstate(divide="ignore", invalid="ignore"):
        return clean(np.log(values))


class Indicator(Declared):
    version = "1"
    slot = Slot.INDICATOR

    def lookback(self, params) -> int:
        raise NotImplementedError

    def feature(self, view, params) -> np.ndarray:
        raise NotImplementedError

    def evaluate(self, view, params, inputs):
        return np.asarray(params["sign"] * self.feature(view, params), dtype=np.float64)


class Momentum(Indicator):
    name = "k2_momentum"
    requires_fields = ("close",)
    warmup = 61
    param_axes = _axes(lookback=ParamAxis(5, 60, 5, int))

    def lookback(self, params):
        return params["lookback"] + 1

    def feature(self, view, params):
        close = history_array(view, "close", self.lookback(params))
        return safe_div(close[-1], close[0]) - 1


class Volatility(Indicator):
    name = "k2_volatility"
    requires_fields = ("close",)
    warmup = 61
    param_axes = _axes(window=ParamAxis(5, 60, 5, int))

    def lookback(self, params):
        return params["window"] + 1

    def feature(self, view, params):
        close = history_array(view, "close", self.lookback(params))
        return np.std(np.diff(_log(close), axis=0), axis=0)


class RSI(Indicator):
    name = "k2_rsi"
    requires_fields = ("close",)
    warmup = 31
    param_axes = _axes(window=ParamAxis(5, 30, 5, int))

    def lookback(self, params):
        return params["window"] + 1

    def feature(self, view, params):
        delta = np.diff(history_array(view, "close", self.lookback(params)), axis=0)
        gain = np.maximum(delta, 0).mean(axis=0)
        loss = np.maximum(-delta, 0).mean(axis=0)
        total = gain + loss
        out = 100 * gain / np.where(total > 0, total, 1.0)
        return np.where(total == 0, 50.0, out)  # flat window is neutral; NaN stays NaN


class MovingAverageRatio(Indicator):
    name = "k2_ma_ratio"
    requires_fields = ("close",)
    warmup = 100
    param_axes = _axes(window=ParamAxis(5, 100, 5, int))

    def lookback(self, params):
        return params["window"]

    def feature(self, view, params):
        close = history_array(view, "close", self.lookback(params))
        return safe_div(close[-1], close.mean(axis=0)) - 1


class MovingAverageCross(Indicator):
    """Fast mean over slow mean, with slow = fast + gap so that the grid has no joint constraint."""

    name = "k2_ma_cross"
    requires_fields = ("close",)
    warmup = 60
    param_axes = _axes(fast=ParamAxis(2, 20, 2, int), gap=ParamAxis(5, 40, 5, int))

    def lookback(self, params):
        return params["fast"] + params["gap"]

    def feature(self, view, params):
        close = history_array(view, "close", self.lookback(params))
        return safe_div(close[-params["fast"]:].mean(axis=0), close.mean(axis=0)) - 1


class VolumeSurge(Indicator):
    name = "k2_volume_surge"
    requires_fields = ("volume",)
    warmup = 61
    param_axes = _axes(window=ParamAxis(5, 60, 5, int))

    def lookback(self, params):
        return params["window"] + 1

    def feature(self, view, params):
        volume = history_array(view, "volume", self.lookback(params))
        return safe_div(volume[-1], volume[:-1].mean(axis=0)) - 1


class FundingLevel(Indicator):
    name = "k2_funding_level"
    requires_fields = ("funding",)
    warmup = 1
    param_axes = _axes()

    def lookback(self, params):
        return 1

    def feature(self, view, params):
        return history_array(view, "funding", 1)[-1]


class FundingChange(Indicator):
    name = "k2_funding_change"
    requires_fields = ("funding",)
    warmup = 22
    param_axes = _axes(window=ParamAxis(1, 21, 4, int))

    def lookback(self, params):
        return params["window"] + 1

    def feature(self, view, params):
        funding = history_array(view, "funding", self.lookback(params))
        return funding[-1] - funding[0]


def _true_range(high, low, close):
    prev = close[:-1]
    return np.maximum.reduce([high[1:] - low[1:], np.abs(high[1:] - prev), np.abs(low[1:] - prev)])


class ATRPercent(Indicator):
    name = "k2_atr_pct"
    requires_fields = ("high", "low", "close")
    warmup = 31
    param_axes = _axes(window=ParamAxis(5, 30, 5, int))

    def lookback(self, params):
        return params["window"] + 1

    def feature(self, view, params):
        high, low, close = (history_array(view, f, self.lookback(params))
                            for f in self.requires_fields)
        return safe_div(_true_range(high, low, close).mean(axis=0), close[-1])


class ADX(Indicator):
    """One-window directional index: DX over the window with no Wilder smoothing (documented)."""

    name = "k2_adx"
    requires_fields = ("high", "low", "close")
    warmup = 31
    param_axes = _axes(window=ParamAxis(5, 30, 5, int))

    def lookback(self, params):
        return params["window"] + 1

    def feature(self, view, params):
        high, low, close = (history_array(view, f, self.lookback(params))
                            for f in self.requires_fields)
        up, down = high[1:] - high[:-1], low[:-1] - low[1:]
        plus = np.where((up > down) & (up > 0), up, 0.0).sum(axis=0)
        minus = np.where((down > up) & (down > 0), down, 0.0).sum(axis=0)
        total = _true_range(high, low, close).sum(axis=0)
        di_plus, di_minus = safe_div(100 * plus, total), safe_div(100 * minus, total)
        denom = di_plus + di_minus
        dx = safe_div(100 * np.abs(di_plus - di_minus), np.where(denom == 0, np.nan, denom))
        return np.where(denom == 0, 0.0, dx)


class Breakout(Indicator):
    name = "k2_breakout"
    requires_fields = ("close",)
    warmup = 61
    param_axes = _axes(window=ParamAxis(5, 60, 5, int))

    def lookback(self, params):
        return params["window"] + 1

    def feature(self, view, params):
        close = history_array(view, "close", self.lookback(params))
        return safe_div(close[-1], close[:-1].max(axis=0)) - 1


INDICATORS = (Momentum, Volatility, RSI, MovingAverageRatio, MovingAverageCross, VolumeSurge,
              FundingLevel, FundingChange, ATRPercent, ADX, Breakout)
