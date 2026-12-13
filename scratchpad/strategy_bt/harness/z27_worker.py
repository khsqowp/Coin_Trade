"""Frozen ensemble coordinates and K3 target-path evaluation."""
from dataclasses import replace
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile

import numpy as np
import pandas as pd
from scipy.special import ndtr

from ba5_common import data, digest, encode
from k3_hash import source_hash
from rm0_contract import ModuleNode, ModuleRegistry, ParamAxis, Slot
from rm1b_nav import _naive_daily
from z8_k3_worker import ARMS, SAMPLES, Grid as BaseGrid, Run, k3
from z27_exec import execute

TARGETS = "z27_targets.npz"
TARGET_CAP = 64 * 1024**2
MAX_SETTINGS = 600_000


def root():
    return data("cache/z27_20261214")


def canonical(point, groups):
    mode, *members = point
    if (type(mode) is not int or not 0 <= mode <= 3 or not 2 <= len(members) <= 8
            or any(type(i) is not int or not 0 <= i < len(groups) for i in members)
            or members != sorted(set(members))):
        raise ValueError("invalid or noncanonical portfolio coordinate")
    if mode == 1:
        counts = [sum(groups[j] == groups[i] for j in members) for i in members]
        if min(counts) == max(counts):
            raise ValueError("cluster equal is equivalent to sleeve equal")
    return tuple(point)


