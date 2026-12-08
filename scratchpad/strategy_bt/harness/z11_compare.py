"""Compare collected Z11 throughput against the fixed Z8 server measurements."""
import argparse
import json
import math

from ba5_common import SCOPE, data, digest, encode
from z11_plan import BASELINE, declared_grid


def metric(value, *, allow_zero=False):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or value < 0 or (not allow_zero and value == 0)):
        raise ValueError("invalid Z11 measurement")
    return value


def compare_market(market, inventory, timing, count):
    grid = declared_grid(market)
    if count != grid.total or set(timing) != {"wall_seconds", "cpu_seconds"}:
        raise ValueError("unexpected Z11 plan count or timing schema")
    expected = {f"z8_{market}_{group:08d}.parquet": len(grid.ordinals(group))
                for group in range(grid.groups)}
    for name, item in inventory.items():
        if (name not in expected or type(item["rows"]) is not int or item["rows"] != expected[name]
                or type(item["bytes"]) is not int or item["bytes"] <= 0):
            raise ValueError("unexpected Z11 part name, size or row count")
    cells = sum(item["rows"] for item in inventory.values())
    size = sum(item["bytes"] for item in inventory.values())
    wall = metric(timing["wall_seconds"])
    cpu = metric(timing["cpu_seconds"])
    base_rate, base_cpu = BASELINE[market]
    return dict(planned_cells=count, published_cells=cells, missing_cells=count - cells,
                cells_per_second=cells / wall, cpu_seconds_per_cell=cpu / cells if cells else None,
                throughput_vs_server=cells / wall / base_rate,
                cpu_speedup_vs_server=base_cpu * cells / cpu if cells else None,
                wall_seconds=wall, cpu_seconds=cpu, parts=len(inventory), part_bytes=size,
                mean_part_bytes=size / len(inventory) if inventory else None,
                max_part_bytes=max((item["bytes"] for item in inventory.values()), default=None),
                bytes_per_cell=size / cells if cells else None)


def compare(receipt, manifest, timing):
    plan = receipt["plan"]
    pin = digest(encode(plan))
    if pin != receipt["plan_sha256"] or timing["plan_sha256"] != pin:
        raise ValueError("Z11 measurement plan hash mismatch")
    declarations = {entry["market"]: entry for entry in plan["z8"]["grids"]}
    if (len(plan["z8"]["grids"]) != len(BASELINE) or set(declarations) != set(BASELINE)
            or plan["z8"]["promotion"] != {"limit": 0, "mapping": {}}
            or set(timing["markets"]) != set(BASELINE)
            or set(manifest["batches"]) != {entry["batch"] for entry in declarations.values()}
            or manifest["scope"] != SCOPE or manifest["g_eligible"] is not False):
        raise ValueError("Z11 batch, market or scope mismatch")
    results = {}
    for market, entry in declarations.items():
        grid = declared_grid(market)
        if entry["group_size"] != grid.group_size or entry["axes"] != grid.space.declaration():
            raise ValueError("Z11 grid differs from declaration")
        results[market] = compare_market(market, manifest["batches"][entry["batch"]],
                                         timing["markets"][market], entry["count"])
    planned = sum(row["planned_cells"] for row in results.values())
    published = sum(row["published_cells"] for row in results.values())
    states = manifest["states"]
    if (manifest["batch_denominator"] != planned
            or set(states) - {"SCREENED", "FAILED", "UNTESTED"}
            or any(type(value) is not int or value < 0 for value in states.values())
            or states.get("UNTESTED", 0) != planned - published
            or states.get("SCREENED", 0) + states.get("FAILED", 0) != published
            or manifest.get("followup_parts")):
        raise ValueError("Z11 TrialLedger denominator disagrees with collected parts")
    extras = {name: metric(timing[name], allow_zero=True) for name in
              ("input_download_seconds", "result_upload_seconds", "controller_download_seconds",
               "cost_usd")}
    if type(timing["cost_final"]) is not bool:
        raise ValueError("cost_final must indicate final billed cost or provisional estimate")
    end_to_end = metric(timing["end_to_end_seconds"])
    if end_to_end < max(extras["input_download_seconds"], extras["result_upload_seconds"],
                        extras["controller_download_seconds"],
                        sum(row["wall_seconds"] for row in results.values())):
        raise ValueError("Z11 end-to-end time is shorter than a measured phase")
    return dict(scope=SCOPE, plan_sha256=pin, markets=results, states=states,
                batch_denominator=planned, complete=published == planned,
                end_to_end_seconds=end_to_end, cost_final=timing["cost_final"], **extras)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    parser.add_argument("manifest")
    parser.add_argument("timing")
    args = parser.parse_args()
    paths = [data(name) for name in (args.plan, args.manifest, args.timing)]
    documents = []
    for path in paths:
        with path.open("rb") as handle:
            blob = handle.read(4 * 1024**2 + 1)
        if len(blob) > 4 * 1024**2:
            raise ValueError("Z11 receipt exceeds 4 MiB")
        documents.append(json.loads(blob))
    print(json.dumps(compare(*documents), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
