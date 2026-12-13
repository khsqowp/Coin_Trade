"""Recover selection evidence from read-only full TRAIN reconciliation stores."""
from collections import Counter
from contextlib import closing
import json
from math import isfinite

from ba5_common import atomic, data, encode
from z12_standalone_run import read
from z20_analysis import classify_r6
from z20_design import readonly
from z23_select import histories, prior

LANES = dict(r6="z20", r7a="z21", r7b="z21", r8="z22", r9="z23", r10="z23")


def root():
    return data("cache/z24_20261214")


def predecessor(run):
    return data(root().parent / f"{LANES[run]}_20261210")


def margins(arms):
    if any(score is None for score in arms):
        return []
    year = arms[0]["year_metrics"]["BTC"]
    values = [score["excess_vs_benchmark"] for score in arms]
    values.extend((year["excess_by_year"].get("2022", -1), year["without_largest_year"]))
    if not all(isfinite(value) for value in values):
        raise ValueError("nonfinite selection evidence")
    return values


def scan(run, folder):
    if run == "r6":
        report, = folder.glob("z20_analysis_*.json")
        document = json.loads(read(report, 16 * 1024**2))
        path = folder / f"staging_{document['manifest_sha256']}.sqlite3"
        _, batch, _ = prior(run)
        with closing(readonly(path)) as db:
            records = classify_r6(db, batch, histories())
        rows = [((n, round(t * 160), k, combo), row["status"], row["margins"])
                for row in records for n, t, k, combo in [row["key"]]]
        expected = document["status"]
    else:
        document = json.loads(read(folder / "analysis.json", 16 * 1024**2))
        counts = document["evaluated_setting_states"]
        expected = counts if run == "r8" else {
            key.split(".", 1)[1]: value for key, value in counts.items() if key.startswith(run + ".")}
        from z24_archive_scan import records as scan_archive
        rows = list(scan_archive(run, folder))
    actual = Counter(row[1] for row in rows)
    if actual != expected or document["g_pass"] != 0:
        raise ValueError(f"{run} reconciliation differs from published TRAIN analysis")
    atomic(root() / f"z24_{run}_evidence.json", encode(dict(run=run, counts=actual, rows=rows)))
    print(run, dict(actual), flush=True)


if __name__ == "__main__":
    import sys

    for name in (sys.argv[1:] or LANES):
        if (root() / f"z24_{name}_evidence.json").is_file():
            continue
        scan(name, predecessor(name))
