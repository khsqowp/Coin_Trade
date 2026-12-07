"""S1 staged search over RM0 axes, with a separate search budget and one trial ledger.

evaluate(cell) -> dict with excess_vs_benchmark (float or None), metrics, regime_metrics.
Optional keys: daily_excess (tape), data_failure (DATA_* code), cost_micros (int).
Every evaluated cell goes through Recorder, which admits it to a TrialLedger before
evaluation. Budget refusals happen before admission, so refused cells are not counted.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
import math
import random
import time
from typing import Callable, Mapping

from ba6_surface import Surface
from rm0_contract import FailureCode, ParamAxis, TrialLedger, TrialRecord, TrialState, _ordered_axes
from rm3_registry import Space

INTERFACE = "s1/v1"


class BudgetExhausted(RuntimeError):
    """Raised before admission, so the refused cell stays out of the denominator."""


@dataclass(frozen=True)
class Budget:
    """Search allowance in cells and CPU seconds. Separate from the SearchSpace size."""
    max_cells: int | None = None
    max_cpu_seconds: float | None = None

    def __post_init__(self):
        if self.max_cells is not None and (type(self.max_cells) is not int or self.max_cells < 0):
            raise ValueError("max_cells must be a nonnegative int or None")
        if self.max_cpu_seconds is not None and (
                type(self.max_cpu_seconds) not in (int, float) or not self.max_cpu_seconds >= 0):
            raise ValueError("max_cpu_seconds must be nonnegative or None")


def _normal(value):
    if isinstance(value, Mapping):
        return {str(key): _normal(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normal(item) for item in value]
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("non-finite cell value")
        return 0.0 if value == 0 else value
    return value


def canonical(value) -> str:
    return json.dumps(_normal(value), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False)


def cell_id(cell: Mapping) -> str:
    return sha256(canonical({"interface": INTERFACE, "cell": cell}).encode()).hexdigest()


def _real(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _record(cid, result, error, spent) -> TrialRecord:
    """Map one evaluation to a ledger row. Unscored or failed cells keep their admission."""
    if error is None and isinstance(result, Mapping):
        cost = result.get("cost_micros", 0)
        if type(cost) is not int or cost < 0:
            raise ValueError("cost_micros must be a nonnegative int")
        code = result.get("data_failure")
        if code is not None:
            code = FailureCode(code)
            if not code.value.startswith("DATA_"):
                raise ValueError("data_failure must be a DATA_ code")
            return TrialRecord(cid, TrialState.DATA_INSUFFICIENT, (code,), spent, cost)
        excess = result.get("excess_vs_benchmark")
        if _real(excess) and excess > 0:
            return TrialRecord(cid, TrialState.SCREENED, (), spent, cost)
        if _real(excess):
            return TrialRecord(cid, TrialState.FAILED, (FailureCode.BENCHMARK,), spent, cost)
    return TrialRecord(cid, TrialState.FAILED, (FailureCode.EXECUTION,), spent, 0)


class Recorder:
    """The only evaluation path: admit once, evaluate once, charge the budget, cache."""

    def __init__(self, evaluate: Callable[[dict], Mapping], *, ledger=None, budget=None,
                 clock=time.process_time):
        self.evaluate = evaluate
        self.ledger = ledger if ledger is not None else TrialLedger()
        self.budget = budget if budget is not None else Budget()
        self.clock = clock
        self.cache: dict[str, Mapping] = {}
        self.cells = 0
        self.cpu_seconds = 0.0

    def __call__(self, cell: Mapping) -> Mapping:
        cid = cell_id(cell)
        if cid in self.cache:
            return self.cache[cid]
        if self.budget.max_cells is not None and self.cells >= self.budget.max_cells:
            raise BudgetExhausted("cells")
        if self.budget.max_cpu_seconds is not None and self.cpu_seconds >= self.budget.max_cpu_seconds:
            raise BudgetExhausted("cpu")
        if self.ledger.admit(cid).state is not TrialState.UNTESTED:
            raise RuntimeError("cell already admitted by another recorder")
        start = self.clock()
        try:
            result, error = self.evaluate(dict(cell)), None
        except Exception as exc:  # an unscored admission stays in the denominator
            result, error = None, type(exc).__name__
        spent = max(0.0, self.clock() - start)
        self.cells += 1
        self.cpu_seconds += spent
        self.ledger.update(_record(cid, result, error, spent))
        cached = result if error is None and isinstance(result, Mapping) else {
            "excess_vs_benchmark": None, "error": error or "NOT_A_MAPPING"}
        self.cache[cid] = cached
        return cached


def unconditional(axes: Mapping[str, ParamAxis]) -> dict[str, ParamAxis]:
    ordered = _ordered_axes(axes)
    if any(axis.active_if for axis in ordered.values()):
        raise NotImplementedError("staged search needs unconditional axes; use rm3 Space to count conditional ones")
    return dict(ordered)


def refined_axis(axis: ParamAxis, divisor: int) -> ParamAxis:
    """Step divided by divisor. Integer axes cannot refine below step 1."""
    if axis.dtype is float:
        step = float(Decimal(str(axis.step)) / divisor)
    else:
        step = max(1, int(axis.step) // divisor)
    return replace(axis, step=step)


def _nearest(values, target):
    return min(range(len(values)), key=lambda i: abs(values[i] - target))


def _evaluate_box(box, recorder, min_excess, valid):
    names = sorted(box)
    scores = {}
    for coord in product(*(range(len(box[name])) for name in names)):
        params = {name: box[name][i] for name, i in zip(names, coord)}
        excess = recorder(params).get("excess_vs_benchmark")
        scores[coord] = excess
        if _real(excess) and excess >= min_excess:
            valid.append(params)
    return scores


def _plateaus(box, scores, coords):
    names = sorted(box)
    surface = Surface(box)
    found = []
    for coord in coords:
        report = surface.plateau(coord, scores)
        if report["pass"]:
            params = {name: box[name][i] for name, i in zip(names, coord)}
            found.append({"params": params, "excess": scores[coord], "plateau": report})
    return found


def _dedupe(items):
    seen, out = set(), []
    for item in items:
        key = canonical(item["params"])
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _box(center, radius, declared, divisor):
    """Fine values within one previous-level step of the center, per axis."""
    box = {}
    for name in sorted(declared):
        fine = refined_axis(declared[name], divisor)
        tol = 1e-9 * max(1.0, abs(center[name]))
        box[name] = [v for v in fine.values() if abs(v - center[name]) <= radius[name] + tol]
    return box


def staged_search(axes, recorder: Recorder, *, divisors=(1, 10), min_excess=0.0, max_seeds=20):
    """Coarse grid at declared steps, then refine only around passing plateau centers.

    divisors[k] divides the declared step at level k. Each stage evaluates a local box of
    fine cells around every seed and keeps only seeds whose center passes the plateau rule.
    """
    declared = unconditional(axes)
    names = sorted(declared)
    if not divisors or divisors[0] != 1 or list(divisors) != sorted(set(divisors)):
        raise ValueError("divisors must start at 1 and increase")
    if type(max_seeds) is not int or max_seeds < 1:
        raise ValueError("max_seeds must be a positive int")
    valid, stages = [], []
    centers, radius = None, None
    status, stop = "COMPLETE", None
    try:
        for level, divisor in enumerate(divisors):
            before = recorder.cells
            if level == 0:
                boxes = [{name: list(refined_axis(declared[name], 1).values()) for name in names}]
            else:
                boxes = [_box(center["params"], radius, declared, divisor) for center in centers]
            found = []
            for box in boxes:
                scores = _evaluate_box(box, recorder, min_excess, valid)
                coords = [c for c, x in scores.items() if _real(x) and x >= min_excess]
                found.extend(_plateaus(box, scores, coords))
            found = sorted(_dedupe(found),
                           key=lambda p: (-p["plateau"]["local_median"], canonical(p["params"])))
            step = {name: refined_axis(declared[name], divisor).step for name in names}
            stages.append({"level": level, "step": step, "cells": recorder.cells - before,
                           "plateaus": found})
            if not found:
                status, stop = "NO_PLATEAU", f"level {level}"
                break
            centers = found[:max_seeds]
            radius = step
    except BudgetExhausted as exc:
        status, stop = "BUDGET_EXHAUSTED", str(exc)
    finest = {name: refined_axis(declared[name], divisors[-1]) for name in names}
    return {"status": status, "stop": stop, "stages": stages,
            "final_plateaus": stages[-1]["plateaus"] if stages else [],
            "valid": valid, "cells": recorder.cells, "cpu_seconds": recorder.cpu_seconds,
            "ledger": recorder.ledger.summary(), "search_space_total": Space(finest).total}


def full_enumeration(axes, recorder: Recorder, *, min_excess=0.0):
    """Reference: every cell on the given lattice, plateau-tested at every screened cell."""
    declared = unconditional(axes)
    names = sorted(declared)
    box = {name: list(declared[name].values()) for name in names}
    valid = []
    scores = _evaluate_box(box, recorder, min_excess, valid)
    coords = [c for c, x in scores.items() if _real(x) and x >= min_excess]
    return {"plateaus": _plateaus(box, scores, coords), "valid": valid, "cells": len(scores)}


def agreement(staged_plateaus, reference_plateaus) -> float:
    """Jaccard overlap of plateau centers; 1.0 when both are empty."""
    a = {canonical(p["params"]) for p in staged_plateaus}
    b = {canonical(p["params"]) for p in reference_plateaus}
    return 1.0 if not (a | b) else len(a & b) / len(a | b)


def sample_audit(axes_fine, recorder: Recorder, staged_valid, *, declared_step, n, seed,
                 min_excess=0.0):
    """Uniform ordinal sample of the fine space. A valid cell is a miss when no staged-valid
    cell lies within one declared step on every axis."""
    space = Space(axes_fine)
    rng = random.Random(seed)
    names = sorted(declared_step)
    tol = {name: declared_step[name] * (1 + 1e-9) + 1e-12 for name in names}
    sampled_valid, misses, examples = 0, 0, []
    for _ in range(n):
        params = space.params_at(rng.randrange(space.total))
        excess = recorder(params).get("excess_vs_benchmark")
        if not (_real(excess) and excess >= min_excess):
            continue
        sampled_valid += 1
        covered = any(all(abs(params[k] - v[k]) <= tol[k] for k in names) for v in staged_valid)
        if not covered:
            misses += 1
            if len(examples) < 3:
                examples.append(params)
    return {"sampled": n, "sampled_valid": sampled_valid, "misses": misses,
            "miss_rate": misses / sampled_valid if sampled_valid else 0.0,
            "space_total": space.total, "examples": examples}
