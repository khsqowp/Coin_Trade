#!/usr/bin/env python3
"""Rebuild UTC minute bars from checksum-verified Binance Spot trades.

Offline only. Inputs and outputs are restricted to Coin_Trade/trading_data.
Original archives and Kline files are never modified.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
from research_paths import require_trading_data_dir, require_within_trading_data

ROOT = Path(__file__).resolve().parents[3]
SYMBOLS = ("BTCUSDT", "ETHUSDT", "BNBUSDT", "LTCUSDT")
YEAR = 2018
MONTHS = tuple(range(1, 13))
MIN_FREE_BYTES = 40 * 1024**3
TRADE_REL = Path("cache/spot_trade_reconstruction_2018")
KLINE_REL = Path("external/crypto/binance/spot_klines_1m")
OUTPUT_REL = TRADE_REL / "canonical_utc"
ETH_MAY_SHA256 = "821268078851971bc2b6461117266c78a06a6191f09ff6c35366fb785eb95889"
ETH_MAY_ID_MIN = 22_941_104
ETH_MAY_ID_MAX = 26_937_868
ETH_MAY_RAW_ROWS = 4_045_765
ETH_MAY_UNIQUE_ROWS = 3_996_765
ETH_MAY_DUPLICATE_ROWS = 49_000
FIELDS = (
    "open_time", "open", "high", "low", "close", "volume", "close_time",
    "quote_volume", "count", "taker_buy_volume", "taker_buy_quote_volume", "ignore",
)
SCHEMA = pa.schema([
    ("open_time", pa.int64()), ("open", pa.float64()), ("high", pa.float64()),
    ("low", pa.float64()), ("close", pa.float64()), ("volume", pa.float64()),
    ("close_time", pa.int64()), ("quote_volume", pa.float64()), ("count", pa.int64()),
    ("taker_buy_volume", pa.float64()), ("taker_buy_quote_volume", pa.float64()),
    ("ignore", pa.int64()),
])


def data_root_from_env() -> Path:
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def ensure_space() -> None:
    data_root = data_root_from_env()
    if shutil.disk_usage(data_root).free < MIN_FREE_BYTES:
        raise RuntimeError("Stopped: free disk space is below 40 GiB")


def prepare_output_directory(data_root: Path, run_id: str) -> Path:
    output_parent = require_within_trading_data(data_root / OUTPUT_REL)
    output_parent.mkdir(parents=True, exist_ok=True)
    output_parent = require_within_trading_data(output_parent)
    output_dir = require_within_trading_data(output_parent / run_id)
    output_dir.mkdir(exist_ok=False)
    return output_dir


def file_sha256(path: Path) -> str:
    path = require_within_trading_data(path)
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_archives(data_root: Path) -> dict[str, str]:
    archive_root = data_root / TRADE_REL
    hashes: dict[str, str] = {}
    for symbol in SYMBOLS:
        for month in MONTHS:
            name = f"{symbol}-trades-{YEAR}-{month:02d}.zip"
            archive = require_within_trading_data(archive_root / name)
            sidecar = require_within_trading_data(archive_root / f"{name}.CHECKSUM")
            if not archive.is_file() or not sidecar.is_file():
                raise FileNotFoundError(f"Missing source archive or checksum: {name}")
            expected = sidecar.read_text().strip().split()[0]
            actual = file_sha256(archive)
            if actual != expected:
                raise ValueError(f"Official SHA-256 mismatch: {name}")
            hashes[name] = actual
    if len(hashes) != len(SYMBOLS) * len(MONTHS):
        raise ValueError(f"Expected 48 verified archives, found {len(hashes)}")
    return hashes


class Aggregate:
    """Accumulate one interval while keeping floating-point sums stable."""

    def __init__(self) -> None:
        self.open: float | None = None
        self.high = -math.inf
        self.low = math.inf
        self.close: float | None = None
        self.count = 0
        self.volume = self.volume_c = 0.0
        self.quote = self.quote_c = 0.0
        self.buy_volume = self.buy_volume_c = 0.0
        self.buy_quote = self.buy_quote_c = 0.0

    @staticmethod
    def add_sum(total: float, comp: float, value: float) -> tuple[float, float]:
        adjusted = value - comp
        updated = total + adjusted
        return updated, (updated - total) - adjusted

    def add(self, price: float, qty: float, quote: float, taker_buy: bool) -> None:
        if self.open is None:
            self.open = price
        self.high = max(self.high, price)
        self.low = min(self.low, price)
        self.close = price
        self.volume, self.volume_c = self.add_sum(self.volume, self.volume_c, qty)
        self.quote, self.quote_c = self.add_sum(self.quote, self.quote_c, quote)
        if taker_buy:
            self.buy_volume, self.buy_volume_c = self.add_sum(
                self.buy_volume, self.buy_volume_c, qty
            )
            self.buy_quote, self.buy_quote_c = self.add_sum(
                self.buy_quote, self.buy_quote_c, quote
            )
        self.count += 1

    def output_row(self, open_time: int) -> tuple[int | float, ...]:
        if self.open is None or self.close is None:
            raise ValueError("Cannot emit an empty aggregate")
        return (
            open_time, self.open, self.high, self.low, self.close, self.volume,
            open_time + 59_999, self.quote, self.count, self.buy_volume, self.buy_quote, 0,
        )


class ExactDuplicateFilter:
    """Allowlist only the independently audited ETH May duplicate block."""

    def __init__(self) -> None:
        self.range_size = ETH_MAY_ID_MAX - ETH_MAY_ID_MIN + 1
        self.seen = bytearray((self.range_size + 7) // 8)
        self.digests = bytearray(self.range_size * 16)
        self.raw_rows = 0
        self.unique_rows = 0
        self.duplicate_rows = 0

    def keep(self, record: list[str]) -> bool:
        trade_id = int(record[0])
        index = trade_id - ETH_MAY_ID_MIN
        if not 0 <= index < self.range_size:
            raise ValueError(f"ETH May trade ID outside audited range: {trade_id}")
        digest = hashlib.blake2b(",".join(record).encode(), digest_size=16).digest()
        slot, mask = index // 8, 1 << (index % 8)
        self.raw_rows += 1
        if self.seen[slot] & mask:
            self.duplicate_rows += 1
            start = index * 16
            if self.digests[start : start + 16] != digest:
                raise ValueError(f"Conflicting ETH May duplicate ID: {trade_id}")
            return False
        self.seen[slot] |= mask
        start = index * 16
        self.digests[start : start + 16] = digest
        self.unique_rows += 1
        return True

    def finish(self) -> dict[str, int]:
        missing = self.range_size - self.unique_rows
        actual = (self.raw_rows, self.unique_rows, self.duplicate_rows, missing)
        expected = (
            ETH_MAY_RAW_ROWS,
            ETH_MAY_UNIQUE_ROWS,
            ETH_MAY_DUPLICATE_ROWS,
            0,
        )
        if actual != expected:
            raise ValueError(f"ETH May duplicate audit counts changed: {actual}")
        return {
            "raw_rows": self.raw_rows,
            "unique_rows": self.unique_rows,
            "exact_duplicate_rows_removed": self.duplicate_rows,
            "missing_ids_in_audited_range": missing,
            "conflicting_duplicate_ids": 0,
        }


class SourceWindowAudit:
    """Compare trades with the exact windows named by source Kline open_time."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.times = [int(row["open_time"]) for row in rows]
        if any(a >= b for a, b in zip(self.times, self.times[1:])):
            raise ValueError("Source Kline times are not strictly increasing")
        if any(b - a < 60_000 for a, b in zip(self.times, self.times[1:])):
            raise ValueError("Source Kline 60-second windows overlap")
        self.index = 0
        self.aggregate: Aggregate | None = None
        self.metrics: Counter[str] = Counter()
        self.uncovered_trade_rows = 0

    @staticmethod
    def equal(a: float, b: float) -> bool:
        return math.isclose(a, b, rel_tol=1e-10, abs_tol=1e-8)

    def _finish_row(self) -> None:
        local = self.rows[self.index]
        agg = self.aggregate
        if agg is None:
            if int(local["count"]) != 0:
                self.metrics["local_nonzero_without_trade"] += 1
            for field in ("volume", "quote_volume", "taker_buy_volume", "taker_buy_quote_volume"):
                if float(local[field]) != 0.0:
                    self.metrics[f"{field}_without_trade"] += 1
            return
        if int(local["count"]) != agg.count:
            self.metrics["count"] += 1
        expected = {
            "open": agg.open, "high": agg.high, "low": agg.low, "close": agg.close,
            "volume": agg.volume, "quote_volume": agg.quote,
            "taker_buy_volume": agg.buy_volume, "taker_buy_quote_volume": agg.buy_quote,
        }
        for field, value in expected.items():
            if value is None or not self.equal(float(local[field]), float(value)):
                self.metrics[field] += 1

    def add(self, timestamp: int, price: float, qty: float, quote: float, taker_buy: bool) -> None:
        while self.index < len(self.rows) and timestamp >= self.times[self.index] + 60_000:
            self._finish_row()
            self.index += 1
            self.aggregate = None
        if (
            self.index < len(self.rows)
            and self.times[self.index] <= timestamp < self.times[self.index] + 60_000
        ):
            if self.aggregate is None:
                self.aggregate = Aggregate()
            self.aggregate.add(price, qty, quote, taker_buy)
        else:
            self.uncovered_trade_rows += 1

    def finish(self) -> tuple[dict[str, int], int]:
        while self.index < len(self.rows):
            self._finish_row()
            self.index += 1
            self.aggregate = None
        return dict(self.metrics), self.uncovered_trade_rows


