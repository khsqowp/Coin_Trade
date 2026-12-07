"""K2 atomic threshold, protection and sizing modules.

Threshold inputs are cross-sectionally standardized inside the module, so thresholds have one
unit (z-score) whatever the upstream score. Position-dependent modules read the explicit
PositionState supplied by the executor and never keep state of their own.
"""
from __future__ import annotations

from types import MappingProxyType

import numpy as np

from k2_common import POSITION, Declared, clean, crosssec_z, history_array, safe_div
from rm0_contract import ParamAxis, Slot


def _move(position, close):
    """Signed-long move since the reference price, NaN where flat or unreferenced."""
    move = safe_div(close, position.entry_price) - 1
    return np.where(position.held, move, np.nan)


class EntryThreshold(Declared):
    name = "k2_entry_threshold"
    version = "1"
    slot = Slot.ENTRY
    requires_fields = ()
    warmup = 0
    param_axes = MappingProxyType({"threshold": ParamAxis(-2.0, 2.0, 0.5, float)})
    input_ports = frozenset({"score"})
    required_ports = frozenset({"score"})

    def evaluate(self, view, params, inputs):
        return crosssec_z(inputs["score"]) >= params["threshold"]


class ExitThreshold(Declared):
    name = "k2_exit_threshold"
    version = "1"
    slot = Slot.EXIT
    requires_fields = ()
    warmup = 0
    param_axes = MappingProxyType({"threshold": ParamAxis(-2.0, 2.0, 0.5, float)})
    input_ports = frozenset({"score"})
    required_ports = frozenset({"score"})

    def evaluate(self, view, params, inputs):
        return crosssec_z(inputs["score"]) <= params["threshold"]


class FixedStop(Declared):
    name = "k2_stop_fixed"
    version = "1"
    slot = Slot.STOP
    requires_fields = ("close",)
    warmup = 1
    param_axes = MappingProxyType({"pct": ParamAxis(0.02, 0.2, 0.02, float)})

    def evaluate(self, view, params, inputs):
        close = history_array(view, "close", 1)[-1]
        return _move(inputs[POSITION], close) <= -params["pct"]


class ATRStop(Declared):
    """Stop at mult times the ATR fraction supplied by the child indicator on port `atr`."""

    name = "k2_stop_atr"
    version = "1"
    slot = Slot.STOP
    requires_fields = ("close",)
    warmup = 1
    param_axes = MappingProxyType({"mult": ParamAxis(1.0, 5.0, 0.5, float)})
    input_ports = frozenset({"atr"})
    required_ports = frozenset({"atr"})

    def evaluate(self, view, params, inputs):
        close = history_array(view, "close", 1)[-1]
        return _move(inputs[POSITION], close) <= -params["mult"] * np.abs(clean(inputs["atr"]))


class FixedTakeProfit(Declared):
    name = "k2_take_profit_fixed"
    version = "1"
    slot = Slot.TAKE_PROFIT
    requires_fields = ("close",)
    warmup = 1
    param_axes = MappingProxyType({"pct": ParamAxis(0.02, 0.4, 0.02, float)})

    def evaluate(self, view, params, inputs):
        close = history_array(view, "close", 1)[-1]
        return _move(inputs[POSITION], close) >= params["pct"]


class HoldingPeriod(Declared):
    name = "k2_holding_period"
    version = "1"
    slot = Slot.HOLDING_PERIOD
    requires_fields = ()
    warmup = 0
    param_axes = MappingProxyType({"max_bars": ParamAxis(1, 30, 1, int)})

    def evaluate(self, view, params, inputs):
        position = inputs[POSITION]
        return position.held & (position.held_bars >= params["max_bars"])


class TopKSizing(Declared):
    """Long-only top-k by standardized score among entry-eligible, non-exiting names.

    mode 0 is equal weight, and mode 1 is inverse volatility from the `vol` port.
    """

    name = "k2_sizing_topk"
    version = "1"
    slot = Slot.SIZING
    requires_fields = ()
    warmup = 0
    param_axes = MappingProxyType({"k": ParamAxis(1, 10, 1, int), "mode": ParamAxis(0, 1, 1, int)})
    input_ports = frozenset({"score", "entry", "exit", "vol"})

    def port_rule(self, params):
        required = {"score", "entry"} | ({"vol"} if params["mode"] == 1 else set())
        return self.input_ports, frozenset(required)

    def evaluate(self, view, params, inputs):
        z = crosssec_z(inputs["score"])
        ok = np.asarray(inputs["entry"], dtype=bool) & np.isfinite(z)
        if "exit" in inputs:
            ok &= ~np.asarray(inputs["exit"], dtype=bool)
        vol = clean(inputs.get("vol", np.full(z.shape, np.nan)))
        if params["mode"] == 1:
            ok &= np.isfinite(vol) & (vol > 0)
        cols = np.flatnonzero(ok)
        chosen = cols[np.argsort(-z[cols], kind="stable")][: params["k"]]
        weights = np.zeros(z.shape)
        if chosen.size:
            raw = np.ones(chosen.size) if params["mode"] == 0 else 1.0 / vol[chosen]
            weights[chosen] = raw / raw.sum()
        return weights


ATOMS = (EntryThreshold, ExitThreshold, FixedStop, ATRStop, FixedTakeProfit, HoldingPeriod,
         TopKSizing)
