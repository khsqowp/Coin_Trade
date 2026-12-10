"""Freeze r6 candidates and audit every arm against historical TRAIN admissions."""

import argparse
from contextlib import closing
from hashlib import file_digest
from itertools import product
import json

import sqlite3

import pyarrow.parquet as pq

from ba5_common import atomic, data, digest, encode
from z15_modules import catalog
from z17_audit import key, read, root as r5_root
from z17_design import allocation
from z17_merge import ChunkStore
from z19_analysis import ROUND_SHA, classify_r5
from z19_merge import root as r5_results
from z20_run import Deadline, declaration, prepare

CAPS = {"plateau": 12857, "atr": 15714, "hold": 15714, "weight": 15714, "reserve": 11428}
CATALOG = frozenset(catalog("coin"))
ARMS = range(7)


def root():
    return data(r5_root().parent / "z20_20261210")


def canonical(point):
    n, tick, top, combo = point
    if len(combo) < 7:
        if not set(combo) <= {"atr_stop", "inverse_vol"}:
            return point
        combo = ("k2_momentum", 1, False, "atr" if "atr_stop" in combo else "none",
                 False, False, int("inverse_vol" in combo))
    indicator, sign, signal, stop, take, hold, mode = combo[:7]
    multiplier = 2 if stop == "atr" else 0
    holding = 10 if hold else 0
    if len(combo) == 9:
        axis, value = combo[7:]
        if axis == "atr":
            stop, multiplier = "atr", value
        else:
            holding = value
    return n or (20 if indicator == "k2_momentum" else 0), tick, top, (
        indicator, sign, signal, stop, take, holding, mode, multiplier)


def readonly(path):
    return sqlite3.connect(data(path).as_uri() + "?mode=ro", uri=True)


def unpack_point(raw):
    n, tick, top, combo = json.loads(raw)
    return n, tick, top, tuple(combo)


def historic(cache):
    arms, manifest_ids, stats = set(), set(), {}
    aws = cache / "z12_20261208"
    dbs = {"r3": cache / "z17_20261210", "r4": cache / "z18_20261210", "r5": r5_results()}
    r2 = json.loads(read(cache / "z14_20261208.json", 80 * 1024**2))["records"]["coin"]
    aliases = json.loads(read(r5_results() / "z19_aliases.json", 16 * 1024**2))["mapping"]
    all_r2 = None
    for rid, pin in ROUND_SHA.items():
        folder = "aws_r4_final" if rid == "r4" else f"aws_{rid}"
        path = data(aws / folder / "res/manifest.json")
        raw = read(path, 256 * 1024**2)
        if digest(raw) != pin:
            raise ValueError(f"{rid} manifest hash changed")
        manifest = json.loads(raw)
        ids = set(manifest["declared_cell_ids"])
        if len(ids) != len(manifest["declared_cell_ids"]):
            raise ValueError(f"{rid} duplicate declared IDs")
        manifest_ids.update(ids)
        stats[rid] = {"declared": len(ids), "coin_arms": 0, "sha256": pin}
        if rid == "r1":
            all_r2 = ids
            continue
        if rid == "r2":
            if not all_r2 <= ids:
                raise ValueError("r1 ID coverage is incomplete")
            rows = ((canonical((r["key"][0], round(r["key"][1] * 80), r["key"][2],
                                tuple(r["key"][3]))), arm, cid)
                    for r in r2 for arm, cid in enumerate(r["ids"]))
            stats["r1"]["coin_arms"] = sum(cid in all_r2 for r in r2 for cid in r["ids"])
            consume(rows, ids, arms, stats[rid], manifest, aliases)
        else:
            with closing(readonly(dbs[rid] / "staging.sqlite3")) as db:
                rows = ((canonical(unpack_point(raw)), arm, cid) for raw, arm, cid in db.execute(
                    "SELECT coord,arm,id FROM arms NOT INDEXED WHERE round=? AND market='coin'", (rid,)))
                consume(rows, ids, arms, stats[rid], manifest, aliases)
    if not set(aliases) <= manifest_ids or not set(aliases.values()) <= manifest_ids:
        raise ValueError("Z19 alias IDs are absent from pinned manifests")
    print("historical scenario ID coverage", stats, flush=True)
    return arms, manifest_ids, stats


def consume(rows, ids, arms, stats, manifest, aliases):
    expected = {cid for name, receipt in manifest["parts"].items() if name.startswith("z8_coin_")
                for cid in receipt["cell_ids"]}
    observed = set()
    for point, arm, cid in rows:
        if arm not in ARMS or cid not in ids or cid in observed:
            raise ValueError("historical scenario identity differs")
        observed.add(cid)
        arms.add((point, arm))
    if observed != expected:
        raise ValueError("historical coin arm coverage differs from receipts")
    stats["coin_arms"] = len(observed)
    stats["aliases"] = sum(cid in aliases for cid in observed)