class Plan:
    def __init__(self, points, roster):
        if (not 2 <= len(roster) <= 24 or any(
                not re.fullmatch("[0-9a-f]{64}", cid) or type(group) is not int
                or not 0 <= group < len(roster) for cid, group in roster)
                or [r[0] for r in roster] != sorted({r[0] for r in roster})):
            raise ValueError("invalid frozen representative roster")
        self.roster = tuple(map(tuple, roster))
        self.groups = tuple(group for _, group in roster)
        self.points = tuple(canonical(point, self.groups) for point in points)
        if not 1 <= len(self.points) <= MAX_SETTINGS or len(set(self.points)) != len(self.points):
            raise ValueError("invalid or repeated portfolio settings")

    def declaration(self):
        return dict(run_id="r14", settings=len(self.points),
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
            raise IndexError("ordinal outside r14")
        index, arm = divmod(ordinal, len(ARMS))
        mode, *members = self.plan.points[index]
        sample, cost, delay = ARMS[arm]
        return dict(portfolio="z27/r14", rule=mode, members=members,
                    representatives=[self.plan.roster[i][0] for i in members],
                    sample=sample, cost=cost, delay=delay)


def inverse(alpha):
    # One more day of lag than needed at the close. No decision sees its own daily return.
    sigma = pd.DataFrame(alpha.T).rolling(63, min_periods=20).std().shift(1).to_numpy()
    return (1 / np.maximum(sigma, .0025)).T


def coefficients(mode, groups, inverse_vol, regimes):
    size, days = inverse_vol.shape
    equal = np.full((size, 1), 1 / size)
    if mode == 0:
        return equal
    cluster = np.asarray([1 / (len(set(groups)) * groups.count(g)) for g in groups])[:, None]
    if mode == 1:
        return cluster
    ready = np.isfinite(inverse_vol).all(axis=0)
    scores = np.where(ready[None, :], inverse_vol, 1.)
    weighted = scores / scores.sum(axis=0)
    if mode == 2:
        return weighted
    return np.where(regimes == "bull", weighted, np.where(regimes == "bear", cluster, equal))


def allocate(paths, weights):
    result = np.einsum("id,idj->dj", np.broadcast_to(weights, paths.shape[:2]), paths)
    gross = result.sum(axis=1)
    result /= np.maximum(gross, 1.)[:, None]  # Roundoff at the unit gross cap.
    return result


def hac_p(values, lag=20):
    if len(values) <= lag:
        return 1.
    centered = values - values.mean()
    var = centered @ centered / len(values)
    for k in range(1, lag + 1):
        var += 2 * (1-k/(lag+1)) * (centered[k:] @ centered[:-k]) / len(values)
    return float(ndtr(-values.mean() * np.sqrt(len(values) / var))) if var > 0 else 1.


class PortfolioTargets:
    """RM0 identity for a frozen portfolio target operator."""

    name = "z27_portfolio_targets"
    version = "1"
    slot = Slot.SIZING
    requires_fields = ()
    warmup = 0
    param_axes = {"rule": ParamAxis(0, 3, 1, int),
                  **{f"m{i}": ParamAxis(-1, 23, 1, int) for i in range(8)}}

    def evaluate(self, view, params, inputs):
        raise RuntimeError("frozen targets require the r14 portfolio execution adapter")


class Evaluator(k3.Evaluator):
    def __init__(self, grid, inputs, targets, pin):
        panels, benches, labels, primary = inputs
        super().__init__("coin", panels, benches, labels, primary, self.tree_for, k3.FEES["coin"])
        self.groups = grid.plan.groups
        self.segments = [self.segment({"sample": sample}) for sample, _, _ in ARMS]
        full = panels["full"][0]
        self.regimes = labels.reindex(_naive_daily(full.dates)).shift(1).to_numpy()
        self.paths, self.iv = self.load_targets(targets, pin)
        logic = source_hash(Path(__file__), k3.ROOT)
        binding = digest(encode([logic, grid.plan.roster, pin]))
        # The identity node denotes the exact frozen target operator, with no K2 invocation.
        self.module = replace(ModuleRegistry().register(PortfolioTargets()), code_hash=binding)

    def load_targets(self, raw, pin):
        if len(raw) > TARGET_CAP or digest(raw) != pin:
            raise ValueError("frozen targets SHA differs")
        size, days = len(self.groups), len(self.regimes)
        expected = {"alpha.npy": size*days*8, **{
            f"arm{i}.npy": size*panel.opens.size*8
            for i, (panel, _, _, _) in enumerate(self.segments)}}
        with ZipFile(BytesIO(raw)) as archive:
            members = archive.infolist()
            if (len(members) != len(expected) or {info.filename for info in members} != set(expected)
                    or any(not expected[info.filename] <= info.file_size <= expected[info.filename]+4096
                           for info in members)):
                raise ValueError("unexpected expanded target archive dimensions")
        with np.load(BytesIO(raw), allow_pickle=False) as arrays:
            if set(arrays.files) != {"alpha", *(f"arm{i}" for i in range(len(ARMS)))}:
                raise ValueError("target fields differ")
            alpha = arrays["alpha"]
            if alpha.dtype != np.float64 or alpha.shape != (size, days) or np.isinf(alpha).any():
                raise ValueError("invalid frozen relative returns")
            paths = tuple(arrays[f"arm{i}"] for i in range(len(ARMS)))
        for path, (panel, _, start, end) in zip(paths, self.segments, strict=True):
            if (path.dtype != np.float64 or path.shape != (size, *panel.opens.shape)
                    or not np.isfinite(path).all() or (path < 0).any()
                    or (path.sum(axis=2) > 1 + 1e-12).any()
                    or np.any(path * ~panel.eligible[None, :, :])):
                raise ValueError("invalid or leveraged frozen target")
        return paths, inverse(alpha)

    def tree_for(self, cell):
        members = cell["members"] + [-1] * (8 - len(cell["members"]))
        return ModuleNode(self.module, dict(rule=cell["rule"],
                          **{f"m{i}": member for i, member in enumerate(members)}))

    def __call__(self, cell):
        sample, cost, delay = (cell[k] for k in ("sample", "cost", "delay"))
        arm = ARMS.index((sample, cost, delay))
        panel, _, start, end = self.segments[arm]
        members = cell["members"]
        weights = coefficients(cell["rule"], [self.groups[i] for i in members],
                               self.iv[members], self.regimes)
        targets = allocate(self.paths[arm][members], weights)
        result = execute(targets, panel, self.fees, delay=delay, cost=cost, start=start, stop=end)
        nav = pd.Series(result.nav[0, start:end+1].copy(), index=_naive_daily(panel.dates[start:end+1]))
        if end == len(panel.dates)-1:
            nav.iloc[-2] = nav.iloc[-1]
            nav = nav.iloc[:-1]
        score = self.score(nav, result)
        if arm == 0:
            pvalues = {}
            for name, benchmark in self.benchmarks.items():
                pair = nav.to_frame("strategy").join(benchmark.rename("benchmark"), how="inner")
                relative = np.diff(np.log(pair.strategy / pair.benchmark))
                pvalues[name] = hac_p(relative)
            score["hac_intersection_p"] = max(pvalues.values())
        return score


class PortfolioRun(Run):
    def _identity_tree(self, key):
        # The module hash is already pinned to source, targets and the frozen roster.
        import json
        return self.evaluate.tree_for(json.loads(key))


def load_run(grid, budget, *, inputs, targets, pin):
    evaluator = Evaluator(grid, inputs, targets, pin)
    fingerprints = {}
    for sample in SAMPLES:
        panel, views, start, stop = evaluator.segment({"sample": sample})
        fingerprints[sample] = k3.fingerprint(panel, views, evaluator.benchmarks, start, stop)
    versions = k3.versions_for("coin")
    versions = replace(versions, validation=replace(versions.validation, name="z27/r14",
                       version=evaluator.module.code_hash))
    return PortfolioRun(grid, evaluator, versions, fingerprints, budget)
