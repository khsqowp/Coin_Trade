"""Walk-forward confirmation funnel analysis for Z31 (r18) under pre-registered 20 rules."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from itertools import groupby
import json
from math import isfinite
from pathlib import Path

from ba5_common import SCOPE, atomic, encode
from z12_standalone_run import read
from z23_analysis import throughput
from z25_common import BASELINE, window
from z31_design import ALL_GROUPS, ARMS, FUNNEL_TRIALS, RULES, RUN, SPLITS, root
from z31_merge import connect

ARMS_PER_SPLIT = 7


def _coord_from_cell(cell):
    n = int(cell["lookback"])
    tick = round(float(cell["threshold"]) * 320)
    top = int(cell["top_k"])
    combo = tuple(cell["combination"]) if "combination" in cell else tuple(cell.get("modules", ()))
    layers = tuple(tuple(layer) for layer in cell.get("layers", ()))
    return (n, tick, top, combo), layers


def moore1_neighbors(coord):
    """Return canonical Moore-1 parameter neighbor coordinates for plateau selection."""
    (n, tick, top, combo), layers = coord
    out = []
    if not layers:
        for dn in (-1, 0, 1):
            for dt in (-8, 0, 8):
                if dn == 0 and dt == 0:
                    continue
                nn, nt = n + dn, tick + dt
                if 5 <= nn <= 60 and -640 <= nt <= 640:
                    out.append(((nn, nt, top, combo), ()))
    else:
        src, fam, w, t4, sm, st = layers[0]
        for dw in (-2, 0, 2):
            for dt4 in (-4, 0, 4):
                for dsm in (-1, 0, 1):
                    if dw == 0 and dt4 == 0 and dsm == 0:
                        continue
                    nw, nt4, nsm = w + dw, t4 + dt4, sm + dsm
                    if 10 <= nw <= 60 and -88 <= nt4 <= 320 and 1 <= nsm <= 8:
                        out.append(((n, tick, top, combo), ((src, fam, nw, nt4, nsm, st),)))
    return out


def _min_excess_sharpe(evidence):
    vals = []
    for bench in evidence["benchmarks"].values():
        val = bench.get("excess_sharpe")
        if val is None or not isfinite(val):
            return None
        vals.append(float(val))
    return min(vals) if vals else None


def _select_for_rule(rule_kind, k, anchor_only, candidates, coord_sel_base):
    """Strictly causal selection: reads ONLY selection-window metrics, NEVER evaluation data."""
    pool = [c for c in candidates if (not anchor_only or c["is_anchor"])]
    scored = []
    for cand in pool:
        sel0 = cand["sel_base"]
        sel1 = cand["sel_cost2x"]
        if sel0 is None or sel1 is None:
            continue
        base_ex = float(sel0["excess_vs_benchmark"])
        cost2_ex = float(sel1["excess_vs_benchmark"])
        if not (isfinite(base_ex) and isfinite(cost2_ex)):
            continue
        if rule_kind == "sel_base_excess":
            primary = base_ex
        elif rule_kind == "sel_cost2x_excess":
            primary = cost2_ex
        elif rule_kind == "plateau_mean":
            nbrs = [coord_sel_base[nb] for nb in moore1_neighbors(cand["coord"]) if nb in coord_sel_base]
            primary = (base_ex + sum(nbrs)) / (1 + len(nbrs))
        elif rule_kind == "plateau_gated":
            nbrs = [coord_sel_base[nb] for nb in moore1_neighbors(cand["coord"]) if nb in coord_sel_base]
            if base_ex <= 0.0 or len(nbrs) < 4:
                continue
            passed = sum(v >= base_ex * 0.5 for v in nbrs)
            if passed / len(nbrs) < 0.70:
                continue
            primary = base_ex
        elif rule_kind == "sel_min_sharpe":
            primary = _min_excess_sharpe(sel0)
            if primary is None:
                continue
        elif rule_kind == "sel_calmar_excess":
            mdd = float(sel0["metrics"]["mdd"])
            if not isfinite(mdd):
                continue
            primary = base_ex / max(mdd, 0.10)
        elif rule_kind == "sel_mdd_defended":
            defense = sel0.get("wf_defense")
            if not defense or defense["strategy_mdd"] > defense["btc_mdd"]:
                continue
            primary = float(sel0["benchmarks"]["BTC"]["excess_cagr"])
            if not isfinite(primary):
                continue
        else:
            raise ValueError(f"unknown selection rule kind: {rule_kind}")
        scored.append((primary, cost2_ex, cand["setting"], cand))

    if not scored:
        reason = "NO_PLATEAU_CANDIDATE" if rule_kind == "plateau_gated" else (
            "NO_DEFENDED_CANDIDATE" if rule_kind == "sel_mdd_defended" else "NO_ELIGIBLE_CANDIDATE"
        )
        return [], reason

    # Deterministic tie-breaking: highest primary, highest selection cost2x excess, lowest setting index.
    scored.sort(key=lambda row: (-row[0], -row[1], row[2]))
    chosen = [row[3] for row in scored[:k]]
    if len(chosen) < k and rule_kind in ("plateau_gated", "sel_mdd_defended"):
        reason = "NO_PLATEAU_CANDIDATE" if rule_kind == "plateau_gated" else "NO_DEFENDED_CANDIDATE"
        return [], reason
    return chosen, "SELECTED"


def _aggregate_eval(selected):
    """Aggregate K3 evaluation-window metrics across K selected candidates (equal weight)."""
    if not selected:
        return None
    arm_names = ("eval_base", "eval_cost2x", "eval_delay", "eval_sym0", "eval_sym1")
    for cand in selected:
        if any(cand[name] is None for name in arm_names):
            return None

    k = len(selected)
    arms_summary = {}
    for name in arm_names:
        excesses = [float(c[name]["excess_vs_benchmark"]) for c in selected]
        btc_excess = [float(c[name]["benchmarks"]["BTC"]["excess_cagr"]) for c in selected]
        mdds = [float(c[name]["metrics"]["mdd"]) for c in selected]
        arms_summary[name] = dict(
            mean_excess_cagr=sum(excesses) / k,
            min_member_excess_cagr=min(excesses),
            mean_btc_excess_cagr=sum(btc_excess) / k,
            mean_mdd=sum(mdds) / k,
        )

    base_defenses = [c["eval_base"]["wf_defense"] for c in selected]
    btc_return = float(base_defenses[0]["btc_return"])
    btc_mdd = float(base_defenses[0]["btc_mdd"])
    strat_return = sum(float(d["strategy_return"]) for d in base_defenses) / k
    strat_mdd = sum(float(d["strategy_mdd"]) for d in base_defenses) / k
    down_vals = [float(d["down_day_defense"]) for d in base_defenses if d.get("down_day_defense") is not None]
    hac_ps = [float(c["eval_base"]["hac_intersection_p"]) for c in selected]

    return dict(
        k_selected=k,
        selected_settings=[c["setting"] for c in selected],
        selected_ids=[c["eval_base_id"] for c in selected],
        arms=arms_summary,
        eval_strategy_return=strat_return,
        eval_btc_return=btc_return,
        eval_btc_excess_return=strat_return - btc_return,
        eval_strategy_mdd=strat_mdd,
        eval_btc_mdd=btc_mdd,
        eval_mdd_improvement=btc_mdd - strat_mdd,
        eval_down_day_defense=(sum(down_vals) / len(down_vals) if down_vals else None),
        eval_min_excess_all_arms=min(arms_summary[name]["mean_excess_cagr"] for name in arm_names),
        eval_hac_p_max=max(hac_ps),
        eval_hac_p_mean=sum(hac_ps) / k,
    )


def holm(tests, denominator):
    if type(denominator) is not int or denominator < len(tests) or denominator < 1:
        raise ValueError("invalid Holm denominator")
    passed = set()
    for offset, (p, key) in enumerate(sorted(tests)):
        if p > 0.05 / (denominator - offset):
            break
        passed.add(key)
    return passed


def load_settings(db):
    """Load evaluated walk-forward cells grouped by setting index from SQLite."""
    by_split = {s["split_id"]: [] for s in SPLITS}
    setting_count = 0
    complete_settings = 0
    rows = db.execute("SELECT ordinal,id,payload FROM cells WHERE run=? ORDER BY ordinal", (RUN,))
    for setting, group in groupby(rows, key=lambda row: row[0] // len(ARMS)):
        setting_count += 1
        arms = [None] * len(ARMS)
        arm_ids = [None] * len(ARMS)
        meta_cell = None
        for ordinal, cid, raw in group:
            row = json.loads(raw)
            cell = json.loads(row["cell_json"])["cell"]
            arm = ordinal % len(ARMS)
            expected = ARMS[arm]
            if (cell.get("wf_funnel") != "z31/r18"
                    or (cell["wf_window"], cell["universe"], cell["cost"], cell["delay"]) != expected):
                raise ValueError("r18 evidence scenario mismatch")
            if meta_cell is None:
                meta_cell = cell
            arm_ids[arm] = cid
            if row["status"] == "SCREENED":
                evidence = json.loads(row["metrics_json"])
                for ref in evidence["benchmarks"].values():
                    window(ref["dates"])
                arms[arm] = evidence
        if meta_cell is None:
            continue
        if all(a is not None for a in arms):
            complete_settings += 1
        coord = _coord_from_cell(meta_cell)
        for s in SPLITS:
            sid = s["split_id"]
            base_idx = sid * ARMS_PER_SPLIT
            by_split[sid].append(dict(
                setting=setting,
                group=meta_cell["group"],
                is_anchor=bool(meta_cell["is_anchor"]),
                coord=coord,
                sel_base=arms[base_idx + 0],
                sel_cost2x=arms[base_idx + 1],
                eval_base=arms[base_idx + 2],
                eval_base_id=arm_ids[base_idx + 2],
                eval_cost2x=arms[base_idx + 3],
                eval_delay=arms[base_idx + 4],
                eval_sym0=arms[base_idx + 5],
                eval_sym1=arms[base_idx + 6],
            ))
    return by_split, setting_count, complete_settings


def evaluate_funnel(by_split, shared_denominator=None):
    """Run all 20 pre-fixed rules x 4 splits x 6 candidate groups (480 funnel trials)."""
    records = []
    by_group_rule = defaultdict(dict)
    rule_states = Counter()
    shared_tests = []
    diag_tests = []

    for group_name in ALL_GROUPS:
        for s in SPLITS:
            sid = s["split_id"]
            cands = (
                by_split[sid] if group_name == "G5_all"
                else [c for c in by_split[sid] if c["group"] == group_name]
            )
            # Selection-only lookup map for plateau neighbor calculations (ZERO eval data!).
            coord_sel_base = {
                c["coord"]: float(c["sel_base"]["excess_vs_benchmark"])
                for c in cands
                if c["sel_base"] is not None and isfinite(float(c["sel_base"]["excess_vs_benchmark"]))
            }
            for rule_id, rule_kind, k, anchor_only in RULES:
                selected, status = _select_for_rule(rule_kind, k, anchor_only, cands, coord_sel_base)
                ev = _aggregate_eval(selected) if status == "SELECTED" else None
                if status == "SELECTED" and ev is None:
                    status = "INCOMPLETE"
                rec = dict(
                    group=group_name,
                    split=s["name"],
                    split_id=sid,
                    rule_id=rule_id,
                    rule_kind=rule_kind,
                    k=k,
                    anchor_only=anchor_only,
                    status=status,
                    evaluation=ev,
                )
                records.append(rec)
                by_group_rule[(group_name, rule_id)][sid] = rec
                rule_states[status] += 1
                if ev is not None:
                    trial_key = f"{group_name}:{s['name']}:{rule_id}"
                    shared_tests.append((ev["eval_hac_p_max"], trial_key))
                    diag_tests.append((ev["eval_hac_p_max"], trial_key))

    wf_keep = []
    stitched = []
    group_rule_verdicts = Counter()
    for (group_name, rule_id), split_map in sorted(by_group_rule.items()):
        complete = all(split_map[sid]["evaluation"] is not None for sid in range(len(SPLITS)))
        if not complete:
            verdict = "INCOMPLETE"
        else:
            all_arms_pos = all(
                split_map[sid]["evaluation"]["eval_min_excess_all_arms"] > 0.0
                for sid in range(len(SPLITS))
            )
            wf1_ev = split_map[1]["evaluation"]
            bear_2022_ok = (
                wf1_ev["eval_btc_excess_return"] >= 0.0
                and wf1_ev["eval_strategy_mdd"] <= wf1_ev["eval_btc_mdd"]
            )
            verdict = "WF_KEEP" if (all_arms_pos and bear_2022_ok) else (
                "PRUNED_EVAL_STRESS" if not all_arms_pos else "PRUNED_2022_BEAR"
            )
        group_rule_verdicts[verdict] += 1

        # Compute non-overlapping stitched 2-year OOS summaries: Pair A (wf1+wf3), Pair B (wf0+wf2).
        pair_summary = {}
        for pair_name, (a, b) in (("wf1_wf3_2022_2023", (1, 3)), ("wf0_wf2_2021h2_2023h1", (0, 2))):
            ea = split_map[a]["evaluation"]
            eb = split_map[b]["evaluation"]
            if ea is not None and eb is not None:
                comp_strat = (1.0 + ea["eval_strategy_return"]) * (1.0 + eb["eval_strategy_return"]) - 1.0
                comp_btc = (1.0 + ea["eval_btc_return"]) * (1.0 + eb["eval_btc_return"]) - 1.0
                pair_summary[pair_name] = dict(
                    stitched_strategy_return=comp_strat,
                    stitched_btc_return=comp_btc,
                    stitched_btc_excess_return=comp_strat - comp_btc,
                    max_split_mdd=max(ea["eval_strategy_mdd"], eb["eval_strategy_mdd"]),
                    min_split_eval_excess=min(ea["eval_min_excess_all_arms"], eb["eval_min_excess_all_arms"]),
                )
        summary_entry = dict(
            group=group_name,
            rule_id=rule_id,
            verdict=verdict,
            stitched=pair_summary,
            wf1_2022=(split_map[1]["evaluation"] if split_map[1]["evaluation"] is not None else None),
        )
        stitched.append(summary_entry)
        if verdict == "WF_KEEP":
            wf_keep.append(summary_entry)

    diag_passed = holm(diag_tests, FUNNEL_TRIALS) if diag_tests else set()
    shared_passed = (
        holm(shared_tests, shared_denominator + FUNNEL_TRIALS)
        if shared_denominator is not None and shared_denominator >= BASELINE and shared_tests
        else None
    )
    return dict(
        funnel_trials_declared=FUNNEL_TRIALS,
        funnel_trial_states=dict(rule_states),
        group_rule_verdicts=dict(group_rule_verdicts),
        wf_keep_count=len(wf_keep),
        wf_keep=wf_keep,
        stitched_count=len(stitched),
        stitched_top=sorted(
            [row for row in stitched if "wf1_wf3_2022_2023" in row["stitched"]],
            key=lambda r: (-r["stitched"]["wf1_wf3_2022_2023"]["stitched_btc_excess_return"], r["group"], r["rule_id"]),
        )[:20],
        shared_holm_denominator=(shared_denominator + FUNNEL_TRIALS if shared_denominator is not None else None),
        shared_holm_pass_count=(len(shared_passed) if shared_passed is not None else None),
        diagnostic_funnel_holm_denominator=FUNNEL_TRIALS,
        diagnostic_funnel_holm_pass_count=len(diag_passed),
        diagnostic_funnel_holm_note="DIAGNOSTIC_ONLY_TRAIN_NOT_G",
        records=records,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    merge = json.loads(read(root() / "z31_merge.json", 32 * 1024**2))
    cumulative = merge.get("shared", {}).get("summary", {}).get("cells_counted_in_denominator")
    with closing(connect()) as db:
        by_split, total_settings, complete_settings = load_settings(db)
    funnel = evaluate_funnel(by_split, shared_denominator=cumulative)
    report = dict(
        scope=SCOPE,
        g_pass=0,
        year_2018="outside_coin_train_snapshot",
        denominator_shared=cumulative,
        z31_cells_counted=merge["denominator"]["cells_counted_in_denominator"],
        settings_total=total_settings,
        settings_complete=complete_settings,
        splits=[{k: v for k, v in s.items() if k in ("name", "sel_dates", "eval_dates")} for s in SPLITS],
        rules=[dict(id=r[0], kind=r[1], k=r[2], anchor_only=r[3]) for r in RULES],
        funnel=funnel,
        throughput=throughput({RUN: args.results}) if args.results else "NOT_MEASURED",
    )
    atomic(root() / "z31_analysis.json", encode(report))
    print(json.dumps({
        "g_pass": 0,
        "z31_cells_counted": report["z31_cells_counted"],
        "settings_complete": complete_settings,
        "group_rule_verdicts": funnel["group_rule_verdicts"],
        "wf_keep_count": funnel["wf_keep_count"],
        "shared_holm_pass_count": funnel["shared_holm_pass_count"],
        "diagnostic_funnel_holm_pass_count": funnel["diagnostic_funnel_holm_pass_count"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
