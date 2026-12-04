"""Shared constants, fail-closed data loader, and QA guards for Lane B CR- V1 families."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import hashlib
import json
from math import isfinite
import os
from pathlib import Path
from typing import Sequence

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from research_paths import (
    require_trading_data_dir,
    require_within_repository,
    require_within_trading_data,
)

SYMBOLS_30: tuple[str, ...] = (
    "AAVEUSDT", "ADAUSDT", "APTUSDT", "ARBUSDT", "ATOMUSDT",
    "AVAXUSDT", "BCHUSDT", "BNBUSDT", "BTCUSDT", "CRVUSDT",
    "DOGEUSDT", "DOTUSDT", "ETCUSDT", "ETHUSDT", "FILUSDT",
    "HBARUSDT", "INJUSDT", "LINKUSDT", "LTCUSDT", "NEARUSDT",
    "OPUSDT", "RUNEUSDT", "SEIUSDT", "SOLUSDT", "SUIUSDT",
    "TIAUSDT", "TRXUSDT", "UNIUSDT", "WLDUSDT", "XRPUSDT",
)

TRAIN_CLOSE_MS = 1699286400000  # 2023-11-06T16:00:00Z
TRAIN_MIN_MONTH = "2020-01"     # matches GRID_START_MS = 2020-01-01T00:00:00Z (§3-1)
TRAIN_MAX_MONTH = "2023-11"
GRID_START_MS = 1577836800000  # 2020-01-01T00:00:00Z
BAR_MS = 14_400_000  # 4h
MINUTE_MS = 60_000
DAY_MS = 86_400_000
N_BARS = 8434  # 2020-01-01T00:00Z .. 2023-11-06T12:00Z (closes 16:00Z)
GRID_MS: tuple[int, ...] = tuple(GRID_START_MS + i * BAR_MS for i in range(N_BARS))
DAY_START = GRID_START_MS // DAY_MS  # 18262 (2020-01-01)
DAY_END = (TRAIN_CLOSE_MS - 1) // DAY_MS  # 19667 (2023-11-06)
N_DAYS = DAY_END - DAY_START + 1  # 1406

WARMUP_BARS = 180
MIN_UNIVERSE = 10
K_LEGS = 3
SLOT_WEIGHT = 1.0 / (2 * K_LEGS)
W_GRID: tuple[int, ...] = (6, 12, 24, 48)
H_GRID: tuple[int, ...] = (12, 24, 48)
GRID_12: tuple[tuple[int, int], ...] = tuple((w, h) for w in W_GRID for h in H_GRID)
INTERIOR_SETTINGS: frozenset[tuple[int, int]] = frozenset({(12, 24), (24, 24)})

BASE_SIDE_COST = 0.0006
STRESS_SIDE_COST = 0.0012
SEED = 20261122
N_EFF_DEFAULT = 6200
VALID_FUNDING_HOURS = frozenset({1, 2, 4, 8})
POLICIES: tuple[str, str] = ("adverse_only", "signed_strict")

PREREG_DOCS: dict[str, tuple[str, str]] = {
    "CR-SPOTFLOW-XS-V1": (
        "PREREG_CR_SPOTFLOW_XS_V1_20261204.md",
        "3cbd886c2e2417366a3aaacc08cb5b2bebd2cbe81a8d476fc1ff1ef254bfed6d",
    ),
    "CR-BASIS-XS-V1": (
        "PREREG_CR_BASIS_XS_V1_20261204.md",
        "10b186ec61cbd3c7442fbd9cb66e8d46041530fbb519e3d4690779368bddb626",
    ),
}

HERE = Path(__file__).resolve().parent


_HEX_CHARS = frozenset("0123456789abcdef")


def _is_sha256_hex(value: str | None) -> bool:
    return value is not None and len(value) == 64 and all(ch in _HEX_CHARS for ch in value)


def _compute_input_fingerprint(entries: Sequence[Sequence[object]]) -> tuple[int, str | None, str]:
    """Deterministically hash sorted unique [rel_path, size, sha256] entries and return status."""
    by_path: dict[str, list[object]] = {}
    has_incomplete = False
    for entry in entries:
        rel = str(entry[0])
        size = int(entry[1])
        digest = None if entry[2] is None else str(entry[2])
        if size < 0 or not _is_sha256_hex(digest):
            has_incomplete = True
            by_path[rel] = [rel, -1, None]
        else:
            by_path[rel] = [rel, size, digest]
    if not by_path:
        return 0, None, "empty"
    valid_entries = [by_path[k] for k in sorted(by_path) if by_path[k][2] is not None]
    if not valid_entries:
        return len(by_path), None, "incomplete_read_error"
    fp_bytes = json.dumps(valid_entries, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    digest_all = hashlib.sha256(fp_bytes).hexdigest()
    status = "incomplete_read_error" if has_incomplete else "complete"
    return len(by_path), digest_all, status


class RunInvalid(ValueError):
    """Raised when path, cutoff, or runtime QA invariants fail (triggers X5)."""

    def __init__(
        self,
        message: str,
        fp_entries: Sequence[Sequence[object]] = (),
        opened_file_count: int | None = None,
        input_fingerprint_sha256: str | None = None,
        input_fingerprint_status: str | None = None,
    ) -> None:
        super().__init__(message)
        self.fp_entries: tuple[tuple[str, int, str | None], ...] = tuple(
            (str(e[0]), int(e[1]), None if e[2] is None else str(e[2])) for e in fp_entries
        )
        computed_cnt, computed_sha, computed_status = _compute_input_fingerprint(self.fp_entries)
        self.opened_file_count = computed_cnt if opened_file_count is None else int(opened_file_count)
        self.input_fingerprint_sha256 = (
            computed_sha if input_fingerprint_sha256 is None else input_fingerprint_sha256
        )
        if input_fingerprint_status is not None:
            self.input_fingerprint_status = input_fingerprint_status
        elif computed_status == "complete":
            self.input_fingerprint_status = "partial_qa_failed"
        else:
            self.input_fingerprint_status = computed_status

    def __reduce__(self) -> tuple[object, tuple[object, ...]]:
        return (
            RunInvalid,
            (
                str(self),
                self.fp_entries,
                self.opened_file_count,
                self.input_fingerprint_sha256,
                self.input_fingerprint_status,
            ),
        )


@dataclass(frozen=True)
class FundingEventRec:
    timestamp: int
    rate: float
    mark_price: float | None
    coverage_gap: bool = False
    used_fallback: bool = False


@dataclass
class SymbolPanel:
    symbol: str
    um_complete: np.ndarray  # bool[N_BARS]
    spot_complete: np.ndarray  # bool[N_BARS]
    um_cum_complete: np.ndarray  # int32[N_BARS]
    um_exec_open: np.ndarray  # float64[N_BARS], NaN if missing
    spot_exec_open: np.ndarray  # float64[N_BARS], NaN if missing
    um_open: np.ndarray  # float64[N_BARS], complete 4h open else NaN
    um_high: np.ndarray  # float64[N_BARS], complete 4h high (max 1m high) else NaN
    um_low: np.ndarray  # float64[N_BARS], complete 4h low (min 1m low) else NaN
    um_close: np.ndarray  # float64[N_BARS], complete 4h close else NaN
    spot_open: np.ndarray  # float64[N_BARS], complete 4h open else NaN
    spot_high: np.ndarray  # float64[N_BARS], complete 4h high (max 1m high) else NaN
    spot_low: np.ndarray  # float64[N_BARS], complete 4h low (min 1m low) else NaN
    spot_close: np.ndarray  # float64[N_BARS], complete 4h close else NaN
    um_qv: np.ndarray  # float64[N_BARS]
    um_tbq: np.ndarray  # float64[N_BARS]
    spot_qv: np.ndarray  # float64[N_BARS]
    spot_tbq: np.ndarray  # float64[N_BARS]
    basis_4h: np.ndarray  # float64[N_BARS], 240-min mean ln(um_c/spot_c) else NaN
    um_bar_last_1m_ts: np.ndarray  # int64[N_BARS], -1 if no 1m bar in slot
    um_bar_last_1m_close: np.ndarray  # float64[N_BARS], NaN if no 1m bar in slot
    um_day_last_close: dict[int, float]  # utc_day -> last valid 1m close
    spot_day_last_close: dict[int, float]  # utc_day -> last valid 1m close (BTC diag)
    funding_ts: tuple[int, ...]  # sorted normalized timestamps (obs + gap)
    funding_events: tuple[FundingEventRec, ...]  # aligned with funding_ts
    cadence_transitions: int
    mark_fallback_count: int
    coverage_gap_count: int


@dataclass
class LoadedTrainData:
    symbols: tuple[str, ...]
    panels: dict[str, SymbolPanel]
    input_fingerprint_sha256: str
    opened_file_count: int
    total_cadence_transitions: int
    total_mark_fallbacks: int
    total_coverage_gaps: int
    input_fingerprint_status: str = "complete"


def verify_prereg_document(family: str) -> tuple[Path, str]:
    """Verify frozen PREREG file inside repository and exact SHA-256."""
    if family not in PREREG_DOCS:
        raise RunInvalid(f"unknown family: {family}")
    filename, expected_sha = PREREG_DOCS[family]
    doc_path = require_within_repository(HERE / filename)
    actual_sha = hashlib.sha256(doc_path.read_bytes()).hexdigest()
    if actual_sha != expected_sha:
        raise RunInvalid(f"PREREG digest mismatch for {family}: {actual_sha} != {expected_sha}")
    return doc_path, actual_sha


def _read_bytes_and_sha256(path: Path, rel: str, fp_entries: list[list[object]]) -> bytes:
    """Open file once (O_NOFOLLOW), audit-record it upon open, read bytes, and hash."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as exc:
        raise RunInvalid(f"failed to open {rel}: {exc}", fp_entries=fp_entries) from exc
    entry_idx = len(fp_entries)
    fp_entries.append([rel, -1, None])
    try:
        with os.fdopen(fd, "rb") as stream:
            raw = stream.read()
    except OSError as exc:
        raise RunInvalid(f"failed to read after open for {rel}: {exc}", fp_entries=fp_entries) from exc
    fp_entries[entry_idx] = [rel, len(raw), hashlib.sha256(raw).hexdigest()]
    return raw


