"""Fourth-pass grid on the existing K3 tree and target-portfolio accounting paths."""
from dataclasses import replace
from functools import lru_cache
import json
from pathlib import Path

from ba5_common import digest, encode
from k2_compose import make_node
from k3_hash import source_hash
from rm0_contract import ParamAxis
from z21_cashweight import exposure
from z22_breadth import Breadth
from z24_worker import Evaluator as TreeEvaluator, Plan as PriorTreePlan
from z27_worker import (Evaluator as PortfolioEvaluator, Grid as PortfolioGrid,
                        canonical)
from z32_tree import tree_factory
from z8_k3_worker import ARMS, SAMPLES, Grid as BaseGrid, Run, k3

MAX_SETTINGS = 125000


def normalize(point):
    if point[0] == "portfolio":
        return ("portfolio", *point[1:])
    kind, n, tick, top, combo, layers = point
    if kind != "tree" or type(tick) is not int or not -1280 <= tick <= 1280:
        raise ValueError("invalid r19 point")
    combo = tuple(combo)
    layers = tuple(map(tuple, layers))
    for _, _, _, layer_tick, _, _ in layers:
        if type(layer_tick) is not int or not -176 <= layer_tick <= 640:
            raise ValueError("invalid r19 overlay threshold")
    return kind, n, tick, top, combo, layers


class Plan:
    def __init__(self, points, roster):
        if not 1 <= len(points) <= MAX_SETTINGS:
            raise ValueError("r19 setting count outside limit")
        self.points = tuple(map(normalize, points))
        if len(set(self.points)) != len(self.points):
            raise ValueError("duplicate r19 coordinate")
        self.roster = tuple(map(tuple, roster))
        PortfolioGrid([(0, 0, 1)], roster)
        self.groups = tuple(group for _, group in self.roster)
        for point in self.points:
            if point[0] == "portfolio":
                canonical(list(point[1:]), self.groups)
            else:
                _, n, tick, top, family, layers = point
                PriorTreePlan([(3 if len(layers) == 2 else 1, (n, tick // 2, top, family),
                                tuple((src, fam, w, t // 2, s, q)
                                      for src, fam, w, t, s, q in layers))])

    def declaration(self):
        return dict(run_id="r19", settings=len(self.points),
                    sha256=digest(encode([self.roster, self.points])))


class Grid(BaseGrid):
    def __init__(self, points, roster):
        super().__init__("coin", 1, group_size=14)
        self.plan = Plan(points, roster)
        self.total = len(self.plan.points) * len(ARMS)
        self.groups = -(-self.total // self.group_size)

    def groups_for(self, index, workers):
        for start in range(0, self.groups, 256):
            yield from range(start + index, min(start + 256, self.groups), workers)

    def cell(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError("ordinal outside r19")
        point = self.plan.points[ordinal // len(ARMS)]
        sample, cost, delay = ARMS[ordinal % len(ARMS)]
        scenario = dict(sample=sample, cost=cost, delay=delay)
        if point[0] == "portfolio":
            _, rule, *members = point
            return dict(portfolio="z32/r19", rule=rule, members=members,
                        representatives=[self.plan.roster[i][0] for i in members], **scenario)
        _, n, tick, top, family, layers = point
        return dict(lookback=n, threshold=tick / 640, top_k=top, layers=layers,
                    representative=False, refinement="z32/r19",
                    **{"combination" if len(family) >= 7 else "modules": family}, **scenario)


class RefinedTree(TreeEvaluator):
    def __init__(self, inputs):
        super().__init__(inputs)
        self.bare = tree_factory("coin")
        self.sources = {src: (families, replace(handle, param_axes={
            **handle.param_axes, "tick": ParamAxis(-22., 80., .125, float)}))
            for src, (families, handle) in self.sources.items()}
        panel = inputs[0]["full"][0]
        breadth = Breadth(panel.closes, panel.eligible & panel.tradable & ~panel.retire, panel.symbols)

        @lru_cache(maxsize=64)
        def factor(source, family, window, tick, smooth, steps):
            point = family, window, tick / 8, smooth, steps
            return exposure(self.prices, point) if source == "btc" else breadth.exposure(point)

        @lru_cache(maxsize=64)
        def overlay(layers):
            result = factor(*layers[0])
            return result * factor(*layers[1]) if len(layers) == 2 else result

        self.overlay = overlay

    def tree_for(self, cell):
        tree = self.bare(cell)
        for source, family, window, tick, smooth, steps in cell["layers"]:
            families, handle = self.sources[source]
            tree = make_node(handle, dict(family=families.index(family), window=window,
                             tick=tick / 8, smooth=smooth, steps=steps), (("base", tree),))
        return tree


class Evaluator:
    def __init__(self, grid, inputs, targets, pin):
        kinds = {point[0] for point in grid.plan.points}
        self.tree = RefinedTree(inputs) if "tree" in kinds else None
        self.portfolio = (PortfolioEvaluator(grid, inputs, targets, pin)
                          if "portfolio" in kinds else None)

    def __call__(self, cell):
        return (self.portfolio if "portfolio" in cell else self.tree)(cell)


class MixedRun(Run):
    def _identity_tree(self, key):
        cell = json.loads(key)
        if "portfolio" in cell:
            return self.evaluate.portfolio.tree_for(cell)
        from k3_hash import transitive_tree
        return transitive_tree(self.evaluate.tree.tree_for(cell), k3.ROOT, self.hashes)


def load_run(grid, budget, *, inputs, targets, pin):
    evaluator = Evaluator(grid, inputs, targets, pin)
    basis = evaluator.tree or evaluator.portfolio
    fingerprints = {}
    for sample in SAMPLES:
        panel, views, start, stop = basis.segment({"sample": sample})
        fingerprints[sample] = k3.fingerprint(panel, views, basis.benchmarks, start, stop)
    versions = k3.versions_for("coin")
    paths = (Path(__file__), Path(__file__).with_name("z32_tree.py"))
    version = digest(encode([source_hash(path, k3.ROOT) for path in paths]))
    versions = replace(versions, validation=replace(versions.validation, name="z32/r19", version=version))
    return MixedRun(grid, evaluator, versions, fingerprints, budget)
