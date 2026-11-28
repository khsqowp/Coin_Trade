"""Fixed-rule historical diagnostic for the published Wonyotti-inspired proxy."""

from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from research_paths import create_exclusive_data_file, require_trading_data_dir, require_within_trading_data


REPO = Path("/Users/user/CODE/Coin_Trade")
SYMBOLS = ("BTCUSDT", "ETHUSDT")
MONTHS = pd.period_range("2020-01", "2023-12", freq="M")
START = pd.Timestamp("2020-01-01T00:00:00Z")
END = pd.Timestamp("2024-01-01T00:00:00Z")
TEST_START = pd.Timestamp("2022-05-01T00:00:00Z")
ROUND_TRIP_COST = 12.0 / 10_000
STOP_PCT = 0.04
PREREG = REPO / "scratchpad/strategy_bt/orderblock_loop/PREREG_WONYOTTI_PUBLIC_PROXY_HISTORICAL_V2_20261128.md"
RUN_DIR = "cache/wonyotti_public_proxy_historical/run_20261128_02"


def data_root() -> Path:
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def wilder_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.astype(float).diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = pd.Series(np.nan, index=close.index, dtype=float)
    avg_loss = pd.Series(np.nan, index=close.index, dtype=float)
    if len(close) <= period:
        return avg_gain.rename("rsi")
    avg_gain.iloc[period] = gain.iloc[1:period + 1].mean()
    avg_loss.iloc[period] = loss.iloc[1:period + 1].mean()
    for i in range(period + 1, len(close)):
        avg_gain.iloc[i] = ((period - 1) * avg_gain.iloc[i - 1] + gain.iloc[i]) / period
        avg_loss.iloc[i] = ((period - 1) * avg_loss.iloc[i - 1] + loss.iloc[i]) / period
    rs = avg_gain / avg_loss
    rsi = 100.0 - 100.0 / (1.0 + rs)
    rsi = rsi.mask((avg_loss == 0) & (avg_gain > 0), 100.0)
    rsi = rsi.mask((avg_gain == 0) & (avg_loss > 0), 0.0)
    rsi = rsi.mask((avg_gain == 0) & (avg_loss == 0), 50.0)
    return rsi.rename("rsi")


