"""Report r17 TRAIN status under Z21-Z23 cash-lane and Z14/Z20 momentum gates."""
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
from z30_design import LIQ_QUANTILES, MAX_POSITIONS, MAX_WEIGHTS, RUN, root
from z30_merge import connect, prepare_job

LIQ_IDX = {v: i for i, v in enumerate(LIQ_QUANTILES)}
POS_IDX = {v: i for i, v in enumerate(MAX_POSITIONS)}
CAP_IDX = {v: i for i, v in enumerate(MAX_WEIGHTS)}


def exec_neighbors(point, effects):
    """Count adjacent execution-axis neighbors retaining >= 50% of center excess."""
    anchor, period, offset, liq_q, max_pos, max_w = point
    center = effects[point]
    qi, ki, wi = LIQ_IDX[liq_q], POS_IDX[max_pos], CAP_IDX[max_w]
    candidates = []
    for dq in (-1, 1):
        if 0 <= qi + dq < len(LIQ_QUANTILES):
            candidates.append((anchor, period, offset, LIQ_QUANTILES[qi + dq], max_pos, max_w))
    for dk in (-1, 1):
        if 0 <= ki + dk < len(MAX_POSITIONS):
            candidates.append((anchor, period, offset, liq_q, MAX_POSITIONS[ki + dk], max_w))
    for dw in (-1, 1):
        if 0 <= wi + dw < len(MAX_WEIGHTS):
            candidates.append((anchor, period, offset, liq_q, max_pos, MAX_WEIGHTS[wi + dw]))
    if period > 1:
        candidates.append((anchor, period, (offset - 1) % period, liq_q, max_pos, max_w))
        if period > 2:
            candidates.append((anchor, period, (offset + 1) % period, liq_q, max_pos, max_w))
    candidates = list(dict.fromkeys(candidates))
    retained = sum(effects.get(nb, float("-inf")) >= center / 2 for nb in candidates)
    return retained, len(candidates)


def deduplicate(records, signatures):
    representatives = {}
    for key in sorted(records):
        record = records[key]
        if record["momentum_status"] != "KEEP":
            continue
        group = (key[0], key[1], key[3], key[4], key[5], signatures[key])
        previous = representatives.setdefault(group, record["base_id"])
        if previous != record["base_id"]:
            record.update(momentum_status="PRUNED_DUPLICATE", duplicate_of=previous)


def year_summary(evidence):
    year = evidence["year_metrics"]["BTC"]
    annual = year["excess_by_year"]
    positive = [value for value in annual.values() if value > 0]
    return dict(
        btc_2022_excess=annual.get("2022"),
        btc_without_largest_year=year["without_largest_year"],
        btc_largest_positive_year_share=(max(positive) / fsum(positive) if positive else None),
    )


