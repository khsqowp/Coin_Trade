"""Verify historical declaration IDs and economic coordinates before packaging."""
from hashlib import file_digest
import json

import pyarrow.parquet as pq

from ba5_common import data, digest
from z12_standalone_run import read
from z19_merge import MANIFEST_SHA
from z20_run import declaration as declare6
from z21_id_audit import HISTORY
from z21_run import declaration as declare7
from z22_run import declaration as declare8
from z23_run import declaration as declare9
from z23_audit import coordinates as legacy_coordinates
from z24_design import base_core, coordinate
from z24_sources import LANES, predecessor, root

COUNTS = dict(r6=499989, r7a=414725, r7b=414720, r8=270000, r9=318745, r10=285964)
DECLARATIONS = dict(r6=declare6, r7a=declare7, r7b=declare7, r8=declare8, r9=declare9, r10=declare9)


def prior_coordinates(cell, scope):
    if "overlay" in cell and (not isinstance(cell["overlay"], (tuple, list))
                              or len(cell["overlay"]) != 5
                              or type(cell.get("base")) is not int
                              or not 0 <= cell["base"] <= 5):
        return
    if "layers" in cell:
        yield coordinate((cell["lookback"], round(cell["threshold"] * 320), cell["top_k"],
                          cell.get("combination") or cell.get("modules", ())), cell["layers"])
        return
    for point in legacy_coordinates(cell, scope):
        if "overlay" in cell:
            source, base, (family, w, tick, s, q) = point
            if family == "unit" or base == 5:
                continue
            yield coordinate(base_core(base), ((source, family, w, 2*tick, s, q),))
        else:
            n, tick, top, _ = point
            yield coordinate((n, 2*tick, top, cell.get("combination") or cell.get("modules", ())), ())


def job_grid(run):
    job = predecessor(run) / f"job_{run}"
    inventory = json.loads(read(job / "inventory.json", 32 * 1024**2))
    raw = read(job / "batch.json", 16 * 1024**2)
    pin = ({"sha256": json.loads(read(job / "JOB_READY.txt", 8192))["hashes"]["batch.json"],
            "bytes": len(raw)} if run == "r6" else inventory["input"]["batch.json"])
    if digest(raw) != pin["sha256"] or len(raw) != pin["bytes"]:
        raise ValueError(f"{run} batch integrity differs")
    _, grid = next(iter(DECLARATIONS[run](json.loads(raw))))
    if grid.total != COUNTS[run]:
        raise ValueError(f"{run} declared count differs")
    return grid


def ledger(ids, points):
    folder = data("ky_store")
    raw = read(folder / "manifest.json", 32 * 1024**2)
    pin = read(folder / "MANIFEST.sha256", 256).decode().strip()
    manifest = json.loads(raw)
    if digest(raw) != pin or manifest["schema"] != "ky/v1":
        raise ValueError("shared TrialLedger manifest differs")
    with data(folder / "trial_ledger_snapshot.json").open("rb") as stream:
        header, marker, _ = stream.read(8192).partition(b',"records":[')
    if not marker:
        raise ValueError("shared TrialLedger snapshot header exceeds its audit limit")
    snapshot = json.loads(header + b"}")
    counted = snapshot["summary"]["cells_counted_in_denominator"]
    if counted != 3_860_256 or snapshot["confirmed_count"] != 0:
        raise ValueError("shared TrialLedger denominator or confirmation status changed")
    total = 0
    for entry in manifest["parts"]["cells"]:
        path = data(folder / entry["file"])
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                raise ValueError("shared TrialLedger part hash differs")
        part = pq.ParquetFile(path)
        if part.metadata.num_rows != entry["rows"]:
            raise ValueError("shared TrialLedger part count differs")
        total += entry["rows"]
        for batch in part.iter_batches(columns=["key", "v2", "cell_json", "market", "scope"],
                                       batch_size=4096, use_threads=False):
            keys, v2s, cells, markets, scopes = (col.to_pylist() for col in batch.columns)
            if ids.intersection(keys) or ids.intersection(v2s):
                raise ValueError("r11 overlaps shared TrialLedger identity")
            for payload, market, scope in zip(cells, markets, scopes, strict=True):
                if market != "coin" or not payload or not any(k in payload for k in (
                        '"overlay"', '"threshold"', '"layers"')):
                    continue
                cell = json.loads(payload).get("cell", {})
                if points.intersection(prior_coordinates(cell, scope or "")):
                    raise ValueError("r11 overlaps shared TrialLedger economics")
    if total < 3_860_256:
        raise ValueError(f"shared TrialLedger incomplete: {total}")
    if read(folder / "MANIFEST.sha256", 256).decode().strip() != pin:
        raise ValueError("shared TrialLedger changed during audit")
    return dict(ledger_rows=total, ledger_counted=counted, ledger_sha256=pin)


def audit(run):
    if any(not layers and core[1] % 2 != 1 for _, core, layers in run.grid.plan.points):
        raise ValueError("plain r11 thresholds must lie between every earlier threshold grid")
    points = {coordinate(core, layers) for _, core, layers in run.grid.plan.points}
    if len(points) != len(run.grid.plan.points):
        raise ValueError("duplicate r11 economic coordinate")
    ids = set()
    for ordinal in range(run.grid.total):
        row = run.expected(ordinal)
        if row["cell_id"] in ids or row["v2"] in ids or row["cell_id"] == row["v2"]:
            raise ValueError("duplicate r11 identity")
        ids.update((row["cell_id"], row["v2"]))
    counts = {}
    for rid, pin in {**HISTORY, "r5": MANIFEST_SHA}.items():
        folder = "aws_r4_final" if rid == "r4" else "aws_" + rid
        raw = read(root().parent / "z12_20261208" / folder / "res/manifest.json", 256 * 1024**2)
        if digest(raw) != pin:
            raise ValueError(f"{rid} result manifest integrity differs")
        previous = json.loads(raw)["declared_cell_ids"]
        if ids.intersection(previous):
            raise ValueError(f"r11 overlaps {rid} declaration")
        counts[rid] = len(previous)
    for rid in LANES:
        grid = job_grid(rid)
        folder = predecessor(rid) / f"aws_{rid}/results"
        raw = read(folder / "manifest.json", 256 * 1024**2)
        manifest = json.loads(raw)
        previous = manifest["declared_cell_ids"]
        if len(previous) != grid.total or ids.intersection(previous):
            raise ValueError(f"r11 declaration conflict with {rid}")
        starts = (0, *grid.ends[:-1]) if hasattr(grid, "ends") else range(0, grid.total, 7)
        for start in starts:
            cell = grid.cell(start)
            if points.intersection(prior_coordinates(cell, f"{LANES[rid]}:{rid}")):
                raise ValueError(f"r11 economic overlap with {rid}")
        counts[rid] = len(previous)
    result = dict(prior_ids=counts, overlap_settings=0, overlap_ids=0, **ledger(ids, points))
    print("audit", result, flush=True)
    return result
