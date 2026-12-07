"""Declared-axis adjacency and deterministic plateau representatives."""
from collections import defaultdict
from itertools import product
import math
from statistics import median

from ba6_ingest import encode


def _is_real_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _num_key(value):
    val = float(value)
    return 0.0 if val == 0.0 else val


def cohort(row):
    return (row["family_id"], row["plugin"], row["universe_mode"], row["start"], row["end"],
            row.get("fold"), row.get("stage"), row.get("window"),
            row["min_qvol_usd"], row["delist_haircut"])


class Surface:
    def __init__(self, axes):
        if not isinstance(axes, dict) or not axes:
            raise ValueError("invalid declared parameter axes")
        self.axes = {}
        self.numeric = {}
        self.declared_axes = {}
        self.positions = {}
        for name, values in sorted(axes.items()):
            if not isinstance(values, (list, tuple)) or not values:
                raise ValueError("invalid declared parameter axes")
            is_num = all(_is_real_number(v) for v in values)
            if is_num:
                ordered = sorted(values, key=float)
                keys = tuple(_num_key(v) for v in ordered)
            else:
                ordered = list(values)
                keys = tuple(encode(v) for v in ordered)
            if len(set(keys)) != len(keys):
                raise ValueError("invalid declared parameter axes")
            self.numeric[name] = is_num
            self.declared_axes[name] = ordered
            self.axes[name] = keys
            self.positions[name] = {val: i for i, val in enumerate(keys)}

    def coordinate(self, params):
        if self.axes.keys() != params.keys():
            raise ValueError("parameters do not match declared axes")
        coords = []
        for name in self.axes:
            val = params[name]
            if self.numeric[name]:
                if not _is_real_number(val):
                    raise ValueError(f"non-numeric value for numeric axis {name!r}")
                key = _num_key(val)
            else:
                key = encode(val)
            if key not in self.positions[name]:
                raise ValueError(f"parameter {name!r}={val!r} not in declared axis")
            coords.append(self.positions[name][key])
        return tuple(coords)

    def neighbors(self, coord):
        names = tuple(self.axes)
        sizes = tuple(len(self.axes[name]) for name in names)
        # Any outer edge of a numeric axis with >= 2 points (including 2x2 corners)
        # is not an interior plateau center.
        for i, n, name in zip(coord, sizes, names):
            if self.numeric[name] and n >= 2 and i in (0, n - 1):
                return ()
            if not self.numeric[name] and n >= 3 and i in (0, n - 1):
                return ()
        windows = [range(max(0, i-1), min(n, i+2)) for i, n in zip(coord, sizes)]
        return tuple(other for other in product(*windows) if other != coord)

    def plateau(self, coord, scores):
        center = scores.get(coord)
        neighbors = self.neighbors(coord)
        nearby = [scores.get(other) for other in neighbors]
        valid = [value for value in nearby if _is_real_number(value)]
        if not _is_real_number(center):
            return {
                "pass": False,
                "neighbors": len(neighbors),
                "observed_neighbors": len(valid),
                "retained_neighbors": 0,
                "local_median": median(valid) if valid else None,
            }
        retained = sum(value >= center * 0.5 and value > 0 for value in valid)
        return {
            "pass": bool(center > 0 and len(neighbors) >= 2
                         and retained * 10 >= 7 * len(neighbors)),
            "neighbors": len(neighbors),
            "observed_neighbors": len(valid),
            "retained_neighbors": retained,
            "local_median": median([center, *valid]),
        }

    def heatmap(self, scores):
        return [{"coordinate": point, "sharpe": score} for point, score in sorted(scores.items())]


def representatives(candidates):
    """Use breadth, neighborhood median and parameter order for each cohort."""
    groups = defaultdict(list)
    for candidate in candidates:
        groups[candidate["cohort"]].append(candidate)
    return sorted((min(group, key=lambda c: (-c["plateau"]["retained_neighbors"],
                                            -c["plateau"]["local_median"], c["coordinate"], c["id"]))
                   for group in groups.values()),
                  key=lambda c: (-c["plateau"]["retained_neighbors"],
                                 -c["plateau"]["local_median"], c["id"]))
