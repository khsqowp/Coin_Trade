"""Evaluate frozen long-only daily trees with unchanged K3 execution."""
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from ba5_common import digest, encode
from k3_hash import source_hash
from z24_worker import Plan as PriorPlan
from z27_worker import hac_p
from z32_worker import RefinedTree
from z8_k3_worker import ARMS, SAMPLES, Grid as BaseGrid, Run, k3

START = 2
MAX_SETTINGS = 20_000


class Plan:
    def __init__(self, points):
        if not 1 <= len(points) <= MAX_SETTINGS:
            raise ValueError("candidate cap")
        self.points = tuple((n, tick, top, tuple(family), tuple(map(tuple, layers)))
                            for n, tick, top, family, layers in points)
        if len(set(self.points)) != len(self.points):
            raise ValueError("duplicate candidate")
        for n, tick, top, family, layers in self.points:
            if type(tick) is not int or not -1280 <= tick <= 1280:
                raise ValueError("invalid threshold")
            if any(type(layer[3]) is not int or not -176 <= layer[3] <= 640 for layer in layers):
                raise ValueError("invalid overlay threshold")
            PriorPlan([(3 if len(layers) == 2 else 1, (n, tick // 2, top, family),
                        tuple((s, f, w, t // 2, m, q) for s, f, w, t, m, q in layers))])

    def declaration(self):
        return dict(run_id="r21", points=len(self.points), sha256=digest(encode(self.points)))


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
        if not 0 <= ordinal < self.total:
            raise IndexError("outside r21 cell range")
        index, arm = divmod(ordinal, len(ARMS))
        n, tick, top, family, layers = self.plan.points[index]
        sample, cost, delay = ARMS[arm]
        return dict(lookback=n, threshold=tick / 640, top_k=top, layers=layers,
                    representative=False, sample=sample, cost=cost, delay=delay,
                    **{"combination" if len(family) >= 7 else "modules": family})


class Evaluator(RefinedTree):
    def __init__(self, inputs):
        super().__init__(inputs)
        self.start = START

    def __call__(self, cell):
        nav, _, result = self.run(cell)
        score = self.score(nav, result)
        if (cell["sample"], cell["cost"], cell["delay"]) == ARMS[0]:
            pvalues = {}
            for name, benchmark in self.benchmarks.items():
                pair = pd.concat([nav.rename("strategy"), benchmark.rename("benchmark")],
                                 axis=1, join="inner")
                log_relative = np.diff(np.log(pair.strategy / pair.benchmark))
                pvalues[name] = hac_p(log_relative)
                if name == "BTC":
                    score["paired_btc_daily"] = np.expm1(log_relative).tolist()
            score["hac_intersection_p"] = max(pvalues.values())
        return score


def load_run(grid, budget, inputs):
    evaluator = Evaluator(inputs)
    fingerprints = {}
    for sample in SAMPLES:
        panel, views, start, stop = evaluator.segment({"sample": sample})
        fingerprints[sample] = k3.fingerprint(panel, views, evaluator.benchmarks, start, stop)
    versions = k3.versions_for("coin")
    paths = (Path(__file__), Path(__file__).with_name("z34_inputs.py"))
    version = digest(encode([source_hash(path, k3.ROOT) for path in paths]))
    versions = replace(versions, validation=replace(versions.validation, name="z36/r21", version=version))
    return Run(grid, evaluator, versions, fingerprints, budget)
