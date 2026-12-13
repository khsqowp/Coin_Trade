"""Deterministic third-pass refinements of cross-round KEEP neighborhoods."""
from collections import defaultdict
from itertools import zip_longest
import json

from ba5_common import encode
from z12_standalone_run import read
from z20_design import canonical
from z21_design import BASES
from z24_sources import LANES, root


def core_key(core):
    n, tick, top, modules = core
    return canonical((n, tick, top, tuple(modules)))


def coordinate(core, layers):
    return core_key(core), tuple(tuple(layer) for layer in layers)


def base_core(base):
    n, tick, top, combo = BASES[base]
    return n, tick * 4, top, combo


def load_evidence():
    momentum, overlays = defaultdict(dict), defaultdict(dict)
    for run in LANES:
        doc = json.loads(read(root() / f"z24_{run}_evidence.json", 32 * 1024**2))
        for point, status, margins in doc["rows"]:
            if run in ("r6", "r9"):
                n, tick, top, combo = point
                core = n, tick * 2, top, tuple(combo)
                momentum[core_key(core)][run] = (core, status, margins)
            else:
                source, base, (family, window, tick, smooth, steps) = point
                overlays[source, base, family][run, window, tick * 2, smooth, steps] = status, margins
    return momentum, overlays


def overlay_support(records):
    old = defaultdict(dict)
    recent = {}
    for (run, w, tick, smooth, steps), (status, values) in records.items():
        point = w, tick, smooth, steps
        if run == "r10":
            recent[point] = status, values
        else:
            old[w, smooth, steps][tick] = status, values
    kept = {}
    for (w, tick, smooth, steps), (status, values) in recent.items():
        if status != "KEEP":
            continue
        band = old[w, smooth, steps]
        distances = [abs(t-tick) for t in band if abs(t-tick) <= 8]
        if not distances:
            continue
        nearest = [item for t, item in band.items() if abs(t-tick) == min(distances)]
        if all(s == "KEEP" for s, _ in nearest):
            width = sum(s == "KEEP" and abs(t-tick) <= 8 for t, (s, _) in band.items())
            kept[w, tick, smooth, steps] = min(min(values), max(min(v) for _, v in nearest)), width
    return kept


