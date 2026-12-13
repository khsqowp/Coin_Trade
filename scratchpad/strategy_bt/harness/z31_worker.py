"""Walk-forward interval K3 evaluator and 28-arm grid for Z31 (r18)."""
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import ndtr

from ba5_common import digest, encode
from k3_hash import source_hash
from z8_k3_worker import Grid as BaseGrid, Run, ViewCache, k3
from z23_worker import BTC, BREADTH
from z24_worker import Evaluator as Z24Evaluator
from z31_design import (ARMS, GROUP_SIZE, GROUPS, MAX_SETTINGS, RUN, SAMPLES,
                        SHARDS, TRAIN_CUTOFF, WINDOWS)


def hac_p(values, lag=20):
    arr = np.asarray(values, dtype=float)
    if len(arr) <= lag or not np.isfinite(arr).all():
        return 1.0
    centered = arr - arr.mean()
    var = float(centered @ centered) / len(arr)
    for k in range(1, lag + 1):
        var += 2.0 * (1.0 - k / (lag + 1)) * float(centered[k:] @ centered[:-k]) / len(arr)
    if var <= 0.0:
        return 1.0
    return float(ndtr(-arr.mean() * np.sqrt(len(arr) / var)))


def intersection_p(nav, benchmarks):
    pvalues = []
    for benchmark in benchmarks.values():
        pair = nav.to_frame("strategy").join(benchmark.rename("benchmark"), how="inner")
        if len(pair) <= 22:
            pvalues.append(1.0)
        else:
            pvalues.append(hac_p(np.diff(np.log(pair.strategy / pair.benchmark))))
    return max(pvalues)


def eval_defense(nav, benchmark):
    pair = pd.concat([nav.rename("strategy"), benchmark.rename("btc")], axis=1).dropna()
    if len(pair) < 3:
        return None
    returns = pair.pct_change().iloc[1:]
    out = {}
    for label in ("strategy", "btc"):
        growth = np.r_[1.0, (1.0 + returns[label]).cumprod().to_numpy()]
        out[f"{label}_return"] = float(growth[-1] - 1.0)
        out[f"{label}_mdd"] = float((1.0 - growth / np.maximum.accumulate(growth)).max())
    out["btc_excess_return"] = out["strategy_return"] - out["btc_return"]
    out["mdd_improvement"] = out["btc_mdd"] - out["strategy_mdd"]
    losses = returns.loc[returns["btc"] < 0]
    out["down_day_defense"] = (
        float(1.0 - losses["strategy"].sum() / losses["btc"].sum())
        if len(losses) and losses["btc"].sum() != 0 else None
    )
    out["days"] = int(len(returns))
    return out


def validate_point(point):
    if len(point) != 4:
        raise ValueError("malformed r18 setting")
    group_id, is_anchor, core, layers = point
    if type(group_id) is not int or not 0 <= group_id < len(GROUPS):
        raise ValueError("invalid r18 group id")
    if type(is_anchor) is not int or is_anchor not in (0, 1):
        raise ValueError("invalid r18 anchor flag")
    if len(core) != 4:
        raise ValueError("invalid r18 core tuple")
    n, tick, top, combo = core
    if (not all(type(x) is int for x in (n, tick, top))
            or not (5 <= n <= 60 and -640 <= tick <= 640 and 1 <= top <= 10)):
        raise ValueError("r18 core parameter outside bounds")
    combo = tuple(combo)
    norm_layers = tuple(tuple(layer) for layer in layers)
    if len(norm_layers) > 1:
        raise ValueError("r18 supports zero or single causal overlay layer")
    for layer in norm_layers:
        if len(layer) != 6:
            raise ValueError("invalid r18 overlay tuple")
        source, family, window, t4, smooth, steps = layer
        if source == "btc":
            valid_fams = BTC[1:]
        elif source == "breadth":
            valid_fams = BREADTH
        else:
            raise ValueError("invalid r18 overlay source")
        if (family not in valid_fams
                or not all(type(x) is int for x in (window, t4, smooth, steps))
                or not (10 <= window <= 60 and -88 <= t4 <= 320
                        and 1 <= smooth <= 8 and steps in (0, 2, 4))):
            raise ValueError("r18 overlay parameter outside bounds")
    return group_id, is_anchor, (n, tick, top, combo), norm_layers


class Plan:
    def __init__(self, points):
        if not isinstance(points, (list, tuple)) or not 1 <= len(points) <= MAX_SETTINGS:
            raise ValueError("invalid r18 settings count")
        self.name = RUN
        self.points = tuple(validate_point(point) for point in points)
        seen = set()
        for _, _, core, layers in self.points:
            key = (core, layers)
            if key in seen:
                raise ValueError("duplicate r18 economic coordinate")
            seen.add(key)

    def declaration(self):
        return dict(run_id=self.name, points=len(self.points), sha256=digest(encode(self.points)))