def aggregate_minutes(minutes: pd.DataFrame, hours: int) -> pd.DataFrame:
    required = {"open_time", "open", "high", "low", "close"}
    if not required.issubset(minutes.columns):
        raise ValueError("minute frame missing required OHLC fields")
    df = minutes.loc[:, ["open_time", "open", "high", "low", "close"]].copy()
    df["time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df = df[(df["time"] >= START) & (df["time"] < END)].sort_values("time")
    if df["time"].duplicated().any():
        raise ValueError("duplicate minute timestamps")
    width = hours * 60
    df["bar_open"] = df["time"].dt.floor(f"{hours}h")
    rows = []
    for stamp, group in df.groupby("bar_open", sort=True):
        times = group["time"].reset_index(drop=True)
        if len(group) != width:
            continue
        expected = pd.date_range(stamp, periods=width, freq="min")
        if not times.equals(pd.Series(expected, name="time")):
            continue
        rows.append({
            "bar_open": stamp,
            "open": float(group.iloc[0]["open"]),
            "high": float(group["high"].max()),
            "low": float(group["low"].min()),
            "close": float(group.iloc[-1]["close"]),
        })
    return pd.DataFrame(rows, columns=["bar_open", "open", "high", "low", "close"])


def add_indicators(bars_4h: pd.DataFrame, bars_1h: pd.DataFrame) -> pd.DataFrame:
    four = bars_4h.copy().reset_index(drop=True)
    four["bb_mid"] = four["close"].rolling(20, min_periods=20).mean()
    deviation = four["close"].rolling(20, min_periods=20).std(ddof=0)
    four["bb_lower"] = four["bb_mid"] - 2.0 * deviation
    four["bb_upper"] = four["bb_mid"] + 2.0 * deviation
    four["rsi"] = wilder_rsi(four["close"])

    one = bars_1h.copy().reset_index(drop=True)
    one["close_time"] = one["bar_open"] + pd.Timedelta(hours=1)
    one["ema20"] = one["close"].ewm(span=20, adjust=False, min_periods=20).mean()
    four["close_time"] = four["bar_open"] + pd.Timedelta(hours=4)
    pos = np.searchsorted(one["close_time"].astype("int64"), four["close_time"].astype("int64"), side="right") - 1
    four["h1_close"] = np.where(pos >= 0, one["close"].reindex(np.maximum(pos, 0)).to_numpy(), np.nan)
    four["h1_ema20"] = np.where(pos >= 0, one["ema20"].reindex(np.maximum(pos, 0)).to_numpy(), np.nan)
    four["long_signal"] = (
        (four["low"] < four["bb_lower"]) & (four["rsi"] < 40.0)
        & (four["h1_close"] > four["h1_ema20"])
    )
    four["short_signal"] = (
        (four["high"] > four["bb_upper"]) & (four["rsi"] > 60.0)
        & (four["h1_close"] < four["h1_ema20"])
    )
    four["long_exit_signal"] = (
        (four["close"].shift(1) < four["bb_mid"].shift(1))
        & (four["close"] >= four["bb_mid"])
    )
    four["short_exit_signal"] = (
        (four["close"].shift(1) > four["bb_mid"].shift(1))
        & (four["close"] <= four["bb_mid"])
    )
    return four


def _funding_between(funding: list[tuple[pd.Timestamp, float]], start: pd.Timestamp,
                     end: pd.Timestamp, side: int) -> tuple[float, int]:
    selected = [rate for stamp, rate in funding if start < stamp <= end]
    return -side * sum(selected), len(selected)


def validate_funding_schedule(actual: pd.DatetimeIndex,
                              expected: pd.DatetimeIndex,
                              tolerance_ms: int = 10) -> bool:
    if (len(actual) != len(expected) or not actual.is_monotonic_increasing
            or not actual.is_unique):
        return False
    difference_ns = np.abs(actual.as_unit("ns").asi8 - expected.as_unit("ns").asi8)
    return bool(np.all(difference_ns <= tolerance_ms * 1_000_000))


def simulate_trades(bars: pd.DataFrame, funding: list[tuple[pd.Timestamp, float]],
                    symbol: str, cost_multiplier: float = 1.0,
                    entry_delay_bars: int = 0,
                    signal_start: pd.Timestamp = START,
                    signal_end: pd.Timestamp = END) -> list[dict]:
    trades: list[dict] = []
    i = 0
    while i < len(bars) - 1:
        row = bars.iloc[i]
        signal_time = pd.Timestamp(row["bar_open"])
        if signal_time < signal_start or signal_time >= signal_end:
            i += 1
            continue
        if bool(row["long_signal"]):
            side = 1
        elif bool(row["short_signal"]):
            side = -1
        else:
            i += 1
            continue

        entry_i = i + 1 + entry_delay_bars
        if entry_i >= len(bars):
            break
        entry = float(bars.iloc[entry_i]["open"])
        if not np.isfinite(entry) or entry <= 0:
            i = entry_i + 1
            continue
        stop = entry * (1.0 - side * STOP_PCT)
        exit_i = None
        exit_price = None
        exit_reason = None
        for j in range(entry_i, len(bars)):
            candle = bars.iloc[j]
            opn = float(candle["open"])
            if (side == 1 and opn <= stop) or (side == -1 and opn >= stop):
                exit_i, exit_price, exit_reason = j, opn, "stop_gap"
                break
            if (side == 1 and float(candle["low"]) <= stop) or (side == -1 and float(candle["high"]) >= stop):
                exit_i, exit_price, exit_reason = j, stop, "stop"
                break
            exit_signal = bool(candle["long_exit_signal"] if side == 1 else candle["short_exit_signal"])
            if exit_signal and j + 1 < len(bars):
                exit_i = j + 1
                exit_price = float(bars.iloc[exit_i]["open"])
                exit_reason = "midline_next_open"
                break

        if exit_i is None:
            exit_i = len(bars) - 1
            exit_price = float(bars.iloc[exit_i]["close"])
            exit_reason = "sample_end"
        entry_time = pd.Timestamp(bars.iloc[entry_i]["bar_open"])
        exit_time = pd.Timestamp(bars.iloc[exit_i]["bar_open"])
        funding_return, funding_events = _funding_between(funding, entry_time, exit_time, side)
        gross = side * (exit_price / entry - 1.0)
        net = gross - ROUND_TRIP_COST * cost_multiplier + funding_return
        trades.append({
            "symbol": symbol,
            "side": "LONG" if side == 1 else "SHORT",
            "signal_time": pd.Timestamp(row["bar_open"]).isoformat(),
            "entry_time": entry_time.isoformat(),
            "exit_time": exit_time.isoformat(),
            "entry": entry,
            "exit": exit_price,
            "exit_reason": exit_reason,
            "gross_return": gross,
            "funding_return": funding_return,
            "net_return": net,
            "funding_events": funding_events,
        })
        i = exit_i
    return trades


def wilson(successes: int, total: int) -> tuple[float, float] | None:
    if total == 0:
        return None
    z = 1.959963984540054
    p = successes / total
    denom = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    radius = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** 0.5) / denom
    return center - radius, center + radius


