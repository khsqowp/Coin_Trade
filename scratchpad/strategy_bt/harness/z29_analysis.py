"""Analyze cost-adjusted r16 TRAIN evidence under the Z21/Z23 pruning order."""
from collections import Counter
from contextlib import closing
from itertools import groupby
from math import isfinite
import json

from ba5_common import SCOPE, atomic, encode
from z12_standalone_run import read
from z21_design import state
from z25_common import window
from z27_analysis import holm
from z29_merge import connect
from z29_worker import ARMS, root


def process(db, denominator=None):
    counts, tests, keep, base_bear = Counter(), [], [], []
    rows = db.execute("SELECT ordinal,id,payload FROM cells WHERE run='r16' ORDER BY ordinal")
    for setting, group in groupby(rows, key=lambda row: row[0] // len(ARMS)):
        arms = [None] * len(ARMS)
        cid, base = None, None
        for ordinal, identity, raw in group:
            row = json.loads(raw)
            cell = json.loads(row["cell_json"])["cell"]
            arm = ordinal % len(ARMS)
            if (cell["portfolio"] != "z29/r16"
                    or (cell["sample"], cell["cost"], cell["delay"]) != ARMS[arm]):
                raise ValueError("r16 evidence scenario differs")
            if row["status"] == "SCREENED":
                result = json.loads(row["metrics_json"])
                for benchmark in result["benchmarks"].values():
                    window(benchmark["dates"])
                arms[arm] = result
                if arm == 0:
                    cid, base = identity, cell
        status = state(arms)
        counts[status] += 1
        if arms[0] is None:
            continue
        p = arms[0]["hac_intersection_p"]
        bear = arms[0]["bear_2022"]
        if not isfinite(p) or not 0 <= p <= 1 or not bear:
            raise ValueError("invalid base diagnostics")
        base_bear.append(bear)
        if status == "KEEP":
            tests.append((p, cid))
            keep.append(dict(setting=setting, id=cid, coordinate=base,
                             score=arms[0]["excess_vs_benchmark"], p=p, bear_2022=bear,
                             short_target_days=arms[0]["short_target_days"],
                             btc_years=arms[0]["year_metrics"]["BTC"]))
    passed = holm(tests, denominator) if denominator is not None else set()
    keep.sort(key=lambda row: (-row["score"], row["id"]))
    for row in keep:
        row["holm"] = row["id"] in passed if denominator is not None else None
    return dict(scope=SCOPE, g_pass=0, denominator=denominator, setting_states=dict(counts),
                keep_count=len(keep), holm_count=len(passed) if denominator is not None else None,
                year_2018="outside TRAIN snapshot", keep=keep,
                bear_2022_counts=dict(
                    base_sample=len(base_bear),
                    positive_return=sum(row["strategy"] > 0 for row in base_bear),
                    positive_btc_excess=sum(row["excess"] > 0 for row in base_bear),
                    improved_drawdown=sum(row["drawdown_improvement"] > 0 for row in base_bear)))


def main():
    merge = json.loads(read(root() / "z29_merge.json", 32 * 1024**2))
    denominator = merge.get("shared", {}).get("summary", {}).get("cells_counted_in_denominator")
    with closing(connect()) as db:
        result = process(db, denominator)
    atomic(root() / "z29_analysis.json", encode(result))
    print({key: value for key, value in result.items() if key != "keep"})


if __name__ == "__main__":
    main()
