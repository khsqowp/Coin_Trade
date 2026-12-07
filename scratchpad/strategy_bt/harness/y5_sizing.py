"""Y5 long-short sizing modules (RM0 Sizing slot). Output is a signed RM4 PositionTarget.

Tail selection matches CR2_factors.portfolio: the top and bottom k = max(count // k_div, 1) of
valid names, cash when fewer than MIN_NAMES names are valid. Every rule is dollar-neutral or
beta-neutral by construction and is then checked against gross and net limits. Short legs must
carry a declared funding convention from the MarketAdapter. The kernel applies the sign.
"""
from math import fsum
from types import MappingProxyType

import numpy as np

from rm0_contract import ParamAxis, Slot
from rm4_position import PositionTarget

MIN_NAMES = 6
GROSS_LIMIT = 1.0
NET_LIMIT = 1e-9
# UM convention enforced by K1: a long pays a positive settlement rate; a short receives it.
FUNDING_SIGN_LONG = -1.0


def tails(scores, eligible, k_div=3):
    """Return (long_idx, short_idx) of equal size k, or None when too few names are valid."""
    valid = np.isfinite(scores) & np.asarray(eligible, dtype=bool)
    count = int(valid.sum())
    if count < MIN_NAMES:
        return None
    k = max(count // k_div, 1)
    order = np.flatnonzero(valid)[np.argsort(scores[valid], kind="stable")]
    return order[count - k:], order[:k]


def dollar_neutral(scores, eligible, k_div=3):
    """Equal weight in both legs, each leg 0.5 of equity."""
    found = tails(scores, eligible, k_div)
    if found is None:
        return np.zeros(len(scores))
    longs, shorts = found
    w = np.zeros(len(scores))
    w[longs] = 0.5 / len(longs)
    w[shorts] = -0.5 / len(shorts)
    return w


def inverse_vol_short(scores, vol, eligible, k_div=3):
    """Equal-weight long leg. Short leg weighted by 1/vol, both legs 0.5 of equity."""
    usable = np.asarray(eligible, dtype=bool) & np.isfinite(vol) & (np.asarray(vol) > 0)
    found = tails(scores, usable, k_div)
    if found is None:
        return np.zeros(len(scores))
    longs, shorts = found
    inv = 1.0 / np.asarray(vol)[shorts]
    w = np.zeros(len(scores))
    w[longs] = 0.5 / len(longs)
    w[shorts] = -0.5 * inv / inv.sum()
    return w


def beta_neutral(scores, beta, eligible, k_div=3):
    """Tails projected so that both sum(w) and sum(w * beta) are zero, gross normalized to 1.

    Same algebra as CR2_factors.portfolio(mode="neutral"). Names need a finite beta to be valid.
    """
    usable = np.asarray(eligible, dtype=bool) & np.isfinite(beta)
    found = tails(scores, usable, k_div)
    if found is None:
        return np.zeros(len(scores))
    longs, shorts = found
    k = len(longs)
    raw = np.zeros(len(scores))
    raw[longs], raw[shorts] = 1.0, -1.0
    selected = raw != 0
    b = np.where(selected, np.nan_to_num(beta), 0.0)
    centered = np.where(selected, b - b.sum() / (2 * k), 0.0)
    slope = (raw * centered).sum() / max((centered ** 2).sum(), 1e-12)
    w = raw - slope * centered
    gross = np.abs(w).sum()
    return w / gross if gross > 1e-10 else np.zeros(len(scores))


def to_target(weights, symbols, adapter, gross_limit=GROSS_LIMIT, net_limit=NET_LIMIT):
    """Build a PositionTarget after gross, net and short-funding checks.

    Raises ValueError on any violation. The check runs before a kernel sees the target.
    """
    w = np.asarray(weights, dtype=float)
    if not np.isfinite(w).all():
        raise ValueError("non-finite weights")
    gross = fsum(np.abs(w))  # same summation as PositionTarget.gross
    if gross_limit < gross <= gross_limit + 1e-12:
        # shortcut: float-noise overshoot only (RM4 rejects gross > 1 strictly), rescaled, larger
        # overshoots still raise below. Upgrade: exact rational weights if noise ever matters.
        w = w * ((gross_limit * (1 - 1e-15)) / gross)
        gross = fsum(np.abs(w))  # same summation as PositionTarget.gross
    if gross > gross_limit:
        raise ValueError(f"gross {gross:.12f} exceeds limit {gross_limit}")
    if abs(float(w.sum())) > net_limit:
        raise ValueError(f"net {float(w.sum()):.3e} exceeds limit {net_limit}")
    weights_map = {symbols[i]: float(x) for i, x in enumerate(w) if x != 0}
    for symbol, x in weights_map.items():
        if x < 0 and adapter.terms(symbol).funding_model is None:
            raise ValueError(f"short {symbol} lacks a declared funding convention")
    return PositionTarget(weights_map)


def short_funding_sign(adapter, symbol):
    """Declared settlement sign applied to a short leg: the opposite of a long's sign."""
    if adapter.terms(symbol).funding_model != "um_settlements":
        raise ValueError(f"no UM settlement convention for {symbol}")
    return -FUNDING_SIGN_LONG


class LongShortSizing:
    """RM0 Sizing module. mode 0 dollar-neutral, 1 inverse-vol short leg, 2 beta-neutral."""

    name = "y5_longshort_sizing"
    version = "1"
    slot = Slot.SIZING
    requires_fields = ()
    warmup = 0
    param_axes = MappingProxyType({
        "mode": ParamAxis(0, 2, 1, int),
        "k_div": ParamAxis(2, 5, 1, int),
    })

    def evaluate(self, view, params, inputs):
        scores = np.asarray(inputs["score"], dtype=float)
        eligible = inputs["eligible"]
        mode = params["mode"]
        if mode == 0:
            return dollar_neutral(scores, eligible, params["k_div"])
        if mode == 1:
            return inverse_vol_short(scores, np.asarray(inputs["vol"], dtype=float),
                                     eligible, params["k_div"])
        if mode == 2:
            return beta_neutral(scores, np.asarray(inputs["beta"], dtype=float),
                                eligible, params["k_div"])
        raise ValueError("unknown sizing mode")
