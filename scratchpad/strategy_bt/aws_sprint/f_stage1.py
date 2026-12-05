"""Frozen PLAN_F stage 1 BTC/ETH TRAIN-only sensitivity runner."""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from hashlib import file_digest
from itertools import product
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from research_paths import require_trading_data_dir, require_within_trading_data


SYMBOLS = ("BTCUSDT", "ETHUSDT")
GRIDS = {76: ((63, 70, 77), (180, 200, 220)), 77: ((0.45, 0.50, 0.55), (3, 4, 5))}
SCENARIOS = {"base": (0.0006, 1), "cost_2x": (0.0012, 1), "delay_1bar": (0.0006, 2)}
METRICS = ("trades", "pf", "ev_bp", "mdd", "net_return")
MINUTE = 60_000
DAY = 1440 * MINUTE
FUNDING_STEP = DAY // 3
START = 1577836800000
TRAIN_CUTOFF = 1699286400000
LAST_OPEN = TRAIN_CUTOFF // DAY * DAY
MONTHS = pd.period_range("2020-01", "2023-11", freq="M")
PRICE = "um_klines_1m"
FUNDING = "um_fundingRate"
OHLC = ["open", "high", "low", "close"]
FROZEN = "PREREG_F_STAGE1_20261205.md"


def data_path(path: Path) -> Path:
    expected = Path("/home/noroot/CODE/Coin_Trade/trading_data")
    if os.environ.get("TRADING_DATA_DIR") != str(expected):
        raise ValueError(f"TRADING_DATA_DIR must equal {expected}")
    if expected.is_symlink():
        require_trading_data_dir(str(expected))
        return require_within_trading_data(path)
    # AWS deployment uses a regular directory at the same logical path.
    if not expected.is_dir() or expected.resolve(strict=True) != expected:
        raise ValueError("invalid regular trading_data root")
    path = path if path.is_absolute() else expected / path
    current = expected
    for part in path.relative_to(expected).parts:
        if part == "..":
            raise ValueError("parent traversal in data path")
        current = current / part
        if current.is_symlink():
            raise ValueError(f"symlink in data path: {current}")
    return path


def input_specs(root: Path):
    for kind, symbol, month in product((PRICE, FUNDING), SYMBOLS, MONTHS):
        key = f"crypto/binance/{kind}/{symbol}/{month}.parquet"
        yield kind, symbol, month, key, data_path(root / key)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verify_inputs(root: Path, specs):
    manifest = data_path(root / "MANIFEST.csv")
    expected = {f"raw/{key}": path for _, _, _, key, path in specs}
    selected = {}
    with manifest.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            key = row["key"]
            if key not in expected:
                continue
            if key in selected:
                raise ValueError(f"duplicate manifest key: {key}")
            path = expected[key]
            metadata = path.stat(follow_symlinks=False)
            if (not stat.S_ISREG(metadata.st_mode) or metadata.st_size != int(row["size_bytes"])
                    or digest(path) != row["sha256"]):
                raise ValueError(f"size/checksum mismatch: {key}")
            selected[key] = {"bytes": metadata.st_size, "sha256": row["sha256"]}
    if set(selected) != set(expected):
        raise ValueError(f"missing manifest entries: {sorted(expected.keys() - selected.keys())}")
    return selected


def month_range(month):
    return month.start_time.value // 1_000_000, (month + 1).start_time.value // 1_000_000


def read_month(path, month, kind):
    start, end = month_range(month)
    if start < START or start > LAST_OPEN:
        raise ValueError("month outside TRAIN")
    if kind == PRICE:
        time = "open_time"
        columns = [time, *OHLC]
        stop = min(end, LAST_OPEN + MINUTE, TRAIN_CUTOFF)
    else:
        time = "calc_time"
        columns = [time, "funding_interval_hours", "last_funding_rate"]
        stop = min(end, LAST_OPEN + 1001, TRAIN_CUTOFF)
    frame = pq.read_table(path, columns=columns, filters=[(time, ">=", start), (time, "<", stop)],
                          partitioning=None).to_pandas()
    times = frame.pop(time)
    if (not pd.api.types.is_integer_dtype(times.dtype) or times.isna().any()
            or (times < start).any() or (times >= stop).any()):
        raise ValueError(f"invalid {time} in {path.name}")
    frame.index = times.to_numpy(dtype=np.int64)
    if kind == PRICE:
        expected = np.arange(start, stop, MINUTE)
        prices = frame.to_numpy(dtype=float)
        op, high, low, close = prices.T
        if (not np.array_equal(frame.index, expected) or not np.isfinite(prices).all()
                or (low <= 0).any() or (low > np.minimum(op, close)).any()
                or (high < np.maximum(op, close)).any()):
            raise ValueError(f"missing, disordered or invalid OHLC: {path}")
    return frame