class SymbolStream:
    def __init__(self, writer: pq.ParquetWriter) -> None:
        self.writer = writer
        self.columns: dict[str, list[int | float]] = {field: [] for field in FIELDS}
        self.rows: list[tuple[int | float, ...]] = []
        self.utc_minute: int | None = None
        self.utc_aggregate: Aggregate | None = None
        self.first_minute: int | None = None
        self.last_minute: int | None = None
        self.output_rows = 0
        self.internal_missing_minutes = 0
        self.gap_segments = 0
        self.max_gap = 0
        self.last_id: int | None = None
        self.last_time: int | None = None
        self.first_id: int | None = None
        self.first_time: int | None = None
        self.id_gaps = 0
        self.id_reversals = 0
        self.time_reversals = 0
        self.outside_month = 0
        self.trade_rows = 0

    def accept(
        self,
        record: list[str],
        source_audit: SourceWindowAudit,
        month_start: int,
        month_end: int,
    ) -> None:
        if len(record) != 7:
            raise ValueError(f"Expected 7 trade fields; got {len(record)}")
        trade_id = int(record[0])
        price, qty, quote = float(record[1]), float(record[2]), float(record[3])
        timestamp = int(record[4])
        maker_text = record[5].strip().lower()
        if maker_text not in {"true", "false"}:
            raise ValueError(f"Invalid buyer-is-maker flag: {record[5]!r}")
        if (
            not all(math.isfinite(value) for value in (price, qty, quote))
            or price <= 0
            or qty < 0
            or quote < 0
        ):
            raise ValueError("Invalid trade price or quantity")
        if self.first_id is None:
            self.first_id, self.first_time = trade_id, timestamp
        if self.last_id is not None:
            if self.last_time is None:
                raise RuntimeError("Trade stream timestamp state is inconsistent")
            if trade_id > self.last_id + 1:
                self.id_gaps += trade_id - self.last_id - 1
            if trade_id <= self.last_id:
                self.id_reversals += 1
            if timestamp < int(self.last_time):
                self.time_reversals += 1
        if not month_start <= timestamp < month_end:
            self.outside_month += 1
        self.last_id, self.last_time = trade_id, timestamp
        self.trade_rows += 1
        source_audit.add(timestamp, price, qty, quote, maker_text == "false")
        self._accept_utc(timestamp, price, qty, quote, maker_text == "false")

    def _flush_utc(self) -> None:
        if self.utc_minute is None or self.utc_aggregate is None:
            return
        self.rows.append(self.utc_aggregate.output_row(self.utc_minute))
        self.output_rows += 1
        if len(self.rows) >= 20_000:
            self.write_rows()

    def _accept_utc(
        self, timestamp: int, price: float, qty: float, quote: float, taker_buy: bool
    ) -> None:
        minute = timestamp // 60_000 * 60_000
        if self.utc_minute is None:
            self.utc_minute, self.utc_aggregate = minute, Aggregate()
            self.first_minute = minute
        elif minute != self.utc_minute:
            self._flush_utc()
            gap = (minute - self.utc_minute) // 60_000 - 1
            if gap > 0:
                self.internal_missing_minutes += gap
                self.gap_segments += 1
                self.max_gap = max(self.max_gap, gap)
            self.utc_minute, self.utc_aggregate = minute, Aggregate()
        self.last_minute = minute
        if self.utc_aggregate is None:
            raise RuntimeError("UTC aggregate state was not initialized")
        self.utc_aggregate.add(price, qty, quote, taker_buy)

    def write_rows(self) -> None:
        if not self.rows:
            return
        ensure_space()
        for row in self.rows:
            for field, value in zip(FIELDS, row):
                self.columns[field].append(value)
        table = pa.Table.from_pydict(self.columns, schema=SCHEMA)
        self.writer.write_table(table, row_group_size=len(self.rows))
        self.rows.clear()
        for values in self.columns.values():
            values.clear()
        ensure_space()

    def finish(self) -> dict[str, int | None]:
        if self.time_reversals:
            raise ValueError("Trade timestamps reversed; refusing to publish unordered UTC bars")
        self._flush_utc()
        self.write_rows()
        return {
            "trade_rows": self.trade_rows,
            "first_trade_id": self.first_id,
            "last_trade_id": self.last_id,
            "first_trade_time_ms": self.first_time,
            "last_trade_time_ms": self.last_time,
            "id_gaps": self.id_gaps,
            "duplicate_or_reverse_ids": self.id_reversals,
            "timestamp_reversals": self.time_reversals,
            "rows_outside_month": self.outside_month,
            "canonical_utc_trade_minutes": self.output_rows,
            "internal_utc_no_trade_minutes": self.internal_missing_minutes,
            "internal_utc_gap_segments": self.gap_segments,
            "internal_utc_max_gap_minutes": self.max_gap,
            "first_utc_trade_minute_ms": self.first_minute,
            "last_utc_trade_minute_ms": self.last_minute,
        }


