"""Classify r5 and reconcile the cumulative TRAIN-only statistical roster."""
from collections import Counter, defaultdict
from contextlib import closing
import json
import resource
import sqlite3

from ba5_common import atomic, data, digest, encode
from z12_standalone_run import prepare as prepare_r3
from z13_audit import AWS, pinned
from z14_run import R2, deduplicate, reason, relative, restore
from z16_run import prepare as prepare_r4
from z17_audit import Deadline, R3_SHA, classify, read, source as older_source, spec
from z17_design import economic, records, report_stats
from z17_run import prepare as prepare_r5
from z18_analysis import cluster_stats, coordinate, readonly_r3
from z18_merge import root as root_r4
from z19_merge import EXPECTED, MANIFEST_SHA, connect, inputs, root, source

LIMIT = 300
ROUND_SHA = dict(r1=AWS[1], r2=R2[1], r3=R3_SHA,
                 r4="6db1da6e2c89ee90680c9a68674384186c3c360775e38d5723ec24ce8d814fb2",
                 r5=MANIFEST_SHA)


def neighbors(point, effects):
    look, tick, top, combo = point
    base = effects[point]
    return sum(effects.get((look+dn, tick+dt, top, combo), float("-inf")) >= base/2
               for dn in (-1, 0, 1) for dt in (-1, 0, 1) if dn or dt)


def classify_r5(db):
    grouped = defaultdict(dict)
    for coord, arm, cid, scores, years in db.execute(
            "SELECT coord,arm,id,scores,years FROM arms NOT INDEXED WHERE round='r5' AND market='coin'"):
        n, tick, top, combo = json.loads(coord)
        grouped[n, tick, top, tuple(combo)][arm] = cid, json.loads(scores), json.loads(years)
    if len(grouped) * 7 != EXPECTED or any(set(a) != set(range(7)) for a in grouped.values()):
        raise ValueError("r5 has incomplete coordinates")
    effects = {point: min(arms[0][1].values()) for point, arms in grouped.items()}
    results, signatures = {}, {}
    for point, arms in grouped.items():
        n, tick, top, combo = point
        parts = [arms[i] for i in range(7)]
        values = [min(scores.values()) for _, scores, _ in parts]
        years = [item[2] for item in parts[:3]]
        margins = [*values[:3], min(value for y in years for value in y.values()), min(values[3:])]
        count = neighbors(point, effects)
        key = n, tick / 80, top, combo
        results[key] = dict(key=key, status=reason(margins, count), margins=margins,
                            neighbors=count, base_id=parts[0][0])
        signatures[key] = encode([*[item[1] for item in parts], *years])
    deduplicate(results, signatures)
    return list(results.values())


def regions(rows):
    points = {coordinate(row) for row in rows if row["status"] == "KEEP"}
    groups = []
    while points:
        start = min(points)
        points.remove(start)
        component = [start]
        for n, tick, top, combo in component:
            found = points & {(n+dn, tick+dt, top, combo)
                              for dn, dt in ((1, 0), (-1, 0), (0, 1), (0, -1))}
            points -= found
            component.extend(sorted(found))
        groups.append(sorted(component))
    return sorted(groups, key=lambda group: (-len(group), group))


def load_manifest(path, sha):
    raw = read(path / "manifest.json", 256 * 1024**2)
    if digest(raw) != sha:
        raise ValueError("historical receipt manifest SHA mismatch")
    return json.loads(raw)


