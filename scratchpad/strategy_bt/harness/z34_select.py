"""Deterministic candidate selection from frozen TRAIN summaries only."""
from collections import Counter
import json

from ba5_common import digest, encode
from z12_standalone_run import read
from z34_paths import root
from z34_worker import Plan, ARMS

MIB = 1024**2


def select():
    pins, points, origins, seen = {}, [], [], set()

    def source(path):
        raw = read(root().parent / path, 32*MIB)
        pins[path] = digest(raw)
        return json.loads(raw)

    def retain(point, run, source_id):
        key = encode(point)
        if key in seen:
            return False
        seen.add(key)
        points.append(point)
        origins.append(dict(run=run, source_id=source_id))
        return True

    anchors = source("z30_20261214/z30_sources.json")["anchors"]
    if len(anchors) != 46:
        raise ValueError("Z25 representative count differs")
    for row in anchors:
        n, tick, top, family = row["core"]
        layer = row["overlay"]
        layers = [] if layer is None else [[*layer[:3], layer[3] * 4, *layer[4:]]]
        retain([n, tick * 2, top, family, layers], row["run"], row["id"])

    r9 = source("z24_20261214/z24_r9_evidence.json")["rows"]
    r11 = source("z32_20261214/z32_r11_evidence.json")["points"]
    ranked(r9, "r9", 4, lambda m: (-min(m[:7]),), retain)
    ranked(r11, "r11", 8, lambda m: (-m[0], m[1]), retain)

    r18 = source("z31_20261214/z31_analysis.json")["funnel"]
    spec = source("z31_20261214/job_r18/batch.json")
    groups = {(x["group"], x["rule_id"]) for x in r18["wf_keep"]}
    count = 0
    for row in sorted(r18["records"], key=lambda x: (x["group"], x["rule_id"], x["split_id"])):
        if (row["group"], row["rule_id"]) not in groups or row["k"] != 1:
            continue
        ev = row["evaluation"]
        if row["status"] != "SELECTED" or ev["k_selected"] != 1:
            continue
        index, = ev["selected_settings"]
        _, _, (n, tick, top, family), layers = spec["points"][index]
        new_layers = [[*layer[:3], layer[3]*2, *layer[4:]] for layer in layers]
        count += retain([n, tick*2, top, family, new_layers], "r18", index)
        if count == 4:
            break
    Plan(points)
    return dict(points=points, origins=origins, sources=pins,
                settings=len(points), cells=len(points)*len(ARMS),
                by_round=Counter(row["run"] for row in origins))


def ranked(rows, run, cap, order, retain):
    keys = set()
    candidates = ((order(margins), i, point) for i, (point, status, margins) in enumerate(rows)
                  if status == "KEEP" and margins is not None)
    for _, i, point in sorted(candidates):
        if run == "r9":
            n, tick, top, family = point
            point = [n, tick * 4, top, family, []]
        key = (tuple(point[3]), tuple(tuple(layer[:2]) for layer in point[4]))
        if key not in keys and retain(point, run, i):
            keys.add(key)
            if len(keys) == cap:
                break
