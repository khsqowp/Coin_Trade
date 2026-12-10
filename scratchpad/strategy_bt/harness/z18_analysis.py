"""Summarize audited r4 results and recompute cumulative KEEP statistics."""
from collections import Counter, defaultdict
from contextlib import closing
import json
import sqlite3

from ba5_common import atomic, data, encode
from ba6_effective_trials import ReturnSample
from rm2_funnel import resolution
from z12_standalone_run import prepare as prepare_r3
from z14_run import relative, restore
from z16_run import prepare as prepare_r4
from z17_audit import Deadline, classify, root as r3_root, source, spec
from z17_design import economic, records, report_stats
from z17_stats import PREFIX_PATHS, prefix_scores
from z18_merge import connect, root

LIMIT = 300
MARKETS = ("coin", "us")


def coordinate(row):
    look, threshold, top, combo = row["key"]
    return look, round(threshold * 80), top, tuple(combo)


def signature_counts(old, new, normalize):
    a, b = Counter(map(normalize, old)), Counter(map(normalize, new))
    return dict(r3_internal=sum(a.values()) - len(a), r4_internal=sum(b.values()) - len(b),
                cross_distinct=len(a.keys() & b.keys()),
                cross_r4_settings=sum(b[k] for k in a.keys() & b.keys()))


def regions(rows):
    """Four-connected components in the declared precision grid."""
    by_family = defaultdict(set)
    for row in rows:
        look, tick, top, combo = coordinate(row)
        if len(combo) != 7 and row["status"] == "KEEP":
            by_family[top, combo].add((look, tick))
    output = []
    for (top, combo), remaining in sorted(by_family.items()):
        while remaining:
            start = min(remaining)
            remaining.remove(start)
            component = [start]
            for look, tick in component:
                neighbors = {(look-1, tick), (look+1, tick), (look, tick-2), (look, tick+2)}
                found = remaining & neighbors
                remaining -= found
                component.extend(sorted(found))
            output.append(dict(top=top, combo=combo, coordinates=sorted(component)))
    return output


def readonly_r3():
    path = data(r3_root() / "staging.sqlite3")
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def overlap_ids(db, old_db):
    # All r3 cells scored, so the compact arms table contains every r3 ID.
    old_ids = [cid for cid, in old_db.execute(
        "SELECT id FROM arms NOT INDEXED WHERE round='r3'")]
    if len(old_ids) != 358680 or len(set(old_ids)) != len(old_ids):
        raise ValueError("r3 evaluation IDs are incomplete or duplicated")
    return sum(db.execute("SELECT 1 FROM cells WHERE id=?", (cid,)).fetchone() is not None
               for cid in old_ids)


def choose_replays(keep):
    ranked = sorted(keep, key=lambda x: (-x[2]["margins"][0], x[2]["base_id"]))
    if len(ranked) <= LIMIT:
        return ranked
    old = [item for item in ranked if item[0] == "r3"]
    new = [item for item in ranked if item[0] == "r4"]
    return old[:LIMIT] + new[:max(0, LIMIT-len(old))]


def statistics(keep, n, dbs):
    selected = choose_replays(keep)
    if not selected:
        return dict(keep=0, raw_trials=n, clusters=[], scores={})
    prepares = {"r3": prepare_r3, "r4": prepare_r4}
    primary, binding, effects, refs, labels = {}, {}, {}, {}, {}
    differences = []
    for round_id in sorted({r for r, _, _ in selected}):
        runs = {r.grid.market: r for r in prepares[round_id](
            source(round_id)[1], spec(round_id), Deadline(1200))}
        for _, market, row in (item for item in selected if item[0] == round_id):
            cid = row["base_id"]
            payload, = dbs[round_id].execute("SELECT payload FROM cells WHERE id=?", (cid,)).fetchone()
            cell = json.loads(payload)
            evidence = json.loads(cell["metrics_json"])
            run = runs[market]
            annual = evidence["year_metrics"][run.evaluate.primary]["excess_by_year"]
            positive = {year: value for year, value in annual.items() if value > 0}
            peak = max(positive, key=positive.get) if positive else None
            primary[cid], binding[cid], refs[cid], diff = restore(runs[market], dict(
                row, ordinal=int(cell["source_ref"]),
                scores=relative(evidence, market)))
            effects[cid] = row["margins"][0]
            labels[cid] = dict(round=round_id, market=market, key=row["key"],
                               bear_years={year: annual.get(year) for year in ("2018", "2022")},
                               peak_positive_year=peak,
                               peak_positive_share=positive[peak] / sum(positive.values()) if peak else None)
            differences.append(diff)
    return cluster_stats(keep, n, primary, binding, effects, refs, labels, max(differences))


def cluster_stats(keep, n, primary, binding, effects, refs, labels, max_difference):
    clusters = ReturnSample(capacity=len(primary))
    sample = ReturnSample()
    for cid, tape in primary.items():
        clusters.add(cid, tape)
        sample.add(cid, tape)
    groups = clusters.estimate(n)["sample_clusters"]
    if sum(map(len, groups)) != len(primary):
        raise ValueError("missing KEEP return tape")
    reps = [min(group, key=lambda cid: (-effects[cid], cid)) for group in groups]
    effective = sample.estimate(n)["effective_trials"]
    paths = resolution(n, effective)["full_paths"]
    return dict(keep=len(keep), replayed=len(primary), full_population=len(keep) == len(primary),
                clusters=[dict(members=g, representative=rep) for g, rep in zip(groups, reps)],
                labels=labels, raw_trials=n, effective=effective, full_paths=paths,
                paths_run=PREFIX_PATHS, max_replay_delta=max_difference,
                scores=prefix_scores(reps, n, effective, binding, refs, paths))


def summarize(db, old_db):
    audited = {m: classify(db, "r4", m) for m in MARKETS}
    old = {m: records("r3", m) for m in MARKETS}
    if ([len(audited[m]) for m in MARKETS] != [116658, 1000]
            or [len(old[m]) for m in MARKETS] != [48678, 2562]):
        raise ValueError("r3/r4 setting count mismatch")
    result = {}
    for market in MARKETS:
        new = audited[market]
        result[market] = dict(status=Counter(row["status"] for row in new),
                              ranks=report_stats(new),
                              exact=signature_counts(old[market], new, coordinate),
                              economic=signature_counts(old[market], new,
                                                        lambda r: economic(coordinate(r))))
    result["cross_id_overlap"] = overlap_ids(db, old_db)
    result["precision_regions"] = regions(audited["coin"])
    result["precision_status"] = Counter(row["status"] for row in audited["coin"]
                                         if len(row["key"][3]) != 7)
    if sum(result["precision_status"].values()) != 5200:
        raise ValueError("r4 precision setting count mismatch")
    keep = [(r, market, row) for r, by_market in (("r3", old), ("r4", audited))
            for market, rows in by_market.items() for row in rows if row["status"] == "KEEP"]
    return result, keep


def main():
    merge = json.loads(data(root() / "z18_merge.json").read_bytes())
    n = merge["summary"]["cells_counted_in_denominator"]
    with closing(connect()) as db, closing(readonly_r3()) as old_db:
        result, keep = summarize(db, old_db)
        atomic(root() / "z18_summary.json", encode(result))
        print("r4", {m: result[m]["status"] for m in MARKETS}, "cumulative KEEP", len(keep), flush=True)
        stats = statistics(keep, n, {"r3": old_db, "r4": db})
    atomic(root() / "z18_stats.json", encode(stats))
    print("statistical roster", len(stats["clusters"]), stats["scores"], flush=True)


if __name__ == "__main__":
    main()
