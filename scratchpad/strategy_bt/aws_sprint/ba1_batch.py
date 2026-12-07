"""Deterministic TRAIN grid, checkpointed shards and batch-level gates."""
import argparse
from collections import Counter
from datetime import date
import fcntl
from hashlib import sha256
from itertools import product
import json
import math
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from research_paths import require_trading_data_dir, require_within_trading_data

MODES = ("survivor_only", "with_delisted")
CUTOFFS = {"crypto": "2023-11-06", "us": "2018-10-26", "kr": "2018-10-26"}
NULL_DRAWS = 1000
TRAIN_ONLY = "TRAIN_ONLY_NOT_G"


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def grid_spec(config):
    """Validate all axes before evaluation or checkpoint I/O."""
    market, end = config["market"], config["train_end"]
    modes = tuple(mode for mode in MODES if mode in config["universe_modes"])
    allowed = (MODES, (MODES[0],)) if market == "us" else (MODES,)
    if modes not in allowed or len(modes) != len(config["universe_modes"]):
        raise ValueError("unsupported universe modes")
    for key in ("min_qvol_usd", "delist_haircut"):
        value = config.get(key, 0)
        if (type(value) not in (int, float) or not math.isfinite(value) or value < 0
                or (key == "delist_haircut" and value > 1)):
            raise ValueError(f"invalid {key}")
    if date.fromisoformat(end).isoformat() != end or end > CUTOFFS[market]:
        raise ValueError("TRAIN cutoff exceeded")
    gap = config["survivorship_gap"]
    if type(gap) not in (int, float) or not (0 < gap < math.inf):
        raise ValueError("survivorship_gap must be positive and finite")
    draws = config.get("null_draws", NULL_DRAWS)
    if type(draws) is not int or draws < NULL_DRAWS:
        raise ValueError("null_draws must be an integer at least 1000")
    prior = config.get("prior_trials", 0)
    if type(prior) is not int or prior < 0:
        raise ValueError("prior_trials must be a nonnegative integer")
    scenarios = [(s["cost"], s["delay"]) for s in config["scenarios"]]
    if (any(type(value) is not int for pair in scenarios for value in pair)
            or (1, 0) not in scenarios or not set(scenarios) <= set(product((1, 2), (0, 1)))):
        raise ValueError("scenarios require base and allow cost 1/2, extra delay 0/1")
    if not config["families"] or len(set(scenarios)) != len(scenarios):
        raise ValueError("empty families or duplicate scenarios")
    families = []
    for family, axes in sorted(config["families"].items()):
        names = sorted(axes)
        for name in names:
            values = axes[name]
            if not isinstance(values, list) or not values:
                raise ValueError("all parameter axes must be nonempty lists")
            if len({encode(value) for value in values}) != len(values):
                raise ValueError("duplicate axis value")
        values = tuple(axes[name] for name in names)
        families.append((family, names, values, math.prod(map(len, values))))
    return market, end, modes, sorted(scenarios), families


def iter_cells(config, start=0, stop=None, spec=None):
    market, end, modes, scenarios, families = grid_spec(config) if spec is None else spec
    base = 0
    for family, names, axes, size in families:
        lo = max(0, start-base)
        hi = size if stop is None else min(size, stop-base)
        base += size
        for ordinal in range(lo, hi):
            params = []
            remainder = ordinal
            for axis in reversed(axes):
                remainder, index = divmod(remainder, len(axis))
                params.append(axis[index])
            params = dict(zip(names, reversed(params)))
            for cost, delay in scenarios:
                setting = dict(market=market, train_end=end, family=family,
                               params=params, cost=cost, delay=delay)
                pair = dict(interface_version="ba_interface/v1",
                            market={"crypto": "coin", "us": "us_etf", "kr": "kr"}[market],
                            plugin=family, params=setting["params"], cost_mult=float(cost),
                            lag=1+delay, min_qvol_usd=float(config.get("min_qvol_usd", 0)),
                            delist_haircut=float(config.get("delist_haircut", 0)))
                for mode in modes:
                    payload = dict(pair, universe_mode=mode)
                    cid = digest(payload)[:16]
                    yield cid, dict(setting, mode=mode, id=cid, pair_id=digest(pair)[:16],
                                    contract=dict(payload, cell_id=cid, pair_key=digest(pair)[:16]))


def matrix(config):
    """Materialize a small grid for callers that explicitly request a mapping."""
    return dict(iter_cells(config))


