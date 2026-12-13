"""Explicit seven-scenario r11 grid with causal single and combined cash overlays."""
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from rm1b_nav import _naive_daily
from z21_exec import execute
import pandas as pd

from ba5_common import digest, encode
from k2_compose import build_registry, make_node
from k3_hash import source_hash
from rm0_contract import ParamAxis
from z21_cashweight import CashWeight, exposure
from z22_breadth import Breadth, BreadthWeight
from z23_worker import BTC, BREADTH, BtcEvaluator
from z24_tree import tree_factory
from z8_k3_worker import ARMS, SAMPLES, Grid as BaseGrid, Run, k3


class Plan:
    def __init__(self, points):
        self.name = "r11"
        self.points = tuple((stage, (n, tick, top, tuple(combo)), tuple(map(tuple, layers)))
                            for stage, (n, tick, top, combo), layers in points)
        if not 1 <= len(self.points) <= 73_000:
            raise ValueError("invalid r11 settings count")
        seen = set()
        for stage, core, layers in self.points:
            n, tick, top, _ = core
            if (type(stage) is not int or stage not in (1, 2, 3)
                    or not all(type(x) is int for x in (n, tick, top))
                    or not (5 <= n <= 60 and -640 <= tick <= 640 and 1 <= top <= 10)
                    or len(layers) not in ({1: (0, 1), 2: (0, 1), 3: (2,)}[stage])):
                raise ValueError("invalid r11 core")
            sources = tuple(layer[0] for layer in layers)
            if sources not in ((), ("btc",), ("breadth",), ("btc", "breadth")):
                raise ValueError("invalid r11 layer order")
            for source, family, window, t, smooth, steps in layers:
                if (family not in (BTC[1:] if source == "btc" else BREADTH)
                        or not all(type(x) is int for x in (window, t, smooth, steps))
                        or not (10 <= window <= 180 and -88 <= t <= 320
                                and 1 <= smooth <= 34 and steps in (0, 2, 4))):
                    raise ValueError("invalid r11 overlay")
            key = core, layers
            if key in seen:
                raise ValueError("duplicate r11 setting")
            seen.add(key)

    def declaration(self):
        return dict(run_id=self.name, points=len(self.points), sha256=digest(encode(self.points)))


class Grid(BaseGrid):
    def __init__(self, points):
        super().__init__("coin", 1, group_size=14)
        self.plan = Plan(points)
        self.total = len(self.plan.points) * len(ARMS)
        self.groups = -(-self.total // self.group_size)

    def groups_for(self, index, workers):
        for start in range(0, self.groups, 256):
            yield from range(start + index, min(start + 256, self.groups), workers)

    def cell(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError("ordinal outside r11")
        index, arm = divmod(ordinal, len(ARMS))
        stage, (n, tick, top, combo), layers = self.plan.points[index]
        sample, cost, delay = ARMS[arm]
        return dict(stage=stage, lookback=n, threshold=tick/320, top_k=top,
                    **{"combination" if len(combo) >= 7 else "modules": combo},
                    layers=layers, sample=sample, cost=cost, delay=delay,
                    representative=index < 18)


class Evaluator(BtcEvaluator):
    def __init__(self, inputs):
        super().__init__(inputs)
        del self.tree_for
        panel = inputs[0]["full"][0]
        breadth = Breadth(panel.closes, panel.eligible & panel.tradable & ~panel.retire, panel.symbols)
        _, handles = build_registry((CashWeight, BreadthWeight))
        axes = dict(family=ParamAxis(0, 5, 1, int), window=ParamAxis(0, 180, 1, int),
                    tick=ParamAxis(-22., 80., .25, float), smooth=ParamAxis(0, 34, 1, int),
                    steps=ParamAxis(0, 4, 1, int))
        sources = {"btc": (BTC, replace(handles[CashWeight.name], param_axes=axes)),
                   "breadth": (BREADTH, replace(handles[BreadthWeight.name], param_axes=axes))}
        bare = tree_factory("coin")

        @lru_cache(maxsize=64)
        def factor(source, family, window, tick, smooth, steps):
            point = family, window, tick / 4, smooth, steps
            return exposure(self.prices, point) if source == "btc" else breadth.exposure(point)

        @lru_cache(maxsize=64)
        def factors(layers):
            values = factor(*layers[0])
            return values * factor(*layers[1]) if len(layers) == 2 else values

        self.overlay = factors
        self.bare = bare
        self.sources = sources

    def tree_for(self, cell):
        tree = self.bare(cell)
        for source, family, window, tick, smooth, steps in cell["layers"]:
            families, handle = self.sources[source]
            tree = make_node(handle, dict(family=families.index(family), window=window,
                             tick=tick/4, smooth=smooth, steps=steps), (("base", tree),))
        return tree

    def run(self, cell):
        if not cell["layers"]:
            return k3.Evaluator.run(self, cell)

        panel, views, start, end = self.segment(cell)
        result, tape = execute(self.bare(cell), panel, views, self.fees,
                               exposure=self.overlay(tuple(map(tuple, cell["layers"]))),
                               start=start, stop=end, delay=cell["delay"], cost=cell["cost"])
        nav = pd.Series(result.nav[0, start:end+1].copy(), index=_naive_daily(panel.dates[start:end+1]))
        if end == len(panel.dates)-1:
            nav.iloc[-2] = nav.iloc[-1]
            nav = nav.iloc[:-1]
        return nav, tape, result

    def __call__(self, cell):
        if not cell["layers"]:
            nav, _, result = self.run(cell)
            score = self.score(nav, result)
            if cell["representative"] and cell["sample"] == "full" and cell["cost"] == cell["delay"] == 1:
                pair = pd.concat([nav, self.benchmarks["BTC"]], axis=1).dropna().pct_change().iloc[1:]
                score["paired_btc_daily"] = ((1 + pair.iloc[:, 0]) / (1 + pair.iloc[:, 1]) - 1).tolist()
            return score
        return super().__call__(dict(cell, overlay=tuple(map(tuple, cell["layers"]))))


def load_run(grid, budget, *, inputs):
    evaluator = Evaluator(inputs)
    fingerprints = {}
    for sample in SAMPLES:
        panel, views, start, stop = evaluator.segment({"sample": sample})
        fingerprints[sample] = k3.fingerprint(panel, views, evaluator.benchmarks, start, stop)
    versions = k3.versions_for("coin")
    paths = (Path(__file__), Path(__file__).with_name("z24_tree.py"))
    version = digest(encode([source_hash(path, k3.ROOT) for path in paths]))
    versions = replace(versions, validation=replace(versions.validation, name="z24/r11", version=version))
    return Run(grid, evaluator, versions, fingerprints, budget)