def reduce_prices(minutes):
    full = minutes.loc[minutes.index < LAST_OPEN]
    days = full.groupby(full.index // DAY * DAY).agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"),
    )
    mark_mask = (full.index + MINUTE) % FUNDING_STEP == 0
    marks = full.loc[mark_mask, "close"].copy()
    marks.index += MINUTE
    return days, marks, minutes.loc[minutes.index == LAST_OPEN, "open"]


def funding_cashflow(frame, marks):
    raw_time = frame.index.to_numpy(dtype=np.int64)
    time = raw_time // MINUTE * MINUTE
    rates = frame["last_funding_rate"].to_numpy(dtype=float)
    expected = np.arange(START + FUNDING_STEP, LAST_OPEN + 1, FUNDING_STEP)
    mask = time != START
    if ((raw_time - time > 1000).any() or (np.diff(time) <= 0).any()
            or not np.array_equal(time[mask], expected)
            or not (frame["funding_interval_hours"] == 8).all()
            or not np.isfinite(rates).all() or (np.abs(rates) >= 1).any()):
        raise ValueError("missing or invalid 8-hour funding settlement")
    aligned = marks.reindex(expected).to_numpy(dtype=float)
    if not np.isfinite(aligned).all():
        raise ValueError("missing pre-settlement trade close")
    return pd.Series(aligned * rates[mask], index=expected)


def load_inputs(specs):
    prices = {symbol: [] for symbol in SYMBOLS}
    funding = {symbol: [] for symbol in SYMBOLS}
    for kind, symbol, month, _, path in specs:
        frame = read_month(path, month, kind)
        if kind == PRICE:
            prices[symbol].append(reduce_prices(frame))
        else:
            funding[symbol].append(frame)
    bars, cashflows = {}, {}
    for symbol in SYMBOLS:
        daily, marks, final = (pd.concat(parts) for parts in zip(*prices[symbol]))
        daily.loc[LAST_OPEN, "open"] = final.loc[LAST_OPEN]
        bars[symbol] = daily
        cashflows[symbol] = funding_cashflow(pd.concat(funding[symbol]), marks)
    return bars, cashflows


def signals(bars, family, axis_a, axis_b):
    btc = bars[SYMBOLS[0]].close
    average = btc.rolling(200).mean()
    regime = pd.Series(np.nan, index=btc.index)
    regime.loc[btc > average * 1.03] = 1
    regime.loc[btc < average * 0.97] = 0
    regime = regime.ffill().fillna(0).astype(bool)
    directions, vols = {}, {}
    for symbol, daily in bars.items():
        close = daily.close
        vols[symbol] = close.pct_change(fill_method=None).rolling(20).std() * np.sqrt(365)
        if family == 76:
            signal = ((close > daily.high.shift().rolling(axis_a).max())
                      & (close >= close.rolling(axis_b).mean()) & regime).astype(int)
            signal.iloc[:210] = 0
        else:
            highs, lows, closes = (daily[field].shift().rolling(axis_b) for field in ("high", "low", "close"))
            width = np.maximum(highs.max() - closes.min(), closes.max() - lows.min())
            signal = (close > daily.open + axis_a * width).astype(int)
            signal -= (close < daily.open - axis_a * width).astype(int)
        directions[symbol] = signal
    return pd.DataFrame(directions).to_numpy(), pd.DataFrame(vols).to_numpy()


@dataclass
class Position:
    quantity: float
    margin: float
    entry: float
    fee: float
    expiry: int
    funding: float = 0.0

    def value(self, price):
        return self.margin + self.quantity * (price - self.entry)


