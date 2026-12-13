"""Report r15 TRAIN status under Z14/Z20 momentum and Z21-Z23 cash-lane gates."""
import argparse
from collections import Counter
from contextlib import closing
from itertools import groupby
import json
from math import fsum
from pathlib import Path

from ba5_common import SCOPE, atomic, encode
from z12_standalone_run import read
from z13_audit import year_adjustment
from z14_run import reason, relative
from z21_analysis import paired_stats
from z21_design import ARMS, state as cash_state
from z23_analysis import holm_dsr, throughput
from z28_design import NAMES, root
from z28_merge import connect, prepare_job

NEIGHBORS = tuple((dn, dt) for dn in (-1, 0, 1) for dt in (-2, 0, 2) if dn or dt)


def neighbors(point, effects):
    lookback, tick, top_k, combo, family, window, share = point
    center = effects[point]
    return sum(effects.get((lookback + dn, tick + dt, top_k, combo, family, window, share),
                           float("-inf")) >= center / 2 for dn, dt in NEIGHBORS)


def deduplicate(records, signatures):
    representatives = {}
    for key in sorted(records, key=lambda k: (abs(k[1]), k[1], k)):
        record = records[key]
        if record["status"] != "KEEP":
            continue
        group = (key[0], key[2], key[3], key[4], key[5], key[6], signatures[key])
        previous = representatives.setdefault(group, record["base_id"])
        if previous != record["base_id"]:
            record.update(status="PRUNED_DUPLICATE", representative=previous)


def year_summary(evidence):
    year = evidence["year_metrics"]["BTC"]
    annual = year["excess_by_year"]
    positive = [value for value in annual.values() if value > 0]
    return dict(btc_2022_excess=annual.get("2022"),
                btc_without_largest_year=year["without_largest_year"],
                btc_largest_positive_year_share=(max(positive) / fsum(positive)
                                                 if positive else None))


def process(db, adjust):
    grouped, effects, tapes = [], {}, {}
    rows = db.execute("SELECT ordinal,id,payload FROM cells WHERE run='r15' ORDER BY ordinal")
    for setting, group in groupby(rows, key=lambda row: row[0] // len(ARMS)):
        arms = [None] * len(ARMS)
        base_id, base_cell = None, None
        for ordinal, cid, raw in group:
            row = json.loads(raw)
            cell = json.loads(row["cell_json"])["cell"]
            arm = ordinal % len(ARMS)
            if ARMS[arm] != (cell["sample"], cell["cost"], cell["delay"]):
                raise ValueError("r15 result scenario differs")
            if arm == 0:
                base_id, base_cell = cid, cell
            if row["status"] == "SCREENED":
                evidence = json.loads(row["metrics_json"])
                for ref in evidence["benchmarks"].values():
                    start, end = ref["dates"]
                    if not start <= end <= "2023-11-06":
                        raise ValueError("r15 evidence exceeds coin TRAIN")
                arms[arm] = evidence
                if arm == 0 and cell["representative"] and "paired_btc_daily" in evidence:
                    tapes[cid] = evidence["paired_btc_daily"]
        if base_cell is None:
            raise ValueError("r15 setting missing base arm")
        combo = tuple(base_cell.get("combination") or base_cell.get("modules", ()))
        family, window, share = tuple(base_cell["z28_factor"])
        tick = round(base_cell["threshold"] * 320)
        point = (base_cell["lookback"], tick, base_cell["top_k"], combo, family, window, share)
        if all(arm is not None for arm in arms):
            effects[point] = min(relative(arms[0], "coin").values())
        grouped.append((setting, base_id, base_cell, point, arms))

    records, signatures = {}, {}
    for setting, base_id, cell, point, arms in grouped:
        lookback, tick, top_k, combo, family, window, share = point
        key = (lookback, tick / 320, top_k, combo, family, window, share)
        cash_status = cash_state(arms)
        if any(arm is None for arm in arms):
            records[key] = dict(setting=setting, base_id=base_id, anchor=cell["anchor"],
                                factor=NAMES[family], family=family, window=window, share=share,
                                lookback=lookback, threshold=tick / 320, top_k=top_k,
                                modules=list(combo), representative=bool(cell["representative"]),
                                status="INCOMPLETE", cash_lane_status=cash_status,
                                margins=[], neighbors=0)
            signatures[key] = b""
            continue
        scores = [relative(arm, "coin") for arm in arms]
        values = [min(score.values()) for score in scores]
        years = [adjust(arm) for arm in arms[:3]]
        margins = [*values[:3], min(v for year in years for v in year.values()), min(values[3:])]
        count = neighbors(point, effects)
        records[key] = dict(setting=setting, base_id=base_id, anchor=cell["anchor"],
                            factor=NAMES[family], family=family, window=window, share=share,
                            lookback=lookback, threshold=tick / 320, top_k=top_k,
                            modules=list(combo), representative=bool(cell["representative"]),
                            status=reason(margins, count), cash_lane_status=cash_status,
                            margins=margins, neighbors=count, **year_summary(arms[0]))
        signatures[key] = encode([*scores, *years])

    deduplicate(records, signatures)
    states, by_factor, cash_states, cash_totals = Counter(), Counter(), Counter(), Counter()
    kept, representatives = [], []
    for record in records.values():
        states[record["status"]] += 1
        by_factor[f"{record['factor']}.{record['status']}"] += 1
        cash_states[f"{record['factor']}.{record['cash_lane_status']}"] += 1
        cash_totals[record["cash_lane_status"]] += 1
        if record["status"] == "KEEP":
            kept.append(record)
        if record["representative"] and record["status"] != "INCOMPLETE":
            representatives.append(record)
    kept.sort(key=lambda row: (-min(row["margins"]), row["setting"]))
    representatives.sort(key=lambda row: row["setting"])
    return (dict(states), dict(by_factor), dict(cash_states), dict(cash_totals),
            kept, representatives, tapes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    merge = json.loads(read(root() / "z28_merge.json", 32 * 1024**2))
    cumulative = merge.get("shared", {}).get("summary", {}).get("cells_counted_in_denominator")
    _, _, run, _ = prepare_job(root() / "job_r15")
    adjust = year_adjustment(run)
    with closing(connect()) as db:
        (states, by_factor, cash_states, cash_totals,
         keep, representatives, tapes) = process(db, adjust)
    statistics = paired_stats(tapes, cumulative) if cumulative is not None else {}
    report = dict(scope=SCOPE, g_pass=0, denominator=cumulative,
                  z28_counted=merge["denominator"]["cells_counted_in_denominator"],
                  arm_order=list(ARMS), evaluated_setting_states=states,
                  by_factor_states=by_factor, cash_lane_states=cash_states,
                  cash_lane_totals=cash_totals, year_2018="outside_input_window",
                  keep_count=len(keep), keep_regions=keep,
                  fixed_representatives=representatives,
                  statistics=statistics, holm_dsr=holm_dsr(statistics),
                  throughput=throughput({"r15": args.results}) if args.results else "NOT_MEASURED")
    atomic(root() / "z28_analysis.json", encode(report))
    print(dict(evaluated_setting_states=states, cash_lane_totals=cash_totals,
               keep_count=len(keep), representatives=len(representatives), g_pass=0))


if __name__ == "__main__":
    main()