def month_bounds(month: int) -> tuple[int, int]:
    start = int(datetime(YEAR, month, 1, tzinfo=timezone.utc).timestamp() * 1000)
    end_dt = (
        datetime(YEAR + 1, 1, 1, tzinfo=timezone.utc)
        if month == 12
        else datetime(YEAR, month + 1, 1, tzinfo=timezone.utc)
    )
    return start, int(end_dt.timestamp() * 1000)


def process_month(
    data_root: Path,
    symbol: str,
    month: int,
    stream: SymbolStream,
    repair_verified_eth_may_duplicates: bool,
) -> dict[str, Any]:
    key = f"{YEAR}-{month:02d}"
    archive = require_within_trading_data(
        data_root / TRADE_REL / f"{symbol}-trades-{key}.zip"
    )
    kline = require_within_trading_data(data_root / KLINE_REL / symbol / f"{key}.parquet")
    source_rows = pq.read_table(kline).to_pylist()
    source_audit = SourceWindowAudit(source_rows)
    duplicate_filter = None
    if repair_verified_eth_may_duplicates and symbol == "ETHUSDT" and month == 5:
        if file_sha256(archive) != ETH_MAY_SHA256:
            raise ValueError("ETH May archive hash differs from the audited duplicate file")
        duplicate_filter = ExactDuplicateFilter()
    start, end = month_bounds(month)
    month_before = stream.trade_rows
    first_month_id: int | None = None
    first_month_time: int | None = None
    last_month_id: int | None = None
    last_month_time: int | None = None
    with zipfile.ZipFile(archive) as zipped:
        csv_names = [name for name in zipped.namelist() if name.endswith(".csv")]
        if len(csv_names) != 1:
            raise ValueError(f"Expected one CSV in {archive.name}; found {len(csv_names)}")
        with zipped.open(csv_names[0]) as raw, io.TextIOWrapper(
            raw, encoding="utf-8", newline=""
        ) as source:
            for record in csv.reader(source):
                if first_month_id is None:
                    first_month_id, first_month_time = int(record[0]), int(record[4])
                if duplicate_filter is not None and not duplicate_filter.keep(record):
                    continue
                stream.accept(record, source_audit, start, end)
                last_month_id, last_month_time = int(record[0]), int(record[4])
    duplicate_result = duplicate_filter.finish() if duplicate_filter is not None else None
    mismatches, uncovered = source_audit.finish()
    return {
        "trade_rows": stream.trade_rows - month_before,
        "first_trade_id": first_month_id,
        "last_trade_id": last_month_id,
        "first_trade_time_ms": first_month_time,
        "last_trade_time_ms": last_month_time,
        "source_kline_rows": len(source_rows),
        "source_first_open_time": source_audit.times[0] if source_audit.times else None,
        "source_last_open_time": source_audit.times[-1] if source_audit.times else None,
        "source_open_time_off_utc_minute": sum(
            int(row["open_time"]) % 60_000 != 0 for row in source_rows
        ),
        "source_window_uncovered_trade_rows": uncovered,
        "source_window_mismatches": mismatches,
        "exact_duplicate_repair": duplicate_result,
    }


