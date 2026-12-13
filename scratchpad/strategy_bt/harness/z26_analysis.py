"""Summarize reconciled r13 TRAIN outcomes, constraints, and year concentration."""
from collections import Counter
from contextlib import closing
from itertools import groupby
from math import fsum
import json

from ba5_common import SCOPE, atomic, encode
from z12_standalone_run import read
from z21_design import ARMS, state
from z26_data import MIB, root
from z26_merge import connect


def process(db):
    counts, leaders = Counter(), []
    query = "SELECT ordinal,id,payload FROM cells WHERE run='r13' ORDER BY ordinal"
    for setting, group in groupby(db.execute(query), key=lambda row: row[0] // len(ARMS)):
        arms = [None] * len(ARMS)
        coordinate = None
        for ordinal, cid, raw in group:
            row = json.loads(raw)
            cell = json.loads(row["cell_json"])["cell"]
            arm = ordinal % len(ARMS)
            if ARMS[arm] != (cell["sample"], cell["cost"], cell["delay"]):
                raise ValueError("r13 result scenario differs")
            current = {k: v for k, v in cell.items() if k not in ("sample", "cost", "delay")}
            if coordinate is not None and coordinate != current:
                raise ValueError("r13 diagnostics disagree on economic coordinate")
            coordinate = current
            if row["status"] == "SCREENED":
                arms[arm] = json.loads(row["metrics_json"])
                for ref in arms[arm]["benchmarks"].values():
                    start, end = ref["dates"]
                    if not "2020-11-01" <= start < end <= "2023-10-31":
                        raise ValueError("r13 evidence outside preregistered TRAIN window")
        verdict = state(arms)
        counts[verdict] += 1
        if verdict == "KEEP":
            year = arms[0]["year_metrics"]["BTC"]
            positive = [v for v in year["excess_by_year"].values() if v > 0]
            leaders.append(dict(setting=setting, coordinate=coordinate,
                                excess_cagr=arms[0]["excess_vs_benchmark"],
                                stress_min=min(arm["excess_vs_benchmark"] for arm in arms),
                                excess_2022_btc_log=year["excess_by_year"].get("2022"),
                                without_top_year_log=year["without_largest_year"],
                                largest_positive_year_share=max(positive)/fsum(positive) if positive else None))
    leaders.sort(key=lambda row: (-row["excess_cagr"], row["setting"]))
    return dict(counts), leaders


def main():
    reconciled = json.loads(read(root() / "z26_merge.json", 32 * MIB))
    with closing(connect()) as db:
        counts, leaders = process(db)
    output = dict(scope=SCOPE, g_pass=0, arm_order=ARMS, states=counts,
                  keep_count=len(leaders), top_keep=leaders[:100],
                  denominator=reconciled["denominator"], shared=reconciled.get("shared"),
                  year_2018="outside_input_window", confirmation="NOT_RUN")
    atomic(root() / "z26_analysis.json", encode(output))
    print(dict(states=counts, keep_count=len(leaders), g_pass=0))


if __name__ == "__main__":
    main()
