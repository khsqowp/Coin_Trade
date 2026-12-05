"""Frozen NEWI-35 ETF allocation diagnostic for the physically split TRAIN panel."""

import argparse
import csv
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import stat

import exchange_calendars as xcals
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from f_stage1 import data_path, digest, write_output


KEY = "cache/orderblock/train_split/2018-10-26/us_design_etf.parquet"
PANEL_BYTES = 1_191_630
PANEL_SHA = "3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2"
PANEL_ROWS = 51_226
MANIFEST_KEYS = 14_480
FROZEN = "PREREG_US_NEWI35_R2_20261205.md"
FROZEN_SHA = "e9ac0efbd17257133c7647ebafd3aa1286622e94247834a364988075594bc8a8"
SYMBOLS = ("DIA", "EEM", "EFA", "GLD", "IEF", "IWM", "LQD", "MDY", "QQQ", "SPY", "TLT")
SPY = SYMBOLS.index("SPY")
START = pd.Timestamp("2004-11-18")
CUTOFF = pd.Timestamp("2018-10-26")
GRID = list(product((0.05, 0.10, 0.15), (10, 13, 17, 20)))
SCENARIOS = {"base": (0.001, 1), "cost_2x": (0.002, 1), "delay_1bar": (0.001, 2)}


def read_regular(path, limit):
    with open(path, "rb", opener=lambda name, flags: os.open(
        name, flags | os.O_NOFOLLOW | os.O_NONBLOCK,
    )) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError(f"unexpected file type or size: {path.name}")
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise ValueError(f"file exceeded size limit: {path.name}")
    return content


def verify_panel(root):
    manifest = data_path(root / "MANIFEST.csv")
    content = read_regular(manifest, 4 * 1024 * 1024)
    with_rows = csv.DictReader(content.decode("utf-8").splitlines())
    if not {"key", "size_bytes", "sha256"}.issubset(with_rows.fieldnames or ()):
        raise ValueError("invalid MANIFEST.csv header")
    keys = set()
    panel = None
    for row in with_rows:
        key = row["key"]
        if not key or key in keys:
            raise ValueError("blank or duplicate manifest key")
        keys.add(key)
        if key == f"raw/{KEY}":
            panel = int(row["size_bytes"]), row["sha256"]
    if len(keys) != MANIFEST_KEYS or panel != (PANEL_BYTES, PANEL_SHA):
        raise ValueError("MANIFEST.csv must contain the v2 key count and pinned ETF object")
    path = data_path(root / KEY)
    snapshot = read_regular(path, PANEL_BYTES)
    if len(snapshot) != PANEL_BYTES or sha256(snapshot).hexdigest() != PANEL_SHA:
        raise ValueError("ETF object fails pinned size or SHA-256")
    return snapshot, sha256(content).hexdigest()


def read_panel(snapshot):
    source = pq.ParquetFile(pa.BufferReader(snapshot))
    if (source.metadata.num_rows != PANEL_ROWS or
            source.schema_arrow.field("date").type != pa.timestamp("ns")):
        raise ValueError("unexpected ETF panel row count or timestamp type")
    names = ["date", "ticker", "open", "close", "adj_close"]
    frame = pq.read_table(pa.BufferReader(snapshot), columns=names, filters=[("date", "<=", CUTOFF)],
                          partitioning=None).to_pandas()
    dates = frame["date"]
    if (len(frame) != PANEL_ROWS or dates.isna().any() or
            (dates > CUTOFF).any() or (dates != dates.dt.normalize()).any()):
        raise ValueError("ETF panel contains null, non-session or post-cutoff dates")
    return frame