def receipts(path, manifest, inspect_times):
    counts, cpu, timing = Counter(), Counter(), Counter()
    times = []
    for name, part in manifest["parts"].items():
        split = part.get("timing")
        if not split or sum(v["cells"] for v in split.values()) != part["cells"]:
            raise ValueError("missing per-area receipt timing")
        for label, values in split.items():
            area = "us" if name.startswith("z8_us_") else label
            counts[area] += values["cells"]
            timing[area] += values["cpu_seconds"]
            cpu[area] += part["cpu_seconds"] * values["cells"] / part["cells"]
        if inspect_times:
            times.append((data(path / name).stat().st_mtime, part["cells"]))
    if sum(counts.values()) != manifest["evaluated_cells"]:
        raise ValueError("area cell count mismatch")
    result = dict(areas={a: dict(cells=n, cpu=cpu[a], seconds_per_cell=cpu[a] / n,
                                 timed_seconds_per_cell=timing[a] / n)
                         for a, n in counts.items()},
                  cpu_seconds=manifest["ledger"]["cpu_seconds"],
                  manifest_wall=manifest["wall_seconds"])
    if times:
        resume_start = data(path / "manifest.json").stat().st_mtime - result["manifest_wall"]
        resume_cells = sum(n for timestamp, n in times if timestamp >= resume_start)
        times = sorted(timestamp for timestamp, _ in times)
        gaps = sorted((b-a, a, b) for a, b in zip(times, times[1:]) if b-a >= 60)
        result.update(first_part=times[0], last_part=times[-1], gaps=gaps,
                      resume_start=resume_start, resume_cells=resume_cells,
                      resume_cells_per_hour=resume_cells * 3600 / result["manifest_wall"],
                      elapsed_cells_per_hour=sum(counts.values()) * 3600 / (times[-1]-times[0]),
                      cpu_16v_cells_per_hour=sum(counts.values()) * 16 * 3600 / sum(cpu.values()))
    return result


def volume(folders):
    seen, rounds = set(), {}
    for rid, path in folders.items():
        manifest = load_manifest(path, ROUND_SHA[rid])
        ids = set(manifest.pop("declared_cell_ids"))
        if len(ids) != manifest["evaluated_cells"] or manifest["failed_cells"]:
            raise ValueError("round evaluation count differs from manifest IDs")
        row = dict(evaluated=len(ids), repeat=len(ids & seen), unique=len(ids - seen))
        if rid in ("r3", "r4", "r5"):
            row.update(receipts(path, manifest, rid == "r5"))
        seen.update(ids)
        rounds[rid] = row
    if rounds["r2"]["repeat"] != rounds["r1"]["evaluated"]:
        raise ValueError("r1 evaluation IDs are not contained in r2")
    totals = defaultdict(Counter)
    for item in rounds.values():
        for area, rate in item.get("areas", {}).items():
            totals[area].update(cells=rate["cells"], cpu=rate["cpu"])
    combined = {area: dict(total, seconds_per_cell=total["cpu"] / total["cells"])
                for area, total in totals.items()}
    return dict(rounds=rounds, unique=len(seen), combined=combined,
                gross=sum(r["evaluated"] for r in rounds.values()))


def choose_replays(keep):
    old = [item for item in keep if item[0] != "r5"]
    new = sorted((item for item in keep if item[0] == "r5"),
                 key=lambda item: (-item[2]["margins"][0], item[2]["base_id"]))
    if len(old) > LIMIT:
        raise ValueError("historical KEEP alone exceeds replay limit")
    return old + new[:LIMIT-len(old)]


def load_replay(round_id, row, market, dbs):
    if round_id == "r2":
        return row, {}
    found = dbs[round_id].execute("SELECT payload FROM cells WHERE id=?", (row["base_id"],)).fetchone()
    if found is None:
        raise ValueError("KEEP evidence absent from staging")
    cell = json.loads(found[0])
    evidence = json.loads(cell["metrics_json"])
    return dict(row, ordinal=int(cell["source_ref"]), scores=relative(evidence, market)), evidence


def legacy_batch(r2_input):
    batch = pinned(r2_input / "batch.json",
                   "c1d258de95f04921be96c2752c792c3a4ade00cf8d5f31cb93f41c6c5c09ecab")
    return {**batch, "grids": [dict(entry, count=count) for entry, count in
                               zip(batch["grids"], (30240, 6048), strict=True)]}


def prepare_legacy(base):
    directory = base / "job_r2"
    return next(r for r in prepare_r3(directory, legacy_batch(directory), Deadline(1200))
                if r.grid.market == "coin")


def legacy_record(run, record, archive):
    saved = archive.row(record["ordinal"], record["base_id"])
    fresh = run.expected(record["ordinal"])
    old_versions, new_versions = (json.loads(row["versions"]) for row in (saved, fresh))
    if (any(saved[k] != fresh[k] for k in ("cell", "data_hash"))
            or old_versions["cost"] != new_versions["cost"]):
        raise ValueError("archived r2 replay identity differs")
    evidence = json.loads(saved["evidence"])
    if relative(evidence, "coin") != record["scores"]:
        raise ValueError("archived r2 replay scores differ")
    return dict(record, base_id=fresh["cell_id"]), evidence


