"""Stage ready TRAIN runs and reconcile them through the bounded shared ledger."""
import argparse
from collections import Counter
from contextlib import closing
from importlib import import_module
import json
from math import isfinite
import resource

from ba5_common import SCOPE, atomic, data, encode
from rm0_contract import _require_hash
from z17_merge import append, chunks
from z35_store import Store, publish_snapshot, verify_snapshot

LANES = ((29, "r16"), (30, "r17"), (31, "r18"), (26, "r13"), (28, "r15"),
         (32, "r19"), (34, "r20"))
Z27_LAST_PART = "parts/cells/001384-05637664.parquet"
STAGE_QUERY = ("SELECT id,run,status,COALESCE(json_extract(json_extract(CAST(payload AS TEXT),"
               "'$.metrics_json'),'$.y3_cpu_seconds'),0.0) FROM cells")
SORTED_TOTALS = (32, 34)


def streaming_summary(db, *, sequential_sum=False):
    counts = Counter()

    def seconds():
        for cid, run, status, cpu in db.execute(STAGE_QUERY):
            _require_hash(cid)
            counts[f"{run}.{status}"] += 1
            if status == "missing":
                yield 0.0
            elif type(cpu) not in (int, float) or not isfinite(cpu) or cpu < 0:
                raise ValueError("invalid cumulative resource usage")
            else:
                yield cpu

    if sequential_sum:
        total = 0.0
        for cpu in seconds():
            total += cpu
    else:
        total = sum(seconds())
    return dict(cells_counted_in_denominator=counts.total(), cpu_seconds=total,
                cost_micros=0, rows=dict(counts))


def lane_plan(lane, round_id):
    module = import_module(f"z{lane}_merge")
    if module.RUNS != (round_id,) or not all(
        callable(getattr(module, name)) for name in ("stage", "connect", "shared")
    ):
        raise ValueError(f"Z{lane} merge interface differs")
    job = data(module.root() / f"aws_{round_id}")
    results = data(job / "results")
    required = (data(job / ".unpacked"), data(results / "manifest.json"))
    missing = [str(path) for path in required if not path.is_file()]
    return module, results, missing


def reconcile(db, store, name, *, sorted_totals=False):
    changes = Counter()
    with store.transaction():
        store.scan()
        rows = (json.loads(blob) for blob, in db.execute("SELECT payload FROM cells ORDER BY run,ordinal"))
        for batch in chunks(rows):
            append(store, batch, changes)
        return publish_snapshot(store, dict(enriched_by=name, changes=changes),
                                sorted_totals=sorted_totals)


def merge_lane(lane, round_id, module, results, store):
    name = f"z{lane}_merge"
    # Use the lane's existing verifier, staging database and output contract.
    # The shared phase has one implementation for the Z17, Z26 and Z32 variants.
    with closing(module.connect()) as db:
        counts = module.stage(db, data(module.root() / f"job_{round_id}"), results)
        sorted_totals = lane in SORTED_TOTALS
        report = dict(scope=SCOPE, g_pass=0, changes={round_id: counts},
                      denominator=streaming_summary(db, sequential_sum=sorted_totals))
        report["shared"] = reconcile(db, store, name, sorted_totals=sorted_totals)
    atomic(data(module.root() / f"{name}.json"), encode(report))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="check local readiness without staging")
    mode.add_argument("--apply", action="store_true", help="reconcile ready runs into ky_store")
    mode.add_argument("--verify-z27", action="store_true", help="rebuild the saved Z27 pin read-only")
    args = parser.parse_args()
    data("ky_store")
    if args.verify_z27:
        result = verify_snapshot("ky_store", last_part=Z27_LAST_PART)
        result["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(encode(result).decode(), flush=True)
        return
    for lane, round_id in LANES:
        module, results, missing = lane_plan(lane, round_id)
        status = "skipped" if missing else "ready"
        print(encode(dict(lane=lane, run=round_id, status=status,
                          results=str(results), missing=missing)).decode(), flush=True)
        if args.apply and not missing:
            report = merge_lane(lane, round_id, module, results, Store())
            print(encode(dict(lane=lane, run=round_id, status="merged", **report)).decode(), flush=True)


if __name__ == "__main__":
    main()
