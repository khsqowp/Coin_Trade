"""Verify pinned TRAIN results in bounded groups and stage immutable ledger rows."""
from collections import Counter, defaultdict
from functools import lru_cache
import json
from math import fsum, isclose, isfinite, log1p
import os
import resource
from pathlib import Path
import sqlite3

from ba5_common import CUTOFF, MAX_PART, SCOPE, atomic, data, digest, encode
from rm1_benchmark import ANNUAL
from z8_collect_merge import row_for
from z12_standalone_run import Deadline, prepare, read, receipt
from z13_audit import year_adjustment
from z14_run import deduplicate, reason, relative
from z16_run import prepare as prepare_r4

R3_SHA = "d44ab96f43318d4fc281c566c930951aec40f37506a3d1d8cfb5eddd588f6023"
HERE = Path(__file__).resolve().parent


def root():
    return data(Path(os.environ["TRADING_DATA_DIR"]) / "cache/z17_20261210")


def spec(round_id):
    name = {"r3": "z15_spec_r3.json", "r4": "z16_spec_r4.json"}[round_id]
    data(root())
    return json.loads((HERE / name).read_bytes())


def source(round_id):
    cache = root().parent
    if round_id == "r3":
        return cache / "z12_20261208/aws_r3/res", cache / "z15_20261208/job_r3"
    base = cache / "z16_20261209"
    primary = base / "aws_r4/res"
    z12 = cache / "z12_20261208"
    candidates = (primary, z12 / "aws_r4/res", z12 / "aws_r4_full/res",
                  z12 / "aws_r4_partial/res")
    fallback = None
    for candidate in candidates:
        direct_parent = data(candidate.parent)
        if candidate.is_symlink():
            target = Path(os.path.normpath(direct_parent / candidate.readlink()))
            try:
                candidate = data(target)
            except RuntimeError:
                continue
        if not data(candidate / "manifest.json").is_file():
            continue
        fallback = fallback or candidate
        run_log = data(candidate / "run.log")
        if run_log.is_file() and json.loads(read(run_log, 8192))["state"] == "complete":
            return candidate, base / "job_r4"
    return fallback or data(primary), base / "job_r4"


def key(cell):
    return (cell.get("lookback") or 0, round(cell["threshold"] * 80), cell.get("top_k", 3),
            tuple(cell.get("combination", ())) or tuple(sorted(cell.get("modules", ()))))


def evidence_margins(evidence, market):
    scores = relative(evidence, market)
    cutoff = CUTOFF["crypto" if market == "coin" else market]
    for name, ref in evidence["benchmarks"].items():
        first, last = ref["dates"]
        years = evidence["year_metrics"][name]["excess_by_year"]
        if not first <= last <= cutoff or not years or any(
                not int(first[:4]) <= int(year) <= int(last[:4]) or not isfinite(value)
                for year, value in years.items()):
            raise ValueError("invalid TRAIN year evidence")
        values = ref["strategy"]["cagr"], ref["benchmark"]["cagr"]
        expected = (log1p(values[0]) - log1p(values[1])) * ref["days"] / ANNUAL[market]
        if not isclose(fsum(years.values()), expected, rel_tol=0, abs_tol=1e-10):
            raise ValueError("annual excess log returns disagree with CAGR")
    return scores


def checked_group(path, run, group, saved):
    part = run.part(group)
    blob = read(path / part, MAX_PART)
    side = json.loads(read(path / part.replace(".parquet", ".receipt.json"), 8192))
    cpu, wall = saved["cpu_seconds"], saved["wall_seconds"]
    if (side != saved or digest(blob) != saved["sha256"] or
            not all(isfinite(x) and x >= 0 for x in (cpu, wall)) or
            saved != receipt(run, group, blob, cpu, wall, saved.get("timing"))):
        raise ValueError(f"invalid checkpoint {part}")
    return run.decode(blob, group)


def stage_market(db, round_id, run, path, manifest, ids, position):
    market = run.grid.market
    completed = dict(db.execute("SELECT part, sha FROM parts WHERE round=? AND market=?",
                                (round_id, market)))
    run.expected = lru_cache(maxsize=16)(run.expected)
    adjust = year_adjustment(run)
    for group in range(run.grid.groups):
        name = run.part(group)
        saved = manifest["parts"].get(name)
        ordinals = run.grid.ordinals(group)
        if name in completed:
            if completed[name] != (saved["sha256"] if saved else ""):
                raise ValueError("staged receipt changed")
            continue
        rows = (checked_group(path, run, group, saved) if saved else
                [dict(run.expected(i), status="missing", evidence=None, error=None) for i in ordinals])
        for row in rows:
            if row["cell_id"] != ids[position + row["ordinal"]]:
                raise ValueError("declared identity mismatch")
            stage_row(db, round_id, market, run, row, name, saved, adjust)
        db.execute("INSERT INTO parts VALUES (?,?,?,?)",
                   (round_id, market, name, saved["sha256"] if saved else ""))
        if group % 256 == 255:
            db.commit()
    db.commit()