def ranked_candidates(momentum, overlays):
    stages = [[], [], []]
    bands = defaultdict(dict)
    for (n, tick, top, family), records in momentum.items():
        if not family or family[0] != "k2_momentum" or n < 5:
            continue
        bands[n, top, family][tick] = records
    for (n, top, family), band in bands.items():
        retained = {t: record["r9"] for t, record in band.items()
                    if record.get("r9", (None, "", []))[1] == "KEEP"
                    and record.get("r6", (None, "KEEP", []))[1] == "KEEP"}
        older = {t: min(record["r6"][2]) for t, record in band.items()
                 if record.get("r6", (None, "", []))[1] == "KEEP"}
        alternate = bands.get((n, top, (*family[:6], 0, *family[7:])), {}) if family[6] == 1 else {}
        for tick, (core, _, values) in retained.items():
            if tick + 2 not in retained:
                continue
            nearby = [v for t, v in older.items() if abs(t - tick) <= 8]
            if not nearby:
                continue
            n, _, top, combo = core
            score = min(min(values), min(retained[tick+2][2]), max(nearby))
            width = sum(t in retained for t in range(tick-8, tick+11, 2))
            anchor = {run: [min(row[2]) for t, evidence in alternate.items()
                            for rid, row in evidence.items() if run == rid and abs(t-tick) <= 8
                            and row[1] == "KEEP"] for run in ("r6", "r9")}
            if all(anchor.values()):
                stages[1].append((2, min(score, *map(max, anchor.values())), width,
                                  ((n, tick+1, top, combo), ())))
            else:
                stages[0].append((2, score, width, ((n, tick+1, top, combo), ())))
    supported = defaultdict(dict)
    refinable_axes = (0, 2)
    for (source, base, family), records in overlays.items():
        if base == 5:
            continue
        kept = overlay_support(records)
        for (w, tick, smooth, steps), (score, width) in kept.items():
            point = w, tick, smooth, steps
            supported[base, source][family, *point] = score, width
            if (w, tick+2, smooth, steps) in kept:
                other, span = kept[w, tick+2, smooth, steps]
                stages[0].append((2, min(score, other), min(width, span),
                                  (base_core(base), ((source, family, w, tick+1, smooth, steps),))))
        declared = {point[1:] for point in records}
        for axis in refinable_axes:
            by_other = defaultdict(list)
            for point in declared:
                by_other[point[:axis] + point[axis+1:]].append(point)
            for row in by_other.values():
                ordered = sorted(row)
                for left, right in zip(ordered, ordered[1:]):
                    if left not in kept or right not in kept:
                        continue
                    middle = (left[axis] + right[axis]) // 2
                    if middle == left[axis] or (left[axis] + right[axis]) % 2:
                        continue
                    new = left[:axis] + (middle,) + left[axis+1:]
                    if new in declared:
                        continue
                    score, width = kept[left]
                    other, span = kept[right]
                    stages[0].append((2, min(score, other), min(width, span),
                                      (base_core(base), ((source, family, *new),))))
    for (base, source), points in supported.items():
        by_structure = defaultdict(dict)
        for (family, w, tick, smooth, steps), (score, width) in points.items():
            family_scores = by_structure[w, smooth, steps]
            family_scores[family] = max(family_scores.get(family, (-float("inf"), 0)), (score, width))
        for (family, w, tick, smooth, steps), (score, width) in points.items():
            upper = points.get((family, w, tick+2, smooth, steps))
            anchors = [value for name, value in by_structure[w, smooth, steps].items() if name != family]
            if upper is None or not anchors:
                continue
            anchor_score, anchor_width = max(anchors)
            stages[1].append((2, min(score, upper[0], anchor_score), min(width, upper[1], anchor_width),
                              (base_core(base), ((source, family, w, tick+1, smooth, steps),))))
    for base in range(len(BASES)-1):
        n, tick, top, family = core_key(base_core(base))
        band = bands.get((n, top, family), {})
        margins_by_round = {round_id: [min(row[2]) for t, records in band.items()
                                       for rid, row in records.items() if rid == round_id
                                       and abs(t-tick) <= 8 and row[1] == "KEEP"]
                            for round_id in ("r6", "r9")}
        cross_momentum = all(margins_by_round.values())
        momentum_margin = min(map(max, margins_by_round.values())) if cross_momentum else None
        def strongest(source):
            points = supported[base, source]
            return sorted(points.items(), key=lambda row: (-row[1][0], -row[1][1], row[0]))[:512]
        for btc, (btc_score, btc_width) in strongest("btc"):
            for breadth, (breadth_score, breadth_width) in strongest("breadth"):
                joint = min(btc_score, breadth_score)
                if cross_momentum:
                    joint = min(joint, momentum_margin)
                stages[2].append((5 if cross_momentum else 3, joint, min(btc_width, breadth_width),
                                  (base_core(base), (("btc", *btc), ("breadth", *breadth)))))
    swaps = {coordinate(*proposal[3]) for proposal in stages[1]}
    stages[0] = [proposal for proposal in stages[0] if coordinate(*proposal[3]) not in swaps]
    return stages


def select(max_settings):
    stages = ranked_candidates(*load_evidence())
    ordered = [sorted(stage, key=lambda row: (-row[0], -row[1], -row[2], encode(row[3])))
               for stage in stages]
    selected, seen = [], set()
    for group in zip_longest(*ordered):
        for index, item in enumerate(group, 1):
            if item is None:
                continue
            core, layers = item[3]
            key = coordinate(core, layers)
            if key in seen:
                continue
            seen.add(key)
            selected.append((index, core, layers))
            if len(selected) == max_settings:
                return selected, [len(stage) for stage in stages]
    return selected, [len(stage) for stage in stages]
