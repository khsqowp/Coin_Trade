"""Frozen PLAN_I crypto lane P R2 (NEWI-37 & NEWI-03) TRAIN-only runner."""

from __future__ import annotations

import argparse
from collections import defaultdict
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

_HERE = Path(__file__).resolve().parent
_ORDERBLOCK_DIR = _HERE.parent / "orderblock_loop"
if _ORDERBLOCK_DIR.is_dir():
    sys.path.insert(0, str(_ORDERBLOCK_DIR))
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
from research_paths import require_trading_data_dir, require_within_trading_data


UM_SYMBOLS = (
    "AAVEUSDT", "ADAUSDT", "ATOMUSDT", "AVAXUSDT", "BCHUSDT",
    "BNBUSDT", "BTCUSDT", "CRVUSDT", "DOGEUSDT", "DOTUSDT",
    "ETCUSDT", "ETHUSDT", "LINKUSDT", "RUNEUSDT", "UNIUSDT",
)
BTC_SYMBOL = "BTCUSDT"
BTC_IDX = UM_SYMBOLS.index(BTC_SYMBOL)
ALT_INDICES = tuple(i for i, s in enumerate(UM_SYMBOLS) if s != BTC_SYMBOL)
ALT_SYMBOLS = tuple(UM_SYMBOLS[i] for i in ALT_INDICES)

GRIDS = {
    "NEWI-37": ((15, 25, 40), (5, 10, 14)),
    "NEWI-03": ((0.03, 0.04, 0.05), (0.001, 0.002, 0.003)),
}
SCENARIOS = {"base": (0.0006, 1), "cost_2x": (0.0012, 1), "delay_1bar": (0.0006, 2)}
METRICS = ("trades", "pf", "ev_bp", "mdd", "net_return")

MINUTE = 60_000
FIVE_MIN = 5 * MINUTE
FOUR_HOURS = 240 * MINUTE
DAY = 1440 * MINUTE
FUNDING_STEP = DAY // 3

START_37 = 1604188800000  # 2020-11-01T00:00:00Z
START_03 = 1638316800000  # 2021-12-01T00:00:00Z
TRAIN_CUTOFF = 1699286400000  # 2023-11-06T16:00:00Z
LAST_OPEN = TRAIN_CUTOFF // DAY * DAY  # 2023-11-06T00:00:00Z

MONTHS_37 = pd.period_range("2020-11", "2023-11", freq="M")
MONTHS_03 = pd.period_range("2021-12", "2023-11", freq="M")
MONTHS_03_SET = set(MONTHS_03)

UM_PRICE = "um_klines_1m"
UM_FUNDING = "um_fundingRate"
UM_MARK = "um_markPriceKlines_1m"
UM_METRICS = "um_metrics"
OHLC = ["open", "high", "low", "close"]

BETA_WINDOW_37 = 60
ATR_WINDOW_37 = 20
BETA_CLIP_37 = 2.0
K_MAX_37 = 6
MAX_DAILY_ENTRIES_37 = 2

HOLD_BARS_03 = 6
ATR_BARS_03 = 14
STOP_ATR_MULT_03 = 2.0
MAX_CONCURRENT_03 = 4
MAX_BAR_ENTRIES_03 = 2

MIN_MONTH_RATIO_FULL = 0.90
MIN_MONTH_RATIO_TRUNC = 0.75
MIN_MARK_BAR_MINUTES = 180
MIN_METRICS_BAR_ROWS = 36

FROZEN = "PREREG_I_CRYPTO_LANE_P_R2_20261206.md"
FROZEN_SHA256 = "0ddba730e2e703508388cf93e1c97a45958595a840c82a6f2676d8daa0bd7c1d"
SUPERSEDES_PREREG_SHA256 = "42a35c220d578893cad346a22b9d9f6e3cb47102d579c4160111f401dfe5018c"
OI_NONPOSITIVE_RULE = (
    "finite sum_open_interest_value <= 0 treated as missing (excluded from 5m OI flush; "
    "no forward-fill); NaN/inf fail-closed; monthly valid (>0) ratio >= 0.90 full / "
    ">= 0.75 truncated; 4h bar valid (>=36 of 48) required"
)
_EPOCH_UTC = pd.Timestamp("1970-01-01", tz="UTC")


def data_path(path: Path) -> Path:
    expected = Path("/home/noroot/CODE/Coin_Trade/trading_data")
    if os.environ.get("TRADING_DATA_DIR") != str(expected):
        raise ValueError(f"TRADING_DATA_DIR must equal {expected}")
    if expected.is_symlink():
        require_trading_data_dir(str(expected))
        return require_within_trading_data(path)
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
    for kind, symbol, month in product((UM_PRICE, UM_FUNDING), UM_SYMBOLS, MONTHS_37):
        key = f"crypto/binance/{kind}/{symbol}/{month}.parquet"
        yield kind, symbol, month, key, data_path(root / key)
    for kind, symbol, month in product((UM_MARK, UM_METRICS), UM_SYMBOLS, MONTHS_03):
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
            if (not stat.S_ISREG(metadata.st_mode)
                    or metadata.st_size != int(row["size_bytes"])
                    or digest(path) != row["sha256"]):
                raise ValueError(f"size/checksum mismatch: {key}")
            selected[key] = {"bytes": metadata.st_size, "sha256": row["sha256"]}
    if set(selected) != set(expected):
        raise ValueError(f"missing manifest entries: {sorted(expected.keys() - selected.keys())}")
    return selected