def _list_train_month_files(
    root: Path, rel_dir: Path, *, min_month: str | None = None
) -> list[tuple[Path, str]]:
    directory = require_within_trading_data(root / rel_dir)
    if not directory.is_dir():
        raise RunInvalid(f"missing required directory: {rel_dir}")
    out: list[tuple[Path, str]] = []
    for path in sorted(directory.glob("????-??.parquet")):
        if (min_month is not None and path.stem < min_month) or path.stem > TRAIN_MAX_MONTH:
            continue
        safe = require_within_trading_data(path)
        out.append((safe, safe.relative_to(root).as_posix()))
    return out


def _read_parquet_checked(
    raw: bytes,
    rel: str,
    required_cols: Sequence[str],
    int_cols: Sequence[str],
    num_cols: Sequence[str],
    filters: list[tuple[object, ...]],
) -> pa.Table:
    """Validate Parquet schema and column types BEFORE applying row filters."""
    try:
        schema = pq.ParquetFile(pa.BufferReader(raw)).schema_arrow
    except Exception as exc:
        raise RunInvalid(f"invalid parquet file {rel}: {exc}") from exc
    for col in required_cols:
        if schema.get_field_index(col) < 0:
            raise RunInvalid(f"missing required column {col} in {rel}")
    for col in int_cols:
        if not pa.types.is_integer(schema.field(col).type):
            raise RunInvalid(f"non-integer {col} column in {rel}")
    for col in num_cols:
        col_type = schema.field(col).type
        if not (pa.types.is_floating(col_type) or pa.types.is_integer(col_type)):
            raise RunInvalid(f"non-numeric {col} column in {rel}")
    try:
        return pq.read_table(pa.BufferReader(raw), columns=list(required_cols), filters=filters)
    except Exception as exc:
        raise RunInvalid(f"parquet read failed for {rel}: {exc}") from exc