def aligned_prices(frame):
    prices = frame[["open", "close", "adj_close"]].to_numpy(dtype=float)
    if (set(frame["ticker"]) != set(SYMBOLS) or frame.duplicated(["date", "ticker"]).any()
            or not np.isfinite(prices).all() or (prices <= 0).any()):
        raise ValueError("unexpected ticker, duplicate row or invalid ETF price")
    if xcals.__version__ != "4.13.4":
        raise ValueError("expected exchange_calendars 4.13.4")
    calendar = xcals.get_calendar("XNYS", start=START, end=CUTOFF)
    sessions = calendar.sessions_in_range(START, CUTOFF)
    active = frame[frame.date >= START]
    prices_by_date = active.pivot(index="date", columns="ticker", values=["open", "close", "adj_close"])
    if not prices_by_date.index.equals(sessions) or prices_by_date.isna().any().any():
        raise ValueError("incomplete or unexpected XNYS sessions in common ETF panel")
    closes = prices_by_date["adj_close"].loc[:, SYMBOLS]
    opens = prices_by_date["open"].loc[:, SYMBOLS] * (closes / prices_by_date["close"].loc[:, SYMBOLS])
    if not np.isfinite(opens.to_numpy()).all() or (opens.to_numpy() <= 0).any():
        raise ValueError("non-finite or non-positive adjusted open")
    return opens, closes


def target_weights(closes):
    momentum = closes.pct_change(126, fill_method=None).to_numpy()
    vol = closes.pct_change(fill_method=None).rolling(63).std().to_numpy()
    targets = np.full(momentum.shape, np.nan)
    for i in range(126, len(closes) - 1):
        if not np.isfinite(momentum[i]).all():
            raise ValueError("non-finite momentum")
        leaders = np.argsort(-momentum[i], kind="stable")[:4]
        leaders = leaders[momentum[i, leaders] > 0]
        targets[i] = 0
        targets[i, SPY] = 0.6 if leaders.size else 1.0
        if leaders.size:
            if not np.isfinite(vol[i, leaders]).all() or (vol[i, leaders] <= 0).any():
                raise ValueError("non-positive or non-finite candidate volatility")
            inverse = vol[i, leaders].min() / vol[i, leaders]
            targets[i, leaders] += 0.4 * inverse / inverse.sum()
    return targets


def rebalance(current, target, fee):
    nav = current.sum()
    if not np.isfinite(nav) or nav <= 0:
        raise ValueError("invalid pre-trade NAV")
    weights = current / nav
    remaining = 1.0
    for _ in range(32):
        updated = 1 - fee * np.abs(remaining * target - weights).sum()
        if abs(updated - remaining) <= 1e-13:
            desired = target * (updated * nav)
            return desired, float(np.abs(desired - current).sum() / nav)
        remaining = updated
    raise ValueError("transaction cost iteration did not converge")


def simulate(opens, closes, targets, band, interval, fee, lag):
    final = len(opens) - 1
    nav = np.ones(len(opens))
    fills = []
    pending = None
    shares = None
    for i in range(126, final):
        if pending is not None and pending[0] == i:
            if shares is None:
                desired = pending[1] / (1 + fee)
                traded = float(desired.sum())
            else:
                desired, traded = rebalance(shares * opens[i], pending[1], fee)
            shares = desired / opens[i]
            fills.append((i, traded))
            pending = None
        if shares is not None:
            market = shares * closes[i]
            nav[i] = market.sum()
            if not np.isfinite(nav[i]) or nav[i] <= 0:
                raise ValueError("invalid closing NAV")
        scheduled = i + lag
        if pending is not None or scheduled >= final:
            continue
        if shares is None or (scheduled - fills[-1][0] >= interval and
                              np.abs(targets[i] - market / nav[i]).max() >= band):
            pending = (scheduled, targets[i])
    if shares is None:
        raise ValueError("insufficient sessions for entry and liquidation")
    gross = (shares * opens[final]).sum()
    nav[final] = gross - fee * gross
    if not np.isfinite(nav[final]) or nav[final] <= 0:
        raise ValueError("invalid liquidation NAV")
    fills.append((final, 1.0))
    return nav, fills


def summarize(nav, dates):
    peaks = np.maximum.accumulate(nav)
    annual_nav = pd.Series(nav, index=dates).groupby(dates.year).last()
    previous = annual_nav.shift(fill_value=1.0)
    gains = (annual_nav - previous).clip(lower=0)
    return {
        "net_return": float(nav[-1] - 1),
        "max_drawdown": float((1 - nav / peaks).max()),
        "annual_return": (annual_nav / previous - 1).to_dict(),
        "annual_positive_gain_share": (gains / gains.sum()).to_dict() if gains.sum() else None,
    }