def process_symbol(
    data_root: Path,
    symbol: str,
    output_dir: Path,
    repair_verified_eth_may_duplicates: bool,
) -> dict[str, Any]:
    output_dir = require_within_trading_data(output_dir)
    branch = ".dedup_exploratory" if repair_verified_eth_may_duplicates else ""
    output = require_within_trading_data(
        output_dir / f"{symbol}-1m-{YEAR}-utc{branch}.parquet"
    )
    unverified = require_within_trading_data(
        output_dir / f"{symbol}-1m-{YEAR}-utc{branch}.unverified.parquet"
    )
    partial = require_within_trading_data(
        output_dir / f"{symbol}-1m-{YEAR}-utc.partial.parquet"
    )
    if output.exists() or unverified.exists() or partial.exists():
        raise FileExistsError(f"Refusing to overwrite output: {output}")
    ensure_space()
    monthly: dict[str, Any] = {}
    source_mismatch_totals: Counter[str] = Counter()
    uncovered = 0
    offminute_rows = 0
    previous_source_window_end: int | None = None
    stream_summary: dict[str, Any] = {}
    stream: SymbolStream | None = None
    with pq.ParquetWriter(partial, schema=SCHEMA, compression="zstd") as writer:
        stream = SymbolStream(writer)
        for month in MONTHS:
            ensure_space()
            key = f"{YEAR}-{month:02d}"
            monthly[key] = process_month(
                data_root,
                symbol,
                month,
                stream,
                repair_verified_eth_may_duplicates,
            )
            source_first = monthly[key]["source_first_open_time"]
            source_last = monthly[key]["source_last_open_time"]
            if source_first is not None and previous_source_window_end is not None:
                if source_first < previous_source_window_end:
                    raise ValueError(f"Source Kline windows overlap at {key}")
            if source_last is not None:
                previous_source_window_end = source_last + 60_000
            offminute_rows += monthly[key]["source_open_time_off_utc_minute"]
            uncovered += monthly[key]["source_window_uncovered_trade_rows"]
            source_mismatch_totals.update(monthly[key]["source_window_mismatches"])
        stream_summary = stream.finish()
    metadata = pq.ParquetFile(partial).metadata
    if metadata.num_rows != stream_summary["canonical_utc_trade_minutes"]:
        raise ValueError(f"Output row count mismatch: {symbol}")
    internal_ok = all(stream_summary[key] == 0 for key in (
        "id_gaps", "duplicate_or_reverse_ids", "timestamp_reversals", "rows_outside_month"
    )) and all(monthly[f"{YEAR}-{month:02d}"]["trade_rows"] > 0 for month in MONTHS)
    output_path = output if internal_ok else unverified
    output_hash = file_sha256(partial)
    output_size = partial.stat().st_size
    partial.rename(output_path)
    return {
        "symbol": symbol,
        **stream_summary,
        "all_12_month_objects_nonempty": all(
            monthly[f"{YEAR}-{month:02d}"]["trade_rows"] > 0 for month in MONTHS
        ),
        "trade_stream_internal_consistency_pass": internal_ok,
        "canonical_output_status": (
            "deduplicated_exploratory_internal_consistency"
            if internal_ok and repair_verified_eth_may_duplicates
            else "verified_internal_consistency"
            if internal_ok
            else "unverified"
        ),
        "source_kline_rows": sum(item["source_kline_rows"] for item in monthly.values()),
        "source_open_time_off_utc_minute_rows": offminute_rows,
        "source_window_uncovered_trade_rows": uncovered,
        "source_window_mismatch_totals": dict(source_mismatch_totals),
        "source_kline_reconciliation_pass": (
            uncovered == 0 and not any(source_mismatch_totals.values())
        ),
        "month_details": monthly,
        "canonical_output_rows": metadata.num_rows,
        "canonical_output_bytes": output_size,
        "canonical_output_sha256": output_hash,
        "canonical_output_path": str(output_path.relative_to(data_root)),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run-id", required=True, help="Unique safe run label; prior outputs are preserved"
    )
    parser.add_argument(
        "--repair-verified-eth-may-duplicates",
        action="store_true",
        help="Exploratory branch: drop only audited identical ETHUSDT 2018-05 duplicate IDs",
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", args.run_id):
        parser.error("--run-id must be 1-64 letters, digits, dots, underscores, or hyphens")
    if args.repair_verified_eth_may_duplicates and "dedup" not in args.run_id.lower():
        parser.error("the exploratory duplicate-repair branch requires 'dedup' in --run-id")
    return args


def main() -> None:
    args = parse_args()
    data_root = data_root_from_env()
    ensure_space()
    archive_hashes = verify_archives(data_root)
    output_dir = prepare_output_directory(data_root, args.run_id)
    summaries: list[dict[str, Any]] = []
    for symbol in SYMBOLS:
        try:
            summaries.append(
                process_symbol(
                    data_root,
                    symbol,
                    output_dir,
                    args.repair_verified_eth_may_duplicates,
                )
            )
        except Exception as error:
            ensure_space()
            failure_path = require_within_trading_data(output_dir / "run_failure.json")
            failure_path.write_text(
                json.dumps(
                    {
                        "run_id": args.run_id,
                        "failed_symbol": symbol,
                        "completed_symbols": [item["symbol"] for item in summaries],
                        "error_type": type(error).__name__,
                        "error": str(error),
                    },
                    indent=2,
                    sort_keys=True,
                )
                + "\n"
            )
            raise
    ensure_space()
    archive_root = data_root / TRADE_REL
    summary = {
        "year": YEAR,
        "source": "Binance Vision Spot monthly trades",
        "repair_mode": (
            "exact_eth_2018_05_duplicate_id_exploratory"
            if args.repair_verified_eth_may_duplicates
            else "strict_original_order"
        ),
        "g_gate_pass": False,
        "archive_count": len(archive_hashes),
        "archive_zip_bytes": sum((archive_root / name).stat().st_size for name in archive_hashes),
        "archive_sha256": archive_hashes,
        "symbol_summaries": summaries,
        "interpretation": (
            "Internal consistency is not a guarantee of source completeness or a G-gate pass."
        ),
    }
    summary_path = require_within_trading_data(output_dir / "quality_summary.json")
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(
        json.dumps(
            {"summary_path": str(summary_path.relative_to(data_root)), "symbols": summaries},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