def chunks(config, index=0, count=1):
    spec = grid_spec(config)
    size = config.get("checkpoint_groups", 8192)
    if type(size) is not int or not 1 <= size <= 8192:
        raise ValueError("checkpoint_groups must be in [1, 8192]")
    groups = sum(f[-1] for f in spec[-1])
    for number in range(index, (groups + size - 1)//size, count):
        yield number, list(iter_cells(config, number*size, (number+1)*size, spec))


def read_config(path):
    path = require_within_trading_data(path)
    if path.suffix in {".yaml", ".yml"}:
        import yaml
        return yaml.safe_load(path.read_text())
    if path.suffix != ".json":
        raise ValueError("configuration must be YAML or JSON")
    return json.loads(path.read_text())


def write_atomic(path, value):
    path = require_within_trading_data(path)
    pending = require_within_trading_data(path.with_suffix(path.suffix + ".pending"))
    with pending.open("w") as stream:
        stream.write(encode(value) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    pending.replace(path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def validate_metrics(metrics, draws):
    if len(metrics["null"]) != draws:
        raise ValueError("incorrect number of circular-shift scores")
    values = [metrics["net"], metrics["excess"], *metrics["returns"], *metrics["null"],
              *metrics["time"], *metrics["symbols"], *metrics["concentration"]]
    if not all(math.isfinite(v) for v in values):
        raise ValueError("nonfinite cell evidence")
    if len(metrics["time"]) < 2 or len(metrics["symbols"]) != 2 or not metrics["concentration"]:
        raise ValueError("missing time, symbol or concentration evidence")
    if "null_min_p" in metrics:
        mp = metrics["null_min_p"]
        if type(mp) not in (int, float) or not (math.isfinite(mp) and 0 < mp <= 1):
            raise ValueError("invalid null_min_p")


def checkpoint(output, number):
    return require_within_trading_data(output / f"ba1_part_{number:08d}.parquet")


def read_chunk(path, expected, batch):
    import pyarrow.parquet as pq

    if not path.exists():
        return [{"id": cid, "status": "missing"} for cid, _ in expected]
    table = pq.read_table(path)
    if (table.schema.metadata or {}).get(b"ba1_batch") != batch.encode():
        raise ValueError(f"checkpoint batch mismatch: {path.name}")
    rows = table.to_pylist()
    if [row["id"] for row in rows] != [cid for cid, _ in expected]:
        raise ValueError(f"checkpoint cell mismatch: {path.name}")
    for row in rows:
        row["metrics"] = json.loads(row.pop("evidence"))
        if row["status"] not in ("ok", "failed") or bool(row["metrics"]) != (row["status"] == "ok"):
            raise ValueError(f"invalid checkpoint status: {path.name}")
    return rows


def write_chunk(path, rows, batch):
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = pa.Table.from_pylist([
        dict(id=row["id"], status=row["status"], error=row.get("error"),
             evidence=encode(row.get("metrics"))) for row in rows
    ], schema=pa.schema([("id", pa.string()), ("status", pa.string()),
                        ("error", pa.string()), ("evidence", pa.string())],
                       metadata={b"ba1_batch": batch.encode()}))
    pending = require_within_trading_data(path.with_suffix(".pending"))
    with pending.open("wb") as handle:
        pq.write_table(table, handle, compression="zstd")
        handle.flush()
        os.fsync(handle.fileno())
    pending.replace(path)


def run_shard(config, evaluate, output, index, count, batch, retry_failed=False):
    import numpy as np
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "harness"))
    from h5_coin_core import deflated_sharpe_ratio

    if not 0 <= index < count:
        raise ValueError("shards use zero-based index i/N")
    output = require_within_trading_data(output)
    output.mkdir(parents=True, exist_ok=True)
    draws = config.get("null_draws", NULL_DRAWS)
    trials = grid_size(config) + config.get("prior_trials", 0)
    for number, expected in chunks(config, index, count):
        if shutil.disk_usage(output).free < 40*1024**3:
            raise RuntimeError("less than 40 GiB free")
        path = checkpoint(output, number)
        # A fixed lock pool also serializes overlapping work after repartitioning.
        lock = require_within_trading_data(output / f"ba1_lock_{number % 64:02d}")
        with lock.open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            rows = read_chunk(path, expected, batch)
            changed = False
            for i, ((cid, cell), row) in enumerate(zip(expected, rows, strict=True)):
                if row["status"] == "ok" or (row["status"] == "failed" and not retry_failed):
                    continue
                changed = True
                try:
                    metrics = evaluate(cell)
                    validate_metrics(metrics, draws)
                    exceed = sum(v >= metrics["excess"] for v in metrics.pop("null"))
                    metrics["null_net_exceed"] = exceed
                    metrics["null_exceed"] = max(exceed, metrics.get("null_sharpe_exceed", 0))
                    stats = deflated_sharpe_ratio(np.asarray(metrics.pop("returns")), trials)
                    if config["market"] == "us":
                        for key in ("sr_ann", "sr0_ann"):
                            if stats[key] is not None:
                                stats[key] *= math.sqrt(252 / 365)
                    metrics["dsr"] = stats
                    encode(metrics)
                    rows[i] = dict(id=cid, status="ok", metrics=metrics)
                except (ValueError, KeyError, TypeError, ArithmeticError) as error:
                    rows[i] = dict(id=cid, status="failed", error=str(error))
            if changed:
                write_chunk(path, rows, batch)


def grid_size(config):
    _, _, modes, scenarios, families = grid_spec(config)
    return len(modes) * len(scenarios) * sum(f[-1] for f in families)


def holm(pvalues, denominator=None):
    adjusted = {}
    high = 0.0
    for rank, (cid, p) in enumerate(sorted(pvalues.items(), key=lambda pair: (pair[1], pair[0]))):
        high = max(high, min(1.0, ((denominator or len(pvalues)) - rank) * p))
        adjusted[cid] = high
    return adjusted


def gates_for(m, market=None):
    if m is None:
        return dict.fromkeys(("benchmark", "time", "symbols", "concentration"), False)
    benchmark = m["excess"] > 0
    if market == "us":
        ref = m.get("benchmark_60_40")
        benchmark = benchmark and ref is not None and m["net"] > ref
    return {"benchmark": benchmark, "time": min(m["time"]) > 0,
            "symbols": m.get("symbol_split_valid", True) and min(m["symbols"]) > 0,
            "concentration": max(m["concentration"]) <= 0.70}


def circular_p(metrics, draws):
    if metrics.get("null_resolution_warning", False):
        return 1.0
    return max((1 + metrics["null_exceed"]) / (draws + 1), metrics.get("null_min_p", 0.))


def aggregate(config, output, count, batch):
    if count < 1:
        raise ValueError("shard count must be positive")
    output = require_within_trading_data(output)
    if next(output.glob("ba1_shard_*_of_*"), None) is not None:
        raise ValueError("legacy checkpoints require a separate output directory")
    total = grid_size(config)
    trials = total + config.get("prior_trials", 0)
    draws = config.get("null_draws", NULL_DRAWS)
    histogram = Counter()
    status = Counter()
    for number, expected in chunks(config):
        rows = read_chunk(checkpoint(output, number), expected, batch)
        for (_, cell), row in zip(expected, rows, strict=True):
            status[row["status"]] += 1
            if row["status"] == "ok" and cell["mode"] == "with_delisted":
                histogram[circular_p(row["metrics"], draws)] += 1
    adjusted = {}
    rank = 0
    high = 0.
    for p, frequency in sorted(histogram.items()):
        high = max(high, min(1., (trials - rank) * p))
        adjusted[p] = high
        rank += frequency
    summary = dict(batch=batch, cells_counted_in_denominator=total, correction_denominator=trials,
                   status_counts=dict(status), cells=[], pairs=[], gate_pass_counts={})
    gates_pass = Counter()
    group_size = len(config["universe_modes"]) * len(config["scenarios"])
    for number, expected in chunks(config):
        rows = read_chunk(checkpoint(output, number), expected, batch)
        for first in range(0, len(rows), group_size):
            stop = first + group_size
            group = [(cell, row) for (_, cell), row in zip(expected[first:stop], rows[first:stop], strict=True)]
            lookup = {(cell["cost"], cell["delay"], cell["mode"]): row.get("metrics")
                      for cell, row in group}
            for cell, row in group:
                m = row.get("metrics")
                mode, cost, lag = cell["mode"], cell["cost"], cell["delay"]
                surv, full = (lookup.get((cost, lag, key)) for key in MODES)
                gap = abs(surv["net"] - full["net"]) if surv and full else None
                pair_status = "UNPAIRED" if gap is None else "PAIRED"
                if gap is not None and (gap >= config["survivorship_gap"] or
                        abs(surv.get("sharpe", 0.) - full.get("sharpe", 0.)) >= .15 or
                        abs(surv.get("mdd", 0.) - full.get("mdd", 0.)) >= .05 or
                        (full.get("forced_delist_exits", 0) > 0 and surv["net"] - full["net"] > .02)):
                    pair_status = "SURVIVORSHIP_FLAG"
                gates = gates_for(m, config["market"])
                annual = m.get("annual_relative", {}) if m else {}
                gates["bear"] = all(annual.get(year, -1) >= 0 for year in ("2018", "2022"))
                excluded = m.get("without_event_year", {}) if m else {}
                gates["event_year_exclusion"] = bool(excluded) and min(excluded.values()) > 0
                reference = m.get("benchmark_60_40") if m else None
                if config["market"] == "us":
                    gates["static_60_40"] = reference is not None and m["net"] > reference
                for name, scenario in (("cost_2x", (2, 0)), ("delay_1bar", (1, 1))):
                    other = lookup.get((*scenario, mode))
                    stress = gates_for(other, config["market"])
                    if other is not None and config["market"] == "us" and not other.get("symbol_split_valid", True):
                        # Independent symbol evidence remains a separate required gate.
                        del stress["symbols"]
                    gates[name] = all(stress.values())
                p = circular_p(m, draws) if m else 1.
                eligible = row["status"] == "ok" and mode == "with_delisted"
                b = min(1., p * trials) if eligible else 1.
                h = adjusted.get(p, 1.) if eligible else 1.
                dsr = m["dsr"] if m else {}
                gates.update(circular=p <= .05, bonferroni=b <= .05, holm=h <= .05,
                             dsr=(dsr.get("dsr") or 0) >= .95, paired=pair_status == "PAIRED")
                gates_pass.update(key for key, passed in gates.items() if passed)
                if len(summary["cells"]) < 128:
                    summary["cells"].append(dict(cell["contract"], status=row["status"].upper(),
                        pair_status=pair_status, label=TRAIN_ONLY, scope_label=TRAIN_ONLY, g_eligible=False,
                        SURVIVORSHIP_FLAG=pair_status == "SURVIVORSHIP_FLAG" if gap is not None else None,
                        counts_in_denominator=True, survivorship_warning=(
                            "SURVIVOR_ONLY_EXPLORATORY_ONLY" if mode == MODES[0] else None),
                        gates=gates, bonferroni=b, holm=h,
                        circular_p=p, evidence=m, error=row.get("error")))
                if mode == MODES[0] and len(summary["pairs"]) < 128:
                    summary["pairs"].append(dict(pair_id=cell["pair_id"], gap=gap, status=pair_status))
    summary["gate_pass_counts"] = dict(gates_pass)
    summary["preview_limit"] = 128
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("grid", "run", "merge"))
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--shard", default="0/1")
    parser.add_argument("--retry-failed", action="store_true")
    # z3-cli-start
    parser.add_argument("--engine", choices=("legacy", "kernel"), default="legacy")
    # z3-cli-end
    args = parser.parse_args()
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    output = require_within_trading_data(args.output)
    if not output.name.startswith("ba1_"):
        parser.error("output directory name must start with ba1_")
    config = read_config(args.config)
    total = grid_size(config)
    index, count = map(int, args.shard.split("/"))
    if not 0 <= index < count:
        parser.error("shard must satisfy 0 <= i < N")
    from ba1_panel import batch_identity, build_evaluator
    # z3-cli-start
    from z3_cli import ba1_identity, run_ba1
    if args.engine == "kernel":
        return run_ba1(parser, args, config, output, index, count)
    # z3-cli-end
    batch = ba1_identity(batch_identity)(config)  # z3-cli-original:     batch = batch_identity(config)
    if args.command == "run":
        evaluate = build_evaluator(config)
        output.mkdir(parents=True, exist_ok=True)
        with require_within_trading_data(output / "ba1_report.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            run_shard(config, evaluate, output, index, count, batch, args.retry_failed)
        return
    output.mkdir(parents=True, exist_ok=True)
    with require_within_trading_data(output / "ba1_report.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        payload = (dict(batch=batch, cells_planned=total) if args.command == "grid"
                   else aggregate(config, output, count, batch))
        if payload.get("status_counts", {}).get("missing"):
            parser.error("checkpoint set is incomplete; merge report was not published")
        write_atomic(output / f"ba1_{args.command}.json", payload)


if __name__ == "__main__":
    main()
