"""Select phase-two anchors from verified partial TRAIN checkpoints."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack, closing
from functools import lru_cache
import json
from math import ceil, isfinite

from ba5_common import MAX_PART, atomic, data, digest, encode
from z12_standalone_run import Deadline, read, receipt
from z13_audit import year_adjustment
from z14_run import deduplicate
from z17_audit import evidence_margins, key
from z19_analysis import neighbors
from z20_analysis import evaluate_setting, old_evidence
from z20_design import canonical, readonly
from z20_run import prepare as prepare6
from z21_design import ARMS, state
from z21_run import prepare as prepare7
from z22_run import prepare as prepare8

JOBS = {"r6": ("z20", prepare6), "r7a": ("z21", prepare7),
        "r7b": ("z21", prepare7), "r8": ("z22", prepare8)}


def root():
    return data("cache/z23_20261210")


def prior(name):
    lane, prepare = JOBS[name]
    job = data(root().parent / f"{lane}_20261210/job_{name}")
    inventory = json.loads(read(job / "inventory.json", 32 * 1024**2))
    raw = read(job / "batch.json", 16 * 1024**2)
    if digest(raw) != inventory["input"]["batch.json"]["sha256"]:
        raise ValueError("prior batch pin differs")
    return job, json.loads(raw), prepare


def rows(name, run, batch):
    folder = data(root() / "partial1" / name / "results")
    binding = dict(batches=[run.batch], spec={k: v for k, v in batch.items()
                   if k not in ("deadline_seconds", "shards")})
    if json.loads(read(folder / "z12_binding.json", 16 * 1024**2)) != binding:
        raise ValueError("partial declaration binding differs")
    for part in sorted(folder.glob("z8_coin_*.parquet")):
        group = int(part.stem.rsplit("_", 1)[1])
        if run.part(group) != part.name:
            raise ValueError("noncanonical part name")
        saved = json.loads(read(part.with_suffix(".receipt.json"), 8192))
        blob = read(part, MAX_PART)
        cpu, wall = saved["cpu_seconds"], saved["wall_seconds"]
        if not all(isfinite(t) and t >= 0 for t in (cpu, wall)):
            raise ValueError("invalid receipt timing")
        if saved != receipt(run, group, blob, cpu, wall, saved.get("timing")):
            raise ValueError("partial receipt differs")
        yield from run.decode(blob, group)


def histories():
    cache = root().parent
    legacy = json.loads(read(cache / "z14_20261208.json", 80 * 1024**2))["records"]["coin"]
    with ExitStack() as stack:
        dbs = {rid: stack.enter_context(closing(readonly(cache / f"{lane}_20261210/staging.sqlite3")))
               for rid, lane in (("r3", "z17"), ("r4", "z18"), ("r5", "z19"))}
        return old_evidence(legacy, dbs)


def scan(name):
    job, batch, prepare = prior(name)
    run, = prepare(job, batch, Deadline(1800))
    run.decode = lru_cache(maxsize=1)(run.decode)
    adjust = year_adjustment(run)
    groups = defaultdict(dict)
    cells = failed = 0
    for row in rows(name, run, batch):
        cells += 1
        cell = json.loads(row["cell"])
        arm = ARMS.index((cell["sample"], cell["cost"], cell["delay"]))
        coord = key(cell) if name == "r6" else (cell["base"], tuple(cell["overlay"]))
        if row["status"] != "ok":
            failed += 1
            groups[coord]
            continue
        score = json.loads(row["evidence"])
        if any(not first <= last <= "2023-11-06"
               for first, last in (ref["dates"] for ref in score["benchmarks"].values())):
            raise ValueError("partial evidence dates exceed TRAIN")
        if name == "r6":
            relative = evidence_margins(score, "coin")
            item = row["cell_id"], relative, adjust(score) if arm < 3 else {}
        else:
            item = {k: score[k] for k in ("excess_vs_benchmark", "year_metrics")} if arm == 0 else {
                "excess_vs_benchmark": score["excess_vs_benchmark"]}
        if arm in groups[coord]:
            raise ValueError("duplicate partial coordinate")
        groups[coord][arm] = item
    counts, kept = Counter(), []
    if name == "r6":
        effects = histories()
        effects.update({canonical(p): min(a[0][1].values()) for p, a in groups.items() if len(a) == 7})
        records, signatures = {}, {}
        for p, a in groups.items():
            n, tick, top, combo = p
            label = n, tick / 80, top, combo
            count = neighbors(canonical(p), effects) if len(a) == 7 else 0
            status, margins, signatures[label] = evaluate_setting(a, count)
            records[label] = dict(status=status, margins=margins, base_id=a.get(0, (None,))[0])
        deduplicate(records, signatures)
        for (n, threshold, top, combo), record in records.items():
            counts[record["status"]] += 1
            if record["status"] == "KEEP":
                kept.append(((n, round(threshold * 80), top, combo), record["margins"]))
    else:
        for p, a in groups.items():
            arms = [a.get(i) for i in range(7)]
            if p[0] == 5:
                arms[5:] = [arms[0], arms[0]]
            status = "CONTROL" if p[1][0] == "unit" else state(arms)
            counts[status] += 1
            if status == "KEEP":
                kept.append((p, [v["excess_vs_benchmark"] for v in arms]))
    result = dict(run=name, cells=cells, failed=failed, counts=counts, keep=kept)
    atomic(root() / f"z23_partial_{name}.json", encode(result))
    print(name, cells, failed, counts, flush=True)


def ranked(pool):
    ordered = sorted(pool, key=lambda row: (-min(row[1]), -row[1][0], encode(row[0])))
    return [p for p, _ in ordered[:ceil(len(ordered) / 4)]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", choices=JOBS, nargs="+")
    for name in parser.parse_args().runs:
        scan(name)
