"""Generate bounded Z15 development fixtures and the CPU-budgeted r3 declaration."""
import argparse
from pathlib import Path
import json

from ba5_common import atomic, data, encode
from rm3_registry import Space
from z8_k3_worker import AXES
from z12_standalone_run import declaration


CACHE = "cache/z15_20261208"
HERE = Path(__file__).resolve().parent
FIXTURES = {
    "measure_coin_precision": ("coin", 210, 1),
    "measure_coin_expansion": ("coin", 0, 210),
    "measure_us_expansion": ("us", 0, 210),
    "smoke_coin": ("coin", 90, 210),
    "smoke_us": ("us", 0, 100),
}


def spec(entries, deadline, shards):
    ref = json.loads((HERE / "z12_spec_r2.json").read_bytes())
    rows = {row["market"]: row for row in ref["grids"]}
    grids = []
    for market, precision, expansion in entries:
        # Development precision fixture includes one expansion cell because the
        # r3 declaration always contains an expansion stream.
        grids.append(dict(rows[market], count=precision + expansion,
                          axes=Space(AXES).declaration(),
                          expansion=dict(precision_cells=precision, expansion_cells=expansion)))
    result = dict(deadline_seconds=deadline, shards=shards, grids=grids)
    list(declaration(result))
    return result


def measurements():
    output = {}
    for name, (market, precision, _) in list(FIXTURES.items())[:3]:
        manifest = json.loads(data(f"{CACHE}/{name}/manifest.json").read_bytes())
        if (manifest["state"] != "complete" or manifest["failed_cells"]
                or manifest["evaluated_cells"] != manifest["ledger"]["cells_counted_in_denominator"]):
            raise ValueError(f"incomplete measurement: {name}")
        kind = "precision" if precision else "expansion"
        stats = [part["timing"][kind] for part in manifest["parts"].values()
                 if kind in part["timing"]]
        cells = sum(stat["cells"] for stat in stats)
        if cells < 200:
            raise ValueError(f"insufficient measurement: {name}")
        cpu = sum(stat["cpu_seconds"] for stat in stats)
        output[market, kind] = (cells, cpu / cells)
    return output


def production(stats):
    # Each increment contributes 30% precision, 65% coin expansion and 5%
    # US expansion, all in whole seven-scenario blocks. Reserve 5% of wall
    # time for runner overhead and variation beyond the sampled combinations.
    precision, coin, us = (stats[key][1] for key in (
        ("coin", "precision"), ("coin", "expansion"), ("us", "expansion")))
    unit_cost = 7 * (6 * precision + 13 * coin + us)
    blocks = min(int(25200 * .95 * 16 * 1.5 / unit_cost), 107604 // 42)
    return spec((("coin", 42 * blocks, 91 * blocks), ("us", 0, 7 * blocks)), 27000, 256)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("fixtures", "production"))
    mode = parser.parse_args().mode
    data(".")
    if mode == "fixtures":
        for name, entry in FIXTURES.items():
            atomic(data(f"{CACHE}/{name}.json"), encode(spec((entry,), 3600, 16)))
    else:
        stats = measurements()
        batch = production(stats)
        print(stats, flush=True)
        atomic(data(f"{CACHE}/z15_spec_r3.json"), encode(batch))


if __name__ == "__main__":
    main()