def _read_1m_klines_checked(
    files: Sequence[tuple[Path, str]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[list[object]]]:
    """Read and QA-validate 1m klines strictly below TRAIN_CLOSE_MS (full OHLC + volume)."""
    ot_parts, o_parts, h_parts, l_parts, c_parts, qv_parts, tbq_parts = [], [], [], [], [], [], []
    fp_entries: list[list[object]] = []
    prev_max = -1
    cols = ["open_time", "open", "high", "low", "close", "quote_volume", "taker_buy_quote_volume"]
    num_cols = ("open", "high", "low", "close", "quote_volume", "taker_buy_quote_volume")
    try:
        for path, rel in files:
            raw = _read_bytes_and_sha256(path, rel, fp_entries)
            tbl = _read_parquet_checked(
                raw, rel, cols, ("open_time",), num_cols, [("open_time", "<", TRAIN_CLOSE_MS)]
            )
            if tbl.num_rows == 0:
                continue
            ot = tbl["open_time"].to_numpy(zero_copy_only=False).astype(np.int64, copy=False)
            o = tbl["open"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
            h = tbl["high"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
            l = tbl["low"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
            c = tbl["close"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
            qv = tbl["quote_volume"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
            tbq = tbl["taker_buy_quote_volume"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
            if np.any((ot < 10**12) | (ot >= 10**14) | (ot >= TRAIN_CLOSE_MS) | ((ot % MINUTE_MS) != 0)):
                raise RunInvalid(f"invalid 1m open_time in {rel}")
            if int(ot[0]) <= prev_max or (len(ot) > 1 and np.any(ot[1:] <= ot[:-1])):
                raise RunInvalid(f"non-monotonic or duplicate open_time in {rel}")
            prev_max = int(ot[-1])
            if not (np.all(np.isfinite(o)) and np.all(np.isfinite(h)) and np.all(np.isfinite(l))
                    and np.all(np.isfinite(c)) and np.all(np.isfinite(qv)) and np.all(np.isfinite(tbq))):
                raise RunInvalid(f"non-finite OHLC/volume in {rel}")
            if np.any((o <= 0) | (h <= 0) | (l <= 0) | (c <= 0)):
                raise RunInvalid(f"non-positive OHLC in {rel}")
            if np.any((l > o) | (l > c) | (h < o) | (h < c)):
                raise RunInvalid(f"OHLC invariant violation in {rel}")
            if np.any((qv < 0) | (tbq < 0) | (tbq > qv * (1.0 + 1e-6))):
                raise RunInvalid(f"volume invariant violation in {rel}")
            ot_parts.append(ot)
            o_parts.append(o)
            h_parts.append(h)
            l_parts.append(l)
            c_parts.append(c)
            qv_parts.append(qv)
            tbq_parts.append(tbq)
    except RunInvalid as exc:
        raise RunInvalid(str(exc), fp_entries=fp_entries) from exc
    if not ot_parts:
        empty_i = np.empty(0, dtype=np.int64)
        empty_f = np.empty(0, dtype=np.float64)
        return empty_i, empty_f, empty_f, empty_f, empty_f, empty_f, empty_f, fp_entries
    return (
        np.concatenate(ot_parts),
        np.concatenate(o_parts),
        np.concatenate(h_parts),
        np.concatenate(l_parts),
        np.concatenate(c_parts),
        np.concatenate(qv_parts),
        np.concatenate(tbq_parts),
        fp_entries,
    )


def _aggregate_4h_from_1m(
    ot: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    qv: np.ndarray,
    tbq: np.ndarray,
) -> tuple[
    np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray,
    np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[int, float],
]:
    """Aggregate QA-checked 1m arrays onto fixed 4h UTC grid [GRID_START_MS, TRAIN_CLOSE_MS) with full OHLC."""
    complete = np.zeros(N_BARS, dtype=bool)
    exec_open = np.full(N_BARS, np.nan, dtype=np.float64)
    open_4h = np.full(N_BARS, np.nan, dtype=np.float64)
    high_4h = np.full(N_BARS, np.nan, dtype=np.float64)
    low_4h = np.full(N_BARS, np.nan, dtype=np.float64)
    close_4h = np.full(N_BARS, np.nan, dtype=np.float64)
    qv_4h = np.zeros(N_BARS, dtype=np.float64)
    tbq_4h = np.zeros(N_BARS, dtype=np.float64)
    last_1m_ts = np.full(N_BARS, -1, dtype=np.int64)
    last_1m_close = np.full(N_BARS, np.nan, dtype=np.float64)
    day_last_close: dict[int, float] = {}
    if len(ot) == 0:
        return (
            complete, exec_open, open_4h, high_4h, low_4h, close_4h,
            qv_4h, tbq_4h, last_1m_ts, last_1m_close, day_last_close,
        )
    mask = (ot >= GRID_START_MS) & (ot < TRAIN_CLOSE_MS)
    ot_g, o_g, h_g, l_g, c_g, qv_g, tbq_g = (
        ot[mask], o[mask], h[mask], l[mask], c[mask], qv[mask], tbq[mask]
    )
    if len(ot_g) == 0:
        return (
            complete, exec_open, open_4h, high_4h, low_4h, close_4h,
            qv_4h, tbq_4h, last_1m_ts, last_1m_close, day_last_close,
        )
    # Last 1m close per UTC day (ot_g is strictly ascending)
    days = ot_g // DAY_MS
    day_ends = np.flatnonzero(np.concatenate([days[1:] != days[:-1], [True]]))
    for idx in day_ends:
        day_last_close[int(days[idx])] = float(c_g[idx])
    # Slot indices on 4h grid
    slots = (ot_g - GRID_START_MS) // BAR_MS
    slot_starts = np.flatnonzero(np.concatenate([[True], slots[1:] != slots[:-1]]))
    slot_ends = np.concatenate([slot_starts[1:], [len(ot_g)]])
    for st, en in zip(slot_starts, slot_ends):
        s_idx = int(slots[st])
        slot_open_ms = GRID_START_MS + s_idx * BAR_MS
        if int(ot_g[st]) == slot_open_ms:
            exec_open[s_idx] = float(o_g[st])
        last_1m_ts[s_idx] = int(ot_g[en - 1])
        last_1m_close[s_idx] = float(c_g[en - 1])
        if en - st == 240 and int(ot_g[st]) == slot_open_ms and int(ot_g[en - 1]) == slot_open_ms + 239 * MINUTE_MS:
            complete[s_idx] = True
            open_4h[s_idx] = float(o_g[st])
            high_4h[s_idx] = float(np.max(h_g[st:en]))
            low_4h[s_idx] = float(np.min(l_g[st:en]))
            close_4h[s_idx] = float(c_g[en - 1])
            qv_4h[s_idx] = float(np.sum(qv_g[st:en]))
            tbq_4h[s_idx] = float(np.sum(tbq_g[st:en]))
    return (
        complete, exec_open, open_4h, high_4h, low_4h, close_4h,
        qv_4h, tbq_4h, last_1m_ts, last_1m_close, day_last_close,
    )


def _compute_basis_4h(
    um_ot: np.ndarray, um_c: np.ndarray, um_complete: np.ndarray,
    sp_ot: np.ndarray, sp_c: np.ndarray, sp_complete: np.ndarray,
) -> np.ndarray:
    """Compute exact 240-min mean ln(um_close / spot_close) on bars complete in both."""
    basis = np.full(N_BARS, np.nan, dtype=np.float64)
    both = np.flatnonzero(um_complete & sp_complete)
    if len(both) == 0:
        return basis
    um_pos = np.searchsorted(um_ot, GRID_START_MS + both * BAR_MS)
    sp_pos = np.searchsorted(sp_ot, GRID_START_MS + both * BAR_MS)
    for k, b_idx in enumerate(both):
        u0, s0 = int(um_pos[k]), int(sp_pos[k])
        basis[b_idx] = float(np.mean(np.log(um_c[u0:u0 + 240] / sp_c[s0:s0 + 240])))
    return basis


def _load_funding_checked(
    root: Path, symbol: str, first_um_ms: int, um_ot: np.ndarray, um_c: np.ndarray,
) -> tuple[tuple[int, ...], tuple[FundingEventRec, ...], int, int, int, list[list[object]]]:
    """Load and QA-validate funding events, gaps, cadence transitions, and mark prices."""
    fund_files = _list_train_month_files(root, Path("external/crypto/binance/um_fundingRate") / symbol)
    fp_entries: list[list[object]] = []
    obs_rows: list[tuple[int, int, float, int]] = []  # (calc_time, t_f, rate, hours)
    try:
        for path, rel in fund_files:
            raw = _read_bytes_and_sha256(path, rel, fp_entries)
            tbl = _read_parquet_checked(
                raw,
                rel,
                ("calc_time", "last_funding_rate", "funding_interval_hours"),
                ("calc_time", "funding_interval_hours"),
                ("last_funding_rate",),
                [("calc_time", "<=", TRAIN_CLOSE_MS + 1000)],
            )
            if tbl.num_rows == 0:
                continue
            cts = tbl["calc_time"].to_pylist()
            rates = tbl["last_funding_rate"].to_pylist()
            hours = tbl["funding_interval_hours"].to_pylist()
            for ct, r, h in zip(cts, rates, hours):
                if ct is None or r is None or h is None or isinstance(ct, bool) or isinstance(h, bool):
                    raise RunInvalid(f"null/invalid funding field for {symbol}")
                ct_i = int(ct)
                t_f = ct_i - (ct_i % MINUTE_MS)
                if t_f > TRAIN_CLOSE_MS:
                    continue
                if abs(ct_i - t_f) > 1000:
                    raise RunInvalid(f"funding jitter > 1000ms for {symbol} at {ct_i}")
                h_i = int(h)
                if h_i not in VALID_FUNDING_HOURS:
                    raise RunInvalid(f"invalid funding interval {h_i} for {symbol} at {ct_i}")
                if t_f % (h_i * 3_600_000) != 0:
                    raise RunInvalid(f"off-grid funding timestamp {t_f} (h={h_i}) for {symbol}")
                r_f = float(r)
                if not isfinite(r_f) or not (-1.0 < r_f < 1.0):
                    raise RunInvalid(f"invalid funding rate {r_f} for {symbol} at {ct_i}")
                obs_rows.append((ct_i, t_f, r_f, h_i))
        if not obs_rows:
            raise RunInvalid(f"no funding rows for {symbol}")
        # Check raw calc_time and normalized t_f strict monotonicity (0 duplicates)
        for a, b in zip(obs_rows, obs_rows[1:]):
            if b[0] <= a[0]:
                raise RunInvalid(f"non-monotonic/duplicate raw calc_time for {symbol}: {a[0]} vs {b[0]}")
            if b[1] <= a[1]:
                raise RunInvalid(f"normalized funding timestamp collision for {symbol}: {a[1]} vs {b[1]}")

        # Generate leading, interior, trailing coverage gaps and count all cadence transitions
        gap_ts: set[int] = set()
        transitions = 0
        t0, h0 = obs_rows[0][1], obs_rows[0][3]
        g = t0 - h0 * 3_600_000
        while g >= first_um_ms:
            gap_ts.add(g)
            g -= h0 * 3_600_000
        for (_, t_prev, _, h_prev), (_, t_curr, _, h_curr) in zip(obs_rows, obs_rows[1:]):
            if h_prev != h_curr:
                transitions += 1
            delta = t_curr - t_prev
            min_step = min(h_prev, h_curr) * 3_600_000
            if delta < min_step:
                raise RunInvalid(f"sub-cadence funding step {delta} for {symbol} at {t_curr}")
            if delta != h_prev * 3_600_000 and delta != h_curr * 3_600_000:
                cur = t_prev + min_step
                while cur < t_curr:
                    gap_ts.add(cur)
                    cur += min_step
        t_last, h_last = obs_rows[-1][1], obs_rows[-1][3]
        g = t_last + h_last * 3_600_000
        while g <= TRAIN_CLOSE_MS:
            gap_ts.add(g)
            g += h_last * 3_600_000

        # Read required mark prices strictly < TRAIN_CLOSE_MS with full QA on returned rows
        required_by_month: dict[str, set[int]] = {}
        for _, t_f, _, _ in obs_rows:
            mts = t_f - MINUTE_MS
            if mts >= TRAIN_CLOSE_MS:
                raise RunInvalid(f"mark timestamp >= cutoff for {symbol}: {mts}")
            month = _month_from_ms(mts)
            if month > TRAIN_MAX_MONTH:
                raise RunInvalid(f"mark month > TRAIN_MAX_MONTH for {symbol}: {month}")
            required_by_month.setdefault(month, set()).add(mts)

        marks: dict[int, float] = {}
        mark_dir = require_within_trading_data(root / "external/crypto/binance/um_markPriceKlines_1m" / symbol)
        for month, wanted in sorted(required_by_month.items()):
            mpath = require_within_trading_data(mark_dir / f"{month}.parquet")
            if not mpath.exists():
                continue
            mrel = mpath.relative_to(root).as_posix()
            raw = _read_bytes_and_sha256(mpath, mrel, fp_entries)
            tbl = _read_parquet_checked(
                raw,
                mrel,
                ("open_time", "close"),
                ("open_time",),
                ("close",),
                [("open_time", "in", sorted(wanted)), ("open_time", "<", TRAIN_CLOSE_MS)],
            )
            if tbl.num_rows == 0:
                continue
            m_ot = tbl["open_time"].to_numpy(zero_copy_only=False).astype(np.int64, copy=False)
            m_c = tbl["close"].to_numpy(zero_copy_only=False).astype(np.float64, copy=False)
            if len(m_ot) > 1 and np.any(m_ot[1:] <= m_ot[:-1]):
                raise RunInvalid(f"non-monotonic/duplicate mark open_time for {symbol} {month}")
            if not np.all(np.isfinite(m_c)) or np.any(m_c <= 0):
                raise RunInvalid(f"invalid mark close for {symbol} {month}")
            for ts_i, c_f in zip(m_ot.tolist(), m_c.tolist()):
                if ts_i in marks:
                    raise RunInvalid(f"duplicate mark across files for {symbol}: {ts_i}")
                marks[ts_i] = float(c_f)
    except (RunInvalid, RuntimeError) as exc:
        raise RunInvalid(str(exc), fp_entries=fp_entries) from exc

    # Assemble funding records with fallback to um_klines_1m close ONLY when mark row absent
    events_by_ts: dict[int, FundingEventRec] = {}
    fallback_cnt = 0
    for _, t_f, rate, _ in obs_rows:
        mts = t_f - MINUTE_MS
        mp = marks.get(mts)
        used_fb = False
        if mp is None:
            idx = int(np.searchsorted(um_ot, mts))
            if idx < len(um_ot) and int(um_ot[idx]) == mts:
                mp = float(um_c[idx])
                used_fb = True
                fallback_cnt += 1
        events_by_ts[t_f] = FundingEventRec(t_f, rate, mp, coverage_gap=False, used_fallback=used_fb)
    for g_ts in gap_ts:
        if g_ts not in events_by_ts:
            events_by_ts[g_ts] = FundingEventRec(g_ts, 0.0, None, coverage_gap=True, used_fallback=False)

    sorted_ts = tuple(sorted(events_by_ts))
    sorted_evs = tuple(events_by_ts[ts] for ts in sorted_ts)
    return sorted_ts, sorted_evs, transitions, fallback_cnt, len(gap_ts), fp_entries


def _month_from_ms(ts_ms: int) -> str:
    # Fast pure-stdlib UTC YYYY-MM conversion
    import datetime as _dt
    return _dt.datetime.fromtimestamp(ts_ms / 1000.0, tz=_dt.timezone.utc).strftime("%Y-%m")


def _load_one_symbol(args: tuple[str, str]) -> tuple[SymbolPanel, list[list[object]]]:
    data_root_str, symbol = args
    root = require_trading_data_dir(data_root_str)
    acc_fp: list[list[object]] = []
    try:
        um_files = _list_train_month_files(root, Path("external/crypto/binance/um_klines_1m") / symbol)
        sp_files = _list_train_month_files(
            root, Path("external/crypto/binance/spot_klines_1m") / symbol, min_month=TRAIN_MIN_MONTH
        )
        if not um_files or not sp_files:
            raise RunInvalid(f"missing spot or um files for {symbol}")
        um_ot, um_o, um_h, um_l, um_c, um_qv, um_tbq, fp_um = _read_1m_klines_checked(um_files)
        acc_fp.extend(fp_um)
        sp_ot, sp_o, sp_h, sp_l, sp_c, sp_qv, sp_tbq, fp_sp = _read_1m_klines_checked(sp_files)
        acc_fp.extend(fp_sp)
        if len(um_ot) == 0:
            raise RunInvalid(f"empty UM TRAIN data for {symbol}")
        um_comp, um_eo, um_op, um_hi, um_lo, um_cl, um_qv4, um_tbq4, um_l1t, um_l1c, um_dlc = _aggregate_4h_from_1m(
            um_ot, um_o, um_h, um_l, um_c, um_qv, um_tbq
        )
        sp_comp, sp_eo, sp_op, sp_hi, sp_lo, sp_cl, sp_qv4, sp_tbq4, _, _, sp_dlc = _aggregate_4h_from_1m(
            sp_ot, sp_o, sp_h, sp_l, sp_c, sp_qv, sp_tbq
        )
        basis_4h = _compute_basis_4h(um_ot, um_c, um_comp, sp_ot, sp_c, sp_comp)
        f_ts, f_evs, trans, fb_cnt, gap_cnt, fp_fn = _load_funding_checked(
            root, symbol, int(um_ot[0]), um_ot, um_c
        )
        acc_fp.extend(fp_fn)
    except RunInvalid as exc:
        combined = acc_fp + [list(e) for e in exc.fp_entries]
        raise RunInvalid(str(exc), fp_entries=combined) from exc
    except RuntimeError as exc:
        raise RunInvalid(f"path guard violation for {symbol}: {exc}", fp_entries=acc_fp) from exc
    panel = SymbolPanel(
        symbol=symbol,
        um_complete=um_comp,
        spot_complete=sp_comp,
        um_cum_complete=np.cumsum(um_comp, dtype=np.int32),
        um_exec_open=um_eo,
        spot_exec_open=sp_eo,
        um_open=um_op,
        um_high=um_hi,
        um_low=um_lo,
        um_close=um_cl,
        spot_open=sp_op,
        spot_high=sp_hi,
        spot_low=sp_lo,
        spot_close=sp_cl,
        um_qv=um_qv4,
        um_tbq=um_tbq4,
        spot_qv=sp_qv4,
        spot_tbq=sp_tbq4,
        basis_4h=basis_4h,
        um_bar_last_1m_ts=um_l1t,
        um_bar_last_1m_close=um_l1c,
        um_day_last_close=um_dlc,
        spot_day_last_close=sp_dlc,
        funding_ts=f_ts,
        funding_events=f_evs,
        cadence_transitions=trans,
        mark_fallback_count=fb_cnt,
        coverage_gap_count=gap_cnt,
    )
    return panel, acc_fp


def load_train_data(
    symbols: Sequence[str] = SYMBOLS_30, *, max_workers: int = 4
) -> LoadedTrainData:
    """Load TRAIN-only spot/UM/funding/mark data with fail-closed path and QA guards."""
    env_val = os.environ.get("TRADING_DATA_DIR")
    root = require_trading_data_dir(env_val)
    ordered_syms = tuple(sorted(symbols))
    tasks = [(str(root), s) for s in ordered_syms]
    results: list[tuple[SymbolPanel, list[list[object]]]] = []
    failed_fp: list[Sequence[object]] = []
    first_err: RunInvalid | None = None
    if max_workers <= 1 or len(tasks) == 1:
        for t in tasks:
            try:
                results.append(_load_one_symbol(t))
            except RunInvalid as exc:
                first_err = exc
                failed_fp.extend(exc.fp_entries)
                break
    else:
        with ProcessPoolExecutor(max_workers=max_workers) as pool:
            futs = [pool.submit(_load_one_symbol, t) for t in tasks]
            for fut in futs:
                try:
                    results.append(fut.result())
                except RunInvalid as exc:
                    if first_err is None:
                        first_err = exc
                    failed_fp.extend(exc.fp_entries)
    panels: dict[str, SymbolPanel] = {}
    all_entries: list[Sequence[object]] = []
    for panel, fp_list in results:
        panels[panel.symbol] = panel
        all_entries.extend(fp_list)
    if first_err is not None:
        all_entries.extend(failed_fp)
        cnt, fp_sha, fp_status = _compute_input_fingerprint(all_entries)
        status = "partial_qa_failed" if fp_status == "complete" else fp_status
        raise RunInvalid(
            str(first_err),
            fp_entries=all_entries,
            opened_file_count=cnt,
            input_fingerprint_sha256=fp_sha,
            input_fingerprint_status=status,
        ) from first_err
    cnt, fp_sha, fp_status = _compute_input_fingerprint(all_entries)
    return LoadedTrainData(
        symbols=ordered_syms,
        panels=panels,
        input_fingerprint_sha256=fp_sha or hashlib.sha256(b"[]").hexdigest(),
        opened_file_count=cnt,
        total_cadence_transitions=sum(p.cadence_transitions for p in panels.values()),
        total_mark_fallbacks=sum(p.mark_fallback_count for p in panels.values()),
        total_coverage_gaps=sum(p.coverage_gap_count for p in panels.values()),
        input_fingerprint_status=fp_status,
    )


def funding_range(panel: SymbolPanel, lo_ts: int, hi_ts: int, *, include_lo: bool) -> Sequence[FundingEventRec]:
    """Return funding events in [lo_ts, hi_ts] or (lo_ts, hi_ts] via binary search."""
    left = bisect_left(panel.funding_ts, lo_ts) if include_lo else bisect_right(panel.funding_ts, lo_ts)
    right = bisect_right(panel.funding_ts, hi_ts)
    return panel.funding_events[left:right]
