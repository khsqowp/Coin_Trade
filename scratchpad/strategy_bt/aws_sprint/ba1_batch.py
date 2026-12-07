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


def matrix(config):
    """Expand a Cartesian grid; both panel modes are required for each setting."""
    if set(config["universe_modes"]) != set(MODES):
        raise ValueError("both universe modes are required")
    market, end = config["market"], config["train_end"]
    if date.fromisoformat(end).isoformat() != end or end > CUTOFFS[market]:
        raise ValueError("TRAIN cutoff exceeded")
    gap = config["survivorship_gap"]
    if not (0 < gap < math.inf):
        raise ValueError("survivorship_gap must be positive and finite")
    draws = config.get("null_draws", NULL_DRAWS)
    if type(draws) is not int or draws < NULL_DRAWS:
        raise ValueError("null_draws must be an integer at least 1000")
    prior = config.get("prior_trials", 0)
    if type(prior) is not int or prior < 0:
        raise ValueError("prior_trials must be a nonnegative integer")
    scenarios = [(s["cost"], s["delay"]) for s in config["scenarios"]]
    if (1, 0) not in scenarios or not set(scenarios) <= set(product((1, 2), (0, 1))):
        raise ValueError("scenarios require base and allow cost 1/2, extra delay 0/1")
    cells = {}
    for family, axes in config["families"].items():
        names = sorted(axes)
        if any(not isinstance(axes[n], list) or not axes[n] for n in names):
            raise ValueError("all parameter axes must be nonempty lists")
        for params, (cost, delay) in product(product(*(axes[n] for n in names)), scenarios):
            setting = dict(market=market, train_end=end, family=family,
                           params=dict(zip(names, params)), cost=cost, delay=delay)
            for mode in MODES:
                cell = dict(setting, mode=mode)
                cid = digest(cell)
                if cid in cells:
                    raise ValueError("duplicate grid cell")
                cells[cid] = dict(cell, id=cid, pair_id=digest(setting))
    if not cells:
        raise ValueError("empty grid")
    return dict(sorted(cells.items()))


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


def read_row(path, cid, batch, draws):
    row = json.loads(require_within_trading_data(path).read_text())
    if row["id"] != cid or row["batch"] != batch or row["status"] not in ("ok", "failed"):
        raise ValueError(f"wrong checkpoint identity: {path.name}")
    if row["status"] == "ok":
        validate_metrics(row["metrics"], draws)
    return row


def validate_metrics(metrics, draws):
    if len(metrics["null"]) != draws:
        raise ValueError("incorrect number of circular-shift scores")
    values = [metrics["net"], metrics["excess"], *metrics["returns"], *metrics["null"],
              *metrics["time"], *metrics["symbols"], *metrics["concentration"]]
    if not all(math.isfinite(v) for v in values):
        raise ValueError("nonfinite cell evidence")
    if len(metrics["time"]) < 2 or len(metrics["symbols"]) != 2 or not metrics["concentration"]:
        raise ValueError("missing time, symbol or concentration evidence")


def run_shard(config, evaluate, output, index, count, batch, retry_failed=False):
    if not 0 <= index < count:
        raise ValueError("shards use zero-based index i/N")
    cells = matrix(config)
    folder = require_within_trading_data(output / f"ba1_shard_{index:05d}_of_{count:05d}")
    folder.mkdir(parents=True, exist_ok=True)
    lock = require_within_trading_data(folder / "ba1_shard.lock")
    with lock.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        for cid, cell in cells.items():
            if int(cid, 16) % count != index:
                continue
            path = require_within_trading_data(folder / f"ba1_{cid}.jsonl")
            if path.exists():
                previous = read_row(path, cid, batch, config.get("null_draws", NULL_DRAWS))
                if previous["status"] == "ok" or not retry_failed:
                    continue
            row = dict(id=cid, batch=batch)
            try:
                metrics = evaluate(cell)
                validate_metrics(metrics, config.get("null_draws", NULL_DRAWS))
                row.update(status="ok", metrics=metrics)
            except (ValueError, ArithmeticError) as error:
                row.update(status="failed", error=str(error))
            write_atomic(path, row)


def holm(pvalues, denominator=None):
    adjusted = {}
    high = 0.0
    for rank, (cid, p) in enumerate(sorted(pvalues.items(), key=lambda pair: (pair[1], pair[0]))):
        high = max(high, min(1.0, ((denominator or len(pvalues)) - rank) * p))
        adjusted[cid] = high
    return adjusted


