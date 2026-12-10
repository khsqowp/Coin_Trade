"""Check every declared r8 ID and economic coordinate before publishing readiness."""
from hashlib import file_digest
import json

import pyarrow.parquet as pq

from ba5_common import atomic, data, digest, encode
from y2_store import KnowledgeStore
from z12_standalone_run import Deadline, read
from z19_merge import MANIFEST_SHA
from z20_run import prepare as prepare_r6
from z21_id_audit import HISTORY
from z21_run import prepare as prepare_r7
from z22_design import ARMS, economic
from z22_measure import root
from z22_run import prepare

BATCH_PINS = {
    "r6": ("z20", "a7bd38bedc1513f513c2446835bce7060cdc0155dea3d967db72f3786de804c4"),
    "r7a": ("z21", "643249377934fa69046c4f2456ecdca51121ccc2bc72def151f92adc49f54afd"),
    "r7b": ("z21", "8a2f8e3fa1e34082e463475bb712c3660af067f449219340114277497e6bc750"),
}


def run_ids(run):
    return (run.expected(i)["cell_id"] for i in range(run.grid.total))


def check_ids(seen, ids, label):
    count = 0
    for cid in ids:
        if cid in seen:
            raise ValueError(f"r8 cell ID overlap with {label}")
        count += 1
    return count


def check_economic(seen, cell, label):
    if "overlay" not in cell:
        return
    point = tuple(cell["overlay"])
    if point[0] not in {"ma", "high", "dispersion"}:
        return
    arm = ARMS.index((cell["sample"], cell["cost"], cell["delay"]))
    key = economic(cell["base"], point, arm)
    if key in seen:
        raise ValueError(f"r8 breadth coordinate overlap with {label}")


def ledger_ids(ids, coords):
    ledger_root = data(root().parent.parent / "ky_store")
    if not data(ledger_root / "manifest.json").is_file():
        raise ValueError("shared TrialLedger manifest is missing")
    store = KnowledgeStore(ledger_root)
    counts = dict(rows=0, breadth_rows=0)
    with store._locked():
        for entry in store._manifest()["parts"]["cells"]:
            path = data(store.root / entry["file"])
            with path.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                    raise ValueError("shared TrialLedger part checksum mismatch")
            parquet = pq.ParquetFile(path)
            if parquet.metadata.num_rows != entry["rows"]:
                raise ValueError("shared TrialLedger part row count mismatch")
            for batch in parquet.iter_batches(columns=["key", "cell_json", "scope"],
                                              batch_size=8192, use_threads=False):
                keys, payloads, scopes = (x.to_pylist() for x in batch.columns)
                counts["rows"] += check_ids(ids, keys, "TrialLedger")
                for payload, scope in zip(payloads, scopes, strict=True):
                    if "overlay" not in (payload or "") or (scope or "").startswith("z21:"):
                        continue  # Z21 overlays use the BTC state, including its MA family.
                    cell = json.loads(payload).get("cell", {})
                    if "overlay" in cell:
                        counts["breadth_rows"] += 1
                        check_economic(coords, cell, "TrialLedger")
    return counts


def audit():
    folder = root() / "job_r8"
    batch = json.loads(read(folder / "batch.json", 65536))
    run, = prepare(folder, batch, Deadline(900))
    ids, coords = set(), set()
    for i, cid in enumerate(run_ids(run)):
        cell = run.grid.cell(i)
        arm = ARMS.index((cell["sample"], cell["cost"], cell["delay"]))
        key = economic(cell["base"], tuple(cell["overlay"]), arm)
        if cid in ids or key in coords:
            raise ValueError("internal r8 duplicate ID or economic coordinate")
        ids.add(cid)
        coords.add(key)
    counts = {}
    for name, pin in {**HISTORY, "r5": MANIFEST_SHA}.items():
        archive = "aws_r4_final" if name == "r4" else "aws_" + name
        path = root().parent / "z12_20261208" / archive / "res/manifest.json"
        blob = read(path, 256 * 1024**2)
        if digest(blob) != pin:
            raise ValueError(f"archived {name} declaration SHA differs")
        counts[name] = check_ids(ids, json.loads(blob)["declared_cell_ids"], name)
    for name, (lane, pin) in BATCH_PINS.items():
        prior = root().parent / f"{lane}_20261210/job_{name}"
        raw = read(prior / "batch.json", 1024**2)
        if digest(raw) != pin:
            raise ValueError(f"{name} batch declaration SHA differs")
        loader = prepare_r6 if name == "r6" else prepare_r7
        previous, = loader(prior, json.loads(raw), Deadline(900))
        counts[name] = check_ids(ids, run_ids(previous), name)
        print(name, counts[name], "ID overlaps=0", flush=True)
    report = dict(r8_unique=len(ids), economic_coordinates=len(coords), historical_ids=counts,
                  ledger=ledger_ids(ids, coords), id_overlaps=0, coordinate_overlaps=0,
                  historical_coordinate_basis={
                      "r1_r6": "no breadth sizing overlay in frozen declarations",
                      "r7a_r7b": "BTC-only features use a distinct source and state definition",
                  })
    atomic(root() / "identity_audit.json", encode(report))
    return report
