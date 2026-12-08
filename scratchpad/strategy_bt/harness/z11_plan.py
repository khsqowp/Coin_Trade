"""Capture the Z11 TRAIN inputs and produce an offline BA5 planning receipt."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import shutil
import time

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from ba5_common import CUTOFF, atomic, data, digest, encode
from ba5_cost import TYPES
from ba5_launch import main as ba5_plan
from rm0_contract import ParamAxis
from z8_budget import RunBudget
from z8_inputs import pack, unpack
from z8_k3_worker import Grid, load_run, local_inputs
from z8_transport import input_key

ROOT = "cache/z11_20261208"
CARRIER = "cache/ba1_inputs/z11_20261208/train_us.parquet"
BASELINE = {"coin": (10.1, .926), "us": (2.6, 3.404)}
WINDOWS = {"coin": ("2020-11-01", "2023-10-31", 54),
           "us": ("2004-11-18", "2018-10-26", 11)}
SPEC = dict(config=f"{ROOT}/config.json", run_id="ba5-z11-20261208",
            account="302263081555", region="ap-northeast-2",
            bucket="coin-sprint-302263081555-apne2",
            ami="ami-00000000", subnet="subnet-00000000", security_group="sg-00000000",
            profile="BA5Worker", device="/dev/sda1", instance_type="c7i.4xlarge",
            disk_gib=64, shards=12, attempts=1, timeout_seconds=4800,
            spot_usd_hour="0.45", budget_usd="2.75", overhead_reserve_usd="2.00")


def declared_grid(market):
    if market not in WINDOWS:
        raise ValueError("unsupported Z11 market")
    coin = market == "coin"
    axes = dict(lookback=ParamAxis(5, 50 if coin else 55, 5, int),
                threshold=ParamAxis(-1.5, 1.5, .5, float),
                top_k=ParamAxis(1, 10 if coin else 2, 1, int))
    return Grid(market, 19600 if coin else 4312, axes=axes)


def snapshot_metadata(market, inputs):
    panels, benchmarks, labels, _ = inputs
    panel = panels["full"][0]
    first, last, symbols = WINDOWS[market]
    dates = panel.dates.strftime("%Y-%m-%d").tolist()
    cutoff = CUTOFF["crypto" if market == "coin" else "us"]
    expected_end = "2023-11-01" if market == "coin" else last
    if (dates[0], dates[-1], len(panel.symbols)) != (first, expected_end, symbols):
        raise ValueError("Z11 snapshot cohort or window differs")
    for sample, views in panels.values():
        if not sample.dates.equals(panel.dates) or sample.symbols != panel.symbols:
            raise ValueError("Z11 snapshot sample axes differ")
        if market == "coin" and (sample.tradable[-1].any() or sample.eligible[-1].any()
                                 or np.isfinite(views.values["close"][-1]).any()):
            raise ValueError("Z11 settlement day contains trading or signal prices")
    ranges = {key: [nav.index.min().date().isoformat(), nav.index.max().date().isoformat()]
              for key, nav in (benchmarks | {"regime_labels": labels}).items()}
    if dates[-1] > cutoff or any(end > cutoff for _, end in ranges.values()):
        raise ValueError("Z11 snapshot exceeds TRAIN")
    return dict(symbols=symbols, dates=len(dates), first=first, last_bar=last,
                panel_end=dates[-1], cutoff=cutoff, reference_ranges=ranges)


def write(root, name, blob):
    path = data(root / name)
    if path.exists():
        with path.open("rb") as handle:
            if handle.read(len(blob) + 1) != blob:
                raise ValueError(f"Z11 artifact already exists with different bytes: {path.name}")
    else:
        atomic(path, blob)
    return path


def carrier_config(panel):
    """The BA5 interface requires a BA1 panel even with zero follow-ups."""
    opens = panel.opens.ravel()
    closes = panel.closes.ravel()
    shape = panel.opens.shape
    zeros = np.zeros(opens.size)
    table = pa.table(dict(
        date=pa.array(np.repeat(panel.dates.date, shape[1]), type=pa.date32()),
        symbol=np.tile(panel.symbols, shape[0]), open=opens, close=closes,
        high=np.maximum(opens, closes), low=np.minimum(opens, closes),
        volume=zeros, qvol=zeros, funding=zeros, settle0=zeros, settle8=zeros,
        settle16=zeros, active=panel.tradable.ravel(), exit=panel.retire.ravel()))
    buffer = BytesIO()
    pq.write_table(table, buffer, compression="zstd")
    blob = buffer.getvalue()
    path = data(CARRIER)
    path.parent.mkdir(parents=True, exist_ok=True)
    write(path.parent, path.name, blob)
    return dict(market="us", train_end=CUTOFF["us"], universe_modes=["survivor_only"],
                survivorship_gap=.05, null_draws=1000, checkpoint_groups=1,
                families={"ba2_us_vol_scaling": {"short_win": [20], "long_win": [126],
                          "target_vol": [.1], "rebal_step": [5]}},
                scenarios=[dict(cost=cost, delay=delay) for cost, delay in ((1, 0), (2, 0), (1, 1))],
                panel=dict(path=CARRIER, sha256=digest(blob), universe="us_etf", delisted={}))


def estimates(counts):
    seconds = sum(counts[key] / metrics[0] for key, metrics in BASELINE.items())
    cpus = sum(counts[key] * metrics[1] for key, metrics in BASELINE.items())
    vcpus, _ = TYPES[SPEC["instance_type"]]
    rows = []
    for speed in (1.25, 1.0):
        wall = seconds / speed + 120
        compute = wall / 3600 * float(SPEC["spot_usd_hour"])
        rows.append(dict(instance=SPEC["instance_type"], vcpus=vcpus, shards=SPEC["shards"],
                         throughput_multiplier=speed, k3_seconds=round(seconds / speed, 2),
                         baseline_cpu_seconds=round(cpus, 2), overhead_seconds=120,
                         expected_seconds=round(wall, 2), compute_usd=round(compute, 4),
                         total_with_reserve_usd=round(compute + float(SPEC["overhead_reserve_usd"]), 4)))
    return rows


def main():
    root = data(ROOT)
    if shutil.disk_usage(data(".")).free < 40 * 1024**3:
        raise RuntimeError("requires at least 40 GiB free")
    root.mkdir(parents=True, exist_ok=True)
    grids, snapshots = [], {}
    budget = RunBudget.from_plan(SPEC, time.time() + SPEC["timeout_seconds"] - 1)
    for market in WINDOWS:
        grid = declared_grid(market)
        inputs = local_inputs(market)
        blob = pack(market, *inputs)
        roundtrip = unpack(blob, market)
        metadata = snapshot_metadata(market, roundtrip)
        run = load_run(grid, budget, inputs=roundtrip)
        if run.batch != load_run(grid, budget, inputs=inputs).batch:
            raise ValueError("Z11 input round trip changed batch identity")
        filename = input_key(market).split("/")[-1]
        write(root, filename, blob)
        snapshots[market] = dict(metadata, file=filename, bytes=len(blob), sha256=digest(blob))
        grids.append(dict(market=market, count=grid.total, group_size=grid.group_size,
                          axes=grid.space.declaration(), batch=run.batch))
        if market == "us":
            write(root, "config.json", encode(carrier_config(roundtrip[0]["full"][0])))
    spec = write(root, "spec.json", encode(SPEC))
    declaration = dict(grids=grids, promotion=dict(limit=0, mapping={}))
    declaration_path = write(root, "z8_grid.json", encode(declaration))
    output = data(root / "ba5_plan.json")
    # Capture the actual plan-mode CLI output and pin the two independently saved files.
    stdout = StringIO()
    with redirect_stdout(stdout):
        ba5_plan([str(spec), "--z8-spec", str(declaration_path)])
    receipt = json.loads(stdout.getvalue())
    for market, snapshot in snapshots.items():
        if receipt["plan"]["inputs"][input_key(market)] != {
                key: snapshot[key] for key in ("bytes", "sha256")}:
            raise ValueError("BA5 plan differs from saved Z11 snapshot")
    write(root, output.name, encode(receipt))
    sizes = {entry["market"]: entry["count"] for entry in grids}
    report = dict(snapshots=snapshots, cells=sizes, cost_table=estimates(sizes),
                  plan_sha256=receipt["plan_sha256"], executable=False,
                  modeled_ceiling_usd=receipt["plan"]["modeled_ceiling_usd"])
    write(root, "measurement_plan.json", encode(report))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
