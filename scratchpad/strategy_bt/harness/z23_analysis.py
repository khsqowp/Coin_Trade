"""Summarize Z23 TRAIN evidence: per-status counts, KEEP regions, clusters, cumulative Holm/DSR, throughput."""
from collections import Counter
from contextlib import closing
from itertools import groupby
import argparse
import json
from pathlib import Path
from statistics import median

from ba5_common import SCOPE, atomic, data, encode
from z12_standalone_run import read
from z21_analysis import comparison_arm, paired_stats, parts
from z21_design import ARMS, state
from z22_analysis import controls_for
from z23_merge import RUNS, connect
from z23_select import root


def parts_r9(items):
    """z20-style r9 payloads have no base/overlay; key each point by its parameters."""
    for cid, payload in items:
        item = json.loads(payload)
        cell = json.loads(item["cell_json"])["cell"]
        arm = ARMS.index((cell["sample"], cell["cost"], cell["delay"]))
        evidence = json.loads(item["metrics_json"]) if item["status"] == "SCREENED" else None
        point = json.dumps([cell["lookback"], cell["threshold"], cell["top_k"], cell["combination"]], sort_keys=True)
        yield (None, point), arm, dict(cell, representative=False), cid, evidence, item["data_hash"]


def process(db):
    query = "SELECT id,payload FROM cells WHERE run=?"
    fingerprints = {}
    for run in ("r10",):
        for (base, _), arm, _, _, _, fp in parts(db.execute(query + " AND ordinal<120 ORDER BY ordinal", (run,))):
            fingerprints[(base, arm)] = fp
    controls = controls_for(fingerprints)
    counts, selected, tapes, keep = Counter(), [], {}, {}
    for run in RUNS:
        rows = (parts_r9 if run == "r9" else parts)(db.execute(query + " ORDER BY ordinal", (run,)))
        for (base, point), group in groupby(rows, key=lambda row: row[0]):
            by_arm = {row[1]: row for row in group}
            evidence = [by_arm[i][4] if i in by_arm else None for i in range(len(ARMS))]
            if base == 5:
                evidence[5:] = [evidence[0], evidence[0]]
            status = state(evidence)
            counts[f"{run}.{status}"] += 1
            if status == "KEEP":
                keep.setdefault(run, []).append(dict(base=base, overlay=list(point)))
            if not any(row[2]["representative"] for row in by_arm.values()):
                continue
            cid = by_arm[0][3]
            selected.append(dict(run=run, base=base, overlay=list(point), status=status, id=cid,
                                 arm_metrics=[comparison_arm(score, base, arm, controls)
                                              for arm, score in enumerate(evidence)],
                                 btc_symbol_arms_alias=base == 5))
            if evidence[0] and "paired_btc_daily" in evidence[0]:
                tapes[cid] = evidence[0]["paired_btc_daily"]
    return dict(counts), selected, tapes, keep, len(controls)


def throughput(paths):
    rates = {}
    for run, path in paths.items():
        manifest = json.loads(read(path / "manifest.json", 256 * 1024**2))
        cells, wall = manifest["evaluated_cells"], manifest["wall_seconds"]
        rates[run] = dict(evaluated_cells=cells, wall_seconds=wall,
                          cells_per_hour=cells / wall * 3600 if wall else None, state=manifest["state"])
    return rates


def holm_dsr(statistics):
    values = list(statistics.values())
    return dict(holm_fail=sum(v["holm"] == "FAIL" for v in values),
                holm_unverified=sum(v["holm"] == "UNVERIFIED" for v in values),
                dsr_median=median(v["dsr"] for v in values) if values else None,
                dsr_max=max(v["dsr"] for v in values) if values else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r9", type=Path, help="AWS r9 results dir, for throughput")
    parser.add_argument("--r10", type=Path, help="AWS r10 results dir, for throughput")
    args = parser.parse_args()
    merge = json.loads(read(root() / "merge.json", 32 * 1024**2))
    local = merge["denominator"]["cells_counted_in_denominator"]
    cumulative = merge.get("shared", {}).get("summary", {}).get("cells_counted_in_denominator")
    with closing(connect()) as db:
        counts, representatives, tapes, keep, controls = process(db)
    statistics = paired_stats(tapes, cumulative) if cumulative is not None else {}
    by_base = Counter(r["base"] for r in representatives)
    paths = {run: getattr(args, run) for run in RUNS if getattr(args, run) is not None}
    report = dict(scope=SCOPE, g_pass=0, denominator=cumulative, z23_counted=local,
                  denominator_scope="shared" if cumulative is not None else "UNVERIFIED",
                  year_2018="outside_input_window", arm_order=list(ARMS), control_arms=controls,
                  evaluated_setting_states=counts,
                  keep_counts={run: len(v) for run, v in keep.items()},
                  keep_regions=keep,
                  clusters=dict(representative_clusters=len(representatives), by_base=dict(by_base)),
                  fixed_representatives=representatives,
                  statistics=statistics, holm_dsr=holm_dsr(statistics) if statistics else {},
                  throughput=throughput(paths) if paths else "NOT_MEASURED")
    atomic(root() / "analysis.json", encode(report))
    print(json.dumps({k: report[k] for k in ("denominator", "z23_counted", "evaluated_setting_states",
                                             "keep_counts", "clusters", "holm_dsr", "throughput")},
                     sort_keys=True, default=str))


if __name__ == "__main__":
    main()
