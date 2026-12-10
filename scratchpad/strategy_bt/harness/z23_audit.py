"""Compare every declared scenario with historical inventories and the shared ledger."""
from hashlib import file_digest
import json

import pyarrow.parquet as pq

from ba5_common import data, digest
from z12_standalone_run import Deadline, read
from z19_merge import MANIFEST_SHA
from z21_id_audit import HISTORY
from z23_design import r9_key
from z23_select import prior, root


def coordinates(cell, scope):
    if "overlay" in cell:
        family, w, tick, smooth, steps = cell["overlay"]
        source = cell.get("overlay_source")
        if source:
            return [(source, cell["base"], (family, w, tick, smooth, steps))]
        possible = ("btc",) if scope.startswith("z21:") else (
            ("breadth",) if scope.startswith("z22:") else ("btc", "breadth"))
        return [(name, cell["base"], (family, w, round(tick * 2), smooth, steps))
                for name in possible]
    if type(cell.get("threshold")) not in (float, int):
        return []
    tick = cell["threshold"] * 160
    if abs(tick-round(tick)) > 1e-9:
        return []
    combo = tuple(cell.get("combination", ())) or tuple(sorted(cell.get("modules", ())))
    return [r9_key((cell.get("lookback") or 0, round(tick), cell.get("top_k", 3), combo))]


def hits(ids, known):
    return ids & set(known) if not isinstance(ids, set) else ids.intersection(known)


def ledger(ids, points):
    folder = data("ky_store")
    raw = read(folder / "manifest.json", 32 * 1024**2)
    pin = read(folder / "MANIFEST.sha256", 256).decode().strip()
    if digest(raw) != pin:
        raise ValueError("TrialLedger manifest checksum differs")
    manifest = json.loads(raw)
    if manifest["schema"] != "ky/v1":
        raise ValueError("unexpected TrialLedger manifest")
    total, overlap = 0, set()
    needle = '"overlay"' if len(next(iter(points))) == 3 else '"threshold"'
    for entry in manifest["parts"]["cells"]:
        path = data(folder / entry["file"])
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                raise ValueError("TrialLedger part integrity mismatch")
        part = pq.ParquetFile(path)
        if part.metadata.num_rows != entry["rows"]:
            raise ValueError("TrialLedger row count mismatch")
        total += entry["rows"]
        for batch in part.iter_batches(columns=["key", "v2", "cell_json", "market", "scope"],
                                       batch_size=8192, use_threads=False):
            keys, v2s, payloads, markets, scopes = (col.to_pylist() for col in batch.columns)
            overlap.update(ids[cid] for cid in hits(ids.keys(), keys))
            overlap.update(ids[cid] for cid in hits(ids.keys(), v2s))
            for payload, market, scope in zip(payloads, markets, scopes, strict=True):
                if market != "coin" or not payload or needle not in payload:
                    continue
                cell = json.loads(payload).get("cell", {})
                overlap.update(points.intersection(coordinates(cell, scope or "")))
    return total, pin, overlap


def audit(run, *, previous=None):
    ids, v21, v2 = {}, set(), set()
    name = run.grid.plan.name
    points = set()
    for ordinal in range(run.grid.total):
        item = run.expected(ordinal)
        point, = coordinates(json.loads(item["cell"]), "")
        cid, old = item["cell_id"], item["v2"]
        if cid in v21 or old in v2:
            raise ValueError("internal duplicate scenario ID")
        v21.add(cid)
        v2.add(old)
        ids[cid] = ids[old] = point
        points.add(point)
    if len(points) != len(run.grid.plan.points):
        raise ValueError("internal duplicate economic setting")
    overlaps, counts = set(), {}
    cache = root().parent / "z12_20261208"
    for rid, pin in {**HISTORY, "r5": MANIFEST_SHA}.items():
        dirname = "aws_r4_final" if rid == "r4" else f"aws_{rid}"
        raw = read(cache / dirname / "res/manifest.json", 256 * 1024**2)
        if digest(raw) != pin:
            raise ValueError(f"historical {rid} declaration pin differs")
        old = json.loads(raw)["declared_cell_ids"]
        counts[rid] = len(old)
        overlaps.update(ids[cid] for cid in hits(ids.keys(), old))
    for rid in ("r6", "r7a", "r7b", "r8"):
        folder, batch, prepare = prior(rid)
        earlier, = prepare(folder, batch, Deadline(1800))
        counts[rid] = earlier.grid.total
        for ordinal in range(earlier.grid.total):
            row = earlier.expected(ordinal)
            for cid in (row["cell_id"], row["v2"]):
                if cid in ids:
                    overlaps.add(ids[cid])
        print(name, rid, counts[rid], "declared IDs checked", flush=True)
    if previous:
        overlap9 = previous.intersection(v21 | v2)
        overlaps.update(ids[cid] for cid in overlap9)
    rows, pin, found = ledger(ids, points)
    overlaps.update(found)
    return overlaps, dict(prior_ids=counts, ledger_rows=rows, ledger_sha256=pin,
                          overlap_settings=len(overlaps))
