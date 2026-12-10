"""Generate only preregistered local refinements and exclude prior declarations."""
from collections import deque
from itertools import product
import json

from ba5_common import encode
from z12_standalone_run import read
from z15_modules import catalog
from z20_design import canonical, historic
from z20_plan import valid_family
from z21_design import PARAMETERS, SMOOTH, TICKS, WINDOWS
from z22_design import TICKS as BREADTH_TICKS
from z23_select import JOBS, prior, ranked, root
from z21_run import declaration as declare7
from z22_run import declaration as declare8
from z20_run import declaration as declare6

MAX_CELLS = 318750
DECLARE = dict(r6=declare6, r7a=declare7, r7b=declare7, r8=declare8)
ALLOWED = set(catalog("coin")) | {(), ("atr_stop",), ("inverse_vol",),
                                  ("atr_stop", "inverse_vol")}
OFFSETS = sorted(product(range(-4, 5), range(-16, 17), range(-1, 2)),
                 key=lambda p: (4*abs(p[0])+abs(p[1])+4*abs(p[2]), p))


def r9_key(p):
    n, doubled_tick, top, combo = p
    return canonical((n, doubled_tick, top, tuple(combo)))


def r9_families(combo):
    yield combo
    if len(combo) < 7:
        combo = ("k2_momentum", 1, False, "atr" if "atr_stop" in combo else "none",
                 False, False, int("inverse_vol" in combo))
    base = combo[:7]
    yield (*base[:6], 1-base[6], *combo[7:])
    if len(combo) == 9 and combo[7] == "atr":
        axis = (1, 1.5, 2, 2.5, 3, 4, 5)
        i = axis.index(combo[8])
        for value in axis[max(0, i-1):i+2]:
            yield base if value == 2 else (*base, "atr", value)
    if len(combo) == 9 and combo[7] == "hold":
        axis = (3, 5, 7, 10, 15, 20, 30)
        i = axis.index(combo[8])
        for value in axis[max(0, i-1):i+2]:
            yield base if value == 10 else (*base, "hold", value)


def nearby9(point):
    n, tick, top, combo = point
    families = tuple(dict.fromkeys(f for f in r9_families(tuple(combo)) if valid_family(f, ALLOWED)))
    for dn, dt, dk in OFFSETS:
        x, y, z = n+dn, 2*tick+dt, top+dk
        if 5 <= x <= 60 and -320 <= y <= 320 and 1 <= z <= 10:
            for f in families:
                yield x, y, z, f


def midpoints(value, axis, discrete):
    ordered = sorted(axis)
    i = ordered.index(value)
    adjacent = ordered[max(0, i-1):i+2]
    result = {value}
    for other in adjacent:
        m = (value + other) / 2
        result.add(int(m))
        if discrete and m != int(m):
            result.add(int(m)+1)
    return result


def nearby10(tagged):
    name, (base, (family, w, tick, smooth, steps)) = tagged
    source = "breadth" if name == "r8" else "btc"
    ws = WINDOWS[:12] if name == "r7b" else WINDOWS
    ticks = BREADTH_TICKS[family] if source == "breadth" else PARAMETERS.get(family, TICKS)
    stages = (0, 2, 4)
    i = stages.index(steps)
    candidates = product(midpoints(w, ws, True), midpoints(tick*2, [v*2 for v in ticks], False),
                         midpoints(smooth, SMOOTH, True), stages[max(0, i-1):i+2])
    for p in sorted(candidates, key=lambda p: (
            abs(p[0]-w)+abs(p[1]-2*tick)+abs(p[2]-smooth)+abs(p[3]-steps), p)):
        yield source, base, (family, *p)


def take(anchors, neighbors, old, coordinate, weight):
    seen = set()
    active = deque(map(neighbors, anchors))
    result = []
    cells = 0
    while active and cells < MAX_CELLS:
        iterator = active.popleft()
        for point in iterator:
            key = coordinate(point)
            if key in seen or key in old:
                continue
            added = weight(point)
            if cells + added > MAX_CELLS:
                return result
            seen.add(key)
            result.append(point)
            cells += added
            active.append(iterator)
            break
    return result


def previous9():
    arms, _, _ = historic(root().parent)
    out = {(n, tick*2, top, combo) for (n, tick, top, combo), _ in arms}
    _, batch, _ = prior("r6")
    _, grid = next(declare6(batch))
    out.update(r9_key((n, tick*2, top, grid.plan.families[f])) for f, n, tick, top in grid.plan.points)
    return out


def previous10():
    out = set()
    for name in ("r7a", "r7b", "r8"):
        _, batch, _ = prior(name)
        _, grid = DECLARE[name](batch)[0]
        for base, (family, w, tick, smooth, steps) in grid.plan.points:
            source = "breadth" if name == "r8" else "btc"
            out.add((source, base, (family, w, 2*tick, smooth, steps)))
    return out


def selection(name):
    sources = ("r6",) if name == "r9" else tuple(JOBS)[1:]
    pool = []
    for source in sources:
        document = json.loads(read(root() / f"z23_partial_{source}.json", 16 * 1024**2))
        pool.extend((p if name == "r9" else (source, p), margins) for p, margins in document["keep"])
    anchors = ranked(pool)
    if name == "r9":
        old = previous9()
        points = take(anchors, nearby9, old, r9_key, lambda _: 7)
    else:
        old = previous10()
        points = take(anchors, nearby10, old, lambda p: p, lambda p: 5 if p[1] == 5 else 7)
    return points, dict(keep=len(pool), anchors=len(anchors), prior_coordinates=len(old))