def trade_metrics(trades: list[dict]) -> dict:
    if not trades:
        return {"trades": 0}
    returns = [float(row["net_return"]) for row in trades]
    wins = [x for x in returns if x > 0]
    losses = [-x for x in returns if x < 0]
    return {
        "trades": len(returns),
        "net_win_rate": len(wins) / len(returns),
        "wilson95": wilson(len(wins), len(returns)),
        "net_ev_bp": float(np.mean(returns) * 10_000),
        "profit_factor": sum(wins) / sum(losses) if losses else None,
        "avg_win_loss_ratio": float(np.mean(wins) / np.mean(losses)) if wins and losses else None,
        "compounded_trade_return_pct": (float(np.prod(1 + np.asarray(returns))) - 1) * 100,
        "mdd_at_trade_closes_pct": _trade_close_mdd(returns) * 100,
        "funding_events": sum(int(row["funding_events"]) for row in trades),
        "sample_end_exits": sum(row["exit_reason"] == "sample_end" for row in trades),
    }


def _trade_close_mdd(returns: list[float]) -> float:
    equity = peak = 1.0
    drawdown = 0.0
    for value in returns:
        equity *= 1 + value
        peak = max(peak, equity)
        drawdown = max(drawdown, (peak - equity) / peak)
    return drawdown


def pooled_trade_metrics(trades: list[dict]) -> dict:
    """Pool independent trade statistics without inventing a cross-symbol portfolio."""
    result = trade_metrics(trades)
    result.pop("compounded_trade_return_pct", None)
    result.pop("mdd_at_trade_closes_pct", None)
    return result


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_month(symbol: str, month: pd.Period, root: Path) -> tuple[pd.DataFrame, list[tuple[pd.Timestamp, float]], dict[str, str]]:
    base = root / "external/crypto/binance"
    name = str(month)
    price_path = require_within_trading_data(base / f"um_klines_1m/{symbol}/{name}.parquet")
    funding_path = require_within_trading_data(base / f"um_fundingRate/{symbol}/{name}.parquet")
    if not price_path.is_file() or not funding_path.is_file():
        raise FileNotFoundError(f"missing preregistered input: {symbol} {name}")
    frame = pd.read_parquet(price_path, columns=["open_time", "open", "high", "low", "close"])
    expected = (month.end_time.normalize() - month.start_time.normalize()).days * 1440 + 1440
    month_start_utc = month.start_time.tz_localize("UTC")
    month_end_utc = month.end_time.normalize().tz_localize("UTC")
    expected_first = int(month_start_utc.timestamp() * 1000)
    expected_last = expected_first + (expected - 1) * 60_000
    minute_times = np.sort(frame["open_time"].to_numpy(dtype=np.int64))
    if (len(frame) != expected or frame["open_time"].nunique() != expected
            or int(frame["open_time"].min()) != expected_first
            or int(frame["open_time"].max()) != expected_last
            or not np.all(np.diff(minute_times) == 60_000)):
        raise ValueError(f"incomplete monthly 1m bars: {symbol} {name}")
    price_columns = frame[["open", "high", "low", "close"]].to_numpy(dtype=float)
    if (not np.isfinite(price_columns).all() or np.any(price_columns <= 0)
            or (frame["high"] < frame[["open", "close", "low"]].max(axis=1)).any()
            or (frame["low"] > frame[["open", "close"]].min(axis=1)).any()):
        raise ValueError(f"invalid monthly OHLC: {symbol} {name}")

    rate_frame = pd.read_parquet(funding_path, columns=["calc_time", "last_funding_rate"])
    expected_funding = pd.date_range(
        month_start_utc, month_end_utc + pd.Timedelta(hours=16), freq="8h"
    )
    funding_times = pd.to_datetime(rate_frame["calc_time"], unit="ms", utc=True)
    funding_rates = rate_frame["last_funding_rate"].to_numpy(dtype=float)
    if (not validate_funding_schedule(pd.DatetimeIndex(funding_times), expected_funding,
                                      tolerance_ms=100)
            or not np.isfinite(funding_rates).all()):
        raise ValueError(f"incomplete monthly funding schedule: {symbol} {name}")
    rates = [(pd.Timestamp(row.calc_time, unit="ms", tz="UTC"), float(row.last_funding_rate))
             for row in rate_frame.itertuples(index=False)]
    hashes = {str(price_path.relative_to(root)): _sha256(price_path),
              str(funding_path.relative_to(root)): _sha256(funding_path)}
    return frame, rates, hashes


