"""Build the fixed r4 declaration from the published r3 inputs."""
import json
from pathlib import Path

from ba5_common import digest, encode
from z16_plan import ARMS_PER_POINT, CPU_PER_CELL, R3_BROAD_POINTS, R3_SPEC_SHA

HERE = Path(__file__).resolve().parent


def spec():
    raw = (HERE / "z15_spec_r3.json").read_bytes()
    if digest(raw) != R3_SPEC_SHA:
        raise ValueError("r3 specification pin differs")
    batch = json.loads(raw)
    coin, us = batch["grids"]
    if (coin["expansion"]["expansion_cells"], us["expansion"]["expansion_cells"]) != tuple(
            points * ARMS_PER_POINT for points in R3_BROAD_POINTS.values()):
        raise ValueError("r3 expansion offsets differ")
    precision, us_cells = 13 * 50 * 2 * 4 * ARMS_PER_POINT, 7000
    remaining = 510000 - precision * CPU_PER_CELL["precision"] - us_cells * CPU_PER_CELL["us"]
    broad = int(remaining / (CPU_PER_CELL["coin"] * ARMS_PER_POINT)) * ARMS_PER_POINT
    for row, fine, expanded in ((coin, precision, broad), (us, 0, us_cells)):
        del row["expansion"]
        row.update(count=fine + expanded, r4=dict(precision_cells=fine, expansion_cells=expanded))
    return batch


if __name__ == "__main__":
    from ba5_common import data
    data(".")
    target = HERE / "z16_spec_r4.json"
    with target.open("xb") as handle:
        handle.write(encode(spec()))