def budgets(family, candidates, positions, opening, vol, nav, cash):
    if family == 77:
        return {index: nav / 8 for index in candidates}
    sigmas = {index: vol[index] for index in candidates
              if np.isfinite(vol[index]) and vol[index] > 0}
    if not sigmas:
        return {}
    risk = sum(position.quantity * opening[index] / nav
               * (vol[index] if np.isfinite(vol[index]) else 4.0)
               for index, position in positions.items())
    pool = min(cash / nav, len(sigmas) / 8)
    inverse_sum = sum(1 / value for value in sigmas.values())
    weights = {index: min(0.25, pool / value / inverse_sum) for index, value in sigmas.items()}
    proposal = sum(weights[index] * sigmas[index] for index in weights)
    scale = min(1.0, max(0.0, 1.0 - risk) / proposal) if proposal > 0 else 0.0
    return {index: nav * weight * scale for index, weight in weights.items()}


@dataclass
class PathResult:
    nav: list
    trades: list
    fills: list
    failed: bool = False


def simulate(family, opens, closes, directions, vols, settlements, fee, lag):
    """Opening funding -> scheduled exits -> entries -> intraday funding -> close."""
    cash = 1.0
    positions = {}
    result = PathResult([], [], [])
    hold = 25 if family == 76 else 20
    final = len(opens) - 1
    for day, opening in enumerate(opens):
        for index, position in list(positions.items()):
            payment = position.quantity * settlements[day, 0, index]
            position.funding += payment
            cash -= payment
            if position.expiry == day:
                price = opening[index]
                exit_fee = abs(position.quantity) * price * fee
                cash += position.value(price) - exit_fee
                pnl = position.quantity * (price - position.entry) - position.funding - position.fee - exit_fee
                result.trades.append((pnl, position.margin))
                result.fills.append((day, index, "exit", price, position.quantity))
                del positions[index]
        nav = cash + sum(position.value(opening[index]) for index, position in positions.items())
        if nav <= 0 or not np.isfinite(nav):
            result.failed = True
            return result
        if day >= lag and day + hold <= final:
            signal = directions[day - lag]
            candidates = [index for index, direction in enumerate(signal) if direction and index not in positions]
            allocations = budgets(family, candidates, positions, opening, vols[day - 1], nav, cash)
            for index, amount in allocations.items():
                margin = min(cash / (1.0 + fee), amount)
                if margin <= 1e-12:
                    continue
                quantity = signal[index] * margin / opening[index]
                positions[index] = Position(quantity, margin, opening[index], margin * fee, day + hold)
                cash -= margin * (1.0 + fee)
                result.fills.append((day, index, "entry", opening[index], quantity))
        for index, position in positions.items():
            payment = position.quantity * settlements[day, 1:, index].sum()
            position.funding += payment
            cash -= payment
        closing = cash + sum(position.value(closes[day, index]) for index, position in positions.items())
        result.nav.append(closing)
        if closing <= 0 or not np.isfinite(closing):
            result.failed = True
            return result
    return result


def score(path, dates, btc_bench):
    if path.failed:
        return dict.fromkeys(METRICS) | {"status": "NAV_FAIL"}
    pnl = np.asarray([pnl for pnl, _ in path.trades])
    loss = -pnl[pnl < 0].sum()
    nav = np.r_[1.0, path.nav]
    annual = pd.Series(path.nav, index=dates.year).groupby(level=0).last()
    previous = annual.shift(fill_value=1.0)
    gains = (annual - previous).clip(lower=0.0)
    returns = annual / previous - 1.0
    return {
        "status": "OK", "trades": len(pnl), "pf": float(pnl[pnl > 0].sum() / loss) if loss else None,
        "ev_bp": float(np.mean([pnl / margin for pnl, margin in path.trades]) * 10_000) if len(pnl) else None,
        "mdd": float((1 - nav / np.maximum.accumulate(nav)).max()), "net_return": float(nav[-1] - 1),
        "annual_returns": {str(year): float(value) for year, value in returns.items()},
        "positive_pnl_share": ({str(year): float(value / gains.sum()) for year, value in gains.items()}
                               if gains.sum() else None),
        "2018_relative": None, "2022_btc_relative": float(returns.loc[2022] - btc_bench),
    }