def load_symbol(symbol: str, root: Path) -> tuple[pd.DataFrame, list[tuple[pd.Timestamp, float]], dict[str, str], int]:
    frames = []
    funding = []
    hashes = {}
    for month in MONTHS:
        frame, rates, month_hashes = load_month(symbol, month, root)
        frames.append(frame)
        funding.extend(rates)
        hashes.update(month_hashes)
    minutes = pd.concat(frames, ignore_index=True)
    return minutes, funding, hashes, len(minutes)


def run() -> dict:
    root = data_root()
    prereg_sha = hashlib.sha256(PREREG.read_bytes()).hexdigest()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    by_symbol = {}
    all_hashes = {}
    input_rows = {}
    all_trades = []
    for symbol in SYMBOLS:
        minute_frame, funding, hashes, count = load_symbol(symbol, root)
        bars_1h = aggregate_minutes(minute_frame, 1)
        bars_4h = add_indicators(aggregate_minutes(minute_frame, 4), bars_1h)
        train_bars = bars_4h[bars_4h["bar_open"] < TEST_START].reset_index(drop=True)
        train_trades = simulate_trades(
            train_bars, funding, symbol, signal_start=START, signal_end=TEST_START
        )
        test = simulate_trades(
            bars_4h, funding, symbol, signal_start=TEST_START, signal_end=END
        )
        test_2x = simulate_trades(
            bars_4h, funding, symbol, cost_multiplier=2.0,
            signal_start=TEST_START, signal_end=END,
        )
        delayed_test = simulate_trades(
            bars_4h, funding, symbol, entry_delay_bars=1,
            signal_start=TEST_START, signal_end=END,
        )
        by_symbol[symbol] = {
            "minute_rows": count,
            "bars_1h": len(bars_1h),
            "bars_4h": len(bars_4h),
            "test": trade_metrics(test),
            "test_2x_cost": trade_metrics(test_2x),
            "test_one_bar_delayed": trade_metrics(delayed_test),
            "train": trade_metrics(train_trades),
            "test_by_signal_year": {
                str(year): trade_metrics([row for row in test if row["signal_time"].startswith(str(year))])
                for year in (2022, 2023)
            },
        }
        all_hashes.update(hashes)
        input_rows[symbol] = count
        all_trades.extend(train_trades)
        all_trades.extend(test)

    pooled_test = [row for row in all_trades if pd.Timestamp(row["signal_time"]) >= TEST_START]
    result = {
        "experiment": "WONYOTTI-PUBLIC-PROXY-HISTORICAL-V1",
        "classification": "exploratory_historical_generalization_not_G_candidate",
        "data_cutoff_utc": END.isoformat(),
        "test_start_utc": TEST_START.isoformat(),
        "symbols": list(SYMBOLS),
        "prereg_sha256": prereg_sha,
        "script_sha256": script_sha,
        "minute_rows": input_rows,
        "input_sha256": all_hashes,
        "per_symbol": by_symbol,
        "pooled_test_descriptive_only": pooled_trade_metrics(pooled_test),
        "all_trades": all_trades,
    }
    out_dir = require_within_trading_data(root / RUN_DIR)
    if out_dir.exists():
        raise FileExistsError(f"refusing to overwrite run output: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=False)
    for name, payload in (("summary.json", {k: v for k, v in result.items() if k != "all_trades"}),
                          ("trades.json", all_trades)):
        path = require_within_trading_data(out_dir / name)
        fd = create_exclusive_data_file(path)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True, default=str)
            handle.write("\n")
    return {k: v for k, v in result.items() if k != "all_trades"}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True, default=str))