class Grid(BaseGrid):
    def __init__(self, points):
        super().__init__("coin", 1, group_size=GROUP_SIZE)
        self.plan = Plan(points)
        self.total = len(self.plan.points) * len(ARMS)
        self.groups = -(-self.total // self.group_size)

    def groups_for(self, index, workers):
        for start in range(0, self.groups, SHARDS):
            yield from range(start + index, min(start + SHARDS, self.groups), workers)

    def cell(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError("ordinal outside r18")
        index, arm = divmod(ordinal, len(ARMS))
        group_id, is_anchor, (n, tick, top, combo), layers = self.plan.points[index]
        wf_window, universe, cost, delay = ARMS[arm]
        _, _, bounds = WINDOWS[wf_window]
        return dict(
            wf_funnel="z31/r18",
            wf_window=wf_window,
            wf_bounds=list(bounds),
            group=GROUPS[group_id],
            is_anchor=bool(is_anchor),
            lookback=n,
            threshold=tick / 320,
            top_k=top,
            **{"combination" if len(combo) >= 7 else "modules": combo},
            layers=layers,
            universe=universe,
            sample=f"{wf_window}:{universe}",
            cost=cost,
            delay=delay,
            representative=bool(is_anchor),
        )


class Evaluator(Z24Evaluator):
    """Conservative interval wrapper over existing K3/Z24 accounting (zero new accounting)."""

    def __init__(self, inputs):
        super().__init__(inputs)
        full_panel = inputs[0]["full"][0]
        last_date = str(full_panel.dates[-1].date())
        if last_date > TRAIN_CUTOFF:
            raise ValueError(f"panel exceeds coin TRAIN cutoff: {last_date}")
        for name, (start, stop, (expected_start, expected_end)) in WINDOWS.items():
            if not 0 <= start < stop < len(full_panel.dates):
                raise ValueError(f"invalid walk-forward indices for {name}")
            actual_start = str(full_panel.dates[start].date())
            actual_end_idx = stop - 1 if stop == len(full_panel.dates) - 1 else stop
            actual_end = str(full_panel.dates[actual_end_idx].date())
            if (actual_start, actual_end) != (expected_start, expected_end):
                raise ValueError(
                    f"window {name} calendar mismatch: {(actual_start, actual_end)} != "
                    f"{(expected_start, expected_end)}"
                )
            if actual_end > TRAIN_CUTOFF:
                raise ValueError(f"window {name} exceeds coin TRAIN cutoff")

    def segment(self, cell):
        sample = cell["sample"]
        if ":" not in sample:
            raise ValueError(f"r18 requires explicit walk-forward interval sample: {sample}")
        wf_window, universe = sample.split(":", 1)
        if wf_window not in WINDOWS or universe not in ("full", "symbol_0", "symbol_1"):
            raise ValueError(f"invalid walk-forward sample: {sample}")
        start, stop, (_, expected_end) = WINDOWS[wf_window]
        panel, views = self.panels[universe]
        if not 0 <= start < stop < len(panel.dates):
            raise ValueError("walk-forward bounds outside panel")
        if str(panel.dates[stop].date()) > TRAIN_CUTOFF or expected_end > TRAIN_CUTOFF:
            raise ValueError("walk-forward interval exceeds coin TRAIN cutoff")
        return panel, views, start, stop

    def __call__(self, cell):
        nav, _, result = self.run(cell)
        score = self.score(nav, result)
        wf_window = cell["wf_window"]
        phase = "sel" if wf_window.endswith("_sel") else "eval"
        score["wf_window"] = wf_window
        score["wf_phase"] = phase
        score["wf_defense"] = eval_defense(nav, self.benchmarks["BTC"])
        if phase == "eval":
            score["hac_intersection_p"] = intersection_p(nav, self.benchmarks)
            if (cell["is_anchor"] and cell["universe"] == "full"
                    and cell["cost"] == 1 and cell["delay"] == 1):
                pair = pd.concat([nav, self.benchmarks["BTC"]], axis=1).dropna().pct_change().iloc[1:]
                score["paired_btc_daily"] = ((1 + pair.iloc[:, 0]) / (1 + pair.iloc[:, 1]) - 1).tolist()
        return score


def load_run(grid, budget, *, inputs):
    panels, benches, labels, primary = inputs
    for panel, views in panels.values():
        views.cache = ViewCache(len(panel.dates))
    evaluator = Evaluator(inputs)
    fingerprints = {}
    for sample in SAMPLES:
        panel, views, start, stop = evaluator.segment({"sample": sample})
        fingerprints[sample] = k3.fingerprint(panel, views, evaluator.benchmarks, start, stop)
    if len(set(fingerprints.values())) != len(SAMPLES):
        raise ValueError("walk-forward interval fingerprints must be unique")
    versions = k3.versions_for("coin")
    paths = (Path(__file__), Path(__file__).with_name("z31_design.py"))
    version = digest(encode([source_hash(path, k3.ROOT) for path in paths]))
    versions = replace(
        versions,
        validation=replace(versions.validation, name="z31/r18", version=version),
    )
    return Run(grid, evaluator, versions, fingerprints, budget)
