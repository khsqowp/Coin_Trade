"""One preregistered exploratory UM three-bar order-block-origin diagnostic."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

import search_crypto as common
import search_crypto_r14 as r14
from crypto import Bar, FundingEvent, Setup, Trade, r4_zones, simulate_trade
from metrics import trade_metrics, wilson_lower
from research_paths import (create_exclusive_data_file, require_trading_data_dir,
                            require_within_repository, require_within_trading_data)

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
PREREG = HERE / "PREREG_R50_UM_THREE_BAR_ORIGIN_CLUSTER_20261128.md"
SOURCE_HASHES = HERE / "R50_SOURCE_HASHES.json"
SOURCE_FILES = (
    "scratchpad/strategy_bt/orderblock_loop/search_crypto_r50_three_bar_origin.py",
    "scratchpad/strategy_bt/orderblock_loop/tests/test_search_crypto_r50_three_bar_origin.py",
    "scratchpad/strategy_bt/orderblock_loop/PREREG_R50_UM_THREE_BAR_ORIGIN_CLUSTER_20261128.md",
    "scratchpad/strategy_bt/orderblock_loop/crypto.py",
    "scratchpad/strategy_bt/orderblock_loop/search_crypto.py",
    "scratchpad/strategy_bt/orderblock_loop/search_crypto_r14.py",
    "scratchpad/strategy_bt/orderblock_loop/metrics.py",
    "scratchpad/strategy_bt/orderblock_loop/research_paths.py",
    "scratchpad/strategy_bt/orderblock_loop/ledger_writer_lock.py",
    "scratchpad/strategy_bt/orderblock_loop/trial_ledger_compaction.py",
    "scratchpad/strategy_bt/orderblock_loop/PREREG_R14_FIRST_RETEST_MIDPOINT_CONFIRM.md",
    "scratchpad/strategy_bt/orderblock_loop/PREREG.md",
)
OUT_REL = Path("cache/orderblock/r50_three_bar_origin")
SYMBOLS = (
    "1000SHIBUSDT", "AAVEUSDT", "ADAUSDT", "ATOMUSDT", "AVAXUSDT",
    "BCHUSDT", "BNBUSDT", "BTCUSDT", "CRVUSDT", "DOGEUSDT", "DOTUSDT",
    "ETCUSDT", "ETHUSDT", "FILUSDT", "HBARUSDT", "LINKUSDT", "LTCUSDT",
    "NEARUSDT", "RUNEUSDT", "SOLUSDT", "TRXUSDT", "UNIUSDT", "XRPUSDT",
)
FAMILIES = ("um_klines_1m", "um_fundingRate", "um_markPriceKlines_1m")
MONTHS = tuple(f"{year:04d}-{month:02d}" for year in range(2022, 2027)
               for month in range(1, 13) if (year, month) <= (2026, 5))
DATA_START_MS = int(datetime(2022, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
OOS_START_MS = int(datetime(2024, 9, 1, tzinfo=timezone.utc).timestamp() * 1000)
CUTOFF_MS = int(datetime(2026, 6, 1, tzinfo=timezone.utc).timestamp() * 1000)
MINUTE_MS = 60_000
HOUR_MS = 60 * MINUTE_MS
FOUR_HOUR_MS = 4 * HOUR_MS
MAX_HOLD_BARS = 24
STOP_ATR = 0.10
TARGET_R = 0.50
FUNDING_COLS = ("calc_time", "last_funding_rate", "funding_interval_hours")
KLINE_COLS = ("open_time", "open", "high", "low", "close", "volume")
MARK_COLS = ("open_time", "close")
MANIFEST_SHA = {
    "um_klines_1m": "7492761c3391921920548bfb08d3b4536b3c0c2f0d1703130c38ad576ca6e5bf",
    "um_fundingRate": "562fbf90bfba23644daf7ebea80cf6daab0c7f06131e14d117d5abd2aa2e86e4",
    "um_markPriceKlines_1m": "0ccf43391c78a79ab9376837ee2b818738a94c7ed9154839cf16d1f071386812",
}


@dataclass(frozen=True)
class ZoneEvent:
    """A zone with explicit BOS ID and origin span; no single-origin fiction."""

    signal_index: int
    direction: str
    low: float
    high: float
    atr_at_signal: float
    bos_id: str
    origin_start_ms: int
    origin_end_ms: int


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1_048_576):
            digest.update(chunk)
    return digest.hexdigest()


def _month_paths(family: str, symbol: str) -> list[str]:
    if family not in FAMILIES or symbol not in SYMBOLS:
        raise ValueError("unregistered family or symbol")
    return [f"binance/{family}/{symbol}/{month}.parquet" for month in MONTHS]


def _manifest_subset(root: Path) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    manifest = require_within_trading_data(root / "external/crypto/MANIFEST.csv")
    selected: dict[str, dict[str, str]] = {}
    hasher = {family: hashlib.sha256() for family in FAMILIES}
    with manifest.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        required = {"path", "rows", "bytes", "sha256", "date_range"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("manifest schema missing frozen input columns")
        wanted = {path for family in FAMILIES for symbol in SYMBOLS
                  for path in _month_paths(family, symbol)}
        for row in reader:
            path = row["path"]
            if path not in wanted:
                continue
            if path in selected:
                raise ValueError(f"duplicate frozen manifest path: {path}")
            selected[path] = row
    if len(selected) != len(FAMILIES) * len(SYMBOLS) * len(MONTHS):
        raise FileNotFoundError("frozen three-family manifest cohort is incomplete")
    for path, row in sorted(selected.items()):
        family = path.split("/")[1]
        hasher[family].update(
            "|".join(row[key] for key in ("path", "rows", "bytes", "sha256", "date_range")).encode()
            + b"\n"
        )
    fingerprints = {family: hasher[family].hexdigest() for family in FAMILIES}
    if fingerprints != MANIFEST_SHA:
        raise ValueError("frozen source manifest fingerprint changed")
    return selected, fingerprints


def _verify_frozen_files(root: Path, manifest: dict[str, dict[str, str]]) -> dict[str, int]:
    stats = {"files_verified": 0, "bytes_verified": 0}
    base = require_within_trading_data(root / "external/crypto")
    for rel, row in sorted(manifest.items()):
        path = require_within_trading_data(base / rel)
        if not path.is_file():
            raise FileNotFoundError(f"frozen input missing: {rel}")
        size = path.stat().st_size
        if size != int(row["bytes"]) or _file_sha256(path) != row["sha256"]:
            raise ValueError(f"frozen local file differs from manifest: {rel}")
        stats["files_verified"] += 1
        stats["bytes_verified"] += size
    return stats


def _integer_ms(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise ValueError("timestamp must be an integer millisecond")
    numeric = float(value)
    if not math.isfinite(numeric) or not numeric.is_integer():
        raise ValueError("timestamp must be a finite integer millisecond")
    return int(numeric)


def _minute_ms(value: object) -> int:
    result = _integer_ms(value)
    if result % MINUTE_MS:
        raise ValueError("minute timestamp is not minute-aligned")
    return result


def _aggregate_minutes(frame: pd.DataFrame, duration_ms: int) -> tuple[list[Bar], int, int]:
    expected = duration_ms // MINUTE_MS
    timestamps = [_minute_ms(value) for value in frame["open_time"].tolist()]
    if timestamps != sorted(timestamps) or len(set(timestamps)) != len(timestamps):
        raise ValueError("monthly Kline timestamps must be strictly ordered and unique")
    values = {name: [float(value) for value in frame[name].tolist()]
              for name in KLINE_COLS[1:]}
    for i in range(len(timestamps)):
        o, h, low, close, volume = (values[name][i] for name in KLINE_COLS[1:])
        if not all(math.isfinite(v) for v in (o, h, low, close, volume)):
            raise ValueError("non-finite Kline field")
        if low <= 0 or not low <= min(o, close) <= max(o, close) <= h or volume < 0:
            raise ValueError("invalid Kline OHLCV")
    groups: dict[int, list[int]] = defaultdict(list)
    for index, timestamp in enumerate(timestamps):
        groups[timestamp - timestamp % duration_ms].append(index)
    bars: list[Bar] = []
    incomplete = 0
    for start, indices in sorted(groups.items()):
        if len(indices) != expected or [timestamps[i] for i in indices] != list(
                range(start, start + duration_ms, MINUTE_MS)):
            incomplete += 1
            continue
        bars.append(Bar(
            start, values["open"][indices[0]],
            max(values["high"][i] for i in indices),
            min(values["low"][i] for i in indices),
            values["close"][indices[-1]], sum(values["volume"][i] for i in indices), True,
        ))
    gaps = sum(max(0, (b.timestamp - a.timestamp) // duration_ms - 1)
               for a, b in zip(bars, bars[1:]))
    return bars, incomplete, gaps


def _read_symbol_bars(root: Path, symbol: str, manifest: dict[str, dict[str, str]],
                      fallback_times: set[int]) -> tuple[list[Bar], list[Bar], dict[int, float], dict[str, int]]:
    base = require_within_trading_data(root / "external/crypto/binance/um_klines_1m" / symbol)
    bars_1h: list[Bar] = []
    bars_4h: list[Bar] = []
    fallback: dict[int, float] = {}
    stats = {"price_rows": 0, "incomplete_1h": 0, "incomplete_4h": 0,
             "gaps_1h": 0, "gaps_4h": 0}
    for month in MONTHS:
        rel = f"binance/um_klines_1m/{symbol}/{month}.parquet"
        path = require_within_trading_data(base / f"{month}.parquet")
        frame = pd.read_parquet(path, columns=list(KLINE_COLS),
                                filters=[("open_time", ">=", DATA_START_MS),
                                         ("open_time", "<", CUTOFF_MS)])
        if len(frame) != int(manifest[rel]["rows"]):
            raise ValueError(f"filtered Kline rows differ from manifest: {rel}")
        timestamps = [_minute_ms(value) for value in frame["open_time"].tolist()]
        if timestamps and (timestamps[0] < DATA_START_MS or timestamps[-1] >= CUTOFF_MS):
            raise ValueError("monthly Kline returned a timestamp outside frozen window")
        for i, ts in enumerate(timestamps):
            if ts in fallback_times:
                fallback[ts] = float(frame.iloc[i]["close"])
        bars_1h_month, bad_1h, gaps_1h = _aggregate_minutes(frame, HOUR_MS)
        bars_4h_month, bad_4h, gaps_4h = _aggregate_minutes(frame, FOUR_HOUR_MS)
        bars_1h.extend(bars_1h_month)
        bars_4h.extend(bars_4h_month)
        stats["price_rows"] += len(frame)
        stats["incomplete_1h"] += bad_1h
        stats["incomplete_4h"] += bad_4h
        stats["gaps_1h"] += gaps_1h
        stats["gaps_4h"] += gaps_4h
        del frame
    for bars, duration in ((bars_1h, HOUR_MS), (bars_4h, FOUR_HOUR_MS)):
        if any(a.timestamp >= b.timestamp for a, b in zip(bars, bars[1:])):
            raise ValueError("aggregated bars are not strictly ordered")
        if any((b.timestamp - a.timestamp) % duration for a, b in zip(bars, bars[1:])):
            raise ValueError("aggregated gap is not an integer bar multiple")
    stats["gaps_1h"] = sum(max(0, (b.timestamp - a.timestamp) // HOUR_MS - 1)
                           for a, b in zip(bars_1h, bars_1h[1:]))
    stats["gaps_4h"] = sum(max(0, (b.timestamp - a.timestamp) // FOUR_HOUR_MS - 1)
                           for a, b in zip(bars_4h, bars_4h[1:]))
    return bars_1h, bars_4h, fallback, stats


def _read_funding(root: Path, symbol: str, manifest: dict[str, dict[str, str]]) -> list[tuple[int, float, int]]:
    base = require_within_trading_data(root / "external/crypto/binance/um_fundingRate" / symbol)
    result: list[tuple[int, float, int]] = []
    for month in MONTHS:
        rel = f"binance/um_fundingRate/{symbol}/{month}.parquet"
        path = require_within_trading_data(base / f"{month}.parquet")
        frame = pd.read_parquet(
            path, columns=list(FUNDING_COLS), filters=[("calc_time", "<", CUTOFF_MS)])
        if len(frame) > int(manifest[rel]["rows"]):
            raise ValueError(f"funding rows exceed manifest: {rel}")
        values = []
        for row in frame.itertuples(index=False):
            ts, rate, hours = (_integer_ms(row.calc_time), float(row.last_funding_rate),
                               int(row.funding_interval_hours))
            if ts >= CUTOFF_MS:
                raise ValueError("funding reader returned cutoff-or-later settlement")
            if not math.isfinite(rate) or not -1 < rate < 1 or hours <= 0:
                raise ValueError("invalid funding rate or interval")
            values.append((ts, rate, hours))
        if values != sorted(values) or len({v[0] for v in values}) != len(values):
            raise ValueError("funding settlements must be sorted and unique")
        result.extend(values)
        del frame
    if not result or result != sorted(result):
        raise ValueError(f"no ordered funding history through cutoff for {symbol}")
    if len({row[0] for row in result}) != len(result):
        raise ValueError(f"duplicate funding settlement for {symbol}")
    return result


def _funding_gaps(rows: list[tuple[int, float, int]]) -> list[int]:
    gaps = []
    for (prev, _, prev_hours), (ts, _, _) in zip(rows, rows[1:]):
        expected = prev + prev_hours * HOUR_MS
        while expected < ts - 1000:
            gaps.append(expected)
            expected += prev_hours * HOUR_MS
    if rows:
        ts, _, hours = rows[-1]
        expected = ts + hours * HOUR_MS
        while expected < CUTOFF_MS:
            gaps.append(expected)
            expected += hours * HOUR_MS
    return gaps


def _read_marks(root: Path, symbol: str, manifest: dict[str, dict[str, str]],
                settlements: list[tuple[int, float, int]]) -> tuple[dict[int, float], set[int]]:
    wanted: dict[str, set[int]] = defaultdict(set)
    for ts, _, _ in settlements:
        minute = ts - ts % MINUTE_MS
        prior = minute - MINUTE_MS
        if DATA_START_MS <= prior < CUTOFF_MS:
            month = datetime.fromtimestamp(prior / 1000, timezone.utc).strftime("%Y-%m")
            if month in MONTHS:
                wanted[month].add(prior)
    base = require_within_trading_data(root / "external/crypto/binance/um_markPriceKlines_1m" / symbol)
    marks: dict[int, float] = {}
    for month in MONTHS:
        timestamps = wanted.get(month)
        if not timestamps:
            continue
        rel = f"binance/um_markPriceKlines_1m/{symbol}/{month}.parquet"
        path = require_within_trading_data(base / f"{month}.parquet")
        table = ds.dataset(path, format="parquet").to_table(
            columns=list(MARK_COLS),
            filter=ds.field("open_time").isin(sorted(timestamps))
            & (ds.field("open_time") < CUTOFF_MS),
        )
        for ts, close in zip(table["open_time"].to_pylist(), table["close"].to_pylist()):
            key, value = int(ts), float(close)
            if key not in timestamps or key >= CUTOFF_MS or not math.isfinite(value) or value <= 0:
                raise ValueError("invalid mark row outside frozen settlement selection")
            if key in marks:
                raise ValueError("duplicate mark timestamp")
            marks[key] = value
    return marks, set().union(*wanted.values()) if wanted else set()


def _make_funding_maps(rows: list[tuple[int, float, int]], marks: dict[int, float],
                       fallbacks: dict[int, float]) -> tuple[dict[int, FundingEvent], dict[int, FundingEvent], int]:
    actual: dict[int, FundingEvent] = {}
    proxy: dict[int, FundingEvent] = {}
    fallback_count = 0
    for ts, rate, _ in rows:
        minute = ts - ts % MINUTE_MS
        prior = minute - MINUTE_MS
        mark = marks.get(prior)
        fallback = fallbacks.get(prior)
        if mark is not None:
            actual[ts] = FundingEvent(ts, rate, mark)
            proxy[ts] = FundingEvent(ts, rate, mark)
        elif fallback is not None:
            actual[ts] = FundingEvent(ts, rate, None)
            proxy[ts] = FundingEvent(ts, rate, fallback, used_candle_close_fallback=True)
            fallback_count += 1
        else:
            actual[ts] = FundingEvent(ts, rate, None)
            proxy[ts] = FundingEvent(ts, rate, None)
    for ts in _funding_gaps(rows):
        if ts < CUTOFF_MS:
            actual[ts] = FundingEvent(ts, 0.0, None, coverage_gap=True)
            proxy[ts] = FundingEvent(ts, 0.0, None, coverage_gap=True)
    return actual, proxy, fallback_count


def _segments(bars: list[Bar], duration_ms: int) -> list[list[Bar]]:
    return r14._segments(bars, duration_ms)[0]


def _bos_variants(segment: list[Bar], symbol: str) -> tuple[
        list[ZoneEvent], list[ZoneEvent], list[ZoneEvent], dict[str, int]]:
    baseline, eligible_single, cluster = [], [], []
    rejected: Counter[str] = Counter()
    for old in r4_zones(segment, "bos_origin"):
        i = old.signal_index
        bos_ts = segment[i].timestamp
        bos_id = f"{symbol}|{bos_ts}|{old.direction}"
        base_span = ZoneEvent(i, old.direction, old.low, old.high, old.atr_at_signal,
                              bos_id, segment[old.origin_index].timestamp,
                              segment[old.origin_index].timestamp)
        baseline.append(base_span)
        candidate, reason = _three_bar_zone(segment, old, symbol)
        if candidate is None:
            rejected[reason] += 1
            continue
        eligible_single.append(base_span)
        cluster.append(candidate)
    return baseline, eligible_single, cluster, rejected


def _three_bar_zone(segment: list[Bar], old_zone, symbol: str) -> tuple[ZoneEvent | None, str]:
    index = old_zone.signal_index
    if index < 3:
        return None, "insufficient_pre_bos_bars"
    prior = segment[index - 3:index]
    if any(not bar.complete for bar in prior):
        return None, "incomplete_pre_bos_bar"
    if any(b.timestamp - a.timestamp != FOUR_HOUR_MS for a, b in zip(prior, prior[1:])):
        return None, "pre_bos_gap"
    opposite = all(bar.close < bar.open if old_zone.direction == "long"
                   else bar.close > bar.open for bar in prior)
    if not opposite:
        return None, "not_three_opposite_bars"
    bos_id = f"{symbol}|{segment[index].timestamp}|{old_zone.direction}"
    return ZoneEvent(index, old_zone.direction,
                     min(bar.low for bar in prior), max(bar.high for bar in prior),
                     old_zone.atr_at_signal, bos_id,
                     prior[0].timestamp, prior[-1].timestamp), "eligible"


def _setup(zone: ZoneEvent, bars: list[Bar], touch_index: int,
           delay_bars: int = 0) -> tuple[Setup | None, str]:
    entry_index = touch_index + 1 + delay_bars
    if entry_index >= len(bars) or not bars[entry_index].complete:
        return None, "right_censored_setup"
    if delay_bars == 0:
        return r14._make_setup(zone, bars[touch_index], bars[entry_index], touch_index)
    touch = bars[touch_index]
    midpoint = (zone.low + zone.high) / 2
    if zone.direction == "long":
        if touch.low <= zone.low:
            return None, "invalidated"
        if touch.close <= midpoint:
            return None, "midpoint_failed"
        stop = zone.low - STOP_ATR * zone.atr_at_signal
    else:
        if touch.high >= zone.high:
            return None, "invalidated"
        if touch.close >= midpoint:
            return None, "midpoint_failed"
        stop = zone.high + STOP_ATR * zone.atr_at_signal
    entry = bars[entry_index].open
    if (zone.direction == "long" and entry <= zone.low) or (
            zone.direction == "short" and entry >= zone.high):
        return None, "entry_gapped_past_zone"
    risk = entry - stop if zone.direction == "long" else stop - entry
    if risk <= 0:
        return None, "nonpositive_risk"
    target = entry + TARGET_R * risk if zone.direction == "long" else entry - TARGET_R * risk
    return Setup(zone, entry_index, entry, stop, target), "setup"


def _simulate_segment(bars: list[Bar], funding_actual: dict[int, FundingEvent],
                      funding_proxy: dict[int, FundingEvent], zones: dict[int, ZoneEvent],
                      *, fee: float = 4.0, slip: float = 2.0,
                      delay: int = 0) -> tuple[list[dict[str, object]], dict[str, int]]:
    audit = {key: 0 for key in (
        "zones", "first_touches", "midpoint_failures", "invalidated_zones",
        "expired_zones", "invalid_setups", "right_censored_setups",
        "right_censored_trades", "superseding_zones_dropped", "funding_unscorable_trades",
    )}
    audit["zones"] = len(zones)
    funding_a = common._funding_by_timestamp(bars, funding_actual, HOUR_MS)
    funding_p = common._funding_by_timestamp(bars, funding_proxy, HOUR_MS)
    events: list[dict[str, object]] = []
    active = None
    i = 0
    while i < len(bars):
        new_zone = zones.get(i)
        if active is None:
            if new_zone is not None:
                active = new_zone
            i += 1
            continue
        if new_zone is not None and new_zone.bos_id != active.bos_id:
            audit["superseding_zones_dropped"] += 1
        age = i - active.signal_index
        if age > 24:
            audit["expired_zones"] += 1
            active = None
            continue
        if age == 0:
            i += 1
            continue
        bar = bars[i]
        invalid = bar.low <= active.low if active.direction == "long" else bar.high >= active.high
        overlaps = bar.low <= active.high and bar.high >= active.low
        if invalid:
            audit["invalidated_zones"] += 1
            active = None
            i += 1
            continue
        if not overlaps:
            i += 1
            continue
        audit["first_touches"] += 1
        setup, reason = _setup(active, bars, i, delay)
        if setup is None:
            if reason == "right_censored_setup":
                audit["right_censored_setups"] += 1
            elif reason == "midpoint_failed":
                audit["midpoint_failures"] += 1
            else:
                audit["invalid_setups"] += 1
            active = None
            i += 1
            continue
        kwargs = dict(max_holding_bars=MAX_HOLD_BARS, bar_duration_ms=HOUR_MS,
                      funding_order_policy="fail_closed")
        actual_trade = simulate_trade(bars, setup, funding=funding_a, fee_bps_per_side=fee,
                                      slippage_bps_per_side=slip, **kwargs)
        proxy_trade = simulate_trade(bars, setup, funding=funding_p, fee_bps_per_side=fee,
                                     slippage_bps_per_side=slip, **kwargs)
        if actual_trade is None:
            audit["right_censored_trades"] += 1
            events.append(_event_record(active, setup, None, None, bars,
                                        "right_censored", delay))
            active = None
            i += 1
            continue
        if actual_trade.net_return is None:
            audit["funding_unscorable_trades"] += 1
        events.append(_event_record(active, setup, actual_trade, proxy_trade, bars,
                                    "completed", delay))
        for skipped_index in range(setup.entry_index,
                                   min(actual_trade.exit_index, len(bars) - 1) + 1):
            skipped_zone = zones.get(skipped_index)
            if skipped_zone is not None and skipped_zone.bos_id != active.bos_id:
                audit["superseding_zones_dropped"] += 1
        active = None
        i = max(i + 1, actual_trade.exit_index + 1)
    return events, audit


def _event_record(zone: ZoneEvent, setup: Setup, actual: Trade | None,
                  proxy: Trade | None, bars: list[Bar], status: str,
                  delay: int) -> dict[str, object]:
    entry_ts = bars[setup.entry_index].timestamp
    return {
        "bos_id": zone.bos_id, "entry_ms": entry_ts,
        "signal_ms": entry_ts - delay * HOUR_MS,
        "symbol": zone.bos_id.split("|")[0], "direction": zone.direction,
        "origin_start_ms": zone.origin_start_ms, "origin_end_ms": zone.origin_end_ms,
        "zone_width_pct": (zone.high - zone.low) / ((zone.high + zone.low) / 2),
        "status": status,
        "m2": int(actual is not None and actual.exit_reason == "target"),
        "net_actual": actual.net_return if actual is not None else None,
        "net_proxy": proxy.net_return if proxy is not None else None,
        "exit_reason": actual.exit_reason if actual is not None else "right_censored",
    }


def _simulate_variant(symbol: str, bars_1h: list[Bar], bars_4h: list[Bar],
                      funding_actual: dict[int, FundingEvent], funding_proxy: dict[int, FundingEvent],
                      period_start: int, period_end: int, variant: str,
                      *, fee: float = 4.0, slip: float = 2.0,
                      delay: int = 0) -> tuple[list[dict[str, object]], dict[str, int]]:
    total_events: list[dict[str, object]] = []
    totals: dict[str, int] = defaultdict(int)
    seg1h = _segments(bars_1h, HOUR_MS)
    seg4h = _segments(bars_4h, FOUR_HOUR_MS)
    index_by_start = [{bar.timestamp: index for index, bar in enumerate(segment)}
                      for segment in seg1h]
    mapped_by_segment: list[dict[int, ZoneEvent]] = [dict() for _ in seg1h]
    unaligned = 0
    for four_hour_segment in seg4h:
        all_zones, eligible_single, cluster, rejected = _bos_variants(four_hour_segment, symbol)
        if variant == "C":
            for reason, count in rejected.items():
                totals[f"eligibility_reject_{reason}"] += count
        selected = {"A": all_zones, "B": eligible_single, "C": cluster}[variant]
        for zone in selected:
            activation = int(zone.bos_id.split("|")[1]) + FOUR_HOUR_MS
            if not period_start <= activation < period_end:
                continue
            target = next((j for j, lookup in enumerate(index_by_start)
                           if activation in lookup), None)
            if target is None:
                unaligned += 1
                continue
            activation_index = index_by_start[target][activation]
            mapped_by_segment[target][activation_index] = ZoneEvent(
                activation_index, zone.direction, zone.low, zone.high,
                zone.atr_at_signal, zone.bos_id, zone.origin_start_ms, zone.origin_end_ms,
            )
    totals["unaligned_zones"] += unaligned
    for segment, zone_map in zip(seg1h, mapped_by_segment):
        bounded_segment = [bar for bar in segment if bar.timestamp < period_end]
        if not bounded_segment:
            continue
        events, audit = _simulate_segment(bounded_segment, funding_actual, funding_proxy, zone_map,
                                          fee=fee, slip=slip, delay=delay)
        total_events.extend(events)
        for key, value in audit.items():
            totals[key] += value
    return total_events, dict(totals)


def _metric_summary(events: list[dict[str, object]], audit: dict[str, int]) -> dict[str, object]:
    n_m2 = len(events)
    hits = sum(int(event["m2"]) for event in events)
    actual = [float(e["net_actual"]) for e in events if e["net_actual"] is not None]
    proxy = [float(e["net_proxy"]) for e in events if e["net_proxy"] is not None]
    actual_stats, proxy_stats = trade_metrics(actual), trade_metrics(proxy)
    actual_pf = _json_profit_factor(actual_stats.profit_factor)
    screen = {
        "m2_sample_pass": n_m2 >= 200,
        "m2_rate_pass": bool(n_m2 and hits / n_m2 >= 0.75),
        "actual_mark_net_sample_pass": len(actual) >= 200,
        "actual_mark_ev_pass": bool(actual_stats.expectancy_bps is not None
                                     and actual_stats.expectancy_bps >= 15.0),
        "actual_mark_pf_pass": bool(isinstance(actual_pf, (int, float))
                                     and math.isfinite(actual_pf) and actual_pf >= 1.30),
    }
    screen["m2_screen_pass"] = screen["m2_sample_pass"] and screen["m2_rate_pass"]
    screen["actual_mark_net_screen_pass"] = all(
        screen[key] for key in ("actual_mark_net_sample_pass", "actual_mark_ev_pass",
                                "actual_mark_pf_pass")
    )
    return {
        "m2_n": n_m2, "m2_hits": hits,
        "m2_rate": hits / n_m2 if n_m2 else None,
        "m2_wilson_lower_95": wilson_lower(hits, n_m2) if n_m2 else None,
        "actual_mark_net_n": len(actual), "actual_mark_ev_bp": actual_stats.expectancy_bps,
        "actual_mark_pf": actual_pf,
        "proxy_inclusive_net_n": len(proxy), "proxy_inclusive_ev_bp": proxy_stats.expectancy_bps,
        "proxy_inclusive_pf": _json_profit_factor(proxy_stats.profit_factor),
        "fixed_exploratory_screen": screen,
        "audit": audit,
    }


def _json_profit_factor(value: float | None) -> float | str | None:
    if value is None or math.isfinite(value):
        return value
    if value == math.inf:
        return "unbounded_no_losses"
    raise ValueError("profit factor is non-finite")


def _month_block_bootstrap(events_by_variant: dict[str, list[dict[str, object]]],
                           *, replicates: int = 10_000, seed: int = 50_050) -> dict[str, object]:
    rng = np.random.default_rng(seed)
    block_ms = 30 * 86_400_000
    blocks = int(math.ceil((CUTOFF_MS - OOS_START_MS) / block_ms))
    grouped = {name: defaultdict(list) for name in events_by_variant}
    for name, events in events_by_variant.items():
        for event in events:
            block = int((int(event["entry_ms"]) - OOS_START_MS) // block_ms)
            grouped[name][block].append(event)
    output = {"replicates": replicates, "seed": seed, "block_days": 30,
              "same_blocks_across_variants": True, "contrasts": {}}
    for control in ("A", "B"):
        m2_deltas, ev_deltas = [], []
        for _ in range(replicates):
            sampled = rng.integers(0, blocks, size=blocks)
            metrics = {}
            for name in (control, "C"):
                sample = [event for block in sampled for event in grouped[name].get(int(block), [])]
                m2_n = len(sample)
                m2_rate = sum(int(e["m2"]) for e in sample) / m2_n if m2_n else None
                net = [float(e["net_actual"]) for e in sample if e["net_actual"] is not None]
                ev = sum(net) / len(net) if net else None
                metrics[name] = (m2_rate, ev)
            if metrics["C"][0] is not None and metrics[control][0] is not None:
                m2_deltas.append(metrics["C"][0] - metrics[control][0])
            if metrics["C"][1] is not None and metrics[control][1] is not None:
                ev_deltas.append((metrics["C"][1] - metrics[control][1]) * 10_000)
        output["contrasts"][f"C_minus_{control}"] = {
            "m2_delta_95pct": _percentile_interval(m2_deltas),
            "actual_mark_ev_delta_bp_95pct": _percentile_interval(ev_deltas),
            "valid_m2_replicates": len(m2_deltas), "valid_ev_replicates": len(ev_deltas),
        }
    return output


def _percentile_interval(values: list[float]) -> list[float] | None:
    if not values:
        return None
    return [float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))]


def _write_new_json(root: Path, rel: Path, payload: dict[str, object]) -> Path:
    path = require_within_trading_data(root / rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = create_exclusive_data_file(path)
    raw = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n"
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return path


def _claim_one_shot(root: Path) -> Path:
    output = require_within_trading_data(root / OUT_REL)
    result_path = require_within_trading_data(output / "R50_OOS_RESULT.json")
    claim_path = require_within_trading_data(output / "R50_OOS_CLAIM.lock")
    if result_path.exists():
        raise FileExistsError("one-shot R50 result already exists")
    fd = create_exclusive_data_file(claim_path)
    with os.fdopen(fd, "wb") as claim:
        claim.write(b"R50 one-shot run claimed before market-row parsing\n")
        claim.flush()
        os.fsync(claim.fileno())
    return claim_path


def _verify_source_hashes() -> dict[str, str]:
    source_hash_path = require_within_repository(SOURCE_HASHES)
    with source_hash_path.open(encoding="utf-8") as stream:
        expected = json.load(stream)
    if not isinstance(expected, dict) or set(expected) != set(SOURCE_FILES):
        raise ValueError("source hash artifact must contain the exact frozen file set")
    if any(not isinstance(value, str) or len(value) != 64
           or any(char not in "0123456789abcdef" for char in value)
           for value in expected.values()):
        raise ValueError("source hash artifact contains an invalid SHA-256")
    actual = {}
    for relative, wanted in expected.items():
        path = require_within_repository(REPO / relative)
        digest = _file_sha256(path)
        if digest != wanted:
            raise RuntimeError(f"source hash mismatch: {relative}")
        actual[relative] = digest
    return actual


def main() -> None:
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    source_hashes = _verify_source_hashes()
    manifest, fingerprints = _manifest_subset(root)
    hash_stats = _verify_frozen_files(root, manifest)
    output = require_within_trading_data(root / OUT_REL)
    output.mkdir(parents=True, exist_ok=True)
    _claim_one_shot(root)
    all_events = {name: [] for name in ("A", "B", "C", "C_cost2", "C_delay1")}
    audits = {name: defaultdict(int) for name in all_events}
    train_events = {name: [] for name in ("A", "B", "C")}
    train_audits = {name: defaultdict(int) for name in train_events}
    symbol_stats = {}
    regime_reference = None
    symbol_order = ("BTCUSDT",) + tuple(symbol for symbol in SYMBOLS if symbol != "BTCUSDT")
    for symbol in symbol_order:
        settlements = _read_funding(root, symbol, manifest)
        marks, mark_times = _read_marks(root, symbol, manifest, settlements)
        needed_prices = {ts - ts % MINUTE_MS - MINUTE_MS for ts, _, _ in settlements
                         if DATA_START_MS <= ts - ts % MINUTE_MS - MINUTE_MS < CUTOFF_MS}
        missing_mark_times = needed_prices - set(marks)
        bars_1h, bars_4h, fallback, stats = _read_symbol_bars(
            root, symbol, manifest, missing_mark_times)
        funding_actual, funding_proxy, fallback_count = _make_funding_maps(
            settlements, marks, fallback)
        symbol_stats[symbol] = {**stats, "funding_rows": len(settlements),
                                "mark_rows_used": len(marks), "mark_fallback_events": fallback_count}
        if symbol == "BTCUSDT":
            regime_reference = _btc_regimes(bars_4h)
        for variant in ("A", "B", "C"):
            events, audit = _simulate_variant(symbol, bars_1h, bars_4h, funding_actual,
                                              funding_proxy, DATA_START_MS, OOS_START_MS,
                                              variant)
            train_events[variant].extend(events)
            for key, value in audit.items():
                train_audits[variant][key] += value
        variants = {"A": ("A", 4.0, 2.0, 0), "B": ("B", 4.0, 2.0, 0),
                    "C": ("C", 4.0, 2.0, 0), "C_cost2": ("C", 8.0, 4.0, 0),
                    "C_delay1": ("C", 4.0, 2.0, 1)}
        for label, (variant, fee, slip, delay) in variants.items():
            events, audit = _simulate_variant(symbol, bars_1h, bars_4h, funding_actual,
                                              funding_proxy, OOS_START_MS, CUTOFF_MS,
                                              variant, fee=fee, slip=slip, delay=delay)
            all_events[label].extend(events)
            for key, value in audit.items():
                audits[label][key] += value
        del bars_1h, bars_4h, marks, fallback, funding_actual, funding_proxy, settlements
    summaries = {name: _metric_summary(events, dict(audits[name]))
                 for name, events in all_events.items()}
    train_summaries = {name: _metric_summary(events, dict(train_audits[name]))
                       for name, events in train_events.items()}
    _attach_year_symbol_regime(summaries, all_events, regime_reference)
    _attach_year_symbol_regime(train_summaries, train_events, regime_reference)
    bootstrap = _month_block_bootstrap({k: all_events[k] for k in ("A", "B", "C")})
    payload = {
        "experiment": "R50-UM-THREE-BAR-ORIGIN-CLUSTER",
        "status": "exploratory_oos_completed_not_g_or_core",
        "window": {"start_ms": DATA_START_MS, "oos_start_ms": OOS_START_MS,
                   "cutoff_exclusive_ms": CUTOFF_MS},
        "symbols": list(SYMBOLS), "cohort_sha256": "be398e605a07328080186e5b8c643b1f8a63f6727ce097cd8a6f063d386eb8f3",
        "manifest_fingerprints": fingerprints, "hash_preflight": hash_stats,
        "source_hashes": source_hashes, "symbol_input_audit": symbol_stats,
        "train_diagnostic_only": train_summaries,
        "summaries": summaries, "bootstrap": bootstrap,
        "events": all_events,
        "limitations": ["Official Binance object checksums and source-to-local transformation lineage were not verified.",
                        "No 2018 input; 23 symbols only; not G/core eligible.",
                        "Shared trial ledger was not accessed; no global multiple-test adjustment."],
    }
    result = _write_new_json(root, OUT_REL / "R50_OOS_RESULT.json", payload)
    print(json.dumps({"result_path": str(result), "summaries": summaries,
                      "bootstrap": bootstrap}, indent=2, sort_keys=True, allow_nan=False))


def _btc_regimes(bars: list[Bar]) -> dict[int, str]:
    if not bars:
        return {}
    closes = pd.Series([bar.close for bar in bars], dtype="float64")
    ema = closes.ewm(span=200, adjust=False).mean().tolist()
    return {bar.timestamp + FOUR_HOUR_MS: ("up" if bar.close >= ema[i] else "down")
            for i, bar in enumerate(bars)}


def _attach_year_symbol_regime(summaries: dict[str, dict[str, object]],
                               events_by_variant: dict[str, list[dict[str, object]]],
                               regime_by_close: dict[int, str] | None) -> None:
    regime_by_close = regime_by_close or {}
    close_times = sorted(regime_by_close)
    for label, events in events_by_variant.items():
        grouped: dict[str, list[dict[str, object]]] = defaultdict(list)
        for event in events:
            ts = int(event["entry_ms"])
            grouped[f"symbol:{event['symbol']}"].append(event)
            grouped[f"year:{datetime.fromtimestamp(ts / 1000, timezone.utc).year}"] .append(event)
            regime_index = bisect_right(close_times, int(event["signal_ms"])) - 1
            regime = regime_by_close[close_times[regime_index]] if regime_index >= 0 else "unclassified"
            grouped[f"btc_4h_ema200:{regime}"].append(event)
        summaries[label]["by_symbol_year_regime"] = {
            key: _simple_event_metrics(values) for key, values in sorted(grouped.items())
        }


def _simple_event_metrics(events: list[dict[str, object]]) -> dict[str, object]:
    n = len(events)
    hits = sum(int(event["m2"]) for event in events)
    returns = [float(event["net_actual"]) for event in events if event["net_actual"] is not None]
    return {"n": n, "m2": hits / n if n else None,
            "actual_mark_net_n": len(returns),
            "actual_mark_ev_bp": sum(returns) / len(returns) * 10_000 if returns else None}


if __name__ == "__main__":
    main()
