"""Leave-one-out ablation over a flat module set, measured as benchmark-relative net return."""
import math
from typing import Iterable, Mapping

from s1_search import Recorder


def _excess(result, label):
    value = result.get("excess_vs_benchmark")
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"unscored ablation cell: {label}")
    return float(value)


def ablate(modules, recorder: Recorder, *, tolerance: float) -> dict:
    """modules: name -> slot label, or an iterable of names. Contribution = full - without.

    ESSENTIAL when the contribution exceeds tolerance, HARMFUL when it is below minus tolerance,
    otherwise NEUTRAL. Each ablation is one admitted cell in the shared ledger.
    """
    slots = dict(modules) if isinstance(modules, Mapping) else {name: "" for name in modules}
    names = tuple(sorted(slots))
    if not names:
        raise ValueError("ablation needs at least one module")
    if type(tolerance) not in (int, float) or not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("tolerance must be a finite nonnegative number")
    full = _excess(recorder({"modules": list(names)}), "full tree")
    rows = []
    for name in names:
        rest = [other for other in names if other != name]
        without = _excess(recorder({"modules": rest}), f"without {name}")
        contribution = full - without
        if contribution > tolerance:
            verdict = "ESSENTIAL"
        elif contribution < -tolerance:
            verdict = "HARMFUL"
        else:
            verdict = "NEUTRAL"
        rows.append({"module": name, "slot": slots[name], "excess_without": without,
                     "contribution": contribution, "verdict": verdict})
    return {"excess_full": full, "tolerance": tolerance, "rows": rows}
