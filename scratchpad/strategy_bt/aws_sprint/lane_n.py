"""Shared v3 input checks, portfolio accounting and CLI for Lane N."""

import argparse
import csv
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from f_stage1 import data_path, digest, write_output
from newi35 import (CUTOFF, KEY, PANEL_BYTES, PANEL_ROWS, PANEL_SHA, SCENARIOS,
                    SPY, aligned_prices, read_regular, rebalance, summarize)


PREFIX = "cache/orderblock/train_split/2018-10-26/"
CBOE = PREFIX + "cboe_index_history_train.parquet"
TREASURY = PREFIX + "treasury_par_yield_curve_train.parquet"
INPUTS = {
    KEY: (PANEL_BYTES, PANEL_SHA, PANEL_ROWS),
    CBOE: (676317, "107b7ff639d362a622fc04f8d4f43453e0625ca26249884b69d19521ec60d0bb", 74764),
    TREASURY: (198819, "c965879c2c605124a97e1d8d881a54fa377655fc454a5fb46b3e12e333e5e21f", 7214),
}
MANIFEST_KEYS = 14482
DOCUMENTS = {
    "24": "43dcac4915c3114a90e4cfcc2b5eecff20ae230df4d54622889ed45fd8c17334",
    "42": "7753d1e5e9e18c908a6d8e425f7b037932044e2f80b0da71a66cbdf15c9c5759",
    "protocol": "443642e0f1e99e4ed8c4690f5dbf6656f45a2070fa7a6772d5a27567028383c6",
}


def verify_inputs(root, keys):
    manifest = read_regular(data_path(root / "MANIFEST.csv"), 4 * 1024 * 1024)
    reader = csv.DictReader(manifest.decode("utf-8").splitlines())
    if not {"key", "size_bytes", "sha256"}.issubset(reader.fieldnames or ()):
        raise ValueError("invalid MANIFEST.csv header")
    rows = {}
    for row in reader:
        key = row["key"]
        if not key or key in rows:
            raise ValueError("blank or duplicate manifest key")
        rows[key] = row
    if len(rows) != MANIFEST_KEYS:
        raise ValueError("expected v3 manifest with 14,482 unique keys")
    snapshots = {}
    for key in keys:
        size, checksum, _ = INPUTS[key]
        row = rows[f"raw/{key}"]
        if int(row["size_bytes"]) != size or row["sha256"] != checksum:
            raise ValueError(f"manifest does not match frozen object: {key}")
        snapshot = read_regular(data_path(root / key), size)
        if len(snapshot) != size or sha256(snapshot).hexdigest() != checksum:
            raise ValueError(f"object size or checksum mismatch: {key}")
        snapshots[key] = snapshot
    return snapshots, sha256(manifest).hexdigest()


def read_train(snapshot, key, columns):
    buffer = pa.BufferReader(snapshot)
    parquet = pq.ParquetFile(buffer)
    expected = INPUTS[key][2]
    if parquet.metadata.num_rows != expected or parquet.schema_arrow.field("date").type != pa.timestamp("ns"):
        raise ValueError(f"unexpected schema or physical rows: {key}")
    frame = pq.read_table(pa.BufferReader(snapshot), columns=["date", *columns],
                          filters=[("date", "<=", CUTOFF)], partitioning=None).to_pandas()
    dates = frame["date"]
    if (len(frame) != expected or dates.isna().any() or (dates > CUTOFF).any() or
            (dates != dates.dt.normalize()).any()):
        raise ValueError(f"invalid or post-cutoff dates: {key}")
    return frame


def available_cboe(frame, dates, indices):
    if frame.duplicated(["date", "index"]).any():
        raise ValueError("duplicate Cboe date/index")
    wide = frame.pivot(index="date", columns="index", values="close").loc[:, list(indices)]
    if ((wide.notna() & (~np.isfinite(wide) | (wide <= 0))).any().any()):
        raise ValueError("invalid Cboe closing level")
    aligned = wide.reindex(dates)
    return aligned.where(aligned.notna().all(axis=1), np.nan).ffill(limit=3).shift(1)


def available_spread(frame, dates):
    if frame["date"].duplicated().any():
        raise ValueError("duplicate Treasury date")
    yields = frame.set_index("date")[["2_yr", "10_yr"]]
    if (yields.notna() & ~np.isfinite(yields)).any().any():
        raise ValueError("non-finite Treasury yield")
    return (yields["10_yr"] - yields["2_yr"]).reindex(dates).ffill(limit=3).shift(1)


def signal_days(dates, start, warmup):
    first = dates.get_loc(pd.Timestamp(start)) + warmup
    return np.arange(first, len(dates) - 2, 5)


def simulate(opens, closes, days, targets, fee, lag):
    final = len(opens) - 1
    orders = {day + lag: target for day, target in zip(days, targets, strict=True) if day + lag < final}
    if not orders:
        raise ValueError("no trade within the TRAIN window")
    first = min(orders)
    nav = np.ones(len(opens))
    shares = None
    turnover = 0.0
    for i in range(first, final):
        if i in orders:
            target = orders[i]
            if shares is None:
                desired = target / (1 + fee)
                traded = float(desired.sum())
            else:
                desired, traded = rebalance(shares * opens[i], target, fee)
            shares = desired / opens[i]
            turnover += traded
        nav[i] = shares @ closes[i]
    nav[final] = (shares @ opens[final]) * (1 - fee)
    if not np.isfinite(nav).all() or (nav <= 0).any():
        raise ValueError("invalid strategy NAV")
    return nav, first, len(orders) - 1, (turnover + 1) / 2 * 252 / (len(opens) - first)


