"""Stream r19 TRAIN funnels using unchanged tree and portfolio KEEP gates."""
from collections import Counter
from contextlib import closing
from heapq import heappop, heappush
from itertools import groupby
import json

from ba5_common import SCOPE, atomic, encode
from z21_design import ARMS
from z32_evidence import classify, root
from z32_merge import connect


def process(db, top=100):
    if type(top) is not int or top < 1:
        raise ValueError("invalid top-result bound")
    counts, leaders = Counter(), []
    query = "SELECT ordinal,id,payload FROM cells WHERE run='r19' ORDER BY ordinal"
    for setting, group in groupby(db.execute(query), key=lambda row: row[0] // len(ARMS)):
        arms = [None] * len(ARMS)
        cells = []
        for ordinal, cid, raw in group:
            row = json.loads(raw)
            cell = json.loads(row["cell_json"])["cell"]
            arm = ordinal % len(ARMS)
            if (cell.pop("sample"), cell.pop("cost"), cell.pop("delay")) != ARMS[arm]:
                raise ValueError("r19 scenario mismatch")
            if arm == 0:
                identity = cid
            cells.append(cell)
            if row["status"] == "SCREENED":
                score = json.loads(row["metrics_json"])
                if any(not start <= end <= "2023-11-06"
                       for start, end in (ref["dates"] for ref in score["benchmarks"].values())):
                    raise ValueError("r19 TRAIN bounds exceeded")
                arms[arm] = score
        if any(cell != cells[0] for cell in cells):
            raise ValueError("r19 scenarios bind different configurations")
        portfolio = cells[0].get("portfolio") == "z32/r19"
        kind = "portfolio" if portfolio else "tree"
        if len(cells) != len(ARMS) or any(arm is None for arm in arms):
            counts[kind + ".PRUNED_INCOMPLETE"] += 1
            continue
        point, label, metrics = classify("r14" if portfolio else "r11", cells, arms, refined=True)
        if portfolio and label != "KEEP":
            label = {"BASE": "PRUNED_NO_EDGE", "COST": "PRUNED_COST_FRAGILE",
                     "DELAY": "PRUNED_DELAY_FRAGILE", "TIME": "PRUNED_SPLIT_FAIL",
                     "SYMBOL": "PRUNED_SPLIT_FAIL", "YEAR": "PRUNED_YEAR_DEPENDENT",
                     "REGIME": "PRUNED_REGIME"}.get(label, label)
        counts[kind + "." + label] += 1
        if label == "KEEP" and metrics is not None:
            margin, share = metrics
            score = arms[0]["excess_vs_benchmark"]
            heappush(leaders, (score, -share, margin, setting, identity, kind, point))
            if len(leaders) > top:
                heappop(leaders)
    return dict(scope=SCOPE, g_pass=0, year_2018="outside TRAIN snapshot",
                setting_states=dict(counts), statistical_confirmation="not evaluated",
                leaders=[dict(score=score, share_2021=-share, worst_margin=margin, setting=setting,
                              id=cid, kind=kind, point=point)
                         for score, share, margin, setting, cid, kind, point in sorted(leaders, reverse=True)])


if __name__ == "__main__":
    with closing(connect()) as db:
        report = process(db)
    atomic(root() / "z32_analysis.json", encode(report))
    print(report["setting_states"], flush=True)
