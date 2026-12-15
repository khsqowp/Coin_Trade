"""Select deterministic r21 candidates from pinned TRAIN summaries and declarations."""
from collections import Counter, defaultdict
from itertools import zip_longest
from math import isfinite
import json

from ba5_common import digest, encode
from z12_standalone_run import read
from z21_design import BASES
from z36_paths import root
from z36_worker import ARMS, MAX_SETTINGS, Plan

MIB = 1024**2
GROUP_CAP = 4_000
NEIGHBOR_TARGET = 6_000


def expanded(core, layers, core_scale=2, layer_scale=2):
    n, tick, top, family = core
    return [n, tick * core_scale, top, family,
            [[*layer[:3], layer[3] * layer_scale, *layer[4:]] for layer in layers]]


def coordinates(run, source, excluded):
    if run == "r11":
        for index, (point, status, score) in enumerate(
                source("z32_20261214/z32_r11_evidence.json")["points"]):
            if status == "KEEP" and score is not None:
                yield index, point, score[0]
        return
    if run == "r19":
        report = source("z32_20261214/z32_analysis.json", optional=True)
        if report is None:
            excluded["r19_full_summary_unavailable"] += 1
            report = source("z32_20261214/z32_local_analysis.json")
        if report["g_pass"] != 0:
            raise ValueError("r19 full TRAIN summary missing or invalid")
        for row in report["leaders"]:
            if row["kind"] == "tree":
                yield row["setting"], row["point"], row["score"]
            else:
                excluded["r19_fixed_target"] += 1
        return
    for index, (point, status, margins) in enumerate(
            source(f"z24_20261214/z24_{run}_evidence.json")["rows"]):
        if status != "KEEP":
            continue
        if run == "r9":
            yield index, expanded(point, [], core_scale=4), margins[0]
        else:
            origin, base, layer = point
            if base == 5:
                excluded["r10_btc_um_hold"] += 1
                continue
            yield index, expanded(BASES[base], [[origin, *layer]], 8, 4), margins[0]


def walkforward(source, excluded):
    points = source("z31_20261214/job_r18/batch.json")["points"]
    funnel = source("z36_20261214/r18_train_recovery.json")["funnel"]
    excluded["r18_wf_keep_rules"] = funnel["wf_keep_count"]
    rules = {(row["group"], row["rule_id"]) for row in funnel["wf_keep"]}
    for row in funnel["records"]:
        evaluation = row["evaluation"]
        if (row["group"], row["rule_id"]) not in rules or evaluation is None:
            continue
        if row["k"] != 1 or evaluation["k_selected"] != 1:
            excluded["r18_ensemble"] += 1
            continue
        index, = evaluation["selected_settings"]
        _, _, core, layers = points[index]
        yield index, expanded(core, layers), evaluation["arms"]["eval_base"]["mean_excess_cagr"]


def neighbors(point):
    for axis in range(3):
        for offset in (-1, 1):
            candidate = list(point)
            candidate[axis] += offset
            try:
                Plan([candidate])
            except ValueError:
                continue
            yield candidate


def rank(candidates, prior):
    counts, groups = Counter(), defaultdict(int)
    points, origins = [], []
    seen = set()

    def keep(point, run, index, score, neighbor=False):
        key = encode(point)
        group = run, tuple(point[3]), tuple(tuple(layer[:2]) for layer in point[4])
        if key in prior or key in seen or groups[group] >= GROUP_CAP:
            counts[("r20_overlap" if key in prior else "duplicate" if key in seen else "group_cap")] += 1
            return
        seen.add(key)
        groups[group] += 1
        points.append(point)
        origins.append(dict(run=run, source_id=index, train_score=score, neighbor=neighbor))

    ordered = sorted(candidates, key=lambda row: (-row[0], int(row[1][1:]), row[2]))
    queues = [[row for row in ordered if row[1] == run]
              for run in sorted({row[1] for row in ordered}, key=lambda name: int(name[1:]))]
    interleaved = [row for group in zip_longest(*queues) for row in group if row is not None]
    for score, run, index, point in interleaved:
        keep(point, run, index, score)
        if len(points) == MAX_SETTINGS:
            break
    direct = len(points)
    if direct < NEIGHBOR_TARGET:
        for score, run, index, point in interleaved:
            for neighbor in neighbors(point):
                keep(neighbor, run, index, score, neighbor=True)
                if len(points) == NEIGHBOR_TARGET:
                    return points, origins, counts
    return points, origins, counts


def select():
    pins, excluded, candidates = {}, Counter(), []
    def source(relative, optional=False):
        path = root().parent / relative
        if optional and not path.is_file():
            return None
        raw = read(path, 32 * MIB)
        pins[relative] = digest(raw)
        return json.loads(raw)

    prior = {encode(point) for point in source("z34_20261214/job_r20/batch.json")["points"]}
    for run in ("r9", "r10", "r11", "r18", "r19"):
        rows = walkforward(source, excluded) if run == "r18" else coordinates(run, source, excluded)
        for index, point, score in rows:
            if not isfinite(score):
                raise ValueError("nonfinite TRAIN ranking score")
            candidates.append((score, run, index, point))
    statuses = {}
    for run, path in (("r14", "z27_20261214/z27_analysis.json"),
                      ("r16", "z29_20261214/z29_analysis.json"),
                      ("r17", "z30_20261214/z30_analysis.json")):
        report = source(path)
        if report["g_pass"] != 0:
            raise ValueError("unexpected G status in TRAIN summary")
        statuses[run] = {key: report[key] for key in
                         ("keep_count", "status", "states", "setting_states",
                          "evaluated_setting_states") if key in report}
    points, origins, rejections = rank(candidates, prior)
    Plan(points)
    return dict(points=points, origins=origins, sources=pins, settings=len(points),
                cells=len(points)*len(ARMS), source_status=statuses,
                train_pool=Counter(run for _, run, _, _ in candidates),
                by_round=Counter(row["run"] for row in origins),
                excluded=excluded + rejections)
