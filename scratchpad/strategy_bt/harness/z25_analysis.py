"""Update full-family Holm, Bonferroni and DSR using verified R12 counts."""
import argparse
import json
import re

from ba5_common import SCOPE, atomic, data, digest, encode
from ba6_effective_trials import adjustments, dsr
from rm2_funnel import resolution
from z25_common import BASELINE, MANIFEST_CAP, read, load_job
from z25_merge import merge


def denominator(path=None, pin=None):
    if path is None and pin is None:
        return BASELINE
    if path is None or pin is None or not re.fullmatch("[0-9a-f]{64}", pin):
        raise ValueError("later shared merge requires path and SHA-256")
    raw = read(path, MANIFEST_CAP)
    if digest(raw) != pin:
        raise ValueError("shared merge SHA differs")
    summary = json.loads(raw)["shared"]
    count = summary["summary"]["cells_counted_in_denominator"]
    if not isinstance(summary.get("sha256"), str) or not re.fullmatch("[0-9a-f]{64}", summary["sha256"]):
        raise ValueError("shared ledger digest absent")
    if type(count) is not int or count < BASELINE:
        raise ValueError("shared denominator regressed")
    return count


def analyze(job, results, n):
    batch, bundle, _ = load_job(job)
    verified = merge(job, results)
    minimum = resolution(n, n)["full_paths"]
    stats = verified["results"]
    lower = adjustments({cid: info["raw_p_lower"] for cid, info in stats.items()}, n, n)
    upper = adjustments({cid: info["raw_p_upper"] for cid, info in stats.items()}, n, n)
    for row in bundle["representatives"]:
        cid = row["id"]
        score = stats[cid]
        trials = n - row["dsr_discount"]
        value = dsr(dict(market=row["market"], daily_returns=row["tape"]), trials)
        score.update(holm_lower=lower[cid][1], holm_upper=upper[cid][1],
                     bonferroni_lower=lower[cid][0], bonferroni_upper=upper[cid][0],
                     dsr=value, dsr_trials=trials, reference=row["reference"],
                     passed=score["complete"] and batch["paths_per_method"] >= minimum
                     and upper[cid][1] <= 0.05 and value >= 0.95)
    return dict(scope=SCOPE, denominator=n, min_paths=minimum, paths_per_method=batch["paths_per_method"],
                statistics=stats, statistical_pass=sorted(cid for cid, s in stats.items() if s["passed"]),
                added_evaluation_cells=0, g_pass=0, manifest_sha256=verified["manifest_sha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job")
    parser.add_argument("results")
    parser.add_argument("output")
    parser.add_argument("--shared-merge")
    parser.add_argument("--shared-merge-sha256")
    args = parser.parse_args()
    output = data(args.output)
    count = denominator(args.shared_merge, args.shared_merge_sha256)
    atomic(output, encode(analyze(args.job, args.results, count)))
