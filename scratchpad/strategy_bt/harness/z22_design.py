"""Frozen r8 grid in performance-independent priority order."""
from itertools import product

from z21_design import ARMS, BASES, GROUP_SIZE, SNAPSHOT, SNAPSHOT_SHA, SMOOTH, WINDOWS
from z21_design import base_cell, state as score_state

RUNS = {"r8": ("ma", "high", "dispersion")}
TICKS = {
    "ma": (50, 45, 55, 40, 60, 35, 65, 30, 70, 25, 75, 80),
    "high": (20, 15, 25, 10, 30, 5, 35, 40, 45, 50, 55, 60),
    "dispersion": (15, 12, 18, 9, 21, 6, 24, 27, 30, 33, 36, 39),
}
BUDGET_CPU = 4 * 3600 * 16 * .85


def settings(run):
    for w, i, smooth, steps, family, base in product(
            WINDOWS, range(12), SMOOTH, (0, 2, 4), RUNS[run], range(len(BASES))):
        yield base, (family, w, TICKS[family][i], smooth, steps)


def capacity(run):
    return len(WINDOWS) * 12 * len(SMOOTH) * 3 * len(RUNS[run]) * len(BASES)


def economic(base, point, arm):
    return (BASES[base], "alts-full-pit-d-minus-1/v1", *point), ARMS[arm]


def state(arms, *, duplicate=False):
    return "PRUNED_DUPLICATE" if duplicate else score_state(arms)
