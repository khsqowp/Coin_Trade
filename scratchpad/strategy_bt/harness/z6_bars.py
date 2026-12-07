"""Lane Z6: 54-symbol 1m integrity QA, 30m/60m BarSet builder, and daily OHLCV parity.

Strict guardrails:
  - Reads local monthly 1m archives strictly <= 2023-10 (never opens 2023-11.parquet).
  - Reads Z6 daily 1m ZIPs strictly <= 2023-11-06 after verifying .CHECKSUM SHA-256.
  - Masks post-delisting zero-volume phantom bars strictly after d1 last_active_utc
    (asserting zero volume on every masked bar).
  - Builds y5_timeframe-compatible 30m/60m zstd parquets on the exact TRAIN grid
    [2020-11-01 00:00 UTC .. 2023-11-06 00:00 UTC] (close_ms <= COIN_TRAIN_CUTOFF_MS).
  - Verifies 30m->1d vs 60m->1d vs BA2 daily panel OHLCV parity and M5 15-symbol parity.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import json
import os
from pathlib import Path
import sys
from types import MappingProxyType
from typing import Any
import zipfile

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir, require_within_trading_data  # noqa: E402
import ba2_loaders  # noqa: E402  (read-only import)
import hx_coin  # noqa: E402  (read-only import)
import y5_timeframe as TF  # noqa: E402  (read-only import)
import z6_archive as Z6A  # noqa: E402

START_MS = 1_604_188_800_000   # 2020-11-01 00:00:00 UTC
STOP_MS = 1_699_228_800_000    # 2023-11-06 00:00:00 UTC (= ba2_loaders.COIN_TRAIN_CUTOFF_MS)
DAILY_END_MS = 1_698_796_800_000  # 2023-11-01 00:00:00 UTC (1095 complete days 2020-11-01..2023-10-31)
MINUTE_MS = Z6A.MINUTE_MS
DAY_MS = Z6A.DAY_MS
FIELDS = ("open", "high", "low", "close", "volume", "quote_volume")
OHLC_FIELDS = ("open", "high", "low", "close")
VOL_FIELDS = ("volume", "quote_volume")
BASE_MINUTES = (30, 60)


def _month_bounds_ms(month: str) -> tuple[int, int]:
    p = Z6A.assert_local_month_allowed(month)
    start = pd.Timestamp(f"{p}-01", tz="UTC")
    end = start + pd.offsets.MonthBegin(1)
    return int(start.value // 1_000_000), int(end.value // 1_000_000)


def read_local_um_month_1m(path: Path, month: str) -> pd.DataFrame:
    """Read a local monthly UM 1m parquet strictly <= 2023-10 with row-group bound check."""
    low_ms, high_ms = _month_bounds_ms(month)
    p = require_within_trading_data(path)
    cols = ["open_time", *FIELDS]
    with p.open("rb") as f:
        pf = pq.ParquetFile(f)
        t_col = pf.schema.names.index("open_time")
        for rg in range(pf.metadata.num_row_groups):
            stats = pf.metadata.row_group(rg).column(t_col).statistics
            if not stats or not stats.has_min_max or not (low_ms <= stats.min <= stats.max < high_ms):
                raise ValueError(f"Row-group open_time boundary unproved in {p.name}")
        df = pf.read(columns=cols).to_pandas()
    df["open_time"] = df["open_time"].astype(np.int64)
    for col in FIELDS:
        df[col] = df[col].astype(np.float64)
    return Z6A.validate_1m_frame(df, low_ms, high_ms, label=str(p.name))


def read_local_delisted_month_1m(path: Path, symbol: str, month: str) -> pd.DataFrame:
    """Read a local delisted monthly UM 1m ZIP strictly <= 2023-10."""
    low_ms, high_ms = _month_bounds_ms(month)
    p = require_within_trading_data(path)
    expected_csv = f"{symbol}-1m-{month}.csv"
    with zipfile.ZipFile(p) as zf:
        infos = zf.infolist()
        if len(infos) != 1 or infos[0].filename != expected_csv:
            raise ValueError(f"Unexpected delisted ZIP members in {p.name}")
        with zf.open(infos[0]) as stream:
            rows = list(csv.reader(io.TextIOWrapper(stream, encoding="utf-8-sig")))
    if rows and rows[0] and rows[0][0] == "open_time":
        rows.pop(0)
    if not rows or any(len(r) != len(Z6A.KLINE_COLS) for r in rows):
        raise ValueError(f"Bad delisted CSV in {p.name}")
    # Extract only open_time + FIELDS (indices 0,1,2,3,4,5,7)
    idx_map = [0, 1, 2, 3, 4, 5, 7]
    cols = ["open_time", *FIELDS]
    data = [[r[i] for i in idx_map] for r in rows]
    df = pd.DataFrame(data, columns=cols)
    df["open_time"] = pd.to_numeric(df["open_time"], errors="raise").astype(np.int64)
    for col in FIELDS:
        df[col] = pd.to_numeric(df[col], errors="raise").astype(np.float64)
    return Z6A.validate_1m_frame(df, low_ms, high_ms, label=p.name)


def read_z6_daily_1m(out_dir: Path, symbol: str, day: str) -> pd.DataFrame:
    """Read and checksum-verify one Z6 daily 1m ZIP."""
    key = Z6A.daily_1m_key(symbol, day)
    target = require_within_trading_data(out_dir / "raw_daily/klines" / key)
    sidecar = require_within_trading_data(target.with_suffix(".zip.CHECKSUM"))
    body = target.read_bytes()
    Z6A.verify_checksum_sidecar(sidecar.read_bytes(), body, target.name)
    df = Z6A.parse_daily_1m_zip(body, symbol, day)
    return df[["open_time", *FIELDS]]


def aggregate_complete_bars(
    frame_1m: pd.DataFrame,
    minutes: int,
    grid_ms: np.ndarray,
    stop_ms: int = STOP_MS,
    *,
    require_full_bucket: bool = True,
) -> pd.DataFrame:
    """Aggregate 1m klines into complete N-minute bars on grid_ms plus stop_ms liquidation open."""
    if minutes not in BASE_MINUTES:
        raise ValueError(f"Unsupported bar duration: {minutes}")
    step = minutes * MINUTE_MS
    out = pd.DataFrame(np.nan, index=grid_ms, columns=list(FIELDS), dtype=np.float64)
    if frame_1m.empty:
        return out

    # Strictly keep 1m bars belonging to complete bars with close_ms <= stop_ms
    ts = frame_1m["open_time"].to_numpy(dtype=np.int64)
    sub = frame_1m.loc[(ts >= grid_ms[0]) & (ts < stop_ms)]
    if not sub.empty:
        buckets = (sub["open_time"].to_numpy(dtype=np.int64) // step) * step
        g = sub.groupby(buckets, sort=True)
        agg = g.agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
            quote_volume=("quote_volume", "sum"),
        )
        if require_full_bucket:
            counts = g.size()
            agg = agg.loc[counts == minutes]
        valid_idx = agg.index.intersection(grid_ms[:-1])
        if len(valid_idx):
            out.loc[valid_idx, list(FIELDS)] = agg.loc[valid_idx, list(FIELDS)].to_numpy(dtype=np.float64)

    # Boundary liquidation open at stop_ms (matches M5_data.py & y5_timeframe.py)
    at_stop = frame_1m.loc[ts == stop_ms]
    if len(at_stop) == 1:
        open_px = float(at_stop["open"].iloc[0])
        out.loc[stop_ms, ["open", "close"]] = open_px
    return out


def mask_post_delist_phantom(
    frame_1m: pd.DataFrame, last_active_ms: int | None, symbol: str
) -> tuple[pd.DataFrame, int]:
    """Remove trailing post-delist bars strictly after last_active_ms after asserting 0 volume."""
    if last_active_ms is None or frame_1m.empty:
        return frame_1m, 0
    ts = frame_1m["open_time"].to_numpy(dtype=np.int64)
    after_mask = ts > last_active_ms
    n_after = int(after_mask.sum())
    if n_after == 0:
        return frame_1m, 0
    after_vols = frame_1m.loc[after_mask, "volume"].to_numpy(dtype=np.float64)
    if (after_vols > 0.0).any():
        raise ValueError(f"Non-zero volume found after last_active_ms for delisted {symbol}")
    return frame_1m.loc[~after_mask].reset_index(drop=True), n_after


def load_merged_symbol_1m(
    symbol: str,
    base_dir: Path,
    out_dir: Path,
    delist_info: dict[str, Any] | None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load, merge, and verify all TRAIN 1m data (local monthly <=2023-10 + Z6 daily <=2023-11-06)."""
    parts: list[pd.DataFrame] = []
    n_local_months = 0
    n_daily_gap = 0
    n_daily_tail = 0

    is_delisted = delist_info is not None
    if is_delisted:
        active_days = int(delist_info["active_days_in_panel"])
        if active_days == 0:
            return pd.DataFrame(columns=["open_time", *FIELDS]), {
                "symbol": symbol, "active": False, "reason": "pre_window_delisted",
                "local_months": 0, "daily_gap_files": 0, "daily_tail_files": 0,
                "total_1m_rows": 0, "masked_phantom_1m": 0, "internal_gap_1m": 0,
                "duplicates": 0, "non_monotonic": 0,
            }
        dl_dir = require_within_trading_data(base_dir / "binance_delisted/data/futures/um/monthly/klines" / symbol / "1m")
        for m in Z6A.MONTHS_LOCAL:
            zp = require_within_trading_data(dl_dir / f"{symbol}-1m-{m}.zip")
            if zp.is_file():
                parts.append(read_local_delisted_month_1m(zp, symbol, m))
                n_local_months += 1
        last_active_ms = int(pd.Timestamp(delist_info["last_active_utc"]).value // 1_000_000)
    else:
        um_dir = require_within_trading_data(base_dir / "binance/um_klines_1m" / symbol)
        for m in Z6A.MONTHS_LOCAL:
            pq_path = require_within_trading_data(um_dir / f"{m}.parquet")
            if pq_path.is_file():
                parts.append(read_local_um_month_1m(pq_path, m))
                n_local_months += 1
        last_active_ms = None

    # Append Z6 daily gap-fill and tail files if present on disk
    daily_root = require_within_trading_data(out_dir / "raw_daily/klines" / symbol / "1m")
    if daily_root.is_dir():
        for zp in sorted(daily_root.glob(f"{symbol}-1m-*.zip")):
            day = zp.stem.removeprefix(f"{symbol}-1m-")
            Z6A.assert_train_day_allowed(day)
            parts.append(read_z6_daily_1m(out_dir, symbol, day))
            if day in Z6A.TAIL_DATES:
                n_daily_tail += 1
            else:
                n_daily_gap += 1

    if not parts:
        return pd.DataFrame(columns=["open_time", *FIELDS]), {
            "symbol": symbol, "active": False, "reason": "post_train_listed",
            "local_months": 0, "daily_gap_files": 0, "daily_tail_files": 0,
            "total_1m_rows": 0, "masked_phantom_1m": 0, "internal_gap_1m": 0,
            "duplicates": 0, "non_monotonic": 0,
        }

    merged = pd.concat(parts, ignore_index=True)
    # Sort by open_time only to interleave monthly + gap-fill daily files; duplicates still fail!
    merged = merged.sort_values("open_time", kind="mergesort").reset_index(drop=True)
    merged, n_phantom = mask_post_delist_phantom(merged, last_active_ms, symbol)

    max_allowed_ms = STOP_MS + DAY_MS  # 2023-11-07 00:00:00 UTC exclusive
    Z6A.validate_1m_frame(merged, START_MS, max_allowed_ms, label=f"merged:{symbol}")

    ts = merged["open_time"].to_numpy(dtype=np.int64)
    diffs = np.diff(ts)
    span_1m = int((ts[-1] - ts[0]) // MINUTE_MS) + 1
    internal_gap_1m = span_1m - len(ts)

    qa = {
        "symbol": symbol,
        "active": True,
        "reason": "delisted_in_train" if is_delisted else "active_in_train",
        "local_months": n_local_months,
        "daily_gap_files": n_daily_gap,
        "daily_tail_files": n_daily_tail,
        "total_1m_rows": int(len(ts)),
        "masked_phantom_1m": n_phantom,
        "first_open_utc": pd.Timestamp(int(ts[0]), unit="ms", tz="UTC").isoformat(),
        "last_open_utc": pd.Timestamp(int(ts[-1]), unit="ms", tz="UTC").isoformat(),
        "internal_gap_1m": int(internal_gap_1m),
        "duplicates": int((diffs == 0).sum()),
        "non_monotonic": int((diffs < 0).sum()),
    }
    return merged, qa


def _write_parquet_atomic(frame: pd.DataFrame, target: Path) -> str:
    """Write a zstd parquet atomically inside trading_data and return SHA-256."""
    dest = require_within_trading_data(target)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = require_within_trading_data(dest.with_name(f"{dest.name}.{os.getpid()}.part"))
    try:
        frame.to_parquet(tmp, compression="zstd")
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            tmp.unlink()
    return Z6A.sha256_file(dest)


def rebucket_strict(base: TF.BarSet, minutes: int) -> TF.BarSet:
    """Rebucket via y5_timeframe.rebucket and mask all fields to NaN on any partial bucket."""
    derived = TF.rebucket(base, minutes)
    complete = np.logical_and.reduce([np.isfinite(derived.fields[f]) for f in FIELDS])
    cleaned = {f: np.where(complete, derived.fields[f], np.nan) for f in FIELDS}
    return TF.BarSet(derived.step_ms, derived.open_ms, derived.symbols, MappingProxyType(cleaned))


def load_z6_barset(minutes: int, out_dir: Path | None = None) -> TF.BarSet:
    """Load Z6 54-symbol BarSet (30m/60m base or 240m/1440m strict rebucketed) with SHA-256 check."""
    if minutes in TF.DERIVED_MINUTES:
        return rebucket_strict(load_z6_barset(30, out_dir=out_dir), minutes)
    if minutes not in BASE_MINUTES:
        raise ValueError(f"Unsupported timeframe: {minutes}")
    _, _, default_out = Z6A.z6_paths()
    root_out = require_within_trading_data(out_dir or default_out)
    target = require_within_trading_data(root_out / f"bars_{minutes}m_54.parquet")
    manifest = json.loads(require_within_trading_data(root_out / "z6_manifest.json").read_text())
    expected_sha = manifest["bar_parquets"][f"{minutes}m"]["sha256"]
    if Z6A.sha256_file(target) != expected_sha:
        raise ValueError(f"Z6 {minutes}m parquet SHA-256 mismatch")
    frame = pd.read_parquet(target)
    symbols = tuple(dict.fromkeys(frame.columns.get_level_values(0)))
    open_ms = frame.index.to_numpy(dtype=np.int64)[:-1]
    if open_ms[-1] + minutes * MINUTE_MS > STOP_MS:
        raise ValueError("HOLDOUT BLOCKED: bar close_ms exceeds COIN_TRAIN_CUTOFF_MS")
    fields = {f: frame.xs(f, axis=1, level=1).to_numpy(dtype=np.float64)[:-1] for f in FIELDS}
    return TF.BarSet(minutes * MINUTE_MS, open_ms, symbols, MappingProxyType(fields))


def verify_daily_parity(
    bars_30m: TF.BarSet,
    bars_60m: TF.BarSet,
    panel_54: Any,
    *,
    rtol_ohlc: float = 1e-9,
    rtol_vol: float = 1e-6,
    atol: float = 1e-8,
) -> dict[str, Any]:
    """Compare 30m->1d and 60m->1d aggregations against BA2 54-symbol daily OHLCV."""
    d1_from_30 = rebucket_strict(bars_30m, 1440)
    d1_from_60 = rebucket_strict(bars_60m, 1440)

    # 1. Exact agreement between 30m->1d and 60m->1d on all 1,100 days x 54 symbols
    base_30_vs_60_mismatches = 0
    for f in FIELDS:
        a, b = d1_from_30.fields[f], d1_from_60.fields[f]
        both_nan = np.isnan(a) & np.isnan(b)
        close_ok = np.isclose(a, b, rtol=1e-11, atol=1e-10, equal_nan=True)
        base_30_vs_60_mismatches += int((~(both_nan | close_ok)).sum())

    # 2. Align to BA2 daily panel complete days (2020-11-01..2023-10-31 = 1,095 days)
    n_days = panel_54.highs.shape[0]
    daily_ms = panel_54.index_ms[:n_days]
    if not np.array_equal(d1_from_30.open_ms[:n_days], daily_ms):
        raise ValueError("Daily grid misalignment between Z6 1d and BA2 panel_54")
    if tuple(bars_30m.symbols) != tuple(panel_54.symbols):
        raise ValueError("Symbol ordering mismatch between Z6 and BA2 panel_54")

    ba2_map = {
        "open": panel_54.opens[:n_days],
        "high": panel_54.highs[:n_days],
        "low": panel_54.lows[:n_days],
        "close": panel_54.closes[:n_days],
        "volume": panel_54.volume[:n_days],
        "quote_volume": panel_54.qvol_eff[:n_days],
    }

    z6_valid = np.logical_and.reduce([np.isfinite(d1_from_30.fields[f][:n_days]) for f in FIELDS])
    ba2_valid = (
        np.logical_and.reduce([np.isfinite(ba2_map[f]) for f in FIELDS])
        & (ba2_map["close"] > 0)
    )

    both_valid = z6_valid & ba2_valid
    only_z6 = z6_valid & (~ba2_valid)   # e.g., newly gap-filled 2022-02/04 days!
    only_ba2 = (~z6_valid) & ba2_valid  # e.g., partial listing/delisting boundary days (<48 complete 30m bars)

    ohlc_match = np.ones_like(both_valid, dtype=bool)
    vol_match = np.ones_like(both_valid, dtype=bool)
    max_rel_err: dict[str, float] = {}
    field_mismatches: dict[str, int] = {}

    for f in FIELDS:
        a = d1_from_30.fields[f][:n_days]
        b = ba2_map[f]
        rtol = rtol_ohlc if f in OHLC_FIELDS else rtol_vol
        ok = np.isclose(a, b, rtol=rtol, atol=atol)
        bad = both_valid & (~ok)
        field_mismatches[f] = int(bad.sum())
        if f in OHLC_FIELDS:
            ohlc_match &= (~bad)
        else:
            vol_match &= (~bad)
        if both_valid.any():
            denom = np.maximum(np.abs(b[both_valid]), 1e-12)
            rel = np.abs(a[both_valid] - b[both_valid]) / denom
            max_rel_err[f] = float(rel.max())
        else:
            max_rel_err[f] = 0.0

    n_both = int(both_valid.sum())
    n_ohlc_ok = int((both_valid & ohlc_match).sum())
    n_all_ok = int((both_valid & ohlc_match & vol_match).sum())

    per_symbol = []
    for j, sym in enumerate(bars_30m.symbols):
        bv = both_valid[:, j]
        nb = int(bv.sum())
        no = int((bv & ohlc_match[:, j]).sum())
        na = int((bv & ohlc_match[:, j] & vol_match[:, j]).sum())
        per_symbol.append({
            "symbol": sym,
            "complete_day_overlap": nb,
            "ohlc_match_days": no,
            "ohlcv_match_days": na,
            "ohlcv_match_rate": round(na / nb, 6) if nb else None,
            "z6_only_days_gap_filled": int(only_z6[:, j].sum()),
            "ba2_only_partial_boundary_days": int(only_ba2[:, j].sum()),
        })

    return {
        "compared_window": "2020-11-01..2023-10-31",
        "compared_days": int(n_days),
        "rebucket_30m_vs_60m_mismatches": base_30_vs_60_mismatches,
        "complete_symbol_days_compared": n_both,
        "ohlc_match_count": n_ohlc_ok,
        "ohlc_match_rate": round(n_ohlc_ok / n_both, 8) if n_both else 0.0,
        "ohlcv_match_count": n_all_ok,
        "ohlcv_match_rate": round(n_all_ok / n_both, 8) if n_both else 0.0,
        "field_mismatches": field_mismatches,
        "max_relative_error": max_rel_err,
        "z6_only_gap_filled_symbol_days": int(only_z6.sum()),
        "ba2_only_partial_boundary_symbol_days": int(only_ba2.sum()),
        "per_symbol": per_symbol,
    }


def verify_m5_15_parity(bars_30m: TF.BarSet, bars_60m: TF.BarSet) -> dict[str, Any]:
    """Compare Z6 30m/60m bars on the 15 UM_SYMBOLS against existing M5_v1_{30,60}m caches."""
    out: dict[str, Any] = {}
    for minutes, z6_bs in ((30, bars_30m), (60, bars_60m)):
        m5_bs = TF.load_base(minutes)
        if not np.array_equal(z6_bs.open_ms, m5_bs.open_ms):
            raise ValueError(f"M5 {minutes}m open_ms grid mismatch")
        sym_idx = [z6_bs.symbols.index(s) for s in m5_bs.symbols]
        mismatches = 0
        max_abs = 0.0
        for f in FIELDS:
            a = z6_bs.fields[f][:, sym_idx]
            b = m5_bs.fields[f]
            ok = np.isclose(a, b, rtol=1e-11, atol=1e-10, equal_nan=True)
            mismatches += int((~ok).sum())
            diff = np.abs(a - b)
            max_abs = max(max_abs, float(np.nanmax(diff)))
        out[f"{minutes}m"] = {
            "symbols": len(m5_bs.symbols),
            "bars": int(len(m5_bs.open_ms)),
            "cells_compared": int(len(m5_bs.open_ms) * len(m5_bs.symbols) * len(FIELDS)),
            "mismatches": mismatches,
            "max_abs_diff": max_abs,
        }
    return out


def build_all(workers: int = 8) -> dict[str, Any]:
    """Build 54-symbol 30m/60m parquets, verify integrity & parity, and write SHA-256 manifests."""
    root, base, out_dir = Z6A.z6_paths()
    free_before = Z6A.check_disk_free(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    panel_54 = ba2_loaders.load_coin_universe(mode="with_delisted")
    syms_54 = tuple(panel_54.symbols)
    d1_meta = json.loads(require_within_trading_data(root / "d1_panel_20261206.json").read_text())
    delisted_cohorts = d1_meta["cohorts"]["um"]

    grid_30 = np.arange(START_MS, STOP_MS + 1, 30 * MINUTE_MS, dtype=np.int64)
    grid_60 = np.arange(START_MS, STOP_MS + 1, 60 * MINUTE_MS, dtype=np.int64)

    def _process_one(sym: str) -> tuple[str, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
        frame_1m, qa = load_merged_symbol_1m(sym, base, out_dir, delisted_cohorts.get(sym))
        b30 = aggregate_complete_bars(frame_1m, 30, grid_30, STOP_MS)
        b60 = aggregate_complete_bars(frame_1m, 60, grid_60, STOP_MS)
        qa["bars_30m_complete"] = int(np.isfinite(b30["close"].iloc[:-1]).sum())
        qa["bars_60m_complete"] = int(np.isfinite(b60["close"].iloc[:-1]).sum())
        qa["has_stop_liquidation_open"] = bool(np.isfinite(b30.loc[STOP_MS, "open"]))
        return sym, b30, b60, qa

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_process_one, syms_54))

    frames_30 = {sym: b30 for sym, b30, _, _ in results}
    frames_60 = {sym: b60 for sym, _, b60, _ in results}
    qa_rows = [qa for _, _, _, qa in results]

    df_30 = pd.concat(frames_30, axis=1)
    df_60 = pd.concat(frames_60, axis=1)
    df_30.index.name = "open_time"
    df_60.index.name = "open_time"

    p30 = require_within_trading_data(out_dir / "bars_30m_54.parquet")
    p60 = require_within_trading_data(out_dir / "bars_60m_54.parquet")
    sha30 = _write_parquet_atomic(df_30, p30)
    sha60 = _write_parquet_atomic(df_60, p60)

    # Collect SHA-256 of all raw_daily ZIPs stored under z6_um_intraday
    raw_daily_root = require_within_trading_data(out_dir / "raw_daily/klines")
    raw_files: list[dict[str, Any]] = []
    if raw_daily_root.is_dir():
        for zp in sorted(raw_daily_root.rglob("*.zip")):
            rel = str(zp.relative_to(out_dir))
            raw_files.append({
                "path": rel,
                "bytes": int(zp.stat().st_size),
                "sha256": Z6A.sha256_file(zp),
            })

    # Write interim manifest so load_z6_barset can verify checksums end-to-end
    bar_parquets = {
        "30m": {"path": "bars_30m_54.parquet", "rows": int(len(df_30)), "complete_bars": int(len(df_30) - 1),
                "symbols": len(syms_54), "bytes": int(p30.stat().st_size), "sha256": sha30},
        "60m": {"path": "bars_60m_54.parquet", "rows": int(len(df_60)), "complete_bars": int(len(df_60) - 1),
                "symbols": len(syms_54), "bytes": int(p60.stat().st_size), "sha256": sha60},
    }
    manifest_path = require_within_trading_data(out_dir / "z6_manifest.json")
    manifest_path.write_text(json.dumps({"bar_parquets": bar_parquets}, indent=2) + "\n")

    # Reload via load_z6_barset (proving y5_timeframe BarSet compatibility + SHA check!)
    bs_30 = load_z6_barset(30, out_dir=out_dir)
    bs_60 = load_z6_barset(60, out_dir=out_dir)
    bs_4h = rebucket_strict(bs_30, 240)
    bs_1d = rebucket_strict(bs_30, 1440)

    daily_parity = verify_daily_parity(bs_30, bs_60, panel_54)
    m5_parity = verify_m5_15_parity(bs_30, bs_60)
    free_after = Z6A.check_disk_free(out_dir)

    active_syms = [r["symbol"] for r in qa_rows if r["active"]]
    inactive_syms = [r["symbol"] for r in qa_rows if not r["active"]]

    full_manifest = {
        "lane": "Z6",
        "train_window": {
            "start_utc": "2020-11-01T00:00:00+00:00",
            "bar_close_cutoff_utc": "2023-11-06T00:00:00+00:00",
            "daily_archive_max_day": Z6A.TRAIN_END_DAY,
            "local_monthly_max": Z6A.MONTHLY_MAX,
        },
        "disk_free_bytes_before": free_before,
        "disk_free_bytes_after": free_after,
        "universe_counts": {
            "total_54": len(syms_54),
            "active_in_train": len(active_syms),
            "inactive_in_train": len(inactive_syms),
            "inactive_symbols": inactive_syms,
            "previous_y5_15": len(hx_coin.UM_SYMBOLS),
        },
        "integrity_totals": {
            "total_1m_rows_verified": sum(r["total_1m_rows"] for r in qa_rows),
            "total_masked_phantom_1m": sum(r["masked_phantom_1m"] for r in qa_rows),
            "total_internal_gap_1m": sum(r["internal_gap_1m"] for r in qa_rows),
            "total_duplicates": sum(r["duplicates"] for r in qa_rows),
            "total_non_monotonic": sum(r["non_monotonic"] for r in qa_rows),
        },
        "timeframe_shapes": {
            "30m": [int(len(bs_30.open_ms)), len(bs_30.symbols)],
            "60m": [int(len(bs_60.open_ms)), len(bs_60.symbols)],
            "4h": [int(len(bs_4h.open_ms)), len(bs_4h.symbols)],
            "1d": [int(len(bs_1d.open_ms)), len(bs_1d.symbols)],
        },
        "bar_parquets": bar_parquets,
        "raw_daily_zip_count": len(raw_files),
        "raw_daily_zip_total_bytes": sum(r["bytes"] for r in raw_files),
        "daily_parity": daily_parity,
        "m5_15_parity": m5_parity,
        "per_symbol_qa": qa_rows,
        "raw_daily_files": raw_files,
    }
    manifest_bytes = (json.dumps(full_manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    tmp_m = require_within_trading_data(manifest_path.with_name(f"z6_manifest.{os.getpid()}.part"))
    tmp_m.write_bytes(manifest_bytes)
    os.replace(tmp_m, manifest_path)

    # Write standard SHA-256 sidecar file
    sha_lines = [
        f"{sha30}  bars_30m_54.parquet",
        f"{sha60}  bars_60m_54.parquet",
        f"{Z6A.sha256_file(manifest_path)}  z6_manifest.json",
    ] + [f"{r['sha256']}  {r['path']}" for r in raw_files]
    sha_sidecar = require_within_trading_data(out_dir / "Z6_MANIFEST.sha256")
    sha_sidecar.write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

    # Compact git-committable summary (no raw file list, just summary + hashes + per-symbol QA)
    summary = {k: v for k, v in full_manifest.items() if k != "raw_daily_files"}
    summary["z6_manifest_sha256"] = Z6A.sha256_file(manifest_path)
    summary["z6_sha256_sidecar_sha256"] = Z6A.sha256_file(sha_sidecar)
    summary_path = HERE / "z6_manifest_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    summary = build_all(workers=args.workers)
    print(json.dumps({
        "universe": summary["universe_counts"],
        "integrity": summary["integrity_totals"],
        "timeframe_shapes": summary["timeframe_shapes"],
        "daily_parity_ohlc_rate": summary["daily_parity"]["ohlc_match_rate"],
        "daily_parity_ohlcv_rate": summary["daily_parity"]["ohlcv_match_rate"],
        "daily_parity_compared": summary["daily_parity"]["complete_symbol_days_compared"],
        "daily_parity_gap_filled": summary["daily_parity"]["z6_only_gap_filled_symbol_days"],
        "m5_15_parity": summary["m5_15_parity"],
        "bar_parquets": summary["bar_parquets"],
    }, indent=2))


if __name__ == "__main__":
    main()
