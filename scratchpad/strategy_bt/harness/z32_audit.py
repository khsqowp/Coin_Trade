"""Read-only r1–r18 and shared TrialLedger overlap audit."""
from hashlib import file_digest
from itertools import chain
import json

import pyarrow.parquet as pq

from ba5_common import data, digest
from z12_standalone_run import read
from z19_merge import MANIFEST_SHA
from z20_design import canonical as canonical_core
from z21_id_audit import HISTORY
from z23_make_job import parent_asset
from z24_audit import job_grid, prior_coordinates
from z24_sources import LANES, predecessor
from z30_design import ANCHORS
from z31_audit import structural_jobs
from z32_evidence import folder, root
from z32_worker import ARMS, normalize

MIB = 1024**2


def prior_tree(core, layers):
    n, tick, top, combo = core
    if len(combo) != 8:
        n, tick, top, combo = canonical_core((n, tick, top, tuple(combo)))
    return ("tree", n, tick * 2, top, tuple(combo),
            tuple((s, f, w, t * 2, m, q) for s, f, w, t, m, q in layers))


def economics(cell, scope):
    if "portfolio" in cell and type(cell.get("rule")) is int and "representatives" in cell:
        yield ("portfolio", cell["rule"], *sorted(cell["representatives"]))
        return
    if any(field in cell for field in ("z28_factor", "z30_exec", "z30_exec_policy")):
        return
    if cell.get("refinement") == "z32/r19":
        yield key(normalize(("tree", cell["lookback"], round(cell["threshold"]*640),
                             cell["top_k"], cell.get("combination") or cell.get("modules", ()),
                             cell["layers"])), ())
        return
    if type(cell.get("threshold")) in (int, float):
        for core, layers in prior_coordinates(cell, scope):
            yield prior_tree(core, layers)


def key(point, roster):
    if point[0] == "tree":
        _, n, tick, top, family, layers = point
        n, tick, top, family = canonical_core((n, tick, top, family))
        return ("tree", n, tick, top, family, layers)
    _, mode, *members = point
    return ("portfolio", mode, *sorted(roster[m][0] for m in members))


def declared_economics():
    for name in LANES:
        grid = job_grid(name)
        starts = (0, *grid.ends[:-1]) if hasattr(grid, "ends") else range(0, grid.total, 7)
        for start in starts:
            yield from economics(grid.cell(start), f"{LANES[name]}:{name}")
    for name in ("r11", "r14"):
        batch = json.loads(parent_asset(folder(name) / f"job_{name}", "batch.json"))
        if name == "r11":
            for _, core, layers in batch["points"]:
                yield prior_tree(core, layers)
        else:
            for point in batch["points"]:
                yield key(("portfolio", *point), batch["roster"])
    r17 = json.loads(parent_asset(root().parent / "z30_20261214/job_r17", "batch.json"))
    for index, period, offset, quantile, slots, weight in r17["points"]:
        if (period, offset, quantile, weight) == (1, 0, 0, 100):
            _, _, _, (n, t, _, family), layer = ANCHORS[index]
            yield prior_tree((n, t, slots, family), (layer,) if layer else ())
    r18 = json.loads(parent_asset(root().parent / "z31_20261214/job_r18", "batch.json"))
    for _, _, core, layers in r18["points"]:
        yield prior_tree(core, layers)


def prior_counts(ids):
    counts = {}
    for name, pin in chain({**HISTORY, "r5": MANIFEST_SHA}.items(),
                           ((name, None) for name in (*LANES, "r11", "r14"))):
        if name in LANES:
            path = predecessor(name) / f"aws_{name}/results/manifest.json"
        elif name in ("r11", "r14"):
            path = folder(name) / f"aws_{name}/results/manifest.json"
        else:
            archive = "aws_r4_final" if name == "r4" else f"aws_{name}"
            path = root().parent / "z12_20261208" / archive / "res/manifest.json"
        raw = read(path, 256 * MIB)
        if pin is not None and digest(raw) != pin:
            raise ValueError(f"{name} archived declaration differs")
        previous = json.loads(raw)["declared_cell_ids"]
        if not ids.isdisjoint(previous):
            raise ValueError(f"r19 ID overlaps {name}")
        counts[name] = len(previous)
    structural = structural_jobs()
    for lane, name, arms in ((30, "r17", 7), (31, "r18", 28)):
        job = root().parent / f"z{lane}_20261214/job_{name}"
        inventory = json.loads(read(job / "inventory.json", MIB))
        batch = json.loads(parent_asset(job, "batch.json"))
        if (inventory["run_id"] != name or inventory["g_pass"]
                or inventory["cells"] != len(batch["points"]) * arms):
            raise ValueError(f"{name} batch geometry differs")
        structural[name] = inventory["cells"]
    return counts, structural


def shared_ledger(ids, points):
    store = data("ky_store")
    pin_path = store / "MANIFEST.sha256"
    pin = read(pin_path, 256).decode().strip()
    raw = read(store / "manifest.json", 32 * MIB)
    doc = json.loads(raw)
    if digest(raw) != pin or doc["schema"] != "ky/v1":
        raise ValueError("shared ledger changed or has wrong schema")
    total, overlap = 0, set()
    for entry in doc["parts"]["cells"]:
        path = data(store / entry["file"])
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                raise ValueError("shared TrialLedger part SHA differs")
        parquet = pq.ParquetFile(path)
        if parquet.metadata.num_rows != entry["rows"]:
            raise ValueError("shared TrialLedger row count differs")
        total += entry["rows"]
        columns = ["key", "v2", "cell_json", "market", "scope"]
        for batch in parquet.iter_batches(columns=columns, batch_size=4096, use_threads=False):
            keys, old, payloads, markets, scopes = (col.to_pylist() for col in batch.columns)
            if not ids.isdisjoint(keys) or not ids.isdisjoint(old):
                raise ValueError("r19 overlaps shared TrialLedger ID")
            for raw, market, scope in zip(payloads, markets, scopes, strict=True):
                if market == "coin" and raw and ('"threshold"' in raw or '"representatives"' in raw):
                    overlap.update(points.intersection(economics(json.loads(raw).get("cell", {}), scope or "")))
    if read(pin_path, 256).decode().strip() != pin:
        raise ValueError("shared TrialLedger changed during audit")
    return dict(ledger_sha256=pin, ledger_rows=total), overlap


def audit(run):
    plan = run.grid.plan
    points = {key(point, plan.roster) for point in plan.points}
    if len(points) != len(plan.points):
        raise ValueError("r19 repeats economic coordinate")
    if points.intersection(declared_economics()):
        raise ValueError("r19 repeats a prior declared coordinate")
    if len({(sample, cost, delay, run.fingerprints[sample])
            for sample, cost, delay in ARMS}) != len(ARMS):
        raise ValueError("r19 repeats a scenario")
    ids = set()
    for ordinal in range(run.grid.total):
        row = run.expected(ordinal)
        pair = {row["cell_id"], row["v2"]}
        if len(pair) != 2 or not ids.isdisjoint(pair):
            raise ValueError(f"r19 repeats ID at ordinal {ordinal}")
        ids.update(pair)
    counts, structural = prior_counts(ids)
    ledger, overlaps = shared_ledger(ids, points)
    if overlaps:
        raise ValueError(f"r19 overlaps {len(overlaps)} shared economic coordinates")
    report = dict(prior_ids=counts, prior_structural=structural, audited_cells=run.grid.total,
                  overlap_ids=0, overlap_economics=0, **ledger)
    print("audit", report, flush=True)
    return report
