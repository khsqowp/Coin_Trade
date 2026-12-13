"""Select intraday lifts of Z24's underlying cross-round KEEP neighborhoods."""
from collections import defaultdict
from math import isfinite

from ba5_common import encode
from z24_design import load_evidence
from z26_worker import CLOCKS


def candidates(momentum):
    bands = defaultdict(dict)
    for (days, tick, top, family), records in momentum.items():
        if (not 5 <= days <= 60 or len(family) != 8 or family[0] != "k2_momentum"
                or not 1 <= top <= 10):
            continue
        bands[days, top, family][tick] = records
    eligible = []
    for (days, top, family), band in bands.items():
        old = {tick: row["r6"] for tick, row in band.items() if "r6" in row}
        recent = {}
        for tick, row in band.items():
            if row.get("r9", (None, None))[1] != "KEEP" or any(v[1] != "KEEP" for v in row.values()):
                continue
            near = [t for t in range(tick - 8, tick + 9) if t in old]
            if not near:
                continue
            distance = min(abs(t - tick) for t in near)
            tied = [old[t] for t in near if abs(t - tick) == distance]
            if any(row[1] != "KEEP" for row in tied):
                continue
            values = [*row["r9"][2], *(v for r in tied for v in r[2])]
            if not values or not all(isfinite(v) for v in values):
                raise ValueError("invalid KEEP evidence margin")
            width = sum(old[t][1] == "KEEP" for t in near)
            recent[tick] = min(values), width
        for tick, rank in recent.items():
            point = days, tick, top, *family[1:]
            eligible.append((*rank, point))
            if tick + 2 in recent and tick + 1 not in band:
                other = recent[tick + 2]
                middle = days, tick + 1, top, *family[1:]
                eligible.append((min(rank[0], other[0]), min(rank[1], other[1]), middle))
    eligible.sort(key=lambda p: (-p[0], -p[1], encode(p[2])))
    return [point for _, _, point in eligible]


def decision_hours(period, session):
    return tuple(hour for hour in range(0, 24, period) if session == -1 or hour // 8 == session)


def unique_clocks():
    seen = set()
    for minutes, period, session in CLOCKS:
        key = minutes, decision_hours(period, session)
        if key not in seen:
            seen.add(key)
            yield minutes, period, session


def select():
    momentum, _ = load_evidence()
    bases = candidates(momentum)
    if not bases or len(set(bases)) != len(bases):
        raise ValueError("empty or repeated cross-round KEEP coordinates")
    return [[*clock, *point] for point in bases for clock in unique_clocks()], len(bases)
