"""Causal BTC exposure applied to a K2 sizing target."""
import numpy as np
import pandas as pd

from k2_common import Declared, history_array
from rm0_contract import Slot
from rm4_position import PositionTarget


class CashWeight(Declared):
    name = "z21_cashweight"
    version = "1"
    slot = Slot.SIZING
    requires_fields = ("z21_exposure",)
    warmup = 1
    param_axes = {}
    input_ports = required_ports = frozenset({"base"})

    def evaluate(self, view, params, inputs):
        return inputs["base"] * history_array(view, "z21_exposure", 1)[0]

    @staticmethod
    def apply(target, exposure):
        exposure = float(exposure)
        if not 0 <= exposure <= 1:
            raise ValueError("invalid exposure")
        if exposure == 1:
            return target
        return PositionTarget({symbol: weight * exposure for symbol, weight in
                               target.weights.items() if weight * exposure},
                              target.hedge_symbols)


class BuyHold(Declared):
    name = "z21_btc_um_hold"
    version = "1"
    slot = Slot.SIZING
    requires_fields = ()
    warmup = 1
    param_axes = {}

    def evaluate(self, view, params, inputs):
        return np.array([float(symbol == "BTCUSDT") for symbol in view.core.symbols])


def exposure(prices, point):
    """At decision index d the latest allowed source row is d-1."""
    family, window, tick, smooth, steps = point
    if family == "unit":
        return np.ones(len(prices))
    completed = pd.Series(prices, dtype=float).shift(1)
    completed = completed.where(np.isfinite(completed) & (completed > 0))
    rolling = completed.rolling(window)
    if family in ("ma", "combo"):
        state, width = completed / rolling.mean() - 1, .10
    elif family == "trend":
        state, width = completed / completed.shift(window - 1) - 1, .20
        state = state.where(rolling.count() == window)
    elif family == "drawdown":
        state, width = completed / rolling.max() - 1, .10
    if family != "vol":
        raw = (.5 + (state - tick / 100) / width).clip(0, 1)
    if family in ("vol", "combo"):
        sigma = np.log(completed).diff().rolling(window).std(ddof=1) * np.sqrt(365)
        vol = ((tick / 100 if family == "vol" else .45) / sigma).clip(upper=1)
        raw = vol if family == "vol" else np.minimum(raw, vol)
    out = raw.rolling(smooth).mean().fillna(0).clip(0, 1).to_numpy()
    return np.floor(out * steps + .5) / steps if steps else out
