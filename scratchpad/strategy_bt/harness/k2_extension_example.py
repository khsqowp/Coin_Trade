"""Extension probe: a new indicator added without editing any other K2 file (see k2_test)."""
from types import MappingProxyType

from k2_common import history_array, safe_div
from k2_indicators import Indicator
from rm0_contract import ParamAxis


class RangePosition(Indicator):
    """Close position inside the trailing high-low range over the window."""

    name = "k2_range_position"
    requires_fields = ("high", "low", "close")
    warmup = 20
    param_axes = MappingProxyType({
        "window": ParamAxis(5, 20, 5, int),
        "sign": ParamAxis(-1, 1, 2, int, (0,)),
    })

    def lookback(self, params):
        return params["window"]

    def feature(self, view, params):
        bars = self.lookback(params)
        high, low, close = (history_array(view, f, bars) for f in self.requires_fields)
        return safe_div(close[-1] - low.min(axis=0), high.max(axis=0) - low.min(axis=0))
