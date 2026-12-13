"""Z8 grid and K3 evaluator with a substituted K2 sizing score edge."""
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import pandas as pd

from ba5_common import digest, encode
from k2_compose import build_registry, make_node
from k3_hash import source_hash
from z8_k3_worker import ARMS, SAMPLES, Grid as BaseGrid, Run, ViewCache, k3
from z24_tree import tree_factory
from z28_design import ANCHORS, RUN, SHARES, WINDOWS
from z28_factor import Blend, CloseFactor, FundingCarry


class Plan:
    def __init__(self, points):
        if not isinstance(points, (list, tuple)) or not 1 <= len(points) <= 73_000:
            raise ValueError("invalid r15 settings count")
        self.name = RUN
        self.points = tuple(tuple(point) for point in points)
        coordinates = set()
        for point in self.points:
            if len(point) != 7 or any(type(value) is not int for value in point):
                raise ValueError("invalid r15 setting")
            anchor, n, tick, top, family, window, share = point
            if not 0 <= anchor < len(ANCHORS) or not 0 <= family < len(WINDOWS):
                raise ValueError("invalid r15 anchor or family")
            base_n, base_tick, base_top, _ = ANCHORS[anchor]
            if (abs(n-base_n) > 4 or abs(tick-base_tick) > 12 or (tick-base_tick) % 2
                    or abs(top-base_top) > 4 or not 1 <= top <= 10
                    or window not in WINDOWS[family] or share not in SHARES):
                raise ValueError("r15 setting outside frozen grid")
            key = coordinate(point)
            if key in coordinates:
                raise ValueError("duplicate r15 economic coordinate")
            coordinates.add(key)

    def declaration(self):
        return dict(run_id=RUN, points=len(self.points), sha256=digest(encode(self.points)))


def coordinate(point):
    anchor, n, tick, top, family, window, share = point
    return n, tick, top, ANCHORS[anchor][3], family, window, share


class Grid(BaseGrid):
    def __init__(self, points):
        super().__init__("coin", 1, group_size=14)
        self.plan = Plan(points)
        self.total = len(self.plan.points) * len(ARMS)
        self.groups = -(-self.total // self.group_size)
        # Compute representative status from the fixed anchor/window coordinates,
        # so IDs and receipts agree even when running a sub-batch.
        self.representatives = {(a, n, tick, top, f, WINDOWS[f][0], 4)
                                for a, (n, tick, top, _) in enumerate(ANCHORS[:4])
                                for f in range(len(WINDOWS))}

    def groups_for(self, index, workers):
        for start in range(0, self.groups, 256):
            yield from range(start + index, min(start + 256, self.groups), workers)

    def cell(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError("ordinal outside r15")
        index, arm = divmod(ordinal, len(ARMS))
        point = self.plan.points[index]
        n, tick, top, combo, family, window, share = coordinate(point)
        sample, cost, delay = ARMS[arm]
        return dict(anchor=point[0], lookback=n, threshold=tick/320, top_k=top,
                    **{"combination" if len(combo) >= 7 else "modules": combo},
                    z28_factor=(family, window, share), sample=sample, cost=cost, delay=delay,
                    representative=point in self.representatives)


def trees():
    base = tree_factory("coin")
    _, handles = build_registry((CloseFactor, FundingCarry, Blend))

    @lru_cache(maxsize=64)
    def build(n, threshold, top, combo, spec):
        tree = base(dict(lookback=n, threshold=threshold, top_k=top,
                         **{"combination" if len(combo) >= 7 else "modules": combo}))
        edges = dict(tree.children)
        family, window, share = spec
        if family == 3:
            factor = make_node(handles[FundingCarry.name], dict(window=window))
        else:
            factor = make_node(handles[CloseFactor.name], dict(family=family, window=window))
        edges["score"] = factor if share == 4 else make_node(
            handles[Blend.name], dict(share=share), (("factor", factor), ("momentum", edges["score"])))
        return make_node(tree.module, tree.params, tuple(sorted(edges.items())))

    def tree(cell):
        return build(cell["lookback"], cell["threshold"], cell["top_k"],
                     tuple(cell.get("combination") or cell.get("modules", ())), tuple(cell["z28_factor"]))

    return tree


class Evaluator(k3.Evaluator):
    def __call__(self, cell):
        nav, _, result = self.run(cell)
        score = self.score(nav, result)
        if cell["representative"] and cell["sample"] == "full" and cell["cost"] == cell["delay"] == 1:
            pair = pd.concat([nav, self.benchmarks["BTC"]], axis=1).dropna().pct_change().iloc[1:]
            score["paired_btc_daily"] = ((1 + pair.iloc[:, 0]) / (1 + pair.iloc[:, 1]) - 1).tolist()
        return score


def load_run(grid, budget, *, inputs):
    panels, benches, labels, primary = inputs
    for panel, views in panels.values():
        views.cache = ViewCache(len(panel.dates))
    evaluator = Evaluator("coin", panels, benches, labels, primary, trees(), k3.FEES["coin"])
    fingerprints = {}
    for sample in SAMPLES:
        panel, views, start, stop = evaluator.segment({"sample": sample})
        fingerprints[sample] = k3.fingerprint(panel, views, benches, start, stop)
    versions = k3.versions_for("coin")
    version = source_hash(Path(__file__), k3.ROOT)
    versions = replace(versions, validation=replace(versions.validation, name="z28/r15", version=version))
    return Run(grid, evaluator, versions, fingerprints, budget)