def ledger_coordinate(row, grid_arms):
    doc = json.loads(row["cell_json"] or "{}")
    cell = doc.get("cell")
    if not isinstance(cell, dict) or type(cell.get("threshold")) not in (int, float):
        return None
    if not any(name in cell for name in ("modules", "combination")):
        return None
    tick = cell["threshold"] * 80
    if abs(tick - round(tick)) > 1e-9:
        return None
    saved = json.loads(row["scenario_json"] or "{}")
    scenario = (cell.get("sample") or saved.get("sample") or "full",
                cell.get("cost") or saved.get("cost") or 1,
                cell.get("delay") or saved.get("delay") or 1)
    if scenario in grid_arms:
        return canonical(key(cell)), grid_arms.index(scenario)
    return None


def ledger_candidates(candidates, by_id, arms, grid_arms, legacy_only=False):
    store = ChunkStore()
    manifest = store._manifest()
    ids, legacy = set(), set()
    for entry in manifest["parts"]["cells"]:
        path = data(store.root / entry["file"])
        if legacy_only and known_batch_part(path):
            continue
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                raise ValueError("TrialLedger part hash mismatch")
        table = pq.ParquetFile(path)
        if table.metadata.num_rows != entry["rows"]:
            raise ValueError("TrialLedger part length mismatch")
        for batch in table.iter_batches(batch_size=2048, use_threads=False, columns=[
                "key", "v2", "market", "scope", "cell_json", "scenario_json"]):
            for row in batch.to_pylist():
                if row["key"] in by_id or row["v2"] in by_id:
                    ids.add(by_id.get(row["key"], by_id.get(row["v2"])))
                if row["market"] != "coin" or row["scope"].startswith("z17:"):
                    continue
                hit = ledger_coordinate(row, grid_arms)
                if hit and hit[0] in candidates:
                    legacy.add(hit[0])
                    arms.add(hit)
    return ids, legacy, sum(p["rows"] for p in manifest["parts"]["cells"])


def known_batch_part(path):
    metadata = pq.ParquetFile(path).metadata
    for index in range(metadata.num_columns):
        if metadata.schema.column(index).name == "scope":
            break
    else:
        return False
    for group in range(metadata.num_row_groups):
        stats = metadata.row_group(group).column(index).statistics
        if not stats or not stats.has_min_max or not stats.min.startswith("z17:") or not stats.max.startswith("z17:"):
            return False
    return True


def ranked(rows):
    seeds = []
    for row in rows:
        p = row["key"]
        combo = tuple(p[3])
        if row["status"] != "KEEP" or not (not combo or combo == ("atr_stop",)
                                          or combo[:2] == ("k2_momentum", 1)):
            continue
        seeds.append((row, (p[0], round(p[1] * 80), p[2], combo)))
    return [point for _, point in sorted(
        seeds, key=lambda item: (-min(item[0]["margins"]), -item[0]["margins"][0], item[1]))]


def families(combo, area):
    if area in ("plateau", "reserve"):
        yield combo
        return
    if len(combo) < 7:
        combo = ("k2_momentum", 1, False, "atr" if combo else "none", False, False, 0)
    if area == "weight":
        swapped = (*combo[:6], 1 - combo[6])
        if swapped in CATALOG or swapped == ("k2_momentum", 1, False, "none", False, False, 1):
            yield swapped
        return
    if area == "atr" and combo[3] in ("none", "atr"):
        # Activate the ATR exit in the base tree before replacing its multiplier.
        base = (*combo[:3], "atr", *combo[4:])
        yield from ((*base, "atr", v) for v in (1, 1.5, 2.5, 3, 4, 5))
    elif area == "hold":
        base = (*combo[:5], True, combo[6])
        yield from ((*base, "hold", v) for v in (3, 5, 7, 15, 20, 30))


def choose(seeds, old):
    selected = {}
    seen = {point for point, _ in old}
    for area, cap in CAPS.items():
        dn, dt, dk = {"plateau": (4, 8, 1), "reserve": (8, 16, 2), "weight": (4, 10, 1)}.get(area, (2, 3, 0))
        offsets = sorted(product(range(-dn, dn+1), range(-dt, dt+1), range(-dk, dk+1)),
                         key=lambda p: (abs(p[0])*4 + abs(p[1]) + abs(p[2])*4, p))
        chosen = []
        for n, tick, top, combo in seeds:
            for family in families(combo, area):
                for x, y, z in offsets:
                    point = n+x, tick+y, top+z, family
                    if not (5 <= point[0] <= 60 and -160 <= point[1] <= 160 and 1 <= point[2] <= 10):
                        continue
                    coord = canonical(point)
                    if coord not in seen:
                        seen.add(coord)
                        chosen.append(point)
                    if len(chosen) == cap:
                        break
                if len(chosen) == cap:
                    break
            if len(chosen) == cap:
                break
        selected[area] = chosen
    return selected


