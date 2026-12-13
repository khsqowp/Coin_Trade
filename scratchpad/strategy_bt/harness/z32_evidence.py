"""Verify the recovered r11 and r14 parts and retain compact TRAIN selection evidence."""
from collections import Counter
from io import BytesIO
from math import fsum, isfinite
from pathlib import PurePosixPath
import json
import tarfile

import pyarrow.parquet as pq

from ba5_common import MAX_PART, SCOPE, atomic, data, digest, encode
from z12_standalone_run import read
from z21_design import ARMS, state
from z24_sources import margins
from z27_analysis import verdict

SOURCES = {"r11": (24, 467495), "r14": (27, 431886)}
MIB = 1024 ** 2


def root():
    return data("cache/z32_20261214")


def folder(run):
    lane, _ = SOURCES[run]
    return data(f"cache/z{lane}_20261214")


def classify(run, cells, arms, *, refined=False):
    base = cells[0]
    if run == "r11":
        point = [base["lookback"], round(base["threshold"] * 640), base["top_k"],
                 base.get("combination") or base["modules"],
                 [[src, fam, w, tick if refined else tick * 2, s, q] for src, fam, w, tick, s, q in base["layers"]]]
        label = state(arms)
        values = margins(arms) if label == "KEEP" else []
    else:
        point = [base["rule"], *base["members"]]
        label, diagnostic = verdict(arms)
        values = [arm["excess_vs_benchmark"] for arm in arms] if label == "KEEP" else []
        if values:
            for entry in diagnostic.values():
                values.extend(entry["btc_regimes"].values())
                values.extend(x["min_leave_one_year_out"] for x in entry["years"].values())
                btc = entry["years"]["BTC"]
                values.extend((btc["btc_2022"], .75 - btc["largest_positive_share"]))
    if not values:
        return point, label, None
    years = arms[0]["year_metrics"]["BTC"]["excess_by_year"]
    total = fsum(max(0., value) for value in years.values())
    share = max(0., years.get("2021", 0.)) / total if total else None
    if share is None or "2021" not in years or not all(map(isfinite, (*values, share))):
        return point, label, None
    return point, label, [min(values), share]


def part_rows(run, name, blob, saved, manifest):
    if (len(blob) != saved["bytes"] or digest(blob) != saved["sha256"]
            or saved["cells"] not in (7, 14)):
        raise ValueError(f"{run} result part digest or size differs")
    table = pq.ParquetFile(BytesIO(blob))
    if table.schema_arrow.metadata.get(b"z8_batch") != saved["batch"].encode():
        raise ValueError("part Z8 binding differs")
    rows = table.read(columns=["ordinal", "cell_id", "cell", "status", "scope", "evidence"],
                      use_threads=False).to_pylist()
    start = 14 * int(name.rsplit("_", 1)[1].split(".")[0])
    if ([row["ordinal"] for row in rows] != list(range(start, start + saved["cells"]))
            or [row["cell_id"] for row in rows] != saved["cell_ids"]
            or [row["cell_id"] for row in rows if row["status"] == "failed"] != saved["failed_ids"]
            or saved["cell_ids"] != manifest["declared_cell_ids"][start:start + len(rows)]):
        raise ValueError("receipt coverage or cell identity differs")
    for offset in range(0, len(rows), 7):
        cells, arms = [], []
        for row, arm in zip(rows[offset:offset + 7], ARMS, strict=True):
            cell = json.loads(row["cell"])
            if (row["scope"] != SCOPE or row["status"] not in ("ok", "failed")
                    or (cell.pop("sample"), cell.pop("cost"), cell.pop("delay")) != arm):
                raise ValueError("source scope, status or scenario differs")
            cell.pop("representative", None)
            cells.append(cell)
            score = json.loads(row["evidence"]) if row["status"] == "ok" else None
            if score is not None:
                bounds = [ref["dates"] for ref in score["benchmarks"].values()]
                if not bounds or any(not start <= end <= "2023-11-06" for start, end in bounds):
                    raise ValueError("source evidence exceeds coin TRAIN")
                if not isfinite(score["excess_vs_benchmark"]):
                    raise ValueError("source excess is nonfinite")
            arms.append(score)
        if any(cell != cells[0] for cell in cells[1:]):
            raise ValueError("scenario cells disagree on economic coordinate")
        yield (start + offset) // 7, classify(run, cells, arms)


def scan(run):
    archive = data(folder(run) / f"aws_{run}")
    raw = read(archive / "results/manifest.json", 256 * MIB)
    manifest = json.loads(raw)
    _, total = SOURCES[run]
    if (manifest["scope"] != SCOPE or manifest["g_pass"] != 0 or manifest["state"] != "complete"
            or manifest["evaluated_cells"] != total or len(manifest["declared_cell_ids"]) != total
            or manifest["ledger"]["cells_counted_in_denominator"] != total):
        raise ValueError(f"{run} manifest incomplete or outside contract")
    receipts, seen, points, counts = manifest["parts"], set(), {}, Counter()
    failures = 0
    with data(archive / "results.tar").open("rb") as stream:
        with tarfile.open(fileobj=stream, mode="r|", bufsize=MIB) as bundle:
            for item in bundle:
                name = PurePosixPath(item.name).name
                if name not in receipts:
                    continue
                if (name in seen or item.name != f"results/{name}" or not item.isfile()
                        or not 0 < item.size <= MAX_PART):
                    raise ValueError("invalid source archive member")
                saved = receipts[name]
                for index, (point, label, metrics) in part_rows(
                        run, name, bundle.extractfile(item).read(), saved, manifest):
                    if index in points:
                        raise ValueError("repeated source setting")
                    points[index] = [point, label, metrics]
                    counts[label] += 1
                failures += len(saved["failed_ids"])
                seen.add(name)
    if (seen != set(receipts) or len(points) * 7 != total
            or failures != manifest["failed_cells"]):
        raise ValueError("incomplete source archive")
    result = dict(run=run, source_sha256=digest(raw), counts=counts, failed=failures,
                  rate=total * 3600 / manifest["wall_seconds"],
                  points=[points[i] for i in range(total // 7)])
    atomic(root() / f"z32_{run}_evidence.json", encode(result))
    print(run, total, dict(counts), result["rate"], flush=True)


if __name__ == "__main__":
    import sys

    for source in sys.argv[1:] or SOURCES:
        scan(source)
