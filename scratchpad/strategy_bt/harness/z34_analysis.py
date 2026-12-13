"""Report fixed-family Holm/DSR, controls and regime concentration."""
from collections import Counter
from contextlib import closing
from itertools import groupby
import json

from ba5_common import SCOPE, atomic, encode
from ba6_effective_trials import adjustments, dsr
from z8_k3_worker import ARMS
from z34_merge import connect, prepare_job
from z34_paths import root

REGIMES = ("bear", "bull", "sideways")


def classify(arms):
    if len(arms) != len(ARMS) or any(arm is None for arm in arms):
        return "PRUNED_INCOMPLETE"
    for indices, reason in (((0,), "NO_EDGE"), ((1,), "COST_FRAGILE"),
                            ((2,), "DELAY_FRAGILE"), (range(3, 7), "SPLIT_FAIL")):
        if any(arms[i]["excess_vs_benchmark"] <= 0 for i in indices):
            return "PRUNED_" + reason
    regimes = arms[0]["regime_metrics"]
    if any(reference[key]["days"] < 30 for reference in regimes.values() for key in REGIMES):
        return "PRUNED_REGIME_INCOMPLETE"
    if regimes["BTC"]["bear"]["log_excess"] < 0.:
        return "PRUNED_REGIME"
    for reference in regimes.values():
        contributions = [reference[key]["log_excess"] for key in REGIMES]
        if sum(contributions) - max(contributions) <= 0.:
            return "PRUNED_REGIME_DEPENDENT"
    return "KEEP"


def result(item, expected_arm):
    cell = json.loads(item["cell_json"])["cell"]
    if tuple(cell[k] for k in ("sample", "cost", "delay")) != expected_arm:
        raise ValueError("scenario mismatch")
    if item["status"] != "SCREENED":
        return None
    score = json.loads(item["metrics_json"])
    if any(not "2020-01-02" <= v["dates"][0] <= v["dates"][1] <= "2020-10-31"
           for v in score["benchmarks"].values()):
        raise ValueError("pre-sample evidence date differs")
    return score


def process(db, run):
    n = len(run.grid.plan.points)
    counts, pvalues, rows = Counter(), {}, []
    cells = db.execute("SELECT ordinal,payload FROM cells WHERE run='r20' ORDER BY ordinal")
    grouped = iter(groupby(cells, key=lambda row: row[0] // len(ARMS)))
    current, group = next(grouped, (None, ()))
    for setting in range(n):
        arms = [None] * len(ARMS)
        if setting == current:
            for ordinal, raw in group:
                arm = ordinal % len(ARMS)
                arms[arm] = result(json.loads(raw), ARMS[arm])
            current, group = next(grouped, (None, ()))
        status = classify(arms)
        counts[status] += 1
        base = arms[0]
        cid = run.expected(setting * len(ARMS))["cell_id"]
        pvalues[cid] = base["hac_intersection_p"] if base else 1.
        rows.append(dict(setting=setting, id=cid, state=status,
                         arms=[None if arm is None else arm["excess_vs_benchmark"] for arm in arms],
                         benchmarks=base["benchmarks"] if base else None,
                         regime_metrics=base["regime_metrics"] if base else None,
                         dsr=dsr(dict(market="coin", daily_returns=base["paired_btc_daily"]), n)
                         if base else None))
    if current is not None:
        raise ValueError("result outside declared family")
    corrected = adjustments(pvalues, n, n)
    for row in rows:
        row["raw_p"] = pvalues[row["id"]]
        row["holm_p"] = corrected[row["id"]][1]
    return dict(scope=SCOPE, g_pass=0, family=n, settings=dict(counts), results=rows,
                holm_significant=sum(row["holm_p"] <= .05 for row in rows),
                joint=sum(row["state"] == "KEEP" and row["holm_p"] <= .05
                          and row["dsr"] is not None and row["dsr"] >= .95 for row in rows))


if __name__ == "__main__":
    _, _, full, _ = prepare_job(root() / "job_r20")
    with closing(connect()) as db:
        report = process(db, full)
    atomic(root() / "z34_analysis.json", encode(report))
    print(report["settings"])
