"""Summarize frozen cash-weight TRAIN settings without re-evaluating priced cells."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
from itertools import groupby
import json
from math import fsum, isclose
import sqlite3

from ba5_common import SCOPE, atomic, data, encode
from ba6_effective_trials import adjustments, dsr
from rm2_funnel import resolution
from rm2_null import bootstrap_mean_null
from z12_standalone_run import read
from z21_design import ARMS, BASES, state
from z21_measure import root
from z21_merge import connect

PREFIX_PATHS = 4096


def historical(fingerprints):
    """Retain only exact economic-coordinate controls on the same dated inputs."""
    controls = {}
    for rid, dirname in (("r5", "z19_20261210"), ("r3", "z17_20261210"),
                         ("r4", "z18_20261210")):
        path = data(root().parent / dirname / "staging.sqlite3")
        if not path.is_file():
            continue
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            for base, point in enumerate(BASES[:-1]):
                look, tick, top, combo = point
                keys = [point]
                if combo and combo[0] == "k2_momentum" and look == 20:
                    keys.append((0, tick, top, combo))
                for key in keys:
                    primary_key = encode(key)
                    if rid == "r3":
                        primary_key = primary_key.decode()  # r3 imports predate BLOB coordinates
                    rows = db.execute(
                        "SELECT arm,c.payload FROM arms a JOIN cells c ON c.id=a.id "
                        "WHERE a.round=? AND a.market='coin' AND a.coord IN (?,?)",
                        (rid, primary_key, encode(key).decode() if isinstance(primary_key, bytes)
                         else encode(key)))
                    for arm, payload in rows:
                        item = json.loads(payload)
                        if item["data_hash"] != fingerprints.get((base, arm)):
                            continue
                        evidence = json.loads(item["metrics_json"])
                        controls.setdefault((base, arm), (item["key"], evidence))
    return controls


def parts(items):
    for cid, payload in items:
        item = json.loads(payload)
        cell = json.loads(item["cell_json"])["cell"]
        arm = ARMS.index((cell["sample"], cell["cost"], cell["delay"]))
        evidence = json.loads(item["metrics_json"]) if item["status"] == "SCREENED" else None
        yield (cell["base"], tuple(cell["overlay"])), arm, cell, cid, evidence, item["data_hash"]


def comparisons(evidence, ref):
    if evidence is None:
        return None
    year = evidence["year_metrics"]["BTC"]
    btc = evidence["benchmarks"]["BTC"]
    bear = evidence["regime_metrics"]["BTC"]["bear"]
    positive = [x for x in year["excess_by_year"].values() if x > 0]
    relative = dict(
        worst_excess_cagr=evidence["excess_vs_benchmark"],
        btc_excess_cagr=btc["excess_cagr"],
        btc_bear_excess_cagr=bear.get("excess_cagr"), btc_bear_defense=bear.get("defense"),
        btc_year_log_excess=year["excess_by_year"], btc_without_top_year=year["without_largest_year"],
        btc_largest_positive_year_share=max(positive)/fsum(positive) if positive else None,
        strategy_mdd=btc["strategy"]["mdd"],
        mean_target_exposure=evidence["mean_target_exposure"], dates=btc["dates"])
    if ref is not None:
        cid, control = ref
        cb = control["benchmarks"]["BTC"]
        # Benchmark values and dates must agree before differencing the two effects.
        left, right = btc["benchmark"], cb["benchmark"]
        matched = left.keys() == right.keys() and all(
            value == right[key] or (value is not None and right[key] is not None
                                    and isclose(value, right[key], rel_tol=0., abs_tol=1e-12))
            for key, value in left.items())
        if btc["dates"] != cb["dates"] or btc["days"] != cb["days"] or not matched:
            return dict(relative, control_status="INCOMPARABLE_VALUATION_AXIS", control_id=cid)
        control_bear = control["regime_metrics"]["BTC"]["bear"]
        control_defense = control_bear.get("defense")
        current_defense = relative["btc_bear_defense"]
        relative.update(control_id=cid, cagr_vs_control=btc["strategy"]["cagr"]-cb["strategy"]["cagr"],
                        mdd_vs_control=btc["strategy"]["mdd"]-cb["strategy"]["mdd"],
                        bear_defense_vs_control=None if None in (control_defense, current_defense)
                        else current_defense-control_defense,
                        log_excess_vs_control_by_year={
                            yr: value-control["year_metrics"]["BTC"]["excess_by_year"][yr]
                            for yr, value in year["excess_by_year"].items()})
    return relative


def comparison_arm(score, base, arm, controls):
    own = controls.get((base, 0 if base == 5 and arm >= 5 else arm))
    summary = comparisons(score, own)
    hold = controls.get((5, arm if arm < 5 else 0))
    if summary is not None and hold is not None and base != 5:
        # Symbol splits share dates but the hold exposure is on the full BTC series.
        against_hold = comparisons(score, hold)
        summary["btc_um_control"] = {k: v for k, v in against_hold.items()
                                     if "control" in k}
    return summary


def paired_stats(tapes, n):
    if not tapes:
        return {}
    full_paths = resolution(n, n)["full_paths"]
    tails = {}
    for cid, tape in tapes.items():
        tails[cid] = [bootstrap_mean_null(
            tape, paths=PREFIX_PATHS, method=method,
            seed=int(sha256(encode([cid, method])).hexdigest()[:16], 16)).exceedances
            for method in ("stationary", "fixed")]
    lower = {cid: (max(values)+1)/(full_paths+1) for cid, values in tails.items()}
    adjusted = adjustments(lower, n, n)
    return {cid: dict(exceedances=tails[cid], paths_run=PREFIX_PATHS, target_paths=full_paths,
                      raw_p_lower=lower[cid], holm_p_lower=adjusted[cid][1],
                      holm="FAIL" if adjusted[cid][1] > .05 else "UNVERIFIED",
                      dsr=dsr(dict(market="coin", daily_returns=tapes[cid]), n))
            for cid in tapes}


def process(db):
    control_coords = {}
    for item in parts(db.execute("SELECT id,payload FROM cells WHERE run IN ('r7a','r7b') "
                                 "AND ordinal<140 ORDER BY run,ordinal")):
        (base, point), arm, _, cid, evidence, fingerprint = item
        if point[0] == "unit" and evidence is not None:
            control_coords[(base, arm)] = cid, evidence
        else:
            control_coords.setdefault(("fingerprint", base, arm), fingerprint)
    fingerprints = {(key[1],key[2]): value for key,value in control_coords.items() if len(key) == 3}
    controls = historical(fingerprints)
    controls.update({key:value for key,value in control_coords.items() if len(key) == 2})

    counts, selected, tapes = Counter(), [], {}
    for rid in ("r7a", "r7b"):
        rows = db.execute("SELECT id,payload FROM cells WHERE run=? ORDER BY ordinal", (rid,))
        for coord, group in groupby(parts(rows), key=lambda row: row[0]):
            rows_by_arm = {row[1]: row for row in group}
            base, overlay = coord
            evidence = [rows_by_arm.get(i, (None,)*6)[4] for i in range(7)]
            if base == 5:
                evidence[5:] = [evidence[0], evidence[0]]
            status = "CONTROL" if overlay[0] == "unit" else state(evidence)
            counts[f"{rid}.{status}"] += 1
            if not any(row[2]["representative"] for row in rows_by_arm.values()):
                continue
            details = [comparison_arm(score, base, arm, controls)
                       for arm, score in enumerate(evidence)]
            primary = rows_by_arm.get(0, (None,)*6)[3]
            selected.append(dict(run=rid, base=base, overlay=overlay, arm_metrics=details,
                                 status=status, id=primary, btc_symbol_arms_alias=base == 5))
            if status != "CONTROL" and evidence[0] and "paired_btc_daily" in evidence[0]:
                tapes[primary] = evidence[0]["paired_btc_daily"]
    return dict(counts), selected, tapes, len(controls)


def main():
    merge = json.loads(read(root() / "merge.json", 32 * 1024**2))
    baseline = json.loads(read(root().parent / "z19_20261210/z19_alias_merge.json", 65536))
    prior = baseline["summary"]["cells_counted_in_denominator"]
    local = merge["denominator"]["cells_counted_in_denominator"]
    cumulative = merge.get("shared", {}).get("summary", {}).get("cells_counted_in_denominator")
    n = cumulative if cumulative is not None else prior + local
    with closing(connect()) as db:
        counts, representatives, tapes, controls = process(db)
    report = dict(scope=SCOPE, g_pass=0, denominator=n, z21_counted=local,
                  denominator_scope="shared" if cumulative is not None else "r1_r5_plus_local_only",
                  year_2018="outside_input_window", arm_order=ARMS, control_arms=controls,
                  evaluated_setting_states=counts, fixed_representatives=representatives,
                  statistics=paired_stats(tapes, n))
    atomic(root() / "analysis.json", encode(report))


if __name__ == "__main__":
    main()