def make_spec(base, points):
    entry, = base["grids"]
    return {**base, "deadline_seconds": 28800, "shards": 256, "grids": [
        dict({k: v for k, v in entry.items() if k != "r5"}, r6=allocation(points),
             count=len(points) * len(ARMS))]}


def audit_run(run, history_ids):
    ids, v2, points = {}, set(), set()
    for ordinal in range(run.grid.total):
        cell = run.grid.cell(ordinal)
        arm = run.grid.arms.index((cell["sample"], cell["cost"], cell["delay"]))
        point = canonical(key(cell))
        expected = run.expected(ordinal)
        if ((point, arm) in points or expected["cell_id"] in ids or expected["v2"] in v2
                or expected["cell_id"] in history_ids):
            raise ValueError("r6 arm identity overlaps")
        points.add((point, arm))
        ids[expected["cell_id"]] = ids[expected["v2"]] = point
        v2.add(expected["v2"])
    return ids, points


def reconcile_legacy(directory):
    """Recheck legacy scenario encodings without recomputing the r6 identities."""
    plan_path = directory / "z20_spec_r6.json"
    raw = read(plan_path, 16 * 1024**2)
    batch = json.loads(raw)
    stats = json.loads(read(directory / "z20_design.json", 65536))
    if digest(raw) != stats["sha256"]:
        raise ValueError("r6 audited spec differs")
    _, grid = next(declaration(batch))
    points = [(n, tick, top, grid.plan.families[family]) for family, n, tick, top in grid.plan.points]
    _, legacy, _ = ledger_candidates({canonical(p) for p in points}, {}, set(), grid.arms, legacy_only=True)
    counts = {}
    start = 0
    for area in CAPS:
        end = start + stats["per_area"][area] // 7
        counts[area] = sum(canonical(p) not in legacy for p in points[start:end]) * 7
        start = end
    assert start == len(points)
    kept = [p for p in points if canonical(p) not in legacy]
    entry, = batch["grids"]
    final = make_spec({"grids": [{k: v for k, v in entry.items() if k != "r6"}]}, kept)
    stats.update(cells=len(kept)*7, settings=len(kept), per_area=counts,
                 legacy_recheck_excluded=len(legacy)*7, sha256=digest(encode(final)),
                 estimated_hours=len(kept)*7/63000)
    atomic(plan_path, encode(final))
    atomic(directory / "z20_design.json", encode(stats))
    print(stats, flush=True)


def main():
    directory = root()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reconcile-legacy", action="store_true")
    if parser.parse_args().reconcile_legacy:
        reconcile_legacy(directory)
        return
    parent = data(r5_root() / "job_r5")
    base = json.loads(read(parent / "batch.json", 16 * 1024**2))
    old, ids, historic_stats = historic(directory.parent)
    with closing(readonly(r5_results() / "staging.sqlite3")) as db:
        seeds = ranked(classify_r5(db))
    chosen = choose(seeds, old)
    print("allocated settings", {k: len(v) for k, v in chosen.items()}, flush=True)
    points = [p for area in chosen.values() for p in area]
    batch = make_spec(base, points)
    run, = prepare(parent, batch, Deadline(7200))
    by_id, arms = audit_run(run, ids)
    print("candidate scenario ID coverage", len(arms), flush=True)
    candidates = {point for point, _ in arms}
    exact, legacy, ledger_rows = ledger_candidates(candidates, by_id, old, run.grid.arms)
    excluded = exact | legacy
    chosen = {area: [p for p in group if canonical(p) not in excluded] for area, group in chosen.items()}
    kept = [p for area in chosen.values() for p in area]
    final = make_spec(base, kept)
    list(declaration(final))
    if any((p, arm) in old for p, arm in arms if p not in excluded):
        raise ValueError("historical scenario overlap remains")
    atomic(directory / "z20_spec_r6.json", encode(final))
    stats = dict(cells=len(kept)*7, settings=len(kept), per_area={k: len(v)*7 for k, v in chosen.items()},
                 seeds=len(seeds), prior=historic_stats, ledger_physical_rows=ledger_rows,
                 excluded_by_ledger=len(excluded)*7, audited_cells=len(arms),
                 sha256=digest(encode(final)), estimated_hours=len(kept)*7/63000)
    atomic(directory / "z20_design.json", encode(stats))
    print(stats, flush=True)


if __name__ == "__main__":
    main()
