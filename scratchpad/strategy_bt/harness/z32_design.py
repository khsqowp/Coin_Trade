"""Rank only supported KEEP neighbors and generate deterministic fourth-pass coordinates."""
from collections import Counter, defaultdict
from itertools import zip_longest
import json

from ba5_common import digest, encode
from z12_standalone_run import read
from z24_design import base_core
from z24_sources import LANES, predecessor
from z25_common import load_bundle
from z27_worker import canonical
from z32_evidence import folder, root
from z32_worker import MAX_SETTINGS, normalize


def document(path, limit=32 * 1024**2):
    raw = read(path, limit)
    return json.loads(raw), digest(raw)


def history():
    evidence, pins = defaultdict(dict), {}
    for run, lane in LANES.items():
        pred = predecessor(run)
        path, = pred.glob("z20_analysis_*.json") if run == "r6" else (pred / "analysis.json",)
        report, pins[f"{run}/analysis"] = document(path)
        prior, pins[f"{run}/evidence"] = document(folder("r11") / f"z24_{run}_evidence.json")
        if run == "r6":
            counts = report["status"]
        else:
            counts = report["evaluated_setting_states"]
            if run != "r8":
                counts = {k.split(".", 1)[1]: v for k, v in counts.items() if k.startswith(run + ".")}
        if report["g_pass"] != 0 or counts != prior["counts"]:
            raise ValueError("historical KEEP evidence differs from published analysis")
        for point, label, values in prior["rows"]:
            if label != "KEEP" or not values:
                continue
            if run in ("r6", "r9"):
                n, t, k, modules = point
                layers = ()
                tick = t * 4
            else:
                source, base, (family, w, t, s, q) = point
                if base == 5:
                    continue
                n, t0, k, modules = base_core(base)
                tick = t0 * 2
                layers = ((source, family, w, t * 4, s, q),)
            key = n, k, tuple(modules)
            support = evidence[key].setdefault(run.rstrip("ab"), (set(), set()))
            if layers:
                support[1].update(layers)
            else:
                support[0].add(tick)
    return evidence, pins


def support_for(point, evidence):
    _, n, tick, top, combo, layers = point
    rounds = {"r11"}
    for run, (thresholds, overlays) in evidence.get((n, top, combo), {}).items():
        if any(t in thresholds for t in range(tick - 8, tick + 9)):
            rounds.add(run)
        if any((src, f, w, t + offset, s, q) in overlays
               for src, f, w, t, s, q in layers for offset in (0, -4, 4)):
            rounds.add(run)
    return rounds


def tree_vectors(point):
    _, n, tick, top, combo, layers = point
    return (n, tick, top, *(v for layer in layers for v in layer[2:])), (
        combo, tuple(layer[:2] for layer in layers))


def tree_point(vector, structure):
    n, tick, top, *values = vector
    combo, layers = structure
    return "tree", n, tick, top, combo, tuple(
        (*tag, *values[4*i:4*i+4]) for i, tag in enumerate(layers))


def port_changes(left, right):
    a, layers = left
    b, other = right
    if len(layers) != len(other):
        return False
    if len(a) != len(b):
        return False
    module_changes = sum(x != y for x, y in zip(a, b, strict=True))
    # An extension pair describes one existing stop or holding-period node.
    if len(a) == 9 and a[7] != b[7]:
        return False
    layer_changes = sum(x != y for x, y in zip(layers, other, strict=True))
    return module_changes + layer_changes == 1