def evaluate(bars, cashflows):
    index = bars[SYMBOLS[0]].index
    dates = pd.to_datetime(index, unit="ms", utc=True)
    opens, closes = (np.column_stack([bars[symbol][field] for symbol in SYMBOLS]) for field in ("open", "close"))
    closes[-1] = opens[-1]
    settlements = np.stack([np.column_stack([
        cashflows[symbol].reindex(index + step * FUNDING_STEP, fill_value=0).to_numpy()
        for symbol in SYMBOLS
    ]) for step in range(3)], axis=1)
    btc = bars[SYMBOLS[0]].loc[dates.year == 2022]
    benchmark = btc.close.iloc[-1] / btc.open.iloc[0] - 1.0
    cells = []
    for family, axes in GRIDS.items():
        for x, y in product(range(3), repeat=2):
            a, b = axes[0][x], axes[1][y]
            directions, vols = signals(bars, family, a, b)
            scenarios = {}
            for name, (fee, lag) in SCENARIOS.items():
                path = simulate(family, opens, closes, directions, vols, settlements, fee, lag)
                scenarios[name] = score(path, dates, benchmark)
            cells.append({"id": f"F-{family}-{3*x+y+1:02}", "family": family, "axis_a": a,
                          "axis_b": b, "x": x, "y": y, **scenarios})
    return cells, float(benchmark)


def summaries(cells):
    output = {}
    for family in GRIDS:
        rows = [cell for cell in cells if cell["family"] == family]
        for row in rows:
            value = row["base"]["net_return"]
            neighbors = [other for other in rows if other is not row
                         and max(abs(row["x"] - other["x"]), abs(row["y"] - other["y"])) == 1]
            fraction = None
            if value is not None and value > 0:
                fraction = sum(other["base"]["net_return"] is not None
                               and other["base"]["net_return"] >= 0.5 * value
                               for other in neighbors) / len(neighbors)
            row.update(neighbors=len(neighbors), flatness=fraction,
                       flatness_pass=fraction is not None and fraction >= 0.7,
                       edge=(row["x"], row["y"]) != (1, 1))
        ranked = sorted((row for row in rows if row["base"]["net_return"] is not None),
                        key=lambda row: (-row["base"]["net_return"], row["id"]))
        winner = ranked[0] if ranked else None
        stats = {}
        for scenario, metric in product(SCENARIOS, METRICS):
            values = [row[scenario][metric] for row in rows if row[scenario][metric] is not None]
            stats[f"{scenario}_{metric}"] = {
                "n": len(values), "median": float(np.median(values)) if values else None,
                "q25": float(np.quantile(values, 0.25)) if values else None,
            }
        output[str(family)] = {"winner": winner["id"] if winner else None, "stats": stats}
    return output


def output_text(report, suffix):
    if suffix == ".json":
        return json.dumps(report, indent=2, allow_nan=False) + "\n"
    import io
    stream = io.StringIO()
    rows = []
    for cell in report["cells"]:
        row = {key: value for key, value in cell.items() if key not in SCENARIOS}
        row["scope"] = report["scope"]
        row["winner"] = report["families"][str(cell["family"])]["winner"]
        row["family_stats"] = json.dumps(report["families"][str(cell["family"])]["stats"])
        for name in SCENARIOS:
            for key in (*METRICS, "status", "annual_returns", "positive_pnl_share", "2018_relative", "2022_btc_relative"):
                value = cell[name].get(key)
                row[f"{name}_{key}"] = json.dumps(value) if isinstance(value, dict) else value
        rows.append(row)
    writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def write_output(path, text):
    # Link a completed artifact into place. Concurrent writers cannot overwrite it.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent) as stream:
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
        os.link(stream.name, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path, help="local raw/ directory containing MANIFEST.csv")
    parser.add_argument("--out", required=True, type=Path, help="new .json or .csv under trading_data")
    args = parser.parse_args()
    try:
        raw, out = data_path(args.data_root), data_path(args.out)
        if (out.suffix not in (".json", ".csv") or out.exists() or not out.parent.is_dir()
                or not raw.is_dir() or out.is_relative_to(raw)):
            raise ValueError("require existing raw/ and a new .json/.csv outside raw/ in an existing output directory")
        specs = list(input_specs(raw))
        manifest = verify_inputs(raw, specs)
        bars, cashflows = load_inputs(specs)
        cells, benchmark = evaluate(bars, cashflows)
        report = {"scope": "TRAIN_ONLY_NOT_G", "train_cutoff_ms": TRAIN_CUTOFF, "last_open_ms": LAST_OPEN,
                  "prereg_sha256": digest(Path(__file__).with_name(FROZEN)), "code_sha256": digest(Path(__file__)),
                  "input_manifest": manifest, "btc_2022_return": benchmark, "cells": cells,
                  "families": summaries(cells)}
        write_output(out, output_text(report, out.suffix))
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        parser.exit(2, f"PLAN_F stage 1: {exc}\n")


if __name__ == "__main__":
    main()
