"""Summarize Z22 TRAIN evidence with the Z21 comparison and statistical policy."""
from collections import Counter
from contextlib import closing
from itertools import groupby
import json
import sqlite3

from ba5_common import SCOPE, atomic, data, encode
from z12_standalone_run import read
from z21_analysis import comparison_arm, comparisons, historical, paired_stats, parts
from z22_design import ARMS, state
from z22_measure import root
from z22_merge import connect


def controls_for(fingerprints):
    controls = historical(fingerprints)
    path = data(root().parent / "z21_20261210/merged.sqlite3")
    if path.is_file():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as old:
            rows = old.execute("SELECT id,payload FROM cells WHERE run='r7a' AND ordinal<5")
            for (base, point), arm, _, cid, score, fingerprint in parts(rows):
                if base == 5 and point[0] == "unit" and score is not None and (
                        fingerprint == fingerprints.get((base, arm))):
                    controls[(base, arm)] = cid, score
    return controls


def process(db):
    query = "SELECT id,payload FROM cells WHERE run='r8'"
    fingerprints = {(base, arm): fp for (base, _), arm, _, _, _, fp in
                    parts(db.execute(query + " AND ordinal<120 ORDER BY ordinal"))}
    controls = controls_for(fingerprints)
    counts, selected, tapes = Counter(), [], {}
    for (base, point), group in groupby(parts(db.execute(query + " ORDER BY ordinal")),
                                       key=lambda row: row[0]):
        by_arm = {row[1]: row for row in group}
        evidence = [by_arm[i][4] if i in by_arm else None for i in range(7)]
        if base == 5:
            evidence[5:] = [evidence[0], evidence[0]]
        status = state(evidence)
        counts[status] += 1
        if not any(row[2]["representative"] for row in by_arm.values()):
            continue
        cid = by_arm[0][3]
        selected.append(dict(base=base, overlay=point, status=status, id=cid,
                             arm_metrics=[comparison_arm(score, base, arm, controls)
                                          for arm, score in enumerate(evidence)],
                             btc_symbol_arms_alias=base == 5))
        if evidence[0] and "paired_btc_daily" in evidence[0]:
            tapes[cid] = evidence[0]["paired_btc_daily"]
    return dict(counts), selected, tapes, len(controls)


def main():
    merge = json.loads(read(root() / "merge.json", 32 * 1024**2))
    local = merge["denominator"]["cells_counted_in_denominator"]
    cumulative = merge.get("shared", {}).get("summary", {}).get("cells_counted_in_denominator")
    with closing(connect()) as db:
        counts, representatives, tapes, controls = process(db)
    report = dict(scope=SCOPE, g_pass=0, denominator=cumulative, z22_counted=local,
                  denominator_scope="shared" if cumulative is not None else "UNVERIFIED",
                  year_2018="outside_input_window", arm_order=ARMS, control_arms=controls,
                  evaluated_setting_states=counts, fixed_representatives=representatives,
                  statistics=paired_stats(tapes, cumulative) if cumulative is not None else {})
    atomic(root() / "analysis.json", encode(report))


if __name__ == "__main__":
    main()
