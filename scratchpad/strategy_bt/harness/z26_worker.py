"""K2 horizons in elapsed time with the K3 intraday clock and daily evidence."""
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from ba5_common import digest, encode
from k2_compose import make_node
from k3_hash import source_hash
from rm0_contract import ParamAxis
from z15_modules import refined_handles
from z26_exec import execute
from z8_k3_worker import ARMS, SAMPLES, Grid as BaseGrid, Run, k3

PERIODS = (4, 8, 12, 24)
SESSIONS = (-1, 0, 1, 2)
ARCS = tuple((period, session) for period in PERIODS for session in SESSIONS
             if session == -1 or any(hour // 8 == session for hour in range(0, 24, period)))
# First eight points balance both bar sizes and all rebalance periods.
FIRST = ((60, 4, -1), (30, 8, 1), (60, 12, 1), (30, 24, 0),
         (30, 4, 2), (60, 8, 2), (30, 12, -1), (60, 24, -1))
CLOCKS = FIRST + tuple((m, *arc) for m in (30, 60) for arc in ARCS if (m, *arc) not in FIRST)


def decision_mask(dates, minutes, period, session):
    end = dates + pd.Timedelta(minutes=minutes)
    hour = end.hour.to_numpy()
    result = (end.minute.to_numpy() == 0) & (hour % period == 0)
    return result if session == -1 else result & (hour // 8 == session)


class Plan:
    def __init__(self, points):
        if not isinstance(points, list) or not 1 <= len(points) <= 100_000:
            raise ValueError("invalid r13 setting count")
        self.points = tuple(tuple(point) for point in points)
        if len(set(self.points)) != len(points):
            raise ValueError("duplicate r13 economics")
        for point in self.points:
            minutes, period, session, n, tick, top, sign, signal, stop, take, hold, mode, atr = point
            if ((minutes, period, session) not in CLOCKS
                    or not all(type(x) is int for x in (minutes, period, session, n, tick, top, sign, hold, mode))
                    or not 5 <= n <= 60 or not -640 <= tick <= 640 or not 1 <= top <= 10
                    or sign not in (-1, 1) or stop not in ("none", "fixed", "atr")
                    or type(signal) is not bool or type(take) is not bool or not 0 <= hold <= 30
                    or mode not in (0, 1) or type(atr) not in (int, float)
                    or (stop == "atr" and atr not in tuple(x/2 for x in range(2, 11)))
                    or (stop != "atr" and atr != 0)):
                raise ValueError("invalid r13 economic coordinate")

    def declaration(self):
        return dict(run_id="r13", points=len(self.points), sha256=digest(encode(self.points)))


class Grid(BaseGrid):
    def __init__(self, points):
        super().__init__("coin", 1, group_size=14)
        self.plan = Plan(points)
        self.total = len(self.plan.points) * len(ARMS)
        self.groups = -(-self.total // self.group_size)

    def cell(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError("ordinal outside r13")
        point, arm = divmod(ordinal, len(ARMS))
        minutes, period, session, n, tick, top, sign, signal, stop, take, hold, mode, atr = self.plan.points[point]
        sample, cost, delay = ARMS[arm]
        return dict(bar_minutes=minutes, rebalance_hours=period, utc_session=session,
                    lookback=n * (1440 // minutes), threshold=tick/320, top_k=top, sign=sign,
                    exit_signal=signal, stop=stop, take_profit=take,
                    hold_bars=hold * (1440 // minutes), sizing_mode=mode, atr_multiplier=atr,
                    sample=sample, cost=cost, delay=delay)

    def groups_for(self, shard, workers):
        for index in range(shard, 256, workers):
            yield from range(index, self.groups, 256)


def tree_factory():
    handles = refined_handles()
    for name, axis, low, high in (("momentum", "lookback", 1, 2880),
                                  ("atr_pct", "window", 1, 720),
                                  ("volatility", "window", 1, 960),
                                  ("holding_period", "max_bars", 1, 1440)):
        key = "k2_" + name
        handle = handles[key]
        handles[key] = replace(handle, param_axes={**handle.param_axes, axis: ParamAxis(low, high, 1, int)})
    key = "k2_entry_threshold"
    handle = handles[key]
    handles[key] = replace(handle, param_axes={"threshold": ParamAxis(-2., 2., .003125, float)})

    def node(name, params, **edges):
        return make_node(handles["k2_" + name], params, tuple(sorted(edges.items())))

    def tree(cell):
        scale = 1440 // cell["bar_minutes"]
        score = node("momentum", {"lookback": cell["lookback"], "sign": cell["sign"]})
        exits, edges = {}, {}
        if cell["exit_signal"]:
            exits["signal"] = node("exit_threshold", {"threshold": 0.}, score=score)
        if cell["stop"] == "atr":
            input_atr = node("atr_pct", {"window": 15 * scale, "sign": 1})
            exits["stop"] = node("stop_atr", {"mult": float(cell["atr_multiplier"])}, atr=input_atr)
        if cell["stop"] == "fixed":
            exits["stop"] = node("stop_fixed", {"pct": .06})
        if cell["take_profit"]:
            exits["take_profit"] = node("take_profit_fixed", {"pct": .12})
        if cell["hold_bars"]:
            exits["hold"] = node("holding_period", {"max_bars": cell["hold_bars"]})
        if exits:
            edges["exit"] = node("exit_or", {}, **exits)
        if cell["sizing_mode"]:
            edges["vol"] = node("volatility", {"window": 20 * scale, "sign": 1})
        entry = node("entry_threshold", {"threshold": cell["threshold"]}, score=score)
        return node("sizing_topk", {"k": cell["top_k"], "mode": cell["sizing_mode"]},
                    score=score, entry=entry, **edges)

    return tree


class Evaluator(k3.Evaluator):
    def __init__(self, inputs):
        panels, benchmarks, labels, primary = inputs
        super().__init__("coin", panels, benchmarks, labels, primary, tree_factory(), k3.FEES["coin"])

    def segment(self, cell):
        sample = cell["sample"]
        panel, views = self.panels[cell["bar_minutes"]][sample if sample.startswith("symbol_") else "full"]
        end = panel.dates.get_loc(pd.Timestamp("2023-11-01", tz="UTC"))
        middle = (end // (2 * (1440 // cell["bar_minutes"]))) * (1440 // cell["bar_minutes"])
        return panel, views, middle if sample == "time_late" else 0, middle if sample == "time_early" else end

    def run(self, cell):
        panel, views, start, end = self.segment(cell)
        minutes = cell["bar_minutes"]
        warmup = max(cell["lookback"], 15 * (1440 // minutes) if cell["stop"] == "atr" else 0,
                     20 * (1440 // minutes) if cell["sizing_mode"] else 0) + 1
        decisions = decision_mask(panel.dates, minutes, cell["rebalance_hours"], cell["utc_session"])
        decisions[:warmup - 1] = False
        result, tape = execute(self.tree_for(cell), panel, views, self.fees, decisions=decisions,
                               start=start, stop=end, delay=cell["delay"], cost=cell["cost"])
        stride = 1440 // minutes
        if start % stride or end % stride:
            raise ValueError("r13 scoring window must close at UTC midnight")
        values = result.nav[0, start + stride - 1:end:stride].copy()
        values[-1] = result.nav[0, end]
        index = panel.dates[start:end:stride].tz_localize(None)
        return pd.Series(values, index=index), tape, result

    def __call__(self, cell):
        nav, _, result = self.run(cell)
        return self.score(nav, result)


class ClockRun(Run):
    def __init__(self, grid, evaluator, versions, fingerprints, budget):
        super().__init__(grid, evaluator, versions, fingerprints, budget)

    def expected(self, ordinal):
        from rm0_contract import Scenario
        from rm3_registry import identify

        cell = self.grid.cell(ordinal)
        clock = (cell["bar_minutes"], cell["rebalance_hours"], cell["utc_session"])
        fingerprint = self.fingerprints[f"{clock}/{cell['sample']}"]
        scenario = Scenario(self.versions.cost.name, cell["cost"], cell["delay"])
        key = encode({k: v for k, v in cell.items() if k not in ("sample", "cost", "delay")})
        identity = identify(self.identity_tree(key), fingerprint, scenario, self.versions)
        from ba5_common import SCOPE
        return dict(ordinal=ordinal, cell_id=identity.v21, v2=identity.v2,
                    data_hash=fingerprint, cell=encode(cell).decode(), denominator=True,
                    scope=SCOPE, market="coin", versions=self.version_bytes)


def load_run(grid, budget, inputs):
    evaluator = Evaluator(inputs)
    fingerprints = {}
    for minutes in (30, 60):
        for sample in SAMPLES:
            panel, views, start, stop = evaluator.segment(dict(bar_minutes=minutes, sample=sample))
            base = k3.fingerprint(panel, views, evaluator.benchmarks, start, stop)
            for clock in CLOCKS:
                if clock[0] == minutes:
                    fingerprints[f"{clock}/{sample}"] = digest(encode(["z26/intraday", base, clock]))
    versions = k3.versions_for("coin")
    versions = replace(versions, validation=replace(versions.validation, name="z26/r13",
                       version=source_hash(Path(__file__), k3.ROOT)))
    return ClockRun(grid, evaluator, versions, fingerprints, budget)