def stage_row(db, round_id, market, run, row, name, saved, adjust):
    item = row_for(row, run.batch, name)
    item["scope"] = f"z17:{round_id}:{market}"
    if row["status"] == "ok":
        evidence = json.loads(row["evidence"])
        scores = evidence_margins(evidence, market)
        cell = json.loads(row["cell"])
        arm = run.grid.arms.index((cell["sample"], cell["cost"], cell["delay"]))
        year = adjust(evidence) if arm < 3 else {}
        db.execute("INSERT INTO arms VALUES (?,?,?,?,?,?,?)",
                   (round_id, market, encode(key(cell)), arm, row["cell_id"],
                    encode(scores), encode(year)))
        evidence["y3_cpu_seconds"] = saved["cpu_seconds"] / saved["cells"]
        item["metrics_json"] = encode(evidence).decode()
    db.execute("INSERT INTO cells VALUES (?,?,?)", (row["cell_id"], round_id, encode(item)))


def stage(db, round_id):
    path, inputs = map(data, source(round_id))
    if not (path / "manifest.json").is_file():
        return False
    raw = read(path / "manifest.json", 256 * 1024**2)
    if round_id == "r3" and digest(raw) != R3_SHA:
        raise ValueError("r3 manifest SHA mismatch")
    manifest = json.loads(raw)
    if (manifest["scope"], manifest["g_pass"]) != (SCOPE, 0):
        raise ValueError("research scope mismatch")
    if round_id == "r4" and manifest["state"] != "complete":
        return False
    batch = spec(round_id)
    runs = (prepare if round_id == "r3" else prepare_r4)(inputs, batch, Deadline(600))
    binding = dict(batches=[r.batch for r in runs], spec={"grids": batch["grids"]})
    if json.loads(read(path / "z12_binding.json", 65536)) != binding:
        raise ValueError("batch binding mismatch")
    names = {r.part(g) for r in runs for g in range(r.grid.groups)}
    ids = manifest["declared_cell_ids"]
    cpu = fsum(part["cpu_seconds"] for part in manifest["parts"].values())
    if (set(manifest["parts"]) != names or len(ids) != sum(r.grid.total for r in runs)
            or len(set(ids)) != len(ids) or manifest["failed_cells"] != 0
            or manifest["evaluated_cells"] != len(ids)
            or manifest["ledger"]["cells_counted_in_denominator"] != len(ids)
            or manifest["ledger"]["cost_micros"] != 0
            or not isclose(cpu, manifest["ledger"]["cpu_seconds"], rel_tol=1e-12)
            or manifest["state"] != "complete"):
        raise ValueError("incomplete or inconsistent results")
    position = 0
    for run in runs:
        stage_market(db, round_id, run, path, manifest, ids, position)
        position += run.grid.total
    return True


def classify(db, round_id, market):
    grouped = defaultdict(dict)
    for k, arm, cell_id, scores, years in db.execute(
            "SELECT coord,arm,id,scores,years FROM arms NOT INDEXED WHERE round=? AND market=?",
            (round_id, market)):
        n, t, top, combo = json.loads(k)
        grouped[n, t, top, tuple(combo)][arm] = cell_id, json.loads(scores), json.loads(years)
    effects = {k: min(arms[0][1].values()) for k, arms in grouped.items() if len(arms) == 7}
    records, signatures = {}, {}
    for k, base in effects.items():
        n, t, top, combo = k
        neighbors = sum(effects.get((n+dn, t+dt, top, combo), float("-inf")) >= base / 2
                        for dn in (-5, 0, 5) for dt in (-4, 0, 4) if dn or dt)
        items = [grouped[k][arm] for arm in range(7)]
        values = [min(item[1].values()) for item in items]
        years = [item[2] for item in items[:3]]
        margins = [*values[:3], min(v for arm in years for v in arm.values()), min(values[3:])]
        dedup_key = (n, t / 80, top, combo)
        records[dedup_key] = dict(status=reason(margins, neighbors), key=dedup_key,
                                 margins=margins, base_id=items[0][0], neighbors=neighbors)
        signatures[dedup_key] = encode([*[item[1] for item in items], *years])
    deduplicate(records, signatures)
    return list(records.values())


def connect():
    db = sqlite3.connect(data(root() / "staging.sqlite3"))
    db.execute("PRAGMA temp_store=MEMORY")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS parts(round,market,part,sha,PRIMARY KEY(round,market,part));
        CREATE TABLE IF NOT EXISTS arms(round,market,coord,arm,id,scores,years,
                                        PRIMARY KEY(round,market,coord,arm));
        CREATE TABLE IF NOT EXISTS cells(id PRIMARY KEY,round,payload);
    """)
    return db


def main():
    with connect() as db:
        for round_id in ("r3", "r4"):
            if stage(db, round_id):
                for market in ("coin", "us"):
                    records = classify(db, round_id, market)
                    atomic(data(root() / f"{round_id}_{market}.json"), encode(records))
                    print(round_id, market, Counter(r["status"] for r in records), flush=True)
        print("audit_peak_rss_kib", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, flush=True)


if __name__ == "__main__":
    main()
