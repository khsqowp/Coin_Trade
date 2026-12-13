"""Frozen, ordered r15 factor-rank grid."""
from itertools import islice, product

from ba5_common import data
from z21_design import BASES

RUN = "r15"
WINDOWS = (
    (20, 10, 15, 30, 40, 60),
    (20, 10, 15, 30, 40, 60),
    (2, 1, 3, 4),
    (7, 3, 5, 10, 14, 21),
)
NAMES = ("low_volatility", "vol_adjusted_momentum", "short_reversal", "mean_funding_carry")
ANCHORS = (*((n, tick * 4, k, combo) for n, tick, k, combo in BASES[:5]),
           (40, -160, 3, ("funding", "atr_stop")))
SHARES = (4, 2, 1, 3)
OFFSETS = (0, -1, 1, -2, 2, -3, 3, -4, 4)


def root():
    return data("cache/z28_20261214")


def settings():
    # Rotate families and anchors in every neighborhood; window availability varies by family.
    ticks = (*OFFSETS, -5, 5, -6, 6)
    neighborhoods = sorted(product(OFFSETS, ticks, OFFSETS),
                           key=lambda v: sum(abs(offset) for offset in v))
    for dn, dt, dk in neighborhoods:
        for window_index, share, anchor, family in product(range(6), SHARES, range(6), range(4)):
            if window_index >= len(WINDOWS[family]):
                continue
            n, tick, top, _ = ANCHORS[anchor]
            if 1 <= top + dk <= 10:
                yield anchor, n + dn, tick + 2*dt, top + dk, family, WINDOWS[family][window_index], share


def prefix(count):
    points = list(islice(settings(), count))
    if len(points) != count:
        raise ValueError("r15 grid exhausted")
    return points
