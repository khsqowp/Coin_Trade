"""Fixed daily r16 hedge coordinates and K3-compatible score evidence."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import json
import re
from zipfile import ZipFile

import numpy as np
import pandas as pd

from ba5_common import data, digest, encode
from k3_hash import source_hash
from rm0_contract import ModuleNode, ModuleRegistry, ParamAxis, Slot
from rm1b_nav import _naive_daily
from z8_k3_worker import ARMS, SAMPLES, Grid as BaseGrid, Run, k3
from z29_exec import execute, overlay
from z29_stats import intersection_p

TARGETS = "z29_targets.npz"
TARGET_CAP = 64 * 1024**2
MA = tuple(range(20, 261, 5))
VOL = (5, 10, 15, 20, 30)
SPIKE = (100, 110, 125, 150, 200)
TRIM = (0, 25, 50, 75, 100)
HEDGE = (0, 25, 50, 100)
MAX_SETTINGS = 600_000


def root():
    return data("cache/z29_20261214")


def coordinate(point, count):
    if len(point) != 6 or any(type(i) is not int for i in point):
        raise ValueError("malformed hedge coordinate")
    base, ma, vol, spike, trim, hedge = point
    if not 0 <= base < count or trim not in TRIM or hedge not in HEDGE:
        raise ValueError("unknown base or allocation")
    if (ma, vol, spike) == (0, 0, 0):
        if trim or not hedge:
            raise ValueError("constant hedge requires positive short and no trim")
    elif (ma not in MA or vol not in VOL or spike not in SPIKE
          or not (trim or hedge) or (hedge == 100 and trim)):
        raise ValueError("invalid or equivalent gated hedge")
    return tuple(point)


class Plan:
    def __init__(self, points, roster):
        if (not 1 <= len(roster) <= 48 or roster != sorted(set(roster))
                or any(not re.fullmatch("[0-9a-f]{64}", cid) for cid in roster)):
            raise ValueError("invalid KEEP source roster")
        self.roster = tuple(roster)
        self.points = tuple(coordinate(point, len(roster)) for point in points)
        if not 1 <= len(self.points) <= MAX_SETTINGS or len(set(self.points)) != len(self.points):
            raise ValueError("invalid or repeated hedge points")

    def declaration(self):
        return dict(run_id="r16", settings=len(self.points),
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
            raise IndexError("ordinal outside r16")
        i, arm = divmod(ordinal, len(ARMS))
        base, ma, vol, spike, trim, hedge = self.plan.points[i]
        sample, cost, delay = ARMS[arm]
        return dict(portfolio="z29/r16", base=base, representative=self.plan.roster[base],
                    ma=ma, vol=vol, spike=spike, trim=trim, hedge=hedge,
                    sample=sample, cost=cost, delay=delay)


class Regimes:
    def __init__(self, close):
        close = pd.Series(close)
        relative = np.log(close).diff()
        prior = relative.rolling(120).std().shift(1)
        self.weak = {ma: (close < close.rolling(ma).mean()).to_numpy() for ma in MA}
        self.spike = {vol: (relative.rolling(vol).std() / prior).to_numpy() for vol in VOL}
        self.always = np.isfinite(close.to_numpy())

    def mask(self, ma, vol, spike):
        if ma == 0:
            return self.always
        return self.weak[ma] & (self.spike[vol] >= spike / 100)


class HedgeTargets:
    name = "z29_signed_um_targets"
    version = "1"
    slot = Slot.SIZING
    requires_fields = ()
    warmup = 0
    param_axes = dict(base=ParamAxis(0, 47, 1, int), ma=ParamAxis(0, 260, 5, int),
                      vol=ParamAxis(0, 30, 5, int), spike=ParamAxis(0, 200, 5, int),
                      trim=ParamAxis(0, 100, 25, int), hedge=ParamAxis(0, 100, 25, int))

    def evaluate(self, view, params, inputs):
        raise RuntimeError("signed UM operator requires the r16 adapter")


def load_targets(raw, pin, segments, size):
    if len(raw) > TARGET_CAP or digest(raw) != pin:
        raise ValueError("frozen target SHA differs")
    names = {f"arm{i}.npy": size * panel.opens.size * 8
             for i, (panel, _, _, _) in enumerate(segments)}
    with ZipFile(BytesIO(raw)) as archive:
        members = archive.infolist()
        if (len(members) != len(names) or {f.filename for f in members} != set(names)
                or any(not names[f.filename] <= f.file_size <= names[f.filename]+4096
                       for f in members)):
            raise ValueError("invalid expanded target archive")
    with np.load(BytesIO(raw), allow_pickle=False) as arrays:
        paths = tuple(arrays[f"arm{i}"] for i in range(len(ARMS)))
    for path, (panel, _, _, _) in zip(paths, segments, strict=True):
        if (path.dtype != np.float64 or path.shape != (size, *panel.opens.shape)
                or not np.isfinite(path).all() or (path < 0).any()
                or (path.sum(axis=2) > 1+1e-12).any() or np.any(path * ~panel.eligible)):
            raise ValueError("invalid frozen long tape")
    return paths


def bear_2022(nav, benchmark):
    pair = pd.concat([nav.rename("strategy"), benchmark.rename("btc")], axis=1).dropna()
    returns = pair.pct_change().iloc[1:]
    cuts = returns.loc[returns.index.year == 2022]
    if cuts.empty:
        return None
    result = {}
    for label in cuts:
        growth = np.r_[1., (1 + cuts[label]).cumprod().to_numpy()]
        result[label] = float(growth[-1]-1)
        result[f"{label}_drawdown"] = float((1-growth/np.maximum.accumulate(growth)).max())
    result["excess"] = result["strategy"] - result["btc"]
    result["drawdown_improvement"] = result["btc_drawdown"] - result["strategy_drawdown"]
    return result


class Evaluator(k3.Evaluator):
    def __init__(self, grid, inputs, targets, pin):
        panels, benches, labels, primary = inputs
        super().__init__("coin", panels, benches, labels, primary, self.tree_for, k3.FEES["coin"])
        full, views = panels["full"]
        self.btc = full.symbols.index("BTCUSDT")
        self.regimes = Regimes(views.values["close"][:, self.btc])
        segments = [self.segment({"sample": sample}) for sample, _, _ in ARMS]
        self.paths = load_targets(targets, pin, segments, len(grid.plan.roster))
        self.segments = []
        for panel, _, start, end in segments:
            eligible = panel.eligible.copy()
            eligible[:, self.btc] = full.eligible[:, self.btc]
            self.segments.append((replace(panel, eligible=eligible), start, end))
        self.low = np.fmin(views.values["low"], np.minimum(full.opens, full.closes))
        self.high = np.fmax(views.values["high"], np.maximum(full.opens, full.closes))
        logic = source_hash(Path(__file__), k3.ROOT)
        binding = digest(encode([logic, grid.plan.roster, pin]))
        self.module = replace(ModuleRegistry().register(HedgeTargets()), code_hash=binding)

    def tree_for(self, cell):
        return ModuleNode(self.module, {key: cell[key] for key in HedgeTargets.param_axes})

    def __call__(self, cell):
        sample, cost, delay = (cell[k] for k in ("sample", "cost", "delay"))
        arm = ARMS.index((sample, cost, delay))
        panel, start, end = self.segments[arm]
        mask = self.regimes.mask(*(cell[k] for k in ("ma", "vol", "spike")))
        targets = overlay(self.paths[arm][cell["base"]], mask, self.btc,
                          cell["trim"]/100, cell["hedge"]/100, panel.eligible)
        result = execute(targets, panel, self.low, self.high, self.fees,
                         delay=delay, cost=cost, start=start, stop=end)
        nav = pd.Series(result.nav[0, start:end+1].copy(),
                        index=_naive_daily(panel.dates[start:end+1]))
        if end == len(panel.dates)-1:
            nav.iloc[-2] = nav.iloc[-1]
            nav = nav.iloc[:-1]
        score = self.score(nav, result)
        score["bear_2022"] = bear_2022(nav, self.benchmarks["BTC"])
        score["short_target_days"] = int((targets[start:end-delay, self.btc] < 0).sum())
        if arm == 0:
            score["hac_intersection_p"] = intersection_p(nav, self.benchmarks)
        return score


class HedgeRun(Run):
    def _identity_tree(self, key):
        return self.evaluate.tree_for(json.loads(key))


def load_run(grid, budget, *, inputs, targets, pin):
    evaluator = Evaluator(grid, inputs, targets, pin)
    fingerprints = {}
    for sample in SAMPLES:
        panel, views, start, stop = evaluator.segment({"sample": sample})
        fingerprints[sample] = k3.fingerprint(panel, views, evaluator.benchmarks, start, stop)
    versions = k3.versions_for("coin")
    versions = replace(versions, validation=replace(versions.validation, name="z29/r16",
                       version=evaluator.module.code_hash))
    return HedgeRun(grid, evaluator, versions, fingerprints, budget)