def scenario(opens, closes, dates, days, targets, fee, lag):
    nav, first, reallocations, turnover = simulate(opens, closes, days, targets, fee, lag)
    bench = np.ones(len(opens))
    units = 1 / ((1 + fee) * opens[first, SPY])
    bench[first:-1] = units * closes[first:-1, SPY]
    bench[-1] = units * opens[-1, SPY] * (1 - fee)
    start = days[0]
    result = summarize(nav[start:], dates[start:])
    benchmark = summarize(bench[start:], dates[start:])
    relative = {year: result["annual_return"][year] - benchmark["annual_return"][year]
                if year in result["annual_return"] else None for year in (2008, 2018)}
    result.update(spy=benchmark, bear_relative=relative, annualized_turnover=turnover,
                  reallocations=reallocations, first_fill=dates[first].date().isoformat(),
                  last_fill=dates[-1].date().isoformat())
    return result, nav[start:] if lag == 1 and fee == SCENARIOS["base"][0] else None


def assess(cells, winner, shape, bear_years):
    paths = cells[winner]["paths"]
    net = paths["base"]["net_return"]
    row, col = divmod(winner, shape[1])
    neighbors = [cell for i, cell in enumerate(cells) if i != winner and
                 max(abs(row - i // shape[1]), abs(col - i % shape[1])) <= 1]
    flatness = sum(cell["paths"]["base"]["net_return"] >= net / 2 for cell in neighbors) / len(neighbors)
    relative = paths["base"]["bear_relative"]
    checks = {
        "interior": 0 < row < shape[0] - 1 and 0 < col < shape[1] - 1,
        "positive": net > 0,
        "flatness": flatness >= 0.7,
        "cost": paths["cost_2x"]["net_return"] > 0,
        "delay": paths["delay_1bar"]["net_return"] > 0,
        "bear": all(relative[year] is not None and relative[year] >= 0 for year in bear_years),
    }
    return {"id": cells[winner]["id"], "flatness": flatness, "checks": checks,
            "diagnostic_pass": all(checks.values())}


def evaluate(opens, closes, axes, days, weights, bear_years):
    cells, navs = [], []
    dates = opens.index
    op, cl = opens.to_numpy(), closes.to_numpy()
    for index, (lookback, threshold) in enumerate(product(*axes), 1):
        targets = weights(lookback, threshold)
        if (targets.shape != (len(days), op.shape[1]) or not np.isfinite(targets).all() or
                (targets < 0).any() or not np.allclose(targets.sum(axis=1), 1, rtol=0, atol=1e-12)):
            raise ValueError("invalid allocation targets")
        paths = {}
        for name, (fee, lag) in SCENARIOS.items():
            result, nav = scenario(op, cl, dates, days, targets, fee, lag)
            paths[name] = result
            if name == "base":
                navs.append(nav)
        cells.append({"id": f"{index:02}", "lookback": lookback, "vix_threshold": threshold, "paths": paths})
    winner = min(range(len(cells)), key=lambda i: (-cells[i]["paths"]["base"]["net_return"], i))
    dated_nav = dict(zip(dates[days[0]:].strftime("%Y-%m-%d"), navs[winner].tolist(), strict=True))
    return cells, assess(cells, winner, tuple(map(len, axes)), bear_years), dated_nav


def check_documents(family):
    base = Path(__file__)
    frozen = digest(base.with_name(f"PREREG_US_NEWI{family}_20261205.md"))
    protocol = digest(base.with_name("LANE_N_PROTOCOL_20261205.md"))
    if frozen != DOCUMENTS[family] or protocol != DOCUMENTS["protocol"]:
        raise ValueError("frozen contract SHA-256 mismatch")
    return frozen, protocol


def main(family, extra_keys, run):
    parser = argparse.ArgumentParser(description=f"NEWI-{family} frozen TRAIN diagnostic")
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        root, out = data_path(args.data_root), data_path(args.out)
        if (not root.is_dir() or out.suffix != ".json" or out.exists() or
                not out.parent.is_dir() or out.is_relative_to(root)):
            raise ValueError("require existing raw root and a new JSON path outside raw")
        frozen, protocol = check_documents(family)
        keys = (KEY, *extra_keys)
        snapshots, manifest = verify_inputs(root, keys)
        opens, closes = aligned_prices(read_train(snapshots[KEY], KEY, ["ticker", "open", "close", "adj_close"]))
        cells, winner, dated_nav = run(opens, closes, snapshots)
        report = {
            "family": f"NEWI-{family}", "scope": "TRAIN_ONLY_NOT_G", "manifest_sha256": manifest,
            "prereg_sha256": frozen, "protocol_sha256": protocol, "train_cutoff": CUTOFF.date().isoformat(),
            "partial_final_year": True, "winner_base_daily_nav": dated_nav, "winner": winner, "cells": cells,
            "input_manifest": {f"raw/{key}": {"bytes": INPUTS[key][0], "sha256": INPUTS[key][1]} for key in keys},
            "code_sha256": {name: digest(Path(__file__).with_name(name))
                            for name in (f"newi{family}.py", "lane_n.py", "newi35.py", "f_stage1.py")},
        }
        write_output(out, json.dumps(report, indent=2, allow_nan=False) + "\n")
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        parser.exit(2, f"NEWI-{family}: {exc}\n")
