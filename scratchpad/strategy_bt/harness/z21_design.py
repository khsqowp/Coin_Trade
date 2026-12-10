"""Deterministic disjoint r7 grids with representative coordinates first."""
from itertools import product
from math import isfinite

from z8_k3_worker import ARMS

RUNS = {"r7a": ("ma", "trend"), "r7b": ("vol", "drawdown", "combo")}
WINDOWS = (20, 40, 60, 10, 15, 25, 30, 35, 45, 50, 55, 70, 80, 90, 100, 120, 150, 180)
SMOOTH = (3, 1, 2, 5, 8, 13, 21, 34)
TICKS = (0, 2, -2, 4, -4, 6, -6, 8, -8, 10, -10, 12)
PARAMETERS = {"vol": (45, *(i for i in range(15, 71, 5) if i != 45)),
              "drawdown": (-12, *(i for i in range(0, -23, -2) if i != -12))}
BASES = (
    (20, 142, 1, ()),
    (20, 125, 1, ("k2_momentum", 1, True, "none", True, True, 0)),
    (16, 36, 3, ()),
    (20, 47, 1, ("k2_momentum", 1, True, "atr", True, True, 1)),
    (24, 155, 1, ("funding",)),
    (0, 0, 0, ("z21_btc_um_hold",)),
)
CAPACITY = 18 * 2 * 12 * 8 * 3 * len(BASES)
SNAPSHOT_SHA = "25a5e263baac03654095f5c025565d5647418a02a29b65f3ee9529f2da3f46a2"
SNAPSHOT = "z8_k3_coin.parquet"
GROUP_SIZE = 14
BUDGET_CPU = 26400 * 16 * .85


def settings(run):
    families = RUNS[run]
    if run == "r7a":
        yield 5, ("unit", 0, 0, 0, 0)
    windows = WINDOWS[:36 // len(families)]
    # Every initial block includes all bases and filter families.
    for w, tick_index, smooth, steps in product(windows, range(12), SMOOTH, (0, 2, 4)):
        for family, base in product(families, range(len(BASES))):
            tick = PARAMETERS.get(family, TICKS)[tick_index]
            yield base, (family, w, tick, smooth, steps)


def capacity(run):
    return CAPACITY + int(run == "r7a")


def plan_count(run, rate):
    if not isfinite(rate) or rate <= 0:
        raise ValueError("invalid measured CPU rate")
    return min(capacity(run), int(BUDGET_CPU / (len(ARMS) * rate)))


def base_cell(i):
    look, tick, top, family = BASES[i]
    params = dict(lookback=look, threshold=tick / 80, top_k=top)
    return dict(params, combination=family) if len(family) == 7 else dict(params, modules=family)


def economic(base, point, arm):
    # All retained momentum coordinates are already in Z17's canonical
    # lookback/tick/top/combination form, with sorted precision module names.
    coord = BASES[base]
    return (coord if point[0] == "unit" else (coord, "BTC", *point)), arm


def state(arms):
    if len(arms) != len(ARMS) or any(e is None for e in arms):
        return "PRUNED_INCOMPLETE"
    for indices, reason in [((0,), "NO_EDGE"), ((1,), "COST_FRAGILE"),
                            ((2,), "DELAY_FRAGILE"), (range(3, 7), "SPLIT_FAIL")]:
        if any(arms[i]["excess_vs_benchmark"] <= 0 for i in indices):
            return "PRUNED_" + reason
    btc = arms[0]["year_metrics"]["BTC"]
    if btc["excess_by_year"].get("2022", -1) < 0 or btc["without_largest_year"] <= 0:
        return "PRUNED_YEAR_DEPENDENT"
    return "KEEP"