def statistics(keep, n, dbs, r2_input):
    selected = choose_replays(keep)
    job, r5 = inputs()
    from z19_overlap import ArchivedR2

    archive = ArchivedR2(r2_input.parent)
    batch2 = legacy_batch(r2_input)
    plans = {
        "r2": (prepare_r3, r2_input, batch2),
        "r3": (prepare_r3, older_source("r3")[1], spec("r3")),
        "r4": (prepare_r4, older_source("r4")[1], spec("r4")),
        "r5": (prepare_r5, job, r5),
    }
    primary, binding, effects, refs, labels = {}, {}, {}, {}, {}
    worst = 0
    for round_id in sorted({r for r, _, _ in selected}):
        prepare, directory, batch = plans[round_id]
        runs = {r.grid.market: r for r in prepare(directory, batch, Deadline(1200))}
        for _, market, row in (item for item in selected if item[0] == round_id):
            cid = row["base_id"]
            record, evidence = load_replay(round_id, row, market, dbs)
            run = runs[market]
            if round_id == "r2":
                record, evidence = legacy_record(run, record, archive)
            primary[cid], binding[cid], refs[cid], diff = restore(run, record)
            annual = evidence.get("year_metrics", {}).get(run.evaluate.primary, {}).get("excess_by_year", {})
            positive = {year: value for year, value in annual.items() if value > 0}
            effects[cid] = row["margins"][0]
            labels[cid] = dict(round=round_id, market=market, key=row["key"],
                               bear_2022=annual.get("2022"),
                               share_2021=positive.get("2021", 0) / sum(positive.values()) if positive else None)
            worst = max(worst, diff)
    return cluster_stats(keep, n, primary, binding, effects, refs, labels, worst)


def roster(historical, current, aliases=()):
    unique = {}
    prior_points = set()
    for rid, market, rows in historical + [("r5", "coin", current)]:
        for row in rows:
            if row["status"] == "KEEP":
                point = market, economic(coordinate(row))
                if rid == "r5" and row["base_id"] in aliases and point in prior_points:
                    continue
                if rid != "r5":
                    prior_points.add(point)
                unique.setdefault(row["base_id"], (rid, market, row))
    return list(unique.values())


def main():
    cache = root().parent
    aws = cache / "z12_20261208"
    r2 = json.loads(read(cache / "z14_20261208.json", 80 * 1024**2))["records"]
    folders = {"r1": aws / "aws_r1/res", "r2": aws / "aws_r2/res",
               "r3": older_source("r3")[0], "r4": older_source("r4")[0], "r5": source()}
    volumes = volume(folders)
    r4_db = data(root_r4() / "staging.sqlite3").as_uri() + "?mode=ro"
    merge = json.loads(read(root() / "z19_alias_merge.json", 8192))
    with (closing(connect()) as db, closing(readonly_r3()) as old,
          closing(sqlite3.connect(r4_db, uri=True)) as r4):
        current = classify_r5(db)
        historical = [(r, m, rows) for m in ("coin", "us") for r, rows in (
            ("r2", r2[m]), ("r3", records("r3", m)), ("r4", classify(r4, "r4", m)))]
        prior = {economic(coordinate(row)) for _, market, rows in historical
                 if market == "coin" for row in rows}
        now = [economic(coordinate(row)) for row in current]
        aliases = json.loads(read(root() / "z19_aliases.json", 16 * 1024**2))["mapping"]
        keep = roster(historical, current, aliases)
        result = dict(volume=volumes, status=Counter(r["status"] for r in current),
                      ranks=report_stats(current), regions=regions(current),
                      keep_by_round=Counter(r for r, _, _ in keep),
                      cross_economic=sum(p in prior for p in now),
                      internal_economic=len(now)-len(set(now)),
                      by_area={area: Counter(row["status"] for row in current
                                            if (len(row["key"][3]) == 7) == (area == "expansion"))
                               for area in ("precision", "expansion")})
        atomic(root() / "z19_summary.json", encode(result))
        print("r5", result["status"], "KEEP by round", result["keep_by_round"], flush=True)
        stats = statistics(keep, merge["summary"]["cells_counted_in_denominator"],
                           {"r3": old, "r4": r4, "r5": db}, aws / "job_r2")
    stats["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    atomic(root() / "z19_stats.json", encode(stats))
    print("replayed", stats["replayed"], "clusters", len(stats["clusters"]), stats["scores"], flush=True)


if __name__ == "__main__":
    main()
