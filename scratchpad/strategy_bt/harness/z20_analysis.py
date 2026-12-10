"""Classify r6 TRAIN settings and replay a bounded cumulative KEEP roster."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack, closing
import json

from ba5_common import atomic, data, encode
from z12_standalone_run import prepare as prepare_r3
from z14_run import deduplicate, reason, restore
from z16_run import prepare as prepare_r4
from z17_audit import Deadline, classify, read, source, spec
from z17_design import records
from z17_run import prepare as prepare_r5
from z18_analysis import cluster_stats, coordinate
from z19_analysis import classify_r5, legacy_batch, legacy_record, load_replay, neighbors, roster
from z19_merge import inputs as r5_inputs
from z19_overlap import ArchivedR2
from z20_design import canonical, readonly, root, unpack_point
from z20_merge import connect, inputs
from z20_run import declaration, prepare

LIMIT = 300


def evaluate_setting(parts, retained):
    if set(parts) != set(range(7)):
        return "INCOMPLETE", [], b""
    scores = [parts[i][1] for i in range(7)]
    years = [parts[i][2] for i in range(3)]
    values = [min(s.values()) for s in scores]
    margins = [*values[:3], min(value for y in years for value in y.values()), min(values[3:])]
    return reason(margins, retained), margins, encode([*scores, *years])


def classify_r6(db, batch, old_effects):
    groups = defaultdict(dict)
    for raw, arm, cid, scores, years in db.execute("SELECT coord,arm,id,scores,years FROM arms"):
        groups[unpack_point(raw)][arm] = cid, json.loads(scores), json.loads(years)
    effects = dict(old_effects)
    for point, parts in groups.items():
        if len(parts) == 7:
            effects[canonical(point)] = min(parts[0][1].values())
    _, grid = next(declaration(batch))
    records, signatures = {}, {}
    for family, look, tick, top in grid.plan.points:
        combo = grid.plan.families[family]
        point = look, tick, top, combo
        parts = groups.get(point, {})
        count = neighbors(canonical(point), effects) if len(parts) == 7 else 0
        status, margins, signature = evaluate_setting(parts, count)
        key = look, tick/80, top, combo
        records[key] = dict(key=key, status=status, margins=margins, neighbors=count,
                            base_id=parts[0][0] if 0 in parts else None)
        signatures[key] = signature
    deduplicate(records, signatures)
    return list(records.values())


def old_evidence(r2, dbs):
    effects = {canonical(coordinate(r)): r["margins"][0] for r in r2}
    for rid in ("r3", "r4", "r5"):
        for raw, scores in dbs[rid].execute(
                "SELECT coord,scores FROM arms NOT INDEXED WHERE round=? AND market='coin' AND arm=0", (rid,)):
            # First verified evidence wins when r5 has a Z19 economic alias.
            effects.setdefault(canonical(unpack_point(raw)), min(json.loads(scores).values()))
    return effects


def choose_replays(keep):
    def ranked(rid):
        return sorted((item for item in keep if item[0] == rid),
                      key=lambda item: (-item[2]["margins"][0], item[2]["base_id"]))

    baseline = [item for item in keep if item[0] in ("r2", "r3", "r4")]
    if len(baseline) > LIMIT:
        raise ValueError("historical reference roster exceeds evaluation cap")
    old, new = ranked("r5"), ranked("r6")
    remaining = LIMIT - len(baseline)
    take_new = min(len(new), max(remaining // 2, remaining - len(old)))
    return baseline + old[:remaining-take_new] + new[:take_new]


def statistics(keep, denominator, dbs, cache):
    selected = choose_replays(keep)
    directory = cache / "z12_20261208/job_r2"
    archive = ArchivedR2(directory.parent)
    job5, spec5 = r5_inputs()
    job6, spec6 = inputs()
    plans = dict(r2=(prepare_r3, directory, legacy_batch(directory)),
                 r3=(prepare_r3, source("r3")[1], spec("r3")),
                 r4=(prepare_r4, source("r4")[1], spec("r4")),
                 r5=(prepare_r5, job5, spec5), r6=(prepare, job6, spec6))
    primary, binding, effects, refs, labels = {}, {}, {}, {}, {}
    worst = 0.
    for rid in sorted({r for r, _, _ in selected}):
        build, folder, batch = plans[rid]
        runs = {run.grid.market: run for run in build(folder, batch, Deadline(1200))}
        for _, market, row in (item for item in selected if item[0] == rid):
            cid = row["base_id"]
            record, evidence = load_replay(rid, row, market, dbs)
            run = runs[market]
            if rid == "r2":
                record, evidence = legacy_record(run, record, archive)
            primary[cid], binding[cid], refs[cid], diff = restore(run, record)
            annual = evidence.get("year_metrics", {}).get(run.evaluate.primary, {}).get("excess_by_year", {})
            positive = {year: value for year, value in annual.items() if value > 0}
            effects[cid] = row["margins"][0]
            labels[cid] = dict(round=rid, market=market, key=row["key"], bear_2022=annual.get("2022"),
                               share_2021=positive.get("2021", 0) / sum(positive.values()) if positive else None)
            worst = max(worst, diff)
    if not primary:
        return dict(keep=len(keep), replayed=0, raw_trials=denominator, clusters=[], scores={})
    return cluster_stats(keep, denominator, primary, binding, effects, refs, labels, worst)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-sha256", required=True)
    pin = parser.parse_args().manifest_sha256
    with ExitStack() as stack:
        current = stack.enter_context(closing(connect(pin, readonly=True)))
        merge = json.loads(read(root() / f"z20_merge_{pin}.json", 65536))
        if merge["manifest_sha256"] != pin:
            raise ValueError("r6 merge summary identity differs")
        cache = root().parent
        dbs = {rid: stack.enter_context(closing(readonly(cache / f"{name}/staging.sqlite3")))
               for rid, name in (("r3", "z17_20261210"), ("r4", "z18_20261210"), ("r5", "z19_20261210"))}
        dbs["r6"] = current
        legacy = json.loads(read(cache / "z14_20261208.json", 80 * 1024**2))["records"]
        historical = [(rid, m, rows) for m in ("coin", "us") for rid, rows in (
            ("r2", legacy[m]), ("r3", records("r3", m)), ("r4", classify(dbs["r4"], "r4", m)))]
        aliases = json.loads(read(cache / "z19_20261210/z19_aliases.json", 16 * 1024**2))["mapping"]
        keep = roster(historical, classify_r5(dbs["r5"]), aliases)
        old = old_evidence(legacy["coin"], dbs)
        _, batch = inputs()
        results = classify_r6(current, batch, old)
        if any(canonical(coordinate(row)) in old for row in results):
            raise ValueError("r6 setting overlaps an earlier economic evaluation")
        keep += [("r6", "coin", row) for row in results if row["status"] == "KEEP"]
        stats = statistics(keep, merge["summary"]["cells_counted_in_denominator"], dbs, cache)
    summary = dict(manifest_sha256=pin, status=Counter(r["status"] for r in results),
                   keep_by_round=Counter(rid for rid, _, _ in keep), statistics=stats,
                   missing_keep_replays=len(keep)-stats["replayed"], g_pass=0)
    atomic(data(root() / f"z20_analysis_{pin}.json"), encode(summary))
    print(dict(status=summary["status"], keep=summary["keep_by_round"],
               replayed=stats["replayed"], clusters=len(stats["clusters"]), g_pass=0), flush=True)


if __name__ == "__main__":
    main()
