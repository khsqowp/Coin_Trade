"""Declared-axis adjacency and deterministic plateau representatives."""
from collections import defaultdict
from itertools import product
from statistics import median

from ba6_ingest import encode


def cohort(row):
    return (row["family_id"], row["plugin"], row["universe_mode"], row["start"], row["end"],
            row.get("fold"), row.get("stage"), row.get("window"),
            row["min_qvol_usd"], row["delist_haircut"])


class Surface:
    def __init__(self, axes):
        self.axes = {name: tuple(map(encode, values)) for name, values in sorted(axes.items())}
        if (not self.axes or any(not axis or len(set(axis)) != len(axis)
                                 for axis in self.axes.values())):
            raise ValueError("invalid declared parameter axes")
        self.positions = {name: {val: i for i, val in enumerate(axis)}
                          for name, axis in self.axes.items()}

    def coordinate(self, params):
        if self.axes.keys() != params.keys():
            raise ValueError("parameters do not match declared axes")
        return tuple(self.positions[name][encode(params[name])] for name in self.axes)

    def neighbors(self, coord):
        sizes = tuple(map(len, self.axes.values()))
        # The outer edge of a numeric grid with at least three points is not a plateau center.
        if any(n >= 3 and i in (0, n-1) for i, n in zip(coord, sizes)):
            return ()
        windows = [range(max(0, i-1), min(n, i+2)) for i, n in zip(coord, sizes)]
        return tuple(other for other in product(*windows) if other != coord)

    def plateau(self, coord, scores):
        center = scores[coord]
        neighbors = self.neighbors(coord)
        nearby = [scores.get(other) for other in neighbors]
        valid = [value for value in nearby if value is not None]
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
