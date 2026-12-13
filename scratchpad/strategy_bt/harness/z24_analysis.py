"""Report r11 TRAIN status, ranked KEEP coordinates and fixed representative statistics."""
from collections import Counter
from contextlib import closing
from itertools import groupby
from math import fsum
import argparse
import json
from pathlib import Path

from ba5_common import SCOPE, atomic, encode
from z12_standalone_run import read
from z21_analysis import paired_stats
from z21_design import ARMS, state
from z23_analysis import holm_dsr, throughput
from z24_merge import connect
from z24_sources import margins, root


def process(db):
    counts, kept, tapes = Counter(), [], {}
    rows = db.execute("SELECT ordinal,id,payload FROM cells WHERE run='r11' ORDER BY ordinal")
    for setting, group in groupby(rows, key=lambda row: row[0] // len(ARMS)):
        arms = [None] * len(ARMS)
        for ordinal, cid, raw in group:
            row = json.loads(raw)
            cell = json.loads(row["cell_json"])["cell"]
            arm = ordinal % len(ARMS)
            if ARMS[arm] != (cell["sample"], cell["cost"], cell["delay"]):
                raise ValueError("r11 result scenario differs")
            if row["status"] == "SCREENED":
                arms[arm] = json.loads(row["metrics_json"])
                for ref in arms[arm]["benchmarks"].values():
                    start, end = ref["dates"]
                    if not start <= end <= "2023-11-06":
                        raise ValueError("r11 evidence exceeds coin TRAIN")
                if arm == 0 and cell["representative"] and "paired_btc_daily" in arms[arm]:
                    tapes[cid] = arms[arm]["paired_btc_daily"]
        status = state(arms)
        counts[f"{cell['stage']}.{status}"] += 1
        if status == "KEEP":
            year = arms[0]["year_metrics"]["BTC"]
            annual = year["excess_by_year"]
            positive = [value for value in annual.values() if value > 0]
            kept.append(dict(setting=setting, stage=cell["stage"], lookback=cell["lookback"],
                             threshold=cell["threshold"], top_k=cell["top_k"], layers=cell["layers"],
                             modules=cell.get("combination") or cell.get("modules"),
                             worst_margin=min(margins(arms)), btc_2022_excess=annual.get("2022"),
                             btc_without_largest_year=year["without_largest_year"],
                             btc_largest_positive_year_share=max(positive)/fsum(positive) if positive else None))
    kept.sort(key=lambda row: (-row["worst_margin"], row["setting"]))
    return dict(counts), kept, tapes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    merge = json.loads(read(root() / "z24_merge.json", 32 * 1024**2))
    cumulative = merge.get("shared", {}).get("summary", {}).get("cells_counted_in_denominator")
    with closing(connect()) as db:
        counts, keep, tapes = process(db)
    statistics = paired_stats(tapes, cumulative) if cumulative is not None else {}
    report = dict(scope=SCOPE, g_pass=0, denominator=cumulative,
                  z24_counted=merge["denominator"]["cells_counted_in_denominator"],
                  arm_order=ARMS, evaluated_setting_states=counts,
                  year_2018="outside_input_window", keep_count=len(keep), keep_regions=keep,
                  statistics=statistics, holm_dsr=holm_dsr(statistics),
                  throughput=throughput({"r11": args.results}) if args.results else "NOT_MEASURED")
    atomic(root() / "z24_analysis.json", encode(report))
    print(dict(evaluated_setting_states=counts, keep_count=len(keep), g_pass=0))


if __name__ == "__main__":
    main()