def tree_candidates(rows, evidence):
    candidates, points, axis_rows, structures = {}, {}, defaultdict(list), defaultdict(list)
    declared = set()
    for raw, label, metrics in rows:
        point = normalize(("tree", *raw))
        vector, structure = tree_vectors(point)
        declared.add(point)
        if label == "KEEP" and metrics is not None:
            rounds = support_for(point, evidence)
            if len(rounds) >= 2:
                points[point] = rounds, metrics
                structures[vector].append(structure)
    for point in declared:
        vector, structure = tree_vectors(point)
        for axis in (0, 1, 2, *(3 + 4*i + j for i in range(len(point[-1])) for j in (0, 1, 2))):
            axis_rows[structure, axis, vector[:axis] + vector[axis+1:]].append(vector[axis])
    width, neighbors = Counter(), []
    for (structure, axis, rest), values in axis_rows.items():
        values.sort()
        for a, b in zip(values, values[1:]):
            left = tree_point(rest[:axis] + (a,) + rest[axis:], structure)
            right = tree_point(rest[:axis] + (b,) + rest[axis:], structure)
            if left not in points or right not in points:
                continue
            width[left] += 1
            width[right] += 1
            if (a + b) % 2 == 0 and b - a > 1:
                middle = tree_point(rest[:axis] + ((a + b) // 2,) + rest[axis:], structure)
                neighbors.append((middle, left, right))
    for vector, variants in structures.items():
        for structure in variants:
            for other in variants:
                if not port_changes(structure, other):
                    continue
                left = tree_point(vector, structure)
                width[left] += 1
    for mid, a, b in neighbors:
        offer(candidates, mid, (a, b), points, width, declared)
    return candidates, len(points)


def rank(anchors, points, width):
    evidence = [points[anchor] for anchor in anchors]
    return (-min(len(rounds) for rounds, _ in evidence),
            -min(width[anchor] for anchor in anchors),
            -min(metrics[0] for _, metrics in evidence),
            max(metrics[1] for _, metrics in evidence))


def offer(candidates, point, anchors, points, width, declared):
    if point not in declared:
        score = rank(anchors, points, width)
        if point not in candidates or score < candidates[point]:
            candidates[point] = score


def portfolio_moves(point, allowed, neighbors):
    rule, *members = point
    group = set(members)
    for new in allowed - group:
        if len(members) < 8:
            yield (rule, *sorted(group | {new}))
        for old in group & neighbors[new]:
            yield (rule, *sorted((group - {old}) | {new}))


def portfolio_candidates(rows, roster):
    bundle, pin = load_bundle(root().parent / "z25_20261214/job_r12/z25_inputs.json")
    meta, _ = document(folder("r14") / "z27_roster.json")
    if pin != meta["bundle_sha256"] or list(map(list, roster)) != meta["roster"]:
        raise ValueError("r14 roster evidence differs")
    provenance = {row["id"]: row["run"].rstrip("ab") for row in bundle["representatives"]}
    sources = [provenance[cid] for cid, _ in roster]
    declared = {tuple(point) for point, _, _ in rows}
    kept = {}
    for raw, label, metrics in rows:
        rule, *members = raw
        if label == "KEEP" and metrics is not None:
            rounds = {"r14", *(sources[i] for i in members)}
            if len(rounds) >= 2:
                kept[tuple(raw)] = rounds, metrics
    allowed = {i for point in kept for i in point[1:]}
    neighbors = {i: {j for j in allowed if roster[i][1] == roster[j][1]}
                 for i in allowed}
    groups = tuple(group for _, group in roster)
    width = Counter({point: sum(move in kept for move in portfolio_moves(point, allowed, neighbors))
                     for point in kept})
    # A removal is evidence of width even though the expansion only swaps or adds.
    for point in kept:
        rule, *members = point
        if len(members) > 2:
            width[point] += sum((rule, *members[:i], *members[i+1:]) in kept
                                for i in range(len(members)))
    emitted = set()
    for anchor in sorted(kept, key=lambda p: (*rank((p,), kept, width), p)):
        for move in sorted(set(portfolio_moves(anchor, allowed, neighbors)) - declared - emitted):
            try:
                canonical(list(move), groups)
            except ValueError:
                continue
            emitted.add(move)
            yield ("portfolio", *move)


def design():
    r11, r11_pin = document(root() / "z32_r11_evidence.json")
    r14, r14_pin = document(root() / "z32_r14_evidence.json")
    r14_batch, batch_pin = document(folder("r14") / "job_r14/batch.json")
    old, pins = history()
    trees, supported = tree_candidates(r11["points"], old)
    ordered = sorted(trees, key=lambda p: (*trees[p], encode(p)))
    portfolio = portfolio_candidates(r14["points"], r14_batch["roster"])
    points, counts = [], Counter()
    for pair in zip_longest(ordered, portfolio):
        for point in pair:
            if point is None:
                continue
            points.append(point)
            counts[point[0]] += 1
            if len(points) == MAX_SETTINGS:
                break
        if len(points) == MAX_SETTINGS:
            break
    stats = dict(candidates=counts, supported_r11_keep=supported,
                 r11_states=r11["counts"], r14_states=r14["counts"],
                 recovered_rates={p["run"]: p["rate"] for p in (r11, r14)},
                 SHA256={**pins, "r11": r11_pin, "r14": r14_pin, "r14_batch": batch_pin})
    return points, r14_batch, stats


if __name__ == "__main__":
    from ba5_common import atomic

    points, batch, stats = design()
    atomic(root() / "z32_proposals.json", encode(dict(points=points, roster=batch["roster"],
                                                     target_sha256=batch["target_sha256"], stats=stats)))
    print(stats, flush=True)
