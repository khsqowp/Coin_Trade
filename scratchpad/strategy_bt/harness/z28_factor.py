"""Completed-bar K2 factor indicators for the r15 sizing score port."""
import numpy as np

from k2_common import Declared, clean, crosssec_z, history_array, safe_div
from k2_indicators import Indicator
from rm0_contract import ParamAxis, Slot


class CloseFactor(Indicator):
    name = "z28_close_factor"
    requires_fields = ("close",)
    warmup = 61
    param_axes = dict(family=ParamAxis(0, 2, 1, int), window=ParamAxis(1, 60, 1, int))

    def lookback(self, params):
        return params["window"] + 1

    def evaluate(self, view, params, inputs):
        close = history_array(view, "close", self.lookback(params))
        if params["family"] == 2:
            return 1.0 - safe_div(close[-1], close[0])
        with np.errstate(divide="ignore", invalid="ignore"):
            logs = clean(np.log(close))
        volatility = np.diff(logs, axis=0).std(axis=0)
        if params["family"] == 0:
            return -volatility
        return safe_div(logs[-1] - logs[0], volatility)


class FundingCarry(Indicator):
    name = "z28_funding_carry"
    requires_fields = ("funding",)
    warmup = 21
    param_axes = dict(window=ParamAxis(3, 21, 1, int))

    def lookback(self, params):
        return params["window"]

    def evaluate(self, view, params, inputs):
        return -history_array(view, "funding", self.lookback(params)).mean(axis=0)


class Blend(Declared):
    name = "z28_rank_blend"
    version = "1"
    slot = Slot.INDICATOR
    requires_fields = ()
    warmup = 0
    input_ports = required_ports = frozenset({"factor", "momentum"})
    param_axes = dict(share=ParamAxis(1, 3, 1, int))

    def evaluate(self, view, params, inputs):
        factor, momentum = clean(inputs["factor"]), clean(inputs["momentum"])
        valid = np.isfinite(factor) & np.isfinite(momentum)
        weight = params["share"] / 4
        return (weight * crosssec_z(np.where(valid, factor, np.nan))
                + (1-weight) * crosssec_z(np.where(valid, momentum, np.nan)))
