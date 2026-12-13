"""Compare new cell identities with frozen declarations and the shared knowledge store."""
from hashlib import file_digest
import json

import pyarrow.parquet as pq

from ba5_common import data, digest
from z12_standalone_run import Deadline, read
from z19_merge import MANIFEST_SHA
from z21_id_audit import HISTORY
from z24_audit import job_grid
from z24_run import prepare as prepare_daily
from z24_sources import LANES, predecessor, root as old_root
from z25_common import load_job as load_r12
from z26_data import MIB, root
from z26_design import decision_hours

# Hash validation streams at most this file size per immutable ledger part.
LEDGER_PART_CAP = 512 * MIB
RESULT_MANIFEST_CAP = 256 * MIB
ACTUAL_COORD_FIELDS = ("bar_minutes", "rebalance_hours", "utc_session", "lookback", "threshold",
                       "top_k", "sign", "exit_signal", "stop", "take_profit", "hold_bars",
                       "sizing_mode", "atr_multiplier", "sample", "cost", "delay")


def economic(cell):
    hours = decision_hours(cell["rebalance_hours"], cell["utc_session"])
    return (cell["bar_minutes"], hours, *(cell[name] for name in ACTUAL_COORD_FIELDS[3:]))


def historical(ids):
    counts = {}
    for name, pin in {**HISTORY, "r5": MANIFEST_SHA}.items():
        archive = "aws_r4_final" if name == "r4" else "aws_" + name
        path = data(root().parent / "z12_20261208" / archive / "res/manifest.json")
        raw = read(path, RESULT_MANIFEST_CAP)
        if digest(raw) != pin:
            raise ValueError(f"{name} archived declaration hash differs")
        previous = json.loads(raw)["declared_cell_ids"]
        if not ids.isdisjoint(previous):
            raise ValueError(f"{name} overlaps r13 IDs")
        counts[name] = len(previous)
    for name in LANES:
        grid = job_grid(name)
        raw = read(predecessor(name) / f"aws_{name}/results/manifest.json", RESULT_MANIFEST_CAP)
        previous = json.loads(raw)["declared_cell_ids"]
        if len(previous) != grid.total or not ids.isdisjoint(previous):
            raise ValueError(f"{name} declaration count or identity differs")
        counts[name] = len(previous)
    return counts


def daily_and_null(ids, fingerprints):
    job = data(old_root() / "job_r11")
    raw = read(job / "batch.json", 16 * MIB)
    info = json.loads(read(job / "inventory.json", 32 * MIB))
    if digest(raw) != info["input"]["batch.json"]["sha256"]:
        raise ValueError("r11 declaration SHA mismatch")
    (daily,) = prepare_daily(job, json.loads(raw), Deadline(600))
    if not fingerprints.isdisjoint(daily.fingerprints.values()):
        raise ValueError("r11 and r13 data/clock fingerprints overlap")
    # r11 has only daily cells. Its admitted v2 identities include these fingerprints.
    prior = data(root().parent / "z25_20261214/job_r12")
    _, bundle, _ = load_r12(prior)
    r12 = {row["id"] for row in bundle["representatives"]}
    if not ids.isdisjoint(r12):
        raise ValueError("r12 frozen representative overlaps r13")
    return daily.grid.total, len(r12)


def ledger_audit(ids, coordinates):
    folder = data("ky_store")
    pin = read(folder / "MANIFEST.sha256", 256).decode().strip()
    raw = read(folder / "manifest.json", 32 * MIB)
    manifest = json.loads(raw)
    if digest(raw) != pin or manifest["schema"] != "ky/v1":
        raise ValueError("shared ledger manifest integrity mismatch")
    with data(folder / "trial_ledger_snapshot.json").open("rb") as handle:
        header, marker, _ = handle.read(8192).partition(b',"records":[')
    if not marker:
        raise ValueError("shared ledger snapshot header exceeded its bound")
    snapshot = json.loads(header + b"}")
    if snapshot["confirmed_count"] != 0:
        raise ValueError("unexpected confirmed strategies in shared ledger snapshot")
    rows = 0
    for entry in manifest["parts"]["cells"]:
        path = data(folder / entry["file"])
        if not 0 < path.stat().st_size <= LEDGER_PART_CAP:
            raise ValueError("shared ledger part exceeds audited read bound")
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                raise ValueError("shared ledger part hash differs")
        source = pq.ParquetFile(path)
        if source.metadata.num_rows != entry["rows"]:
            raise ValueError("shared ledger part row count differs")
        for batch in source.iter_batches(batch_size=4096, use_threads=False,
                                         columns=["key", "v2", "cell_json"]):
            keys, v2s, cells = (column.to_pylist() for column in batch.columns)
            if not ids.isdisjoint(keys) or not ids.isdisjoint(v2s):
                raise ValueError("r13 overlaps a shared TrialLedger identity")
            for payload in cells:
                if not payload or '"bar_minutes"' not in payload or '"rebalance_hours"' not in payload:
                    continue
                cell = json.loads(payload).get("cell", {})
                if all(name in cell for name in ACTUAL_COORD_FIELDS) and economic(cell) in coordinates:
                    raise ValueError("r13 overlaps a shared TrialLedger economic coordinate")
        rows += entry["rows"]
    counted = snapshot["summary"]["cells_counted_in_denominator"]
    if counted > rows or pin != read(folder / "MANIFEST.sha256", 256).decode().strip():
        raise ValueError("shared ledger is incomplete or changed during audit")
    return dict(ledger_rows=rows, ledger_counted=counted, ledger_sha256=pin)


def audit(run):
    ids, coordinates = set(), set()
    for ordinal in range(run.grid.total):
        row = run.expected(ordinal)
        coord = economic(run.grid.cell(ordinal))
        pair = {row["cell_id"], row["v2"]}
        if len(pair) != 2 or not ids.isdisjoint(pair) or coord in coordinates:
            raise ValueError("duplicate r13 ID or economic coordinate")
        ids.update(pair)
        coordinates.add(coord)
    counts = historical(ids)
    counts["r11"], counts["r12_references"] = daily_and_null(ids, set(run.fingerprints.values()))
    print("historical declarations audited", counts, flush=True)
    result = dict(prior_ids=counts, overlap_ids=0, overlap_economic_coordinates=0,
                  economic_disjoint_basis="r1-r11 daily; r12 adds no economic evaluation cells",
                  **ledger_audit(ids, coordinates))
    print("shared ledger audited", result, flush=True)
    return result