def scenario(opens, closes, dates, targets, band, interval, fee, lag):
    nav, fills = simulate(opens, closes, targets, band, interval, fee, lag)
    first = fills[0][0]
    bench = np.ones(len(opens))
    units = 1 / ((1 + fee) * opens[first, SPY])
    bench[first:-1] = units * closes[first:-1, SPY]
    gross = units * opens[-1, SPY]
    bench[-1] = gross - fee * gross
    result, benchmark = summarize(nav[126:], dates[126:]), summarize(bench[126:], dates[126:])
    result.update(
        annualized_turnover=sum(traded for _, traded in fills) / 2 * 252 / (len(opens) - first),
        reallocations=len(fills) - 2,
        first_fill=dates[first].date().isoformat(),
        last_fill=dates[-1].date().isoformat(),
        spy=benchmark,
        bear_relative={year: result["annual_return"].get(year, 0) - benchmark["annual_return"].get(year, 0)
                       if year in result["annual_return"] else None for year in (2008, 2018)},
    )
    return result


def evaluate(opens, closes):
    targets = target_weights(closes)
    cells = []
    for i, (band, interval) in enumerate(GRID):
        paths = {name: scenario(opens.to_numpy(), closes.to_numpy(), opens.index,
                                targets, band, interval, *stress) for name, stress in SCENARIOS.items()}
        cells.append({"id": f"{i + 1:02}", "band": band, "interval": interval, "paths": paths})
    winner = min(range(len(cells)), key=lambda i: (-cells[i]["paths"]["base"]["net_return"], i))
    return cells, assess_winner(cells, winner)


def assess_winner(cells, winner):
    paths = cells[winner]["paths"]
    base = paths["base"]
    total = base["net_return"]
    row, col = divmod(winner, 4)
    neighbors = [cell for i, cell in enumerate(cells) if i != winner and
                 max(abs(row - i // 4), abs(col - i % 4)) <= 1]
    flatness = sum(cell["paths"]["base"]["net_return"] >= total / 2 for cell in neighbors) / len(neighbors)
    retention = paths["cost_2x"]["net_return"] / total if total > 0 else None
    checks = {
        "interior": row == 1 and col in (1, 2),
        "positive": total > 0,
        "flatness": flatness >= 0.7,
        "turnover": base["annualized_turnover"] < 1.5,
        "cost": retention is not None and retention >= 0.85,
        "delay": paths["delay_1bar"]["net_return"] > 0,
        "bear": all(relative is not None and relative >= 0 for relative in base["bear_relative"].values()),
    }
    return {"id": cells[winner]["id"], "flatness": flatness, "cost_retention": retention, "checks": checks,
            "diagnostic_pass": all(checks.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        root, out = data_path(args.data_root), data_path(args.out)
        if (not root.is_dir() or out.suffix != ".json" or out.exists() or
                not out.parent.is_dir() or out.is_relative_to(root)):
            raise ValueError("require existing raw root and a new JSON path outside raw")
        frozen = digest(Path(__file__).with_name(FROZEN))
        if frozen != FROZEN_SHA:
            raise ValueError("preregistration SHA-256 mismatch")
        snapshot, manifest_sha = verify_panel(root)
        cells, winner = evaluate(*aligned_prices(read_panel(snapshot)))
        report = {
            "scope": "TRAIN_ONLY_NOT_G", "family": "NEWI-35", "manifest_sha256": manifest_sha,
            "input_manifest": {f"raw/{KEY}": {"bytes": PANEL_BYTES, "sha256": PANEL_SHA}},
            "prereg_sha256": frozen, "code_sha256": digest(Path(__file__)),
            "train_cutoff": CUTOFF.date().isoformat(), "partial_final_year": True,
            "cells": cells, "winner": winner,
        }
        write_output(out, json.dumps(report, allow_nan=False, indent=2) + "\n")
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        parser.exit(2, f"NEWI-35: {exc}\n")


if __name__ == "__main__":
    main()
