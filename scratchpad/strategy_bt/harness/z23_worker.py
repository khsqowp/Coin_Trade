"""Bind explicit r9/r10 point declarations to the inherited K3 evaluators."""
from bisect import bisect_right
from dataclasses import replace
from functools import lru_cache
from itertools import accumulate
from pathlib import Path

from ba5_common import digest, encode
from k2_compose import build_registry, make_node
from k3_hash import source_hash
from rm0_contract import ParamAxis
from z15_modules import catalog
from z20_plan import valid_family
from z21_cashweight import BuyHold, CashWeight, exposure
from z21_design import BASES
from z21_worker import Evaluator as BtcEvaluator, FAMILIES as BTC
from z22_breadth import Breadth, BreadthWeight
from z22_worker import FAMILIES as BREADTH
from z23_tree import tree_factory
from z8_k3_worker import ARMS, SAMPLES, Grid as BaseGrid, Run, ViewCache, k3


class Plan:
    def __init__(self, name, points):
        self.name = name
        self.points = tuple((a, b, c, tuple(d)) for a, b, c, d in points) if name == "r9" else tuple(
            (source, base, tuple(point)) for source, base, point in points)
        if not self.points or len(self.points) > 68000 or len(set(self.points)) != len(self.points):
            raise ValueError("empty, oversized, or duplicate point declaration")
        allowed = set(catalog("coin")) | {(), ("atr_stop",), ("inverse_vol",),
                                          ("atr_stop", "inverse_vol")}
        for point in self.points:
            if name == "r9":
                n, tick, top, combo = point
                if (not all(type(x) is int for x in (n, tick, top)) or not
                        (5 <= n <= 60 and -320 <= tick <= 320 and 1 <= top <= 10)
                        or not valid_family(combo, allowed)):
                    raise ValueError("invalid r9 point")
            else:
                source, base, (family, window, tick, smooth, steps) = point
                families = BTC[1:] if source == "btc" else BREADTH if source == "breadth" else ()
                if (family not in families or not all(type(x) is int for x in (
                        base, window, tick, smooth, steps)) or not
                        (0 <= base < len(BASES) and 10 <= window <= 180 and -44 <= tick <= 160
                         and 1 <= smooth <= 34 and steps in (0, 2, 4))):
                    raise ValueError("invalid r10 point")

    def declaration(self):
        return dict(run_id=self.name, points=len(self.points), sha256=digest(encode(self.points)))


class Grid(BaseGrid):
    def __init__(self, name, points):
        super().__init__("coin", 1, group_size=14)
        self.plan = Plan(name, points)
        self.ends = tuple(accumulate(5 if name == "r10" and p[1] == 5 else 7
                                     for p in self.plan.points))
        self.total = self.ends[-1]
        self.groups = -(-self.total // self.group_size)

    def groups_for(self, index, workers):
        for block in range(0, self.groups, 256):
            yield from range(block + index, min(block + 256, self.groups), workers)

    def cell(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError("ordinal outside Z23 grid")
        index = bisect_right(self.ends, ordinal)
        arm = ordinal - (self.ends[index - 1] if index else 0)
        point = self.plan.points[index]
        sample, cost, delay = ARMS[arm]
        cell = dict(sample=sample, cost=cost, delay=delay)
        if self.plan.name == "r9":
            n, tick, top, combo = point
            cell.update(lookback=n, threshold=tick / 160, top_k=top)
            cell["combination" if len(combo) >= 7 else "modules"] = combo
        else:
            source, base, overlay = point
            cell.update(base=base, overlay_source=source, overlay=overlay, representative=index < 18)
        return cell


class OverlayEvaluator(BtcEvaluator):
    def __init__(self, inputs):
        super().__init__(inputs)
        panel = inputs[0]["full"][0]
        breadth = Breadth(panel.closes, panel.eligible & panel.tradable & ~panel.retire, panel.symbols)
        _, handles = build_registry((CashWeight, BreadthWeight, BuyHold))
        axes = dict(family=ParamAxis(0, 5, 1, int), window=ParamAxis(0, 180, 1, int),
                    tick=ParamAxis(-22., 80., .5, float), smooth=ParamAxis(0, 34, 1, int),
                    steps=ParamAxis(0, 4, 1, int))
        layers = {"btc": (BTC, replace(handles[CashWeight.name], param_axes=axes)),
                  "breadth": (BREADTH, replace(handles[BreadthWeight.name], param_axes=axes))}

        @lru_cache(maxsize=64)
        def identity(source, base, point):
            families, handle = layers[source]
            family, w, tick, smooth, steps = point
            params = dict(family=families.index(family), window=w, tick=tick / 2,
                          smooth=smooth, steps=steps)
            return make_node(handle, params, (("base", self.underlying(base)),))

        self.tree_for = lambda c: identity(c["overlay_source"], c["base"], tuple(c["overlay"]))

        @lru_cache(maxsize=64)
        def factors(tagged):
            source, family, w, tick, smooth, steps = tagged
            point = family, w, tick / 2, smooth, steps
            return exposure(self.prices, point) if source == "btc" else breadth.exposure(point)

        self.overlay = factors

    def __call__(self, cell):
        return super().__call__(dict(cell, overlay=(cell["overlay_source"], *cell["overlay"])))


def load_run(grid, budget, *, inputs):
    if grid.plan.name == "r9":
        panels, benches, labels, primary = inputs
        for panel, views in panels.values():
            views.cache = ViewCache(len(panel.dates))
        evaluator = k3.Evaluator("coin", panels, benches, labels, primary, tree_factory("coin"), k3.FEES["coin"])
    else:
        evaluator = OverlayEvaluator(inputs)
    fingerprints = {}
    for sample in SAMPLES:
        panel, views, start, stop = evaluator.segment({"sample": sample})
        fingerprints[sample] = k3.fingerprint(panel, views, evaluator.benchmarks, start, stop)
    versions = k3.versions_for("coin")
    version = digest(encode([source_hash(Path(__file__), k3.ROOT),
                             source_hash(Path(__file__).with_name("z23_tree.py"), k3.ROOT)]))
    versions = replace(versions, validation=replace(versions.validation, name=f"z23/{grid.plan.name}",
                                                   version=version))
    return Run(grid, evaluator, versions, fingerprints, budget)