def month_range(month: pd.Period) -> tuple[int, int]:
    start = int((month.start_time.tz_localize("UTC") - _EPOCH_UTC) // pd.Timedelta(1, "ms"))
    end = int(((month + 1).start_time.tz_localize("UTC") - _EPOCH_UTC) // pd.Timedelta(1, "ms"))
    return start, end


def _ms_to_utc_str(ms: int) -> str:
    return pd.Timestamp(ms, unit="ms", tz="UTC").strftime("%Y-%m-%d %H:%M:%S")


def _validate_ohlc(frame: pd.DataFrame, path: Path) -> None:
    if any(not pd.api.types.is_numeric_dtype(frame[col].dtype) for col in OHLC):
        raise ValueError(f"non-numeric OHLC dtype: {path}")
    prices = frame[OHLC].to_numpy(dtype=float)
    op, high, low, close = prices.T
    if (not np.isfinite(prices).all() or (low <= 0).any()
            or (low > np.minimum(op, close)).any()
            or (high < np.maximum(op, close)).any()):
        raise ValueError(f"invalid OHLC values: {path}")


def read_um_price(path: Path, month: pd.Period) -> pd.DataFrame:
    start, end = month_range(month)
    if start < START_37 or start > LAST_OPEN:
        raise ValueError("UM price month outside TRAIN")
    stop = min(end, LAST_OPEN + MINUTE, TRAIN_CUTOFF)
    frame = pq.read_table(
        path, columns=["open_time", *OHLC],
        filters=[("open_time", ">=", start), ("open_time", "<", stop)],
        partitioning=None,
    ).to_pandas()
    times = frame.pop("open_time")
    if (not pd.api.types.is_integer_dtype(times.dtype) or times.isna().any()
            or (times < start).any() or (times >= stop).any()):
        raise ValueError(f"invalid open_time in {path.name}")
    idx = times.to_numpy(dtype=np.int64)
    if not np.array_equal(idx, np.arange(start, stop, MINUTE)):
        raise ValueError(f"missing or disordered UM minutes: {path}")
    frame.index = idx
    _validate_ohlc(frame, path)
    return frame


def read_um_funding(path: Path, month: pd.Period) -> pd.DataFrame:
    start, end = month_range(month)
    if start < START_37 or start > LAST_OPEN:
        raise ValueError("UM funding month outside TRAIN")
    stop = min(end, LAST_OPEN + 1001, TRAIN_CUTOFF)
    frame = pq.read_table(
        path, columns=["calc_time", "funding_interval_hours", "last_funding_rate"],
        filters=[("calc_time", ">=", start), ("calc_time", "<", stop)],
        partitioning=None,
    ).to_pandas()
    times = frame.pop("calc_time")
    if (not pd.api.types.is_integer_dtype(times.dtype) or times.isna().any()
            or (times < start).any() or (times >= stop).any()):
        raise ValueError(f"invalid calc_time in {path.name}")
    frame.index = times.to_numpy(dtype=np.int64)
    return frame


def read_mark_price(path: Path, month: pd.Period) -> pd.Series:
    start, end = month_range(month)
    if start < START_03 or start >= LAST_OPEN:
        raise ValueError("UM mark price month outside NEWI-03 TRAIN")
    stop = min(end, LAST_OPEN, TRAIN_CUTOFF)
    frame = pq.read_table(
        path, columns=["open_time", "close"],
        filters=[("open_time", ">=", start), ("open_time", "<", stop)],
        partitioning=None,
    ).to_pandas()
    times = frame["open_time"]
    if (not pd.api.types.is_integer_dtype(times.dtype) or times.isna().any()
            or (times < start).any() or (times >= stop).any()):
        raise ValueError(f"invalid mark open_time in {path.name}")
    idx = times.to_numpy(dtype=np.int64)
    expected_mins = (stop - start) // MINUTE
    min_ratio = MIN_MONTH_RATIO_TRUNC if stop < end else MIN_MONTH_RATIO_FULL
    if (len(idx) < min_ratio * expected_mins
            or (idx % MINUTE != 0).any() or (np.diff(idx) <= 0).any()):
        raise ValueError(f"mark QA failed (alignment/order/coverage): {path}")
    if not pd.api.types.is_numeric_dtype(frame["close"].dtype):
        raise ValueError(f"non-numeric mark close: {path}")
    closes = frame["close"].to_numpy(dtype=float)
    if not np.isfinite(closes).all() or (closes <= 0).any():
        raise ValueError(f"invalid mark close values: {path}")
    return pd.Series(closes, index=idx, dtype=float)


def read_metrics(path: Path, month: pd.Period) -> tuple[pd.Series, dict]:
    start, end = month_range(month)
    if start < START_03 or start >= LAST_OPEN:
        raise ValueError("UM metrics month outside NEWI-03 TRAIN")
    stop = min(end, LAST_OPEN, TRAIN_CUTOFF)
    start_str, stop_str = _ms_to_utc_str(start), _ms_to_utc_str(stop)
    frame = pq.read_table(
        path, columns=["create_time", "sum_open_interest_value"],
        filters=[("create_time", ">=", start_str), ("create_time", "<", stop_str)],
        partitioning=None,
    ).to_pandas()
    raw_ct = frame["create_time"]
    if raw_ct.isna().any() or not (
        pd.api.types.is_string_dtype(raw_ct.dtype) or pd.api.types.is_object_dtype(raw_ct.dtype)
    ) or (pd.api.types.is_object_dtype(raw_ct.dtype) and not all(isinstance(v, str) for v in raw_ct)):
        raise ValueError(f"invalid create_time dtype/nulls in {path.name}")
    parsed = pd.to_datetime(raw_ct, format="%Y-%m-%d %H:%M:%S", utc=True, errors="raise")
    idx = ((parsed - _EPOCH_UTC) // pd.Timedelta(1, "ms")).to_numpy(dtype=np.int64)
    if ((idx < start).any() or (idx >= stop).any()
            or (idx % FIVE_MIN != 0).any() or (np.diff(idx) <= 0).any()):
        raise ValueError(f"metrics QA failed (alignment/order): {path}")
    oiv_col = frame["sum_open_interest_value"]
    if not pd.api.types.is_numeric_dtype(oiv_col.dtype):
        raise ValueError(f"non-numeric sum_open_interest_value: {path}")
    oiv = oiv_col.to_numpy(dtype=float)
    if not np.isfinite(oiv).all():
        raise ValueError(f"non-finite sum_open_interest_value: {path}")

    pos_mask = oiv > 0
    valid_rows = int(pos_mask.sum())
    expected_rows = (stop - start) // FIVE_MIN
    min_ratio = MIN_MONTH_RATIO_TRUNC if stop < end else MIN_MONTH_RATIO_FULL
    if valid_rows < min_ratio * expected_rows:
        raise ValueError(f"metrics QA failed (valid >0 coverage): {path}")

    total_rows = int(len(oiv))
    zero_rows = int((oiv == 0).sum())
    neg_rows = int((oiv < 0).sum())
    missing_nonpos_rows = total_rows - valid_rows
    affected_4h_bars = 0
    invalidated_4h_bars = 0
    if missing_nonpos_rows > 0:
        bar_ids = idx // FOUR_HOURS * FOUR_HOURS
        _, starts, counts = np.unique(bar_ids, return_index=True, return_counts=True)
        for start_i, cnt in zip(starts, counts):
            n_valid = int(pos_mask[start_i : start_i + cnt].sum())
            if n_valid < cnt:
                affected_4h_bars += 1
                if n_valid < MIN_METRICS_BAR_ROWS:
                    invalidated_4h_bars += 1
    stats = {
        "total_rows_read": total_rows,
        "valid_positive_rows": valid_rows,
        "missing_nonpositive_rows": missing_nonpos_rows,
        "zero_rows": zero_rows,
        "negative_rows": neg_rows,
        "affected_4h_bars_any_nonpositive": affected_4h_bars,
        "invalidated_4h_bars_lt_36_valid": invalidated_4h_bars,
    }
    return pd.Series(oiv[pos_mask], index=idx[pos_mask], dtype=float), stats


def reduce_daily_and_marks(minutes: pd.DataFrame):
    full = minutes.loc[minutes.index < LAST_OPEN]
    days = full.groupby(full.index // DAY * DAY).agg(
        open=("open", "first"), high=("high", "max"),
        low=("low", "min"), close=("close", "last"),
    )
    mark_mask = (full.index + MINUTE) % FUNDING_STEP == 0
    marks = full.loc[mark_mask, "close"].copy()
    marks.index += MINUTE
    return days, marks, minutes.loc[minutes.index == LAST_OPEN, "open"]


def reduce_4h_with_mark(minutes: pd.DataFrame, mark_close: pd.Series):
    full = minutes.loc[minutes.index < LAST_OPEN]
    bar_ids = full.index // FOUR_HOURS * FOUR_HOURS
    bars = full.groupby(bar_ids).agg(
        open=("open", "first"), high=("high", "max"),
        low=("low", "min"), close=("close", "last"),
    )
    aligned_mark = mark_close.reindex(full.index).to_numpy(dtype=float)
    last_close = full["close"].to_numpy(dtype=float)
    valid = np.isfinite(aligned_mark)
    disloc = np.full(len(full), np.nan, dtype=float)
    disloc[valid] = (last_close[valid] - aligned_mark[valid]) / aligned_mark[valid]
    disloc_s = pd.Series(disloc, index=bar_ids)
    counts = disloc_s.groupby(level=0).count()
    mins = disloc_s.groupby(level=0).min()
    mins = mins.where(counts >= MIN_MARK_BAR_MINUTES, np.nan)
    return bars, mins


def reduce_4h_oi_flush(oiv: pd.Series) -> pd.Series:
    if len(oiv) == 0:
        return pd.Series(dtype=float)
    idx = oiv.index.to_numpy(dtype=np.int64)
    if (np.diff(idx) <= 0).any():
        raise ValueError("non-monotonic OIV index in reduce_4h_oi_flush")
    vals = oiv.to_numpy(dtype=float)
    if not np.isfinite(vals).all():
        raise ValueError("non-finite OIV in reduce_4h_oi_flush")
    bar_ids = idx // FOUR_HOURS * FOUR_HOURS
    out = {}
    unique_bars, starts, counts = np.unique(bar_ids, return_index=True, return_counts=True)
    for b_id, start_i, cnt in zip(unique_bars, starts, counts):
        seg = vals[start_i : start_i + cnt]
        pos = seg[seg > 0]
        if len(pos) < MIN_METRICS_BAR_ROWS:
            out[int(b_id)] = np.nan
            continue
        run_max = np.maximum.accumulate(pos)
        out[int(b_id)] = float(np.min(pos / run_max - 1.0))
    return pd.Series(out, dtype=float)


def funding_cashflow(frame: pd.DataFrame, marks: pd.Series) -> pd.Series:
    raw_time = frame.index.to_numpy(dtype=np.int64)
    time = raw_time // MINUTE * MINUTE
    rates = frame["last_funding_rate"].to_numpy(dtype=float)
    expected = np.arange(START_37 + FUNDING_STEP, LAST_OPEN + 1, FUNDING_STEP)
    mask = time != START_37
    if ((raw_time < time).any() or (raw_time - time > 1000).any()
            or (np.diff(time) <= 0).any() or not np.array_equal(time[mask], expected)
            or not (frame["funding_interval_hours"] == 8).all()
            or not np.isfinite(rates).all() or (np.abs(rates) >= 1).any()):
        raise ValueError("missing or invalid 8-hour funding settlement")
    aligned = marks.reindex(expected).to_numpy(dtype=float)
    if not np.isfinite(aligned).all():
        raise ValueError("missing pre-settlement trade close")
    return pd.Series(aligned * rates[mask], index=expected)


def load_inputs(specs):
    by_key = {(kind, symbol, month): path for kind, symbol, month, _, path in specs}
    daily_parts = {s: [] for s in UM_SYMBOLS}
    funding_parts = {s: [] for s in UM_SYMBOLS}
    bar4h_parts = {s: [] for s in UM_SYMBOLS}
    disloc_parts = {s: [] for s in UM_SYMBOLS}
    flush_parts = {s: [] for s in UM_SYMBOLS}
    metrics_qa = {
        "rule": OI_NONPOSITIVE_RULE,
        "total_rows_read": 0,
        "valid_positive_rows": 0,
        "missing_nonpositive_rows": 0,
        "zero_rows": 0,
        "negative_rows": 0,
        "affected_files": 0,
        "total_files": 0,
        "affected_4h_bars_any_nonpositive": 0,
        "invalidated_4h_bars_lt_36_valid": 0,
        "total_4h_bars_nan_oi_flush": 0,
        "by_symbol": {s: 0 for s in UM_SYMBOLS},
        "by_month": {},
    }
    by_month_acc: dict[str, int] = defaultdict(int)
    for symbol in UM_SYMBOLS:
        for month in MONTHS_37:
            minutes = read_um_price(by_key[(UM_PRICE, symbol, month)], month)
            daily_parts[symbol].append(reduce_daily_and_marks(minutes))
            if month in MONTHS_03_SET:
                mark_s = read_mark_price(by_key[(UM_MARK, symbol, month)], month)
                b4h, d4h = reduce_4h_with_mark(minutes, mark_s)
                bar4h_parts[symbol].append(b4h)
                disloc_parts[symbol].append(d4h)
                oiv_s, st = read_metrics(by_key[(UM_METRICS, symbol, month)], month)
                flush_parts[symbol].append(reduce_4h_oi_flush(oiv_s))
                metrics_qa["total_files"] += 1
                metrics_qa["total_rows_read"] += st["total_rows_read"]
                metrics_qa["valid_positive_rows"] += st["valid_positive_rows"]
                metrics_qa["missing_nonpositive_rows"] += st["missing_nonpositive_rows"]
                metrics_qa["zero_rows"] += st["zero_rows"]
                metrics_qa["negative_rows"] += st["negative_rows"]
                metrics_qa["affected_4h_bars_any_nonpositive"] += st["affected_4h_bars_any_nonpositive"]
                metrics_qa["invalidated_4h_bars_lt_36_valid"] += st["invalidated_4h_bars_lt_36_valid"]
                if st["missing_nonpositive_rows"] > 0:
                    metrics_qa["affected_files"] += 1
                    metrics_qa["by_symbol"][symbol] += st["missing_nonpositive_rows"]
                    by_month_acc[str(month)] += st["missing_nonpositive_rows"]
            funding_parts[symbol].append(read_um_funding(by_key[(UM_FUNDING, symbol, month)], month))
    metrics_qa["by_month"] = {m: int(by_month_acc[m]) for m in sorted(by_month_acc)}
    daily_bars, cashflows, bars_4h, disloc_4h, flush_4h = _assemble_all(
        daily_parts, funding_parts, bar4h_parts, disloc_parts, flush_parts,
    )
    metrics_qa["total_4h_bars_nan_oi_flush"] = int(
        sum(int(np.isnan(flush_4h[s]).sum()) for s in UM_SYMBOLS)
    )
    return daily_bars, cashflows, bars_4h, disloc_4h, flush_4h, metrics_qa


def _assemble_all(daily_parts, funding_parts, bar4h_parts, disloc_parts, flush_parts):
    exp_days = np.arange(START_37, LAST_OPEN, DAY)
    exp_4h = np.arange(START_03, LAST_OPEN, FOUR_HOURS)
    daily_bars, cashflows = {}, {}
    bars_4h, disloc_4h, flush_4h = {}, {}, {}
    for symbol in UM_SYMBOLS:
        daily, marks, final = (pd.concat(parts) for parts in zip(*daily_parts[symbol]))
        if (not np.array_equal(daily.index.to_numpy(dtype=np.int64), exp_days)
                or LAST_OPEN not in final.index or len(final) != 1):
            raise ValueError(f"incomplete UM daily grid: {symbol}")
        final_open = float(final.loc[LAST_OPEN])
        daily.loc[LAST_OPEN, "open"] = final_open
        daily_bars[symbol] = daily
        cashflows[symbol] = funding_cashflow(pd.concat(funding_parts[symbol]), marks)

        b4h = pd.concat(bar4h_parts[symbol])
        if not np.array_equal(b4h.index.to_numpy(dtype=np.int64), exp_4h):
            raise ValueError(f"incomplete UM 4h grid: {symbol}")
        b4h.loc[LAST_OPEN, "open"] = final_open
        bars_4h[symbol] = b4h
        disloc_4h[symbol] = pd.concat(disloc_parts[symbol]).reindex(exp_4h).to_numpy(dtype=float)
        flush_4h[symbol] = pd.concat(flush_parts[symbol]).reindex(exp_4h).to_numpy(dtype=float)
    return daily_bars, cashflows, bars_4h, disloc_4h, flush_4h


def _true_range(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray) -> np.ndarray:
    tr = np.empty_like(closes, dtype=float)
    tr[0] = highs[0] - lows[0]
    tr[1:] = np.maximum.reduce([
        highs[1:] - lows[1:],
        np.abs(highs[1:] - closes[:-1]),
        np.abs(lows[1:] - closes[:-1]),
    ])
    return tr


def signals_newi37(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray,
                   breakout_days: int, exit_days: int):
    """Pure causal daily breakout + cluster cap + 60d BTC beta state machine."""
    n_days = closes.shape[0]
    n_alts = len(ALT_INDICES)
    alt_arr = np.asarray(ALT_INDICES, dtype=int)
    ret = np.empty_like(closes, dtype=float)
    ret[0] = np.nan
    ret[1:] = closes[1:] / closes[:-1] - 1.0
    tr = _true_range(highs, lows, closes)

    exits = np.zeros((n_days, n_alts), dtype=bool)
    entries = np.zeros((n_days, n_alts), dtype=np.int8)
    entry_betas = np.full((n_days, n_alts), np.nan, dtype=float)
    in_sig = np.zeros(n_alts, dtype=np.int8)

    for t in range(BETA_WINDOW_37, n_days):
        exited_today = np.zeros(n_alts, dtype=bool)
        ex_low = lows[t - exit_days : t, alt_arr].min(axis=0)
        ex_high = highs[t - exit_days : t, alt_arr].max(axis=0)
        cur_close = closes[t, alt_arr]
        for a in range(n_alts):
            if in_sig[a] == 1 and cur_close[a] < ex_low[a]:
                exits[t, a] = True
                in_sig[a] = 0
                exited_today[a] = True
            elif in_sig[a] == -1 and cur_close[a] > ex_high[a]:
                exits[t, a] = True
                in_sig[a] = 0
                exited_today[a] = True

        x = ret[t - BETA_WINDOW_37 + 1 : t + 1, BTC_IDX]
        var_x = float(np.var(x, ddof=1)) if np.isfinite(x).all() else np.nan
        if not np.isfinite(var_x) or var_x <= 0:
            continue
        y = ret[t - BETA_WINDOW_37 + 1 : t + 1, alt_arr]
        xc = x - x.mean()
        yc = y - y.mean(axis=0)
        raw_beta = (xc[:, None] * yc).sum(axis=0) / ((BETA_WINDOW_37 - 1) * var_x)
        beta = np.where(np.isfinite(raw_beta), np.clip(raw_beta, -BETA_CLIP_37, BETA_CLIP_37), np.nan)

        active = int(np.count_nonzero(in_sig))
        slots = min(MAX_DAILY_ENTRIES_37, K_MAX_37 - active)
        if slots <= 0:
            continue
        atr20 = tr[t - ATR_WINDOW_37 + 1 : t + 1, alt_arr].mean(axis=0)
        ch_high = highs[t - breakout_days : t, alt_arr].max(axis=0)
        ch_low = lows[t - breakout_days : t, alt_arr].min(axis=0)
        cands = []
        for a in range(n_alts):
            if in_sig[a] != 0 or exited_today[a]:
                continue
            if not (np.isfinite(atr20[a]) and atr20[a] > 0 and np.isfinite(beta[a])):
                continue
            if cur_close[a] > ch_high[a]:
                strength = (cur_close[a] - ch_high[a]) / atr20[a]
                cands.append((-float(strength), ALT_SYMBOLS[a], a, 1))
            elif cur_close[a] < ch_low[a]:
                strength = (ch_low[a] - cur_close[a]) / atr20[a]
                cands.append((-float(strength), ALT_SYMBOLS[a], a, -1))
        cands.sort()
        for _, _, a, direction in cands[:slots]:
            entries[t, a] = direction
            entry_betas[t, a] = float(beta[a])
            in_sig[a] = direction
    return exits, entries, entry_betas


def signals_newi03(opens: np.ndarray, highs: np.ndarray, lows: np.ndarray, closes: np.ndarray,
                   min_disloc: np.ndarray, oi_flush: np.ndarray,
                   oi_drop_thresh: float, disloc_thresh: float):
    """Compute causal 4h liquidation-cascade candidate lists and ATR14."""
    n_bars, n_syms = closes.shape
    tr = _true_range(highs, lows, closes)
    atr14 = np.full((n_bars, n_syms), np.nan, dtype=float)
    for k in range(ATR_BARS_03 - 1, n_bars):
        atr14[k] = tr[k - ATR_BARS_03 + 1 : k + 1].mean(axis=0)
    candidates: list[list[int]] = [[] for _ in range(n_bars)]
    for k in range(ATR_BARS_03, n_bars):
        picked = []
        for i in range(n_syms):
            if (np.isfinite(atr14[k, i]) and atr14[k, i] > 0
                    and np.isfinite(min_disloc[k, i]) and min_disloc[k, i] <= -disloc_thresh
                    and np.isfinite(oi_flush[k, i]) and oi_flush[k, i] <= -oi_drop_thresh
                    and closes[k, i] < opens[k, i]):
                picked.append((float(min_disloc[k, i]), float(oi_flush[k, i]), UM_SYMBOLS[i], i))
        picked.sort()
        candidates[k] = [i for _, _, _, i in picked]
    return candidates, atr14


@dataclass
class PairedPosition:
    alt_idx: int
    alt_qty: float
    alt_entry: float
    btc_qty: float
    btc_entry: float
    total_margin: float
    entry_fee: float
    funding: float = 0.0

    def value(self, prices: np.ndarray) -> float:
        return (self.total_margin
                + self.alt_qty * (prices[self.alt_idx] - self.alt_entry)
                + self.btc_qty * (prices[BTC_IDX] - self.btc_entry))


@dataclass
class LongPosition:
    quantity: float
    margin: float
    entry: float
    fee: float
    expiry_bar: int
    stop_level: float
    stop_exit_bar: int | None = None
    funding: float = 0.0

    def value(self, price: float) -> float:
        return self.margin + self.quantity * (price - self.entry)


@dataclass
class PathResult:
    nav: list
    trades: list
    fills: list
    max_bar_entries: int = 0
    max_concurrent: int = 0
    failed: bool = False


def _close_paired(positions: dict[int, PairedPosition], alt_pos_idx: int,
                  prices: np.ndarray, fee: float, day: int, result: PathResult) -> float:
    pos = positions.pop(alt_pos_idx)
    alt_p, btc_p = float(prices[pos.alt_idx]), float(prices[BTC_IDX])
    exit_fee = (abs(pos.alt_qty) * alt_p + abs(pos.btc_qty) * btc_p) * fee
    cash_delta = pos.value(prices) - exit_fee
    pnl = (pos.alt_qty * (alt_p - pos.alt_entry)
           + pos.btc_qty * (btc_p - pos.btc_entry)
           - pos.funding - pos.entry_fee - exit_fee)
    result.trades.append((pnl, pos.total_margin, alt_pos_idx))
    result.fills.append((day, alt_pos_idx, "exit", alt_p, pos.alt_qty, btc_p, pos.btc_qty))
    return cash_delta


def simulate_newi37(opens: np.ndarray, closes: np.ndarray, exits: np.ndarray,
                    entries: np.ndarray, entry_betas: np.ndarray,
                    settlements: np.ndarray, fee: float, lag: int) -> PathResult:
    """Daily paired BTC-beta-neutral simulator."""
    cash = 1.0
    positions: dict[int, PairedPosition] = {}
    result = PathResult([], [], [])
    final = len(opens) - 1
    n_alts = len(ALT_INDICES)
    for day, opening in enumerate(opens):
        for pos in positions.values():
            pay = pos.alt_qty * settlements[day, 0, pos.alt_idx] + pos.btc_qty * settlements[day, 0, BTC_IDX]
            pos.funding += pay
            cash -= pay
        if day == final:
            for a in sorted(list(positions)):
                cash += _close_paired(positions, a, opening, fee, day, result)
            result.nav.append(cash)
            if cash <= 0 or not np.isfinite(cash):
                result.failed = True
            return result
        sig_day = day - lag
        if sig_day >= 0:
            for a in sorted(list(positions)):
                if exits[sig_day, a]:
                    cash += _close_paired(positions, a, opening, fee, day, result)
        nav = cash + sum(pos.value(opening) for pos in positions.values())
        if nav <= 0 or not np.isfinite(nav):
            result.failed = True
            return result
        if sig_day >= 0:
            reqs = []
            m_alt_t = nav / (2 * K_MAX_37)
            for a in range(n_alts):
                direction = int(entries[sig_day, a])
                if direction != 0 and a not in positions:
                    beta = float(entry_betas[sig_day, a])
                    m_tot_t = m_alt_t * (1.0 + abs(beta))
                    reqs.append((a, direction, beta, m_alt_t, m_tot_t))
            if reqs:
                total_target = sum(item[4] for item in reqs)
                available = max(0.0, cash / (1.0 + fee))
                scale = min(1.0, available / total_target) if total_target > 0 else 0.0
                filled_today = 0
                for a, direction, beta, m_alt_t, m_tot_t in reqs:
                    m_tot = m_tot_t * scale
                    if m_tot <= 1e-12:
                        continue
                    m_alt = m_alt_t * scale
                    alt_idx = ALT_INDICES[a]
                    alt_p, btc_p = float(opening[alt_idx]), float(opening[BTC_IDX])
                    alt_qty = direction * m_alt / alt_p
                    btc_qty = (-direction * beta) * m_alt / btc_p
                    entry_fee = m_tot * fee
                    positions[a] = PairedPosition(
                        alt_idx=alt_idx, alt_qty=alt_qty, alt_entry=alt_p,
                        btc_qty=btc_qty, btc_entry=btc_p,
                        total_margin=m_tot, entry_fee=entry_fee,
                    )
                    cash -= m_tot + entry_fee
                    filled_today += 1
                    result.fills.append((day, a, "entry", alt_p, alt_qty, btc_p, btc_qty))
                if filled_today > result.max_bar_entries:
                    result.max_bar_entries = filled_today
                if len(positions) > result.max_concurrent:
                    result.max_concurrent = len(positions)
        for pos in positions.values():
            pay = (pos.alt_qty * settlements[day, 1:, pos.alt_idx].sum()
                   + pos.btc_qty * settlements[day, 1:, BTC_IDX].sum())
            pos.funding += pay
            cash -= pay
        closing = cash + sum(pos.value(closes[day]) for pos in positions.values())
        result.nav.append(closing)
        if closing <= 0 or not np.isfinite(closing):
            result.failed = True
            return result
    return result


def _close_long(positions: dict[int, LongPosition], idx: int, price: float,
                fee: float, bar: int, result: PathResult) -> float:
    pos = positions.pop(idx)
    exit_fee = abs(pos.quantity) * price * fee
    cash_delta = pos.value(price) - exit_fee
    pnl = pos.quantity * (price - pos.entry) - pos.funding - pos.fee - exit_fee
    result.trades.append((pnl, pos.margin, idx))
    result.fills.append((bar, idx, "exit", price, pos.quantity))
    return cash_delta


def simulate_newi03(bar_times: np.ndarray, opens: np.ndarray, closes: np.ndarray,
                    candidates: list[list[int]], atr14: np.ndarray,
                    settlements: np.ndarray, fee: float, lag: int) -> PathResult:
    """4h long-only elastic rebound simulator with ATR stop, 24h expiry, 8h funding."""
    cash = 1.0
    positions: dict[int, LongPosition] = {}
    result = PathResult([], [], [])
    final = len(opens) - 1
    for bar, opening in enumerate(opens):
        if bar > 0 and bar_times[bar] % FUNDING_STEP == 0:
            for idx, pos in positions.items():
                pay = pos.quantity * settlements[bar, idx]
                pos.funding += pay
                cash -= pay
        if bar == final:
            for idx in sorted(list(positions)):
                cash += _close_long(positions, idx, float(opening[idx]), fee, bar, result)
            result.nav.append(cash)
            if cash <= 0 or not np.isfinite(cash):
                result.failed = True
            return result
        exited_on_bar = set()
        for idx in sorted(list(positions)):
            pos = positions[idx]
            if bar == pos.expiry_bar or (pos.stop_exit_bar is not None and bar == pos.stop_exit_bar):
                cash += _close_long(positions, idx, float(opening[idx]), fee, bar, result)
                exited_on_bar.add(idx)
        nav = cash + sum(pos.value(float(opening[idx])) for idx, pos in positions.items())
        if nav <= 0 or not np.isfinite(nav):
            result.failed = True
            return result
        sig_bar = bar - lag
        if sig_bar >= 0 and candidates[sig_bar]:
            slots = min(MAX_BAR_ENTRIES_03, MAX_CONCURRENT_03 - len(positions))
            if slots > 0:
                chosen = [i for i in candidates[sig_bar]
                          if i not in positions and i not in exited_on_bar][:slots]
                if chosen:
                    target_margin = nav / MAX_CONCURRENT_03
                    total_target = len(chosen) * target_margin
                    available = max(0.0, cash / (1.0 + fee))
                    scale = min(1.0, available / total_target) if total_target > 0 else 0.0
                    margin = target_margin * scale
                    if margin > 1e-12:
                        filled_now = 0
                        for idx in chosen:
                            price = float(opening[idx])
                            qty = margin / price
                            stop_lvl = price - STOP_ATR_MULT_03 * float(atr14[sig_bar, idx])
                            positions[idx] = LongPosition(
                                quantity=qty, margin=margin, entry=price,
                                fee=margin * fee, expiry_bar=bar + HOLD_BARS_03,
                                stop_level=stop_lvl,
                            )
                            cash -= margin * (1.0 + fee)
                            filled_now += 1
                            result.fills.append((bar, idx, "entry", price, qty))
                        if filled_now > result.max_bar_entries:
                            result.max_bar_entries = filled_now
                        if len(positions) > result.max_concurrent:
                            result.max_concurrent = len(positions)
        closing = cash + sum(pos.value(float(closes[bar, idx])) for idx, pos in positions.items())
        result.nav.append(closing)
        if closing <= 0 or not np.isfinite(closing):
            result.failed = True
            return result
        for idx, pos in positions.items():
            if pos.stop_exit_bar is None and closes[bar, idx] < pos.stop_level:
                pos.stop_exit_bar = min(pos.expiry_bar, bar + lag)
    return result


def _top3_excluded_metrics(trades, symbols):
    by_sym = defaultdict(float)
    for pnl, _, idx in trades:
        by_sym[idx] += pnl
    if not by_sym:
        return None, None
    ranked = sorted(by_sym, key=lambda idx: (-by_sym[idx], symbols[idx]))
    excluded = set(ranked[:3])
    rem = [(pnl, margin) for pnl, margin, idx in trades if idx not in excluded]
    if not rem:
        return None, None
    rem_pnl = np.asarray([p for p, _ in rem], dtype=float)
    rem_loss = -rem_pnl[rem_pnl < 0].sum()
    ev_bp = float(np.mean([p / m for p, m in rem]) * 10_000)
    pf = float(rem_pnl[rem_pnl > 0].sum() / rem_loss) if rem_loss > 0 else None
    return ev_bp, pf


def score(path: PathResult, dates, symbols, btc_2022: float):
    if path.failed:
        return dict.fromkeys(METRICS) | {
            "status": "NAV_FAIL", "annual_returns": None, "positive_pnl_share": None,
            "top3_excl_ev_bp": None, "top3_excl_pf": None,
            "2018_relative": None, "2022_btc_relative": None,
            "max_bar_entries_observed": int(path.max_bar_entries),
            "max_concurrent_observed": int(path.max_concurrent),
        }
    pnl = np.asarray([p for p, _, _ in path.trades], dtype=float)
    loss = -pnl[pnl < 0].sum() if len(pnl) else 0.0
    nav = np.r_[1.0, path.nav]
    annual = pd.Series(path.nav, index=dates.year).groupby(level=0).last()
    previous = annual.shift(fill_value=1.0)
    gains = (annual - previous).clip(lower=0.0)
    returns = annual / previous - 1.0
    top3_ev, top3_pf = _top3_excluded_metrics(path.trades, symbols)
    rel_2022 = float(returns.loc[2022] - btc_2022) if 2022 in returns.index else None
    return {
        "status": "OK",
        "trades": int(len(pnl)),
        "pf": float(pnl[pnl > 0].sum() / loss) if loss > 0 else None,
        "ev_bp": float(np.mean([p / m for p, m, _ in path.trades]) * 10_000) if len(pnl) else None,
        "mdd": float((1.0 - nav / np.maximum.accumulate(nav)).max()),
        "net_return": float(nav[-1] - 1.0),
        "annual_returns": {str(year): float(val) for year, val in returns.items()},
        "positive_pnl_share": (
            {str(year): float(val / gains.sum()) for year, val in gains.items()}
            if gains.sum() > 0 else None
        ),
        "top3_excl_ev_bp": top3_ev,
        "top3_excl_pf": top3_pf,
        "2018_relative": None,
        "2022_btc_relative": rel_2022,
        "max_bar_entries_observed": int(path.max_bar_entries),
        "max_concurrent_observed": int(path.max_concurrent),
    }


def _year_btc_return(btc_frame: pd.DataFrame, dates, year: int) -> float:
    complete = btc_frame.iloc[:-1]
    sub = complete.loc[dates[:-1].year == year]
    return float(sub.close.iloc[-1] / sub.open.iloc[0] - 1.0)


def evaluate_newi37(daily_bars, cashflows):
    index = daily_bars[UM_SYMBOLS[0]].index
    dates = pd.to_datetime(index, unit="ms", utc=True)
    opens = np.column_stack([daily_bars[s]["open"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    highs = np.column_stack([daily_bars[s]["high"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    lows = np.column_stack([daily_bars[s]["low"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    closes = np.column_stack([daily_bars[s]["close"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    closes[-1] = opens[-1]
    settlements = np.stack([
        np.column_stack([
            cashflows[s].reindex(index + step * FUNDING_STEP, fill_value=0.0).to_numpy(dtype=float)
            for s in UM_SYMBOLS
        ])
        for step in range(3)
    ], axis=1)
    btc_2022 = _year_btc_return(daily_bars[BTC_SYMBOL], dates, 2022)
    axes = GRIDS["NEWI-37"]
    cells = []
    for x, y in product(range(3), repeat=2):
        breakout_days, exit_days = axes[0][x], axes[1][y]
        exits, entries, entry_betas = signals_newi37(
            highs[:-1], lows[:-1], closes[:-1], breakout_days, exit_days,
        )
        scenarios = {}
        for name, (fee, lag) in SCENARIOS.items():
            path = simulate_newi37(opens, closes, exits, entries, entry_betas, settlements, fee, lag)
            scenarios[name] = score(path, dates, ALT_SYMBOLS, btc_2022)
        cells.append({
            "id": f"I37-{3 * x + y + 1:02}", "family": "NEWI-37",
            "axis_a": breakout_days, "axis_b": exit_days, "x": x, "y": y, **scenarios,
        })
    return cells, btc_2022


def evaluate_newi03(bars_4h, disloc_4h, flush_4h, cashflows):
    index = bars_4h[UM_SYMBOLS[0]].index
    bar_times = index.to_numpy(dtype=np.int64)
    dates = pd.to_datetime(index, unit="ms", utc=True)
    opens = np.column_stack([bars_4h[s]["open"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    highs = np.column_stack([bars_4h[s]["high"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    lows = np.column_stack([bars_4h[s]["low"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    closes = np.column_stack([bars_4h[s]["close"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    closes[-1] = opens[-1]
    disloc_mat = np.column_stack([disloc_4h[s] for s in UM_SYMBOLS])
    flush_mat = np.column_stack([flush_4h[s] for s in UM_SYMBOLS])
    settlements = np.column_stack([
        cashflows[s].reindex(index, fill_value=0.0).to_numpy(dtype=float)
        for s in UM_SYMBOLS
    ])
    btc_2022 = _year_btc_return(bars_4h[BTC_SYMBOL], dates, 2022)
    axes = GRIDS["NEWI-03"]
    cells = []
    for x, y in product(range(3), repeat=2):
        oi_thresh, disloc_thresh = axes[0][x], axes[1][y]
        cands, atr14 = signals_newi03(
            opens[:-1], highs[:-1], lows[:-1], closes[:-1],
            disloc_mat, flush_mat, oi_thresh, disloc_thresh,
        )
        scenarios = {}
        for name, (fee, lag) in SCENARIOS.items():
            path = simulate_newi03(bar_times, opens, closes, cands, atr14, settlements, fee, lag)
            scenarios[name] = score(path, dates, UM_SYMBOLS, btc_2022)
        cells.append({
            "id": f"I03-{3 * x + y + 1:02}", "family": "NEWI-03",
            "axis_a": oi_thresh, "axis_b": disloc_thresh, "x": x, "y": y, **scenarios,
        })
    return cells, btc_2022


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
                fraction = sum(
                    other["base"]["net_return"] is not None
                    and other["base"]["net_return"] >= 0.5 * value
                    for other in neighbors
                ) / len(neighbors)
            row.update(
                neighbors=len(neighbors), flatness=fraction,
                flatness_pass=fraction is not None and fraction >= 0.7,
                edge=(row["x"], row["y"]) != (1, 1),
            )
        ranked = sorted(
            (row for row in rows if row["base"]["net_return"] is not None),
            key=lambda row: (-row["base"]["net_return"], row["id"]),
        )
        winner = ranked[0] if ranked else None
        promotable = bool(
            winner and not winner["edge"]
            and winner["base"]["net_return"] > 0
            and winner["flatness_pass"]
        )
        stats = {}
        for scenario, metric in product(SCENARIOS, METRICS):
            values = [row[scenario][metric] for row in rows if row[scenario][metric] is not None]
            stats[f"{scenario}_{metric}"] = {
                "n": len(values),
                "median": float(np.median(values)) if values else None,
                "q25": float(np.quantile(values, 0.25)) if values else None,
            }
        output[family] = {
            "winner": winner["id"] if winner else None,
            "winner_promotable": promotable,
            "stats": stats,
        }
    return output


def write_output(path: Path, text: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent) as stream:
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
        os.link(stream.name, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path, help="local raw/ directory containing MANIFEST.csv")
    parser.add_argument("--out", required=True, type=Path, help="new .json output path under trading_data")
    args = parser.parse_args()
    try:
        raw, out = data_path(args.data_root), data_path(args.out)
        if (out.suffix != ".json" or out.exists() or not out.parent.is_dir()
                or not raw.is_dir() or out.is_relative_to(raw)):
            raise ValueError("require existing raw/ and a new .json outside raw/ in an existing output directory")
        prereg_sha = digest(Path(__file__).with_name(FROZEN))
        if prereg_sha != FROZEN_SHA256:
            raise ValueError(f"frozen prereg SHA-256 mismatch: {prereg_sha}")
        specs = list(input_specs(raw))
        manifest = verify_inputs(raw, specs)
        daily_bars, cashflows, bars_4h, disloc_4h, flush_4h, metrics_qa = load_inputs(specs)
        cells_37, btc_2022_daily = evaluate_newi37(daily_bars, cashflows)
        cells_03, btc_2022_4h = evaluate_newi03(bars_4h, disloc_4h, flush_4h, cashflows)
        cells = cells_37 + cells_03
        report = {
            "scope": "TRAIN_ONLY_NOT_G",
            "train_cutoff_ms": TRAIN_CUTOFF,
            "last_open_ms": LAST_OPEN,
            "prereg_sha256": prereg_sha,
            "supersedes_prereg_sha256": SUPERSEDES_PREREG_SHA256,
            "code_sha256": digest(Path(__file__)),
            "data_quality": {
                "um_metrics_oi_nonpositive": metrics_qa,
            },
            "input_manifest": manifest,
            "benchmarks": {
                "newi37_btc_um_2022": btc_2022_daily,
                "newi03_btc_um_2022": btc_2022_4h,
            },
            "cells": cells,
            "families": summaries(cells),
        }
        write_output(out, json.dumps(report, indent=2, allow_nan=False) + "\n")
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"PLAN_I crypto lane P R2: {exc}\n")


if __name__ == "__main__":
    main()
