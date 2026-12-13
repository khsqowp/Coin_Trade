"""Analyze r14 cost-adjusted TRAIN performance and shared-denominator Holm."""
from collections import Counter
from contextlib import closing
from itertools import groupby
from math import fsum, isfinite
import json

from ba5_common import SCOPE, atomic, encode
from z12_standalone_run import read
from z25_common import window
from z27_merge import connect
from z27_worker import ARMS, root

REGIMES = ("bull", "bear", "sideways")
BASELINE = 3_860_256


def year_diagnostics(metrics):
    years = metrics["excess_by_year"]
    total = fsum(years.values())
    positive = [value for value in years.values() if value > 0]
    return dict(min_leave_one_year_out=min(total - value for value in years.values()),
                btc_2022=years.get("2022"), largest_positive_share=(
                    max(positive) / fsum(positive) if positive else 1.))


def verdict(arms):
    if len(arms) != len(ARMS) or any(a is None for a in arms):
        return "INCOMPLETE", {}
    for arm, reason in zip(arms, ("BASE", "COST", "DELAY", "TIME", "TIME", "SYMBOL", "SYMBOL"), strict=True):
        if arm["excess_vs_benchmark"] <= 0:
            return reason, {}
    diagnostics = {}
    for i in (0, 2):
        arm = arms[i]
        by_year = {ref: year_diagnostics(metrics) for ref, metrics in arm["year_metrics"].items()}
        by_regime = {regime: arm["regime_metrics"]["BTC"][regime].get("log_excess")
                     for regime in REGIMES}
        diagnostics[str(i)] = dict(years=by_year, btc_regimes=by_regime)
    for entry in diagnostics.values():
        btc = entry["years"]["BTC"]
        if (btc["btc_2022"] is None or btc["btc_2022"] <= 0
                or btc["largest_positive_share"] >= .75
                or any(metric["min_leave_one_year_out"] <= 0 for metric in entry["years"].values())):
            return "YEAR", diagnostics
        if any(v is None or not isfinite(v) or v <= 0 for v in entry["btc_regimes"].values()):
            return "REGIME", diagnostics
    return "KEEP", diagnostics


def holm(tests, denominator):
    if type(denominator) is not int or denominator < len(tests) or denominator < BASELINE:
        raise ValueError("invalid shared denominator")
    passed = set()
    for offset, (p, cid) in enumerate(sorted(tests)):
        if p > .05 / (denominator-offset):
            break
        passed.add(cid)
    return passed


def process(db, denominator=None):
    counts, tests, keep = Counter(), [], []
    rows = db.execute("SELECT ordinal,id,payload FROM cells WHERE run='r14' ORDER BY ordinal")
    for setting, group in groupby(rows, key=lambda row: row[0] // len(ARMS)):
        arms = [None] * len(ARMS)
        cid, base = None, None
        for ordinal, identity, raw in group:
            row = json.loads(raw)
            cell = json.loads(row["cell_json"])["cell"]
            arm = ordinal % len(ARMS)
            if (cell["portfolio"] != "z27/r14"
                    or (cell["sample"], cell["cost"], cell["delay"]) != ARMS[arm]):
                raise ValueError("r14 evidence scenario differs")
            if row["status"] == "SCREENED":
                result = json.loads(row["metrics_json"])
                for benchmark in result["benchmarks"].values():
                    window(benchmark["dates"])
                arms[arm] = result
                if arm == 0:
                    cid, base = identity, cell
        status, diagnostics = verdict(arms)
        counts[status] += 1
        if arms[0] is not None:
            p = arms[0]["hac_intersection_p"]
            if not isfinite(p) or not 0 <= p <= 1:
                raise ValueError("invalid base p value")
            # Rejected portfolio rules receive p=1 as prespecified gated diagnostics.
            if status == "KEEP":
                tests.append((p, cid))
                keep.append(dict(setting=setting, id=cid, rule=base["rule"], representatives=base["representatives"],
                                 score=arms[0]["excess_vs_benchmark"], p=p, diagnostics=diagnostics))
    passed = holm(tests, denominator) if denominator is not None else set()
    keep.sort(key=lambda row: (-row["score"], row["id"]))
    for row in keep:
        row["holm"] = row["id"] in passed if denominator is not None else None
    return dict(scope=SCOPE, g_pass=0, denominator=denominator, setting_states=dict(counts),
                keep_count=len(keep), holm_count=len(passed) if denominator is not None else None,
                year_2018="outside TRAIN snapshot", keep=keep)


def main():
    merge = json.loads(read(root() / "z27_merge.json", 32 * 1024**2))
    denominator = merge.get("shared", {}).get("summary", {}).get("cells_counted_in_denominator")
    with closing(connect()) as db:
        result = process(db, denominator)
    atomic(root() / "z27_analysis.json", encode(result))
    print({key: value for key, value in result.items() if key != "keep"})


if __name__ == "__main__":
    main()
