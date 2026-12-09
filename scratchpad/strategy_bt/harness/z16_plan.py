"""r4 selection with the r3 permutation and TRAIN scenarios frozen."""
from bisect import bisect_right
from itertools import product
from math import prod

from rm0_contract import ParamAxis
from rm3_registry import Space
from z15_modules import BROAD, FINE, catalog, permute
from z8_k3_worker import ARMS

FINE4 = {**FINE, "lookback": ParamAxis(12, 24, 1, int),
         "threshold": ParamAxis(-1., 1.5, .025, float), "top_k": ParamAxis(2, 3, 1, int)}
R3_BROAD_POINTS = {"coin": 33306, "us": 2562}
R3_SPEC_SHA = "550949d76f92f1559c143993b4a9e5ab592d28a4d0b22c8b3ae5f455fb358e4d"
ARMS_PER_POINT = len(ARMS)
CPU_PER_CELL = {"precision": .579, "coin": .614, "us": 1.411}


def unpermute(value, size):
    offset = permute(0, size)
    stride = (permute(1, size) - offset) % size
    return ((value - offset) * pow(stride, -1, size)) % size


def precision_points(modules):
    # Start near the Z14 KEEP cluster and include all four module combinations.
    looks = sorted(range(12, 25), key=lambda n: (abs(n - 17.5), n))
    priorities = (("atr_stop",), (), ("funding",), ("atr_stop", "funding"))
    if set(modules) != set(priorities):
        raise ValueError("unexpected r3 coin precision modules")
    axis = Space(FINE4)
    values = dict(axis.axes)
    thresholds = [i for i in range(-40, 61)
                  if not FINE["threshold"].accepts(i / 40)]
    # Every original .05 coordinate was selected in r3's full precision grid.
    for look, top_k, mods, tick in product(looks, values["top_k"].values(), priorities, thresholds):
        yield dict(lookback=look, threshold=tick / 40, top_k=top_k, modules=list(mods))


class Plan:
    def __init__(self, market, precision_cells, expansion_cells, modules):
        self.market = market
        self.combos = catalog(market)
        broad = Space(BROAD)
        self.broad = tuple(broad.params_at(i) for i in range(broad.total))
        self.combination_order = tuple(self.combos[permute(i, len(self.combos))]
                                       for i in range(len(self.combos)))
        self.fine = tuple(precision_points(modules)) if market == "coin" else ()
        self.offset = R3_BROAD_POINTS[market]
        # Momentum(20), ATR only, equal weights is economically equivalent to
        # r3 precision's direct ATR exit even with the broad OR wrapper.
        aliases = self._precision_aliases() if market == "coin" else []
        self.skipped = tuple(index for index in aliases if index >= self.offset)
        self.skip_ranks = tuple(index - self.offset - n for n, index in enumerate(self.skipped))
        self.fine_cells, self.broad_cells = precision_cells, expansion_cells
        capacity = prod((len(self.broad), len(self.combos))) - self.offset - len(self.skipped)
        if (type(precision_cells) is not int or type(expansion_cells) is not int
                or precision_cells % ARMS_PER_POINT or expansion_cells % ARMS_PER_POINT
                or not 0 <= precision_cells <= len(self.fine) * ARMS_PER_POINT
                or not 1 <= expansion_cells <= capacity * ARMS_PER_POINT):
            raise ValueError("invalid r4 allocation")

    def _precision_aliases(self):
        combo = self.combination_order.index(("k2_momentum", 1, False, "atr", False, False, 0))
        size = len(self.broad)
        candidates = []
        for axis, params in enumerate(self.broad):
            if FINE["threshold"].accepts(params["threshold"]) and params["top_k"] <= 3:
                row = (unpermute(axis, size) - combo) % size
                candidates.append(row * len(self.combos) + combo)
        return sorted(candidates)

    def broad_index(self, index):
        return self.offset + index + bisect_right(self.skip_ranks, index)

    def broad_point(self, raw):
        axis, combo = divmod(raw, len(self.combos))
        params = self.broad[permute((axis + combo) % len(self.broad), len(self.broad))]
        return dict(params, combination=list(self.combination_order[combo]))

    def cell(self, ordinal, _modules):
        paired = min(self.fine_cells, self.broad_cells)
        if ordinal < 2 * paired:
            use_fine = ordinal % 2 == 0
            local = ordinal // 2
        else:
            use_fine = self.fine_cells > self.broad_cells
            local = ordinal - paired
        point, arm = divmod(local, ARMS_PER_POINT)
        params = self.fine[point] if use_fine else self.broad_point(self.broad_index(point))
        return params, arm

    def declaration(self):
        return dict(run_id="r4", r3_sha256=R3_SPEC_SHA, market=self.market,
                    precision=Space(FINE4).declaration(), expansion=Space(BROAD).declaration(),
                    combinations=self.combos, r3_expansion_points=self.offset,
                    precision_cells=self.fine_cells, expansion_cells=self.broad_cells)
