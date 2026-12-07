"""Neighbor retention over N declared axes. Same rule as ba6_surface.Surface, any dimension.

A center passes when it is positive, interior on every axis, has at least two neighbors,
and at least 70 percent of its Chebyshev-1 neighbors keep >= 50 percent of its value
(and stay positive). The per-axis breakdown retests only the +/-1 steps along one axis.
"""
from itertools import product
import math

from s1_search import Recorder

RETAIN = 0.5
REQUIRED = 0.7


def _real(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def neighbor_retention(axes, center, recorder: Recorder, *, retain=RETAIN, required=REQUIRED):
    """axes: name -> sorted value list. center: params equal to values on those lists."""
    names = sorted(axes)
    if set(center) != set(names):
        raise ValueError("center must name every declared axis")
    coord = []
    for name in names:
        values = list(axes[name])
        if len(set(values)) != len(values) or center[name] not in values:
            raise ValueError(f"center value for {name} is not on its declared axis")
        coord.append(values.index(center[name]))
    sizes = [len(axes[name]) for name in names]

    def params_at(point):
        return {name: axes[name][i] for name, i in zip(names, point)}

    center_value = recorder(params_at(coord)).get("excess_vs_benchmark")
    edge = [name for name, i, n in zip(names, coord, sizes) if n >= 2 and i in (0, n - 1)]
    if edge:
        return {"pass": False, "reason": "edge", "edge_axes": edge, "center": center_value}
    windows = [range(i - 1, i + 2) for i in coord]
    neighbors = [point for point in product(*windows) if point != tuple(coord)]
    values = [recorder(params_at(point)).get("excess_vs_benchmark") for point in neighbors]
    retained = sum(_real(v) and v >= retain * center_value and v > 0 for v in values)
    passed = bool(_real(center_value) and center_value > 0 and len(neighbors) >= 2
                  and retained >= required * len(neighbors))
    per_axis = {}
    for k, name in enumerate(names):
        ones = []
        for delta in (-1, 1):
            point = list(coord)
            point[k] += delta
            if 0 <= point[k] < sizes[k]:
                ones.append(params_at(tuple(point)))
        kept = 0
        for cell in ones:
            value = recorder(cell).get('excess_vs_benchmark')
            kept += _real(value) and value >= retain * center_value and value > 0
        per_axis[name] = kept / len(ones) if ones else None
    weakest = min((name for name in names if per_axis[name] is not None),
                  key=lambda name: (per_axis[name], name), default=None)
    return {"pass": passed, "reason": None, "center": center_value, "neighbors": len(neighbors),
            "retained": retained, "retention": retained / len(neighbors), "per_axis": per_axis,
            "weakest_axis": weakest}
