"""Audit r15 against historical declarations and the append-only shared store."""
from hashlib import file_digest
import json

import pyarrow.parquet as pq

from ba5_common import data, digest
from z12_standalone_run import read
from z19_merge import MANIFEST_SHA
from z21_id_audit import HISTORY
from z23_make_job import parent_asset
from z24_sources import LANES, predecessor
from z28_design import root
from z28_worker import ARMS

MIB = 1024**2
FACTOR_KEY = '"z28_factor"'


def compare_manifest(path, ids, pin=None):
    raw = read(path, 256*MIB)
    if pin is not None and digest(raw) != pin:
        raise ValueError("historical manifest SHA differs")
    manifest = json.loads(raw)
    previous = manifest["declared_cell_ids"]
    if ids.intersection(previous):
        raise ValueError("r15 overlaps historical cell identity")
    return len(previous)


def structural_jobs():
    jobs = dict(r11=("z24", {"run", "points", "deadline_seconds", "shards", "input_sha256",
                            "input_bytes"}, 3),
                r12=("z25", None, None),
                r13=("z26", {"run", "points", "deadline_seconds", "shards", "inputs"}, 13),
                r14=("z27", {"run", "points", "deadline_seconds", "shards", "input_sha256",
                            "input_bytes", "roster", "target_sha256"}, None))
    counts = {}
    for name, (lane, keys, width) in jobs.items():
        job = root().parent / f"{lane}_20261214/job_{name}"
        raw = parent_asset(job, "batch.json")
        index = json.loads(read(job / "inventory.json", MIB))
        batch = json.loads(raw)
        if FACTOR_KEY.encode() in raw or index["run_id"] != name or index["g_pass"] != 0:
            raise ValueError(f"{name} historical batch differs")
        if keys is None:
            # r12 declares bootstrap paths over existing candidates. No new strategy identity.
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
    raw = read(folder / "manifest.json", 32*MIB)
    manifest = json.loads(raw)
    if digest(raw) != pin or manifest["schema"] != "ky/v1":
        raise ValueError("shared manifest differs")
    with data(folder / "trial_ledger_snapshot.json").open("rb") as stream:
        header, marker, _ = stream.read(8192).partition(b',"records":[')
    if not marker:
        raise ValueError("shared snapshot header has unexpected layout")
    snapshot = json.loads(header + b"}")
    if snapshot["confirmed_count"] != 0:
        raise ValueError("unexpected confirmed strategy count")
    total = 0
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
            keys, v2, cells = (column.to_pylist() for column in batch.columns)
            if ids.intersection(keys) or ids.intersection(v2):
                raise ValueError("r15 overlaps shared TrialLedger identity")
            if any(payload and FACTOR_KEY in payload for payload in cells):
                raise ValueError("shared TrialLedger already declares the r15 factor axis")
    denominator = snapshot["summary"]["cells_counted_in_denominator"]
    if total < denominator or read(manifest_file, 256).decode().strip() != pin:
        raise ValueError("shared ledger incomplete or changed during audit")
    return dict(ledger_rows=total, ledger_counted=denominator, ledger_sha256=pin)


def audit(run):
    ids = set()
    for ordinal in range(run.grid.total):
        row = run.expected(ordinal)
        v2, v21 = row["v2"], row["cell_id"]
        if v2 == v21 or v2 in ids or v21 in ids:
            raise ValueError("duplicate r15 identity")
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
    result = dict(history_ids=counts, structural_disjoint=structural,
                  audited_cells=run.grid.total, overlap_settings=0, overlap_ids=0,
                  **shared_history(ids))
    print("audit", result, flush=True)
    return result
