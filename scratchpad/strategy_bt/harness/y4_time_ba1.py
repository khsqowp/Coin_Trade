"""Local BA1 per-cell timing on a synthetic TRAIN-shaped panel. Offline: no AWS, no market data.

Each timed cell runs the production path: Evaluator.evaluate, validate_metrics, null exceedance,
and deflated_sharpe_ratio, mirroring ba1_batch.run_shard. Run one process per size so that the
1-cell figure is a cold start and the 20-cell figure is steady state.
"""
import argparse
import json
import os
import shutil
import sys
import time
from hashlib import sha256
from pathlib import Path

for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "aws_sprint"), str(HERE.parent / "orderblock_loop")]

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

import ba5_common as common  # noqa: E402
from ba1_batch import encode, grid_size, iter_cells, validate_metrics  # noqa: E402
from ba1_panel import build_evaluator  # noqa: E402
from h5_coin_core import deflated_sharpe_ratio  # noqa: E402

TRAIN_END = "2023-11-06"
DELISTED = "DEL0USDT"
DELIST_TAIL_DAYS = 200
PLUGIN_AXES = {"lb": [3, 7, 14, 21], "k": [3, 5, 8], "rebal_step": [1, 2, 5],
               "weighting": ["equal", "inv_vol"]}


def synthetic_panel(symbol_count, seed):
    """Rectangular daily panel with the BA1 schema: one delisted name with explicit settlement."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2020-01-01", TRAIN_END, freq="D")
    days, count = len(dates), symbol_count
    symbols = ["BTCUSDT"] + [f"S{i:03d}USDT" for i in range(count - 2)] + [DELISTED]
    close = 100 * np.exp(np.cumsum(rng.normal(0, .03, (days, count)), axis=0))
    open_ = close * (1 + rng.normal(0, .002, (days, count)))
    high = np.maximum(open_, close) * 1.01
    low = np.minimum(open_, close) * .99
    volume = rng.lognormal(13, 1, (days, count))
    active = np.ones((days, count), dtype=np.int64)
    exit_ = np.zeros((days, count), dtype=np.int64)
    j = symbols.index(DELISTED)
    last = days - DELIST_TAIL_DAYS
    active[last:, j] = 0
    exit_[last, j] = 1
    fields = {"open": open_, "close": close, "high": high, "low": low, "volume": volume,
              "qvol": close * volume, "funding": rng.normal(0, 1e-4, (days, count)),
              "settle0": np.zeros((days, count)), "settle8": np.zeros((days, count)),
              "settle16": np.zeros((days, count)), "active": active, "exit": exit_}
    table = pa.table({
        "date": pa.array(np.repeat(dates.date, count), type=pa.date32()),
        "symbol": pa.array(symbols * days, type=pa.string()),
        **{k: pa.array(v.reshape(-1)) for k, v in fields.items()},
    })
    return table, symbols


def config_for(blob, rel_path):
    return {
        "market": "crypto", "train_end": TRAIN_END,
        "universe_modes": ["survivor_only", "with_delisted"], "survivorship_gap": .05,
        "null_draws": 1000, "checkpoint_groups": 1,
        "families": {"ba2_coin_funding_carry": PLUGIN_AXES},
        "scenarios": [dict(cost=1, delay=0), dict(cost=2, delay=0), dict(cost=1, delay=1)],
        "panel": dict(path=rel_path, sha256=sha256(blob).hexdigest(), universe="um",
                      delisted={DELISTED: f"external/crypto/binance_delisted/{DELISTED}.parquet"}),
    }


def time_cell(evaluate, cell, trials, draws):
    c0, w0 = time.process_time(), time.perf_counter()
    metrics = evaluate(cell)
    validate_metrics(metrics, draws)
    exceed = sum(v >= metrics["excess"] for v in metrics.pop("null"))
    metrics["null_net_exceed"] = exceed
    metrics["null_exceed"] = max(exceed, metrics.get("null_sharpe_exceed", 0))
    deflated_sharpe_ratio(np.asarray(metrics.pop("returns")), trials)
    encode(metrics)
    return time.process_time() - c0, time.perf_counter() - w0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cells", type=int, required=True, help="1 or 20 (evenly spaced over the grid)")
    parser.add_argument("--symbols", type=int, default=120)
    parser.add_argument("--seed", type=int, default=20261208)
    parser.add_argument("--out", help="receipt JSON under trading_data")
    args = parser.parse_args(argv)
    if args.cells < 1 or args.symbols < 20:
        parser.error("--cells >= 1 and --symbols >= 20 required")
    table, symbols = synthetic_panel(args.symbols, args.seed)
    buffer = pa.BufferOutputStream()
    pq.write_table(table, buffer, compression="zstd")
    blob = buffer.getvalue().to_pybytes()
    work = common.data(f"cache/ba1_inputs/y4_timing_{os.getpid()}")
    work.mkdir(parents=True)
    try:
        panel_path = work / "panel.parquet"
        panel_path.write_bytes(blob)
        rel = str(panel_path.relative_to(common.data(".")))
        config = config_for(blob, rel)
        t0 = time.process_time()
        evaluate = build_evaluator(config)
        setup = time.process_time() - t0
        cells = [cell for _, cell in iter_cells(config)]
        total = len(cells)
        assert total == grid_size(config), "grid size mismatch"
        step = total // args.cells
        picked = [cells[i * step] for i in range(args.cells)]
        trials, draws = grid_size(config), config["null_draws"]
        cpu, wall = [], []
        for cell in picked:
            c, w = time_cell(evaluate, cell, trials, draws)
            cpu.append(round(c, 4))
            wall.append(round(w, 4))
    finally:
        shutil.rmtree(work)
    receipt = dict(
        schema="y4_time_ba1/v1", synthetic_panel=True, symbols=len(symbols), train_days=int(table.num_rows // len(symbols)),
        grid_cells=total, cells_timed=args.cells, single_thread=True, aws_calls=0,
        real_market_cells=0, setup_cpu_seconds=round(setup, 3), cell_cpu_seconds=cpu,
        cell_wall_seconds=wall, mean_cpu_seconds=round(float(np.mean(cpu)), 4),
        max_cpu_seconds=round(max(cpu), 4), median_cpu_seconds=round(float(np.median(cpu)), 4),
        note="Synthetic panel; cell cost scales with symbol count and days. Cross-check: K3 pilot 0.729 s/cell (real coin data, K3 kernel only).",
    )
    text = json.dumps(receipt, indent=2, sort_keys=True)
    if args.out:
        common.atomic(common.data(args.out), text.encode())
    print(text, flush=True)


if __name__ == "__main__":
    main()
