"""Audit r17 identities and economic coordinates against r1-r16 and shared TrialLedger."""
from hashlib import file_digest
import json
from pathlib import Path

import pyarrow.parquet as pq

from ba5_common import data, digest
from z12_standalone_run import read
from z19_merge import MANIFEST_SHA
from z21_id_audit import HISTORY
from z23_make_job import parent_asset
from z24_sources import LANES, predecessor
from z30_design import coordinate, root
from z30_worker import ARMS

MIB = 1024**2
MARKERS = (b'"z30_exec"', b'"z30_exec_policy"')


def compare_manifest(path, ids, pin=None):
    raw = read(path, 256 * MIB)
    if pin is not None and digest(raw) != pin:
        raise ValueError(f"historical manifest SHA differs: {Path(path).parent.name}")
    previous = json.loads(raw)["declared_cell_ids"]
    if ids.intersection(previous):
        raise ValueError(f"r17 overlaps historical cell identity: {Path(path).parent.name}")
    return len(previous)


def structural_jobs():
    jobs = dict(
        r11=("z24", {"run", "points", "deadline_seconds", "shards", "input_sha256", "input_bytes"}, 3),
        r12=("z25", None, None),
        r13=("z26", {"run", "points", "deadline_seconds", "shards", "inputs"}, 13),
        r14=("z27", {"run", "points", "deadline_seconds", "shards", "input_sha256",
                     "input_bytes", "roster", "target_sha256"}, None),
        r15=("z28", {"run", "points", "deadline_seconds", "shards", "input_sha256", "input_bytes"}, 7),
        r16=("z29", {"run", "points", "deadline_seconds", "shards", "input_sha256",
                     "input_bytes", "roster", "target_sha256"}, 6),
    )
    counts = {}
    for name, (lane, keys, width) in jobs.items():
        job = root().parent / f"{lane}_20261214/job_{name}"
        raw = parent_asset(job, "batch.json")
        index = json.loads(read(job / "inventory.json", MIB))
        batch = json.loads(raw)
        if any(m in raw for m in MARKERS) or index["run_id"] != name or index["g_pass"] != 0:
            raise ValueError(f"{name} historical batch differs")
        if keys is None:
            if "points" in batch or index.get("cells", 0) != 0:
                raise ValueError("unexpected r12 strategy grid")
            counts[name] = 0
            continue
        if set(batch) != keys or batch["run"] != name:
            raise ValueError(f"{name} declaration shape differs")
        if width is not None and any(len(point) != width for point in batch["points"]):
            raise ValueError(f"{name} declaration point shape differs")
        if name == "r14" and not all(3 <= len(point) <= 9 for point in batch["points"]):
            raise ValueError("r14 declaration point shape differs")
        if len(batch["points"]) * len(ARMS) != index["cells"]:
            raise ValueError(f"{name} declaration count differs")
        counts[name] = index["cells"]
    return counts


def shared_history(ids):
    folder = data("ky_store")
    manifest_file = folder / "MANIFEST.sha256"
    pin = read(manifest_file, 256).decode().strip()
    raw = read(folder / "manifest.json", 32 * MIB)
    manifest = json.loads(raw)
    if digest(raw) != pin or manifest["schema"] != "ky/v1":
        raise ValueError("shared TrialLedger manifest differs")
    with data(folder / "trial_ledger_snapshot.json").open("rb") as stream:
        header, marker, _ = stream.read(8192).partition(b',"records":[')
    if not marker:
        raise ValueError("shared TrialLedger snapshot header has unexpected layout")
    snapshot = json.loads(header + b"}")
    if snapshot["confirmed_count"] != 0:
        raise ValueError("unexpected confirmed strategy count in shared ledger")
    total = 0
    text_markers = tuple(m.decode() for m in MARKERS)
    for entry in manifest["parts"]["cells"]:
        path = data(folder / entry["file"])
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                raise ValueError("shared TrialLedger part hash differs")
        part = pq.ParquetFile(path)
        if part.metadata.num_rows != entry["rows"]:
            raise ValueError("shared TrialLedger row count differs")
        total += entry["rows"]
        for batch in part.iter_batches(columns=["key", "v2", "cell_json"],
                                       batch_size=4096, use_threads=False):
            keys, v2, cells = (col.to_pylist() for col in batch.columns)
            if ids.intersection(keys) or ids.intersection(v2):
                raise ValueError("r17 overlaps shared TrialLedger identity")
            if any(payload and any(m in payload for m in text_markers) for payload in cells):
                raise ValueError("shared TrialLedger already declares r17 execution axis")
    denominator = snapshot["summary"]["cells_counted_in_denominator"]
    if total < denominator or read(manifest_file, 256).decode().strip() != pin:
        raise ValueError("shared TrialLedger incomplete or changed during audit")
    return dict(ledger_rows=total, ledger_counted=denominator, ledger_sha256=pin)


def audit(run):
    coords = set()
    for point in run.grid.plan.points:
        coord = coordinate(point)
        if coord in coords:
            raise ValueError("duplicate r17 economic coordinate")
        coords.add(coord)
    if len({(s, c, d, run.fingerprints[s]) for s, c, d in ARMS}) != len(ARMS):
        raise ValueError("duplicate r17 execution scenario")
    ids = set()
    for ordinal in range(run.grid.total):
        row = run.expected(ordinal)
        v2, v21 = row["v2"], row["cell_id"]
        if v2 == v21 or v2 in ids or v21 in ids:
            raise ValueError("duplicate r17 cell identity")
        ids.update((v2, v21))
    counts = {}
    for name, pin in {**HISTORY, "r5": MANIFEST_SHA}.items():
        folder = "aws_r4_final" if name == "r4" else "aws_" + name
        path = root().parent / "z12_20261208" / folder / "res/manifest.json"
        counts[name] = compare_manifest(path, ids, pin)
    for name in LANES:
        path = predecessor(name) / f"aws_{name}/results/manifest.json"
        counts[name] = compare_manifest(path, ids)
    structural = structural_jobs()
    result = dict(
        history_ids=counts,
        structural_disjoint=structural,
        audited_cells=run.grid.total,
        audited_settings=len(coords),
        overlap_settings=0,
        overlap_ids=0,
        **shared_history(ids),
    )
    print("audit", result, flush=True)
    return result
