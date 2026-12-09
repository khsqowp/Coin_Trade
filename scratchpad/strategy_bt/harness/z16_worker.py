"""Bind the r4 grid to the existing Z8 evaluator and canonical identity."""
from dataclasses import replace
from pathlib import Path

from ba5_common import data
from k3_hash import source_hash
from rm3_registry import Space
from z8_k3_worker import ARMS, AXES, SAMPLES, Grid as Z8Grid, Run, ViewCache, k3
from z16_plan import Plan
from z16_tree import tree_factory


class Grid(Z8Grid):
    def __init__(self, market, count, *, axes, arms, allocation):
        # Let Z8 validate the legacy metadata and initialize inherited methods.
        super().__init__(market, 1, axes=axes, arms=arms)
        if (self.arms != ARMS or self.space.declaration() != Space(AXES).declaration()
                or set(allocation) != {"precision_cells", "expansion_cells"}):
            raise ValueError("invalid r4 grid metadata")
        self.plan = Plan(market, **allocation, modules=self.modules)
        if type(count) is not int or count != self.plan.fine_cells + self.plan.broad_cells:
            raise ValueError("r4 count differs from allocation")
        self.total = count
        self.groups = -(-count // self.group_size)


def load_run(grid, budget, *, inputs):
    data(".")
    budget.check()
    market = grid.market
    panels, benches, labels, primary = inputs
    for panel, views in panels.values():
        views.cache = ViewCache(len(panel.dates))
    evaluator = k3.Evaluator(market, panels, benches, labels, primary, tree_factory(market),
                             k3.FEES[market], start=253 if market == "us" else 0)
    fingerprints = {}
    for sample in SAMPLES:
        panel, views, start, stop = evaluator.segment({"sample": sample})
        fingerprints[sample] = k3.fingerprint(panel, views, benches, start, stop)
    versions = k3.versions_for(market)
    version = source_hash(Path(__file__), k3.ROOT)
    versions = replace(versions, validation=replace(
        versions.validation, name="z16-k3-train/r4", version=version))
    return Run(grid, evaluator, versions, fingerprints, budget)
