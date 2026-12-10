"""Bind cash-weight settings to the K3 TRAIN evaluator and checkpoint schema."""
from dataclasses import replace
from bisect import bisect_right
from itertools import accumulate
from functools import lru_cache
from itertools import islice
from pathlib import Path

import pandas as pd

from k2_compose import build_registry, make_node
from k3_hash import source_hash
from rm0_contract import ParamAxis
from rm1b_nav import _naive_daily
from z8_k3_worker import Grid as BaseGrid, Run, ViewCache, k3
from z17_tree import tree_factory
from z21_cashweight import BuyHold, CashWeight, exposure
from z21_design import ARMS, GROUP_SIZE, RUNS, base_cell, capacity, settings
from z21_exec import execute

FAMILIES = ("unit", *RUNS["r7a"], *RUNS["r7b"])


class Plan:
    def __init__(self, name, count):
        self.name, self.count = name, count
        self.points = tuple(islice(settings(name), count))

    def declaration(self):
        return {"z21_run": self.name, "z21_count": self.count}


class Grid(BaseGrid):
    def __init__(self, name, count):
        super().__init__("coin", 1, group_size=GROUP_SIZE)
        if type(count) is not int or not 1 <= count <= capacity(name):
            raise ValueError("invalid Z21 settings count")
        self.plan = Plan(name, count)
        self.ends = tuple(accumulate(5 if base == 5 else 7 for base, _ in self.plan.points))
        self.total = self.ends[-1]
        self.groups = -(-self.total // self.group_size)

    def cell(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError("ordinal outside Z21 grid")
        index = bisect_right(self.ends, ordinal)
        arm = ordinal - (self.ends[index - 1] if index else 0)
        base, point = self.plan.points[index]
        sample, cost, delay = ARMS[arm]
        return dict(base=base, overlay=point, sample=sample, cost=cost, delay=delay,
                    representative=index < int(self.plan.name == "r7a") + 6 * len(RUNS[self.plan.name]))

    def groups_for(self, index, workers):
        # Contiguous blocks of 256 parts are drained in priority order.
        for block in range(0, self.groups, 256):
            yield from range(block + index, min(block + 256, self.groups), workers)


def trees():
    _, handles = build_registry((CashWeight, BuyHold))
    base = tree_factory("coin")
    handle = handles[CashWeight.name]
    axes = {"family": ParamAxis(0, 5, 1, int), "window": ParamAxis(0, 180, 1, int),
            "tick": ParamAxis(-22, 70, 1, int), "smooth": ParamAxis(0, 34, 1, int),
            "steps": ParamAxis(0, 4, 1, int)}
    handle = replace(handle, param_axes=axes)

    @lru_cache(maxsize=64)
    def underlying(i):
        return make_node(handles[BuyHold.name], {}) if i == 5 else base(base_cell(i))

    @lru_cache(maxsize=64)
    def identity(i, p):
        family, *numbers = p
        raw = dict(zip(axes, [FAMILIES.index(family), *numbers], strict=True))
        return make_node(handle, raw, (("base", underlying(i)),))

    return underlying, lambda c: identity(c["base"], tuple(c["overlay"]))


class Evaluator(k3.Evaluator):
    def __init__(self, inputs):
        panels, benches, labels, primary = inputs
        for panel, views in panels.values():
            views.cache = ViewCache(len(panel.dates) + 1)
        underlying, tree = trees()
        super().__init__("coin", panels, benches, labels, primary, tree, k3.FEES["coin"])
        self.underlying = underlying
        panel = panels["full"][0]
        if "BTCUSDT" not in panel.symbols:
            raise ValueError("BTCUSDT missing from execution universe")
        self.prices = benches["BTC"].reindex(_naive_daily(panel.dates)).to_numpy()
        self.overlay = lru_cache(maxsize=64)(lambda point: exposure(self.prices, point))

    def segment(self, cell):
        if cell.get("base") == 5 and cell["sample"].startswith("symbol_"):
            return super().segment({"sample": "full"})
        return super().segment(cell)

    def run(self, cell):
        panel, views, start, end = self.segment(cell)
        result, tape = execute(self.underlying(cell["base"]), panel, views, self.fees,
                               exposure=self.overlay(tuple(cell["overlay"])),
                               start=start, stop=end, delay=cell["delay"], cost=cell["cost"])
        dates = _naive_daily(panel.dates[start:end+1])
        nav = pd.Series(result.nav[0, start:end+1].copy(), index=dates)
        if end == len(panel.dates) - 1:
            nav.iloc[-2] = nav.iloc[-1]
            nav = nav.iloc[:-1]
        return nav, tape, result

    def __call__(self, cell):
        nav, tape, result = self.run(cell)
        score = self.score(nav, result)
        if cell["representative"] and cell["sample"] == "full" and cell["cost"] == cell["delay"] == 1:
            pair = pd.concat([nav, self.benchmarks["BTC"]], axis=1).dropna().pct_change().iloc[1:]
            score["paired_btc_daily"] = ((1 + pair.iloc[:, 0]) / (1 + pair.iloc[:, 1]) - 1).tolist()
        factors = self.overlay(tuple(cell["overlay"]))
        score["mean_target_exposure"] = float(sum(factors[d] for d in tape) / len(tape)) if tape else 0.
        return score


def load_run(grid, budget, *, inputs):
    evaluator = Evaluator(inputs)
    fingerprints = {}
    for sample, *_ in ARMS:
        panel, views, start, stop = evaluator.segment({"sample": sample})
        fingerprints[sample] = k3.fingerprint(panel, views, evaluator.benchmarks, start, stop)
    # BTC controls use identical symbol-universe rows. Scenario identity is still
    # explicit through the distinct pinned symbol-sample fingerprint.
    versions = k3.versions_for("coin")
    versions = replace(versions, validation=replace(versions.validation, name="z21-cashweight/v1",
                        version=source_hash(Path(__file__), k3.ROOT)))
    return Run(grid, evaluator, versions, fingerprints, budget)
