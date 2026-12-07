"""Y3 staged search with conditional axes and integer-aware refinement.

Gate axes (named by some active_if) are enumerated at their declared lattice and never
refined. Each gate assignment defines an active set of free axes; a box is searched only
inside one gate assignment, so a plateau never crosses a change of active set. Cells omit
inactive keys, as RM0 does. Refinement: integer axes refine only to an integer step (a
non-divisible divisor keeps the coarser step); float axes refine by exact decimal division
until the dtype precision limit, where the coarser step is kept. Counts are checked
against rm3 Space in y3_test.py.
"""
from dataclasses import replace
from decimal import Decimal
from itertools import product

from ba6_surface import Surface
from rm0_contract import _ordered_axes
from rm3_registry import Space
from s1_search import BudgetExhausted, _real, canonical

INTERFACE = "y3_axes/v1"


def refined_axis(axis, divisor):
    """Return axis with step/divisor when that keeps the grid on the declared lattice."""
    if divisor == 1 or axis.dtype is bool:
        return axis
    if axis.dtype is int:
        return replace(axis, step=axis.step // divisor) if axis.step % divisor == 0 else axis
    step = Decimal(str(axis.step)) / divisor
    return replace(axis, step=float(step)) if step * divisor == Decimal(str(axis.step)) else axis


def _fine(axis, divisor):
    """(axis, fell_back). Falls back to the declared axis when the dtype cannot hold the grid."""
    refined = refined_axis(axis, divisor)
    if refined is axis:
        return axis, divisor != 1
    try:
        list(refined.values())
    except ValueError:
        return axis, True
    return refined, False


def _split(ordered):
    gating = {key for axis in ordered.values() for key, _ in axis.active_if}
    return [n for n in ordered if n in gating], [n for n in ordered if n not in gating]


def gate_assignments(ordered, gates):
    """Every consistent assignment of the active gate axes, in dependency order."""
    def walk(index, gate):
        if index == len(gates):
            yield dict(gate)
            return
        name = gates[index]
        if not ordered[name].active(gate):
            yield from walk(index + 1, gate)
            return
        for value in ordered[name].values():
            yield from walk(index + 1, {**gate, name: value})
    yield from walk(0, {})


def _active_free(ordered, free, gate):
    return [name for name in free if ordered[name].active(gate)]


def enumerated_count(axes):
    """Cells the gate decomposition lists explicitly. Must equal rm3 Space.total."""
    ordered = _ordered_axes(axes)
    gates, free = _split(ordered)
    total = 0
    for gate in gate_assignments(ordered, gates):
        size = 1
        for name in _active_free(ordered, free, gate):
            size *= sum(1 for _ in ordered[name].values())
        total += size
    return total


def space_total(axes):
    return Space(axes).total


def _lattice(ordered, free, divisor):
    lattice, fallbacks = {}, []
    for name in free:
        lattice[name], fell_back = _fine(ordered[name], divisor)
        if fell_back:
            fallbacks.append(name)
    return lattice, sorted(fallbacks)


def _box(ordered, free, lattice, gate, center=None, radius=None):
    """Free-axis value lists for one gate. With a center, keep values within radius per axis."""
    box = {}
    for name in _active_free(ordered, free, gate):
        values = list(lattice[name].values())
        if center is not None:
            tol = 1e-9 * max(1.0, abs(center[name]))
            values = [v for v in values if abs(v - center[name]) <= radius[name] + tol]
        box[name] = values
    return box


def _evaluate(gate, box, recorder, min_excess, valid):
    """Evaluate every point of one box. Returns (scores keyed by coordinate, points)."""
    names = sorted(box)
    scores = {}
    for coord in product(*(range(len(box[name])) for name in names)):
        point = {name: box[name][i] for name, i in zip(names, coord)}
        excess = recorder({**gate, **point}).get("excess_vs_benchmark")
        scores[coord] = excess
        if _real(excess) and excess >= min_excess:
            valid.append({**gate, **point})
    return scores


def _hits(gate, box, scores, min_excess):
    """Plateau centers in one box. A box with no free axis has no neighbors and no plateau."""
    if not box:
        return []
    names = sorted(box)
    surface = Surface(box)
    hits = []
    for coord, value in scores.items():
        if not (_real(value) and value >= min_excess):
            continue
        report = surface.plateau(coord, scores)
        if report["pass"]:
            point = {name: box[name][i] for name, i in zip(names, coord)}
            hits.append({"gate": gate, "point": point, "params": {**gate, **point},
                         "excess": value, "plateau": report})
    return hits


def _dedupe(items):
    seen, out = set(), []
    for item in items:
        key = canonical(item["params"])
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def staged_search(axes, recorder, *, divisors=(1, 10), min_excess=0.0, max_seeds=20):
    """Coarse lattice over every gate, then local refinement around passing plateau centers.

    Each divisor must be a strict multiple of the previous one. Level k refines the declared
    step by divisors[k]; the next level's radius is the current level's step.
    """
    ordered = _ordered_axes(axes)
    gates, free = _split(ordered)
    if not divisors or divisors[0] != 1 or any(
            b <= a or b % a for a, b in zip(divisors, divisors[1:])):
        raise ValueError("divisors must start at 1 and be strict multiples")
    if type(max_seeds) is not int or max_seeds < 1:
        raise ValueError("max_seeds must be a positive int")
    lattices = [_lattice(ordered, free, d) for d in divisors]
    valid, stages = [], []
    seeds, radius = None, None
    status, stop = "COMPLETE", None
    try:
        for level, (lattice, fallbacks) in enumerate(lattices):
            before, found = recorder.cells, []
            if seeds is None:
                jobs = [(gate, None) for gate in gate_assignments(ordered, gates)]
            else:
                jobs = [(s["gate"], s["point"]) for s in seeds]
            for gate, center in jobs:
                box = _box(ordered, free, lattice, gate, center, radius)
                if any(not values for values in box.values()):
                    continue
                scores = _evaluate(gate, box, recorder, min_excess, valid)
                found.extend(_hits(gate, box, scores, min_excess))
            found = sorted(_dedupe(found),
                           key=lambda p: (-p["plateau"]["local_median"], canonical(p["params"])))
            steps = {name: lattice[name].step for name in free}
            stages.append({"level": level, "divisor": divisors[level], "steps": steps,
                           "dtype_or_integer_fallback": fallbacks,
                           "cells": recorder.cells - before, "plateaus": found})
            if not found:
                status, stop = "NO_PLATEAU", f"level {level}"
                break
            seeds = found[:max_seeds]
            radius = steps
    except BudgetExhausted as exc:
        status, stop = "BUDGET_EXHAUSTED", str(exc)
    finest = {name: (lattices[-1][0][name] if name in lattices[-1][0] else ordered[name])
              for name in ordered}
    return {"status": status, "stop": stop, "stages": stages,
            "final_plateaus": stages[-1]["plateaus"] if stages else [],
            "valid": valid, "cells": recorder.cells, "cpu_seconds": recorder.cpu_seconds,
            "search_space_total": space_total(finest)}


def full_enumeration(axes, recorder, *, min_excess=0.0):
    """Reference: every cell on the declared lattice, plateau-tested inside each gate box."""
    ordered = _ordered_axes(axes)
    gates, free = _split(ordered)
    lattice, _ = _lattice(ordered, free, 1)
    valid, plateaus, before = [], [], recorder.cells
    for gate in gate_assignments(ordered, gates):
        box = _box(ordered, free, lattice, gate)
        if any(not values for values in box.values()):
            continue
        scores = _evaluate(gate, box, recorder, min_excess, valid)
        plateaus.extend(_hits(gate, box, scores, min_excess))
    return {"plateaus": _dedupe(plateaus), "valid": valid, "cells": recorder.cells - before}


def agreement(staged, reference):
    """Jaccard overlap of plateau parameter sets; 1.0 when both are empty."""
    a = {canonical(p["params"]) for p in staged}
    b = {canonical(p["params"]) for p in reference}
    return 1.0 if not (a | b) else len(a & b) / len(a | b)
