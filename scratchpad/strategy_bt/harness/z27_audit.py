"""Audit new identities and canonical economic coordinates."""
import json
from pathlib import Path

from ba5_common import digest, encode
from z12_standalone_run import read
from z19_merge import MANIFEST_SHA
from z21_id_audit import HISTORY
from z24_audit import ledger
from z24_sources import LANES, predecessor
from z27_worker import ARMS, root


def audit(run):
    ids = set()
    settings = set()
    for point in run.grid.plan.points:
        rule, *idx = point
        coordinate = rule, tuple(run.grid.plan.roster[i][0] for i in idx)
        if coordinate in settings:
            raise ValueError("repeated r14 economic coordinate")
        settings.add(coordinate)
    if len({(s, c, d, run.fingerprints[s]) for s, c, d in ARMS}) != len(ARMS):
        raise ValueError("repeated r14 execution scenario")
    for ordinal in range(run.grid.total):
        row = run.expected(ordinal)
        if row["cell_id"] == row["v2"] or row["cell_id"] in ids or row["v2"] in ids:
            raise ValueError("repeated r14 cell ID")
        ids.update((row["cell_id"], row["v2"]))
    counts = {}
    for rid, pin in {**HISTORY, "r5": MANIFEST_SHA}.items():
        folder = "aws_r4_final" if rid == "r4" else "aws_" + rid
        counts[rid] = compare(root().parent / "z12_20261208" / folder / "res/manifest.json", ids, pin)
    for rid in LANES:
        counts[rid] = compare(predecessor(rid) / f"aws_{rid}/results/manifest.json", ids)
    r11 = root().parent / "z24_20261214/job_r11"
    raw = read(r11 / "batch.json", 16 * 1024**2)
    index = json.loads(read(r11 / "inventory.json", 65536))
    if digest(raw) != index["input"]["batch.json"]["sha256"]:
        raise ValueError("r11 declaration SHA differs")
    if any(len(point) != 3 for point in json.loads(raw)["points"]):
        raise ValueError("unexpected r11 coordinate family")
    # r11 has single trees and cash overlays only. Its differently named RM0
    # root operators cannot produce this ensemble operator's identity payload.
    counts["r11_structurally_disjoint"] = index["cells"]
    return dict(history=counts, overlap_ids=0, overlap_coordinates=0,
                audited_cells=run.grid.total, **ledger(ids, set()))


def compare(path, ids, pin=None):
    raw = read(path, 256 * 1024**2)
    if pin is not None and digest(raw) != pin:
        raise ValueError(f"historical manifest SHA differs: {Path(path).parent.name}")
    previous = json.loads(raw)["declared_cell_ids"]
    if ids.intersection(previous):
        raise ValueError("r14 overlaps historical cell IDs")
    return len(previous)