def process(db, adjust):
    grouped, effects, tapes = [], {}, {}
    rows = db.execute("SELECT ordinal,id,payload FROM cells WHERE run=? ORDER BY ordinal", (RUN,))
    for setting, group in groupby(rows, key=lambda row: row[0] // len(ARMS)):
        arms = [None] * len(ARMS)
        base_id, base_cell = None, None
        for ordinal, cid, raw in group:
            row = json.loads(raw)
            cell = json.loads(row["cell_json"])["cell"]
            arm = ordinal % len(ARMS)
            if ARMS[arm] != (cell["sample"], cell["cost"], cell["delay"]):
                raise ValueError("r17 result scenario differs")
            if arm == 0:
                base_id, base_cell = cid, cell
            if row["status"] == "SCREENED":
                evidence = json.loads(row["metrics_json"])
                for ref in evidence["benchmarks"].values():
                    start, end = ref["dates"]
                    if not start <= end <= "2023-11-06":
                        raise ValueError("r17 evidence exceeds coin TRAIN")
                arms[arm] = evidence
                if arm == 0 and cell["representative"] and "paired_btc_daily" in evidence:
                    tapes[cid] = evidence["paired_btc_daily"]
        if base_cell is None:
            raise ValueError("r17 setting missing base arm")
        period, offset, liq_q, max_pos, max_w = tuple(base_cell["z30_exec"])
        point = (base_cell["anchor"], period, offset, liq_q, max_pos, max_w)
        if all(arm is not None for arm in arms):
            effects[point] = min(relative(arms[0], "coin").values())
        grouped.append((setting, base_id, base_cell, point, arms))

    records, signatures = {}, {}
    for setting, base_id, cell, point, arms in grouped:
        anchor, period, offset, liq_q, max_pos, max_w = point
        primary_status = cash_state(arms)
        if any(arm is None for arm in arms):
            records[point] = dict(
                setting=setting, base_id=base_id, anchor=anchor,
                anchor_id=cell["anchor_id"], anchor_source=cell["anchor_source"],
                period=period, offset=offset, liq_q=liq_q, max_pos=max_pos, max_w=max_w,
                representative=bool(cell["representative"]),
                status=primary_status, momentum_status="INCOMPLETE",
                margins=[], neighbors=0, neighbor_pool=0,
            )
            signatures[point] = b""
            continue
        scores = [relative(arm, "coin") for arm in arms]
        values = [min(score.values()) for score in scores]
        years = [adjust(arm) for arm in arms[:3]]
        margins = [*values[:3], min(v for yr in years for v in yr.values()), min(values[3:])]
        retained, pool = exec_neighbors(point, effects)
        # Scale neighbor count to Z14's 6/8 (75%) isolation threshold on available execution neighbors.
        scaled_count = 8 if pool > 0 and retained * 4 >= pool * 3 else 0
        records[point] = dict(
            setting=setting, base_id=base_id, anchor=anchor,
            anchor_id=cell["anchor_id"], anchor_source=cell["anchor_source"],
            period=period, offset=offset, liq_q=liq_q, max_pos=max_pos, max_w=max_w,
            representative=bool(cell["representative"]),
            status=primary_status, momentum_status=reason(margins, scaled_count),
            worst_excess_cagr=arms[0]["excess_vs_benchmark"],
            rebalance_decisions=arms[0].get("rebalance_decisions"),
            mean_target_exposure=arms[0].get("mean_target_exposure"),
            margins=margins, neighbors=retained, neighbor_pool=pool,
            **year_summary(arms[0]),
        )
        signatures[point] = encode([*scores, *years])

    deduplicate(records, signatures)
    states, mom_states = Counter(), Counter()
    by_period, by_liq, by_pos, by_cap, by_lane, by_weekday = (
        Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
    )
    kept, representatives = [], []
    for record in records.values():
        st = record["status"]
        states[st] += 1
        mom_states[record["momentum_status"]] += 1
        by_period[f"p{record['period']}.{st}"] += 1
        by_liq[f"q{record['liq_q']}.{st}"] += 1
        by_pos[f"k{record['max_pos']}.{st}"] += 1
        by_cap[f"w{record['max_w']}.{st}"] += 1
        by_lane[f"{record['anchor_source']}.{st}"] += 1
        if record["period"] == 7:
            by_weekday[f"wd{record['offset']}.{st}"] += 1
        if st == "KEEP":
            kept.append(record)
        if record["representative"] and st != "PRUNED_INCOMPLETE":
            representatives.append(record)
    kept.sort(key=lambda r: (-r["worst_excess_cagr"], r["setting"]))
    representatives.sort(key=lambda r: r["setting"])
    return (
        dict(states), dict(mom_states), dict(by_period), dict(by_liq),
        dict(by_pos), dict(by_cap), dict(by_lane), dict(by_weekday),
        kept, representatives, tapes,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    merge = json.loads(read(root() / "z30_merge.json", 32 * 1024**2))
    cumulative = merge.get("shared", {}).get("summary", {}).get("cells_counted_in_denominator")
    _, _, run, _ = prepare_job(root() / f"job_{RUN}")
    adjust = year_adjustment(run)
    with closing(connect()) as db:
        (states, mom_states, by_period, by_liq, by_pos, by_cap, by_lane, by_weekday,
         keep, representatives, tapes) = process(db, adjust)
    statistics = paired_stats(tapes, cumulative) if cumulative is not None else {}
    report = dict(
        scope=SCOPE,
        g_pass=0,
        denominator=cumulative,
        z30_counted=merge["denominator"]["cells_counted_in_denominator"],
        arm_order=list(ARMS),
        evaluated_setting_states=states,
        momentum_gate_states=mom_states,
        by_period_states=by_period,
        by_liq_states=by_liq,
        by_max_pos_states=by_pos,
        by_max_w_states=by_cap,
        by_anchor_lane_states=by_lane,
        by_weekday_offset_states=by_weekday,
        year_2018="outside_input_window",
        keep_count=len(keep),
        keep_top_50=keep[:50],
        fixed_representatives=representatives,
        statistics=statistics,
        holm_dsr=holm_dsr(statistics),
        throughput=throughput({RUN: args.results}) if args.results else "NOT_MEASURED",
    )
    atomic(root() / "z30_analysis.json", encode(report))
    print(dict(
        evaluated_setting_states=states,
        momentum_gate_states=mom_states,
        keep_count=len(keep),
        representatives=len(representatives),
        g_pass=0,
    ))


if __name__ == "__main__":
    main()