def summarize_rows(config, cells, results):
    import numpy as np
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "harness"))
    from h5_coin_core import deflated_sharpe_ratio
    n = len(cells) + config.get("prior_trials", 0)
    scored = {cid: row["metrics"] for cid, row in results.items() if row["status"] == "ok"}
    # Unscored and historical attempts have p=1 and consume a denominator slot.
    ps = {cid: ((1 + sum(v >= scored[cid]["excess"] for v in scored[cid]["null"]))
                / (len(scored[cid]["null"]) + 1) if cid in scored else 1.0) for cid in cells}
    adjusted = holm(ps, n)
    return {cid: (min(1.0, ps[cid] * n), adjusted[cid], ps[cid],
                  deflated_sharpe_ratio(np.asarray(m["returns"]), n))
            for cid, m in scored.items()}


def gates_for(m):
    if m is None:
        return dict.fromkeys(("benchmark", "time", "symbols", "concentration"), False)
    return {"benchmark": m["excess"] > 0, "time": min(m["time"]) > 0,
            "symbols": m.get("symbol_split_valid", True) and min(m["symbols"]) > 0,
            "concentration": max(m["concentration"]) <= 0.70}


def aggregate(config, output, count, batch):
    if count < 1:
        raise ValueError("shard count must be positive")
    cells = matrix(config)
    results = {}
    for cid in cells:
        index = int(cid, 16) % count
        folder = output / f"ba1_shard_{index:05d}_of_{count:05d}"
        path = require_within_trading_data(folder / f"ba1_{cid}.jsonl")
        if path.exists():
            results[cid] = read_row(path, cid, batch, config.get("null_draws", NULL_DRAWS))
    corrections = summarize_rows(config, cells, results)
    grouped = {}
    stress = {}
    for cid, cell in cells.items():
        grouped.setdefault(cell["pair_id"], {})[cell["mode"]] = cid
        key = digest({k: cell[k] for k in ("family", "params", "mode")})
        stress.setdefault(key, {})[cell["cost"], cell["delay"]] = cid
    pairs = []
    by_cell = {}
    for pair_id, ids in sorted(grouped.items()):
        metrics = [results.get(ids[mode], {}).get("metrics") for mode in MODES]
        gap = abs(metrics[0]["net"] - metrics[1]["net"]) if all(metrics) else None
        pair = dict(pair_id=pair_id, ids=ids, net={mode: m["net"] if m else None
                    for mode, m in zip(MODES, metrics)}, gap=gap, status="UNPAIRED" if gap is None else
                    "SURVIVORSHIP_FLAG" if gap >= config["survivorship_gap"] else "PAIRED")
        pairs.append(pair)
        by_cell.update(dict.fromkeys(ids.values(), pair["status"]))

    rows = []
    for cid, cell in cells.items():
        row = results.get(cid, {"status": "missing"})
        m = row.get("metrics")
        gates = gates_for(m)
        b, h, p, dsr = corrections.get(cid, (1.0, 1.0, 1.0, {}))
        key = digest({k: cell[k] for k in ("family", "params", "mode")})
        for gate, scenario in (("cost_2x", (2, 0)), ("delay_1bar", (1, 1))):
            other = results.get(stress[key].get(scenario), {}).get("metrics")
            gates[gate] = other is not None and all(gates_for(other).values())
        gates.update(circular=p <= .05, bonferroni=b <= .05, holm=h <= .05,
                     dsr=(dsr.get("dsr") or 0) >= .95, paired=by_cell[cid] == "PAIRED")
        rows.append(dict(cell, status=row["status"], pair_status=by_cell[cid],
                         label=TRAIN_ONLY, gates=gates, bonferroni=b, holm=h, circular_p=p,
                         dsr=dsr, net=m["net"] if m else None, evidence={
                             k: v for k, v in m.items() if k not in ("returns", "null")
                         } if m else None, error=row.get("error")))
    return dict(batch=batch, cells_counted_in_denominator=len(cells),
                correction_denominator=len(cells) + config.get("prior_trials", 0),
                status_counts=dict(Counter(row["status"] for row in rows)),
                cells=rows, pairs=pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("grid", "run", "merge"))
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--shard", default="0/1")
    parser.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args()
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    output = require_within_trading_data(args.output)
    if not output.name.startswith("ba1_"):
        parser.error("output directory name must start with ba1_")
    config = read_config(args.config)
    cells = matrix(config)
    index, count = map(int, args.shard.split("/"))
    if not 0 <= index < count:
        parser.error("shard must satisfy 0 <= i < N")
    from ba1_panel import batch_identity, build_evaluator
    batch = batch_identity(config)
    if args.command == "run":
        run_shard(config, build_evaluator(config), output, index, count, batch, args.retry_failed)
        return
    output.mkdir(parents=True, exist_ok=True)
    payload = dict(batch=batch, cells=list(cells.values())) if args.command == "grid" else (
        aggregate(config, output, count, batch))
    with require_within_trading_data(output / "ba1_report.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        write_atomic(output / f"ba1_{args.command}.json", payload)


if __name__ == "__main__":
    main()
