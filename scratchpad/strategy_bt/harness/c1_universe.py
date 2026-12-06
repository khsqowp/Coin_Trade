"""Lane C1: Dynamic cross-sectional OOS universe loader & simulators (TRAIN <= 2023-11-06).

Imports frozen runners (i_crypto_lane_s, i_crypto_lane_p_r2) and harness modules
(hx_coin, h10_delisted_panel) read-only without modifying any existing file.

Strict guardrails:
  - TRADING_DATA_DIR must equal /home/noroot/CODE/Coin_Trade/trading_data (fail-closed).
  - Never opens or reads any monthly parquet file with stem > "2023-11".
  - Enforces PyArrow pushdown filters open_time < LAST_OPEN + MINUTE and
    calc_time < LAST_OPEN + 1001 (strictly <= 2023-11-06 00:00 UTC).
  - Supports arbitrary funding intervals (2h, 4h, 8h) mapped to exact pre-settlement 1m marks.
  - No OHLC imputation/forward-fill in the primary panel; optional mark-price gap bridge
    is strictly separated for the 5-day 2022-02/04 local kline-gap sensitivity diagnostic only.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir, require_within_trading_data
import h10_delisted_panel as h10  # read-only import
import hx_coin as H  # read-only import
import i_crypto_lane_p_r2 as lane_p  # frozen runner, read-only import
import i_crypto_lane_s as lane_s  # frozen runner, read-only import

BTC_SYMBOL = lane_s.BTC_SYMBOL
USED_UM_SYMBOLS: tuple[str, ...] = tuple(lane_s.UM_SYMBOLS)
USED_SPOT_SYMBOLS: tuple[str, ...] = tuple(lane_s.SPOT_SYMBOLS)

START_UM = lane_s.START_06      # 2020-11-01T00:00:00Z
START_SPOT = lane_s.START_05    # 2018-07-01T00:00:00Z
TRAIN_CUTOFF = lane_s.TRAIN_CUTOFF  # 2023-11-06T16:00:00Z
LAST_OPEN = lane_s.LAST_OPEN    # 2023-11-06T00:00:00Z
MINUTE = lane_s.MINUTE
DAY = lane_s.DAY
FUNDING_STEP = lane_s.FUNDING_STEP
MAX_MONTH_STR = "2023-11"
UM_MIN_MONTH_STR = "2020-11"
SPOT_MIN_MONTH_STR = "2018-07"


def trading_data_root() -> Path:
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def binance_root() -> Path:
    return require_within_trading_data(trading_data_root() / "external/crypto/binance")


def c1_cache_dir() -> Path:
    return require_within_trading_data(trading_data_root() / "cache/c1_oos")


def assert_train_month_allowed(month_str: str) -> None:
    """Fail-closed guard: reject any monthly file after 2023-11."""
    if not (len(month_str) == 7 and month_str[4] == "-"):
        raise ValueError(f"invalid month string: {month_str!r}")
    if month_str > MAX_MONTH_STR:
        raise ValueError(f"HOLDOUT BLOCKED: refusing to access month > {MAX_MONTH_STR}: {month_str}")


def discover_binance_universes(broot: Path | None = None) -> dict[str, tuple[str, ...]]:
    """Return sorted local Binance UM(35)/Spot(33) lists and exact unused OOS subsets."""
    root = require_within_trading_data(broot or binance_root())
    all_um = tuple(sorted(p.name for p in (root / "um_klines_1m").iterdir() if p.is_dir()))
    all_spot = tuple(sorted(p.name for p in (root / "spot_klines_1m").iterdir() if p.is_dir()))
    used_um_set = set(USED_UM_SYMBOLS)
    used_spot_set = set(USED_SPOT_SYMBOLS)
    oos_um = tuple(s for s in all_um if s not in used_um_set)
    oos_spot = tuple(s for s in all_spot if s not in used_spot_set)
    oos_spot_strict_disjoint = tuple(s for s in oos_spot if s not in used_um_set)
    return {
        "all_um": all_um,
        "used_um": USED_UM_SYMBOLS,
        "oos_um": oos_um,
        "all_spot": all_spot,
        "used_spot": USED_SPOT_SYMBOLS,
        "oos_spot": oos_spot,
        "oos_spot_strict_disjoint": oos_spot_strict_disjoint,
    }


def _list_pre_cutoff_months(sym_dir: Path, min_month: str) -> list[str]:
    if not sym_dir.is_dir():
        return []
    months = []
    for p in sorted(sym_dir.glob("*.parquet")):
        stem = p.stem
        if stem > MAX_MONTH_STR:
            continue
        if stem < min_month:
            continue
        assert_train_month_allowed(stem)
        months.append(stem)
    return months


def _read_kline_month_strict(path: Path, month_str: str, is_um: bool) -> tuple[pd.DataFrame, dict[str, int]]:
    """Read 1m klines strictly within [month_start, min(month_end, LAST_OPEN + MINUTE))."""
    assert_train_month_allowed(month_str)
    path = require_within_trading_data(path)
    p = pd.Period(month_str, freq="M")
    start, end = lane_s.month_range(p)
    min_start = START_UM if is_um else START_SPOT
    if start < min_start or start > LAST_OPEN:
        raise ValueError(f"month {month_str} outside TRAIN window")
    stop = min(end, LAST_OPEN + MINUTE, TRAIN_CUTOFF)
    frame = pq.read_table(
        path,
        columns=lane_s.KLINE_COLS,
        filters=[("open_time", ">=", start), ("open_time", "<", stop)],
        partitioning=None,
    ).to_pandas()
    if frame.empty:
        return frame, {"rows": 0, "zero_vol": 0, "zero_qvol": 0}
    times = frame.pop("open_time")
    if (not pd.api.types.is_integer_dtype(times.dtype) or times.isna().any()
            or (times < start).any() or (times >= stop).any()):
        raise ValueError(f"invalid open_time in {path}")
    idx = times.to_numpy(dtype=np.int64)
    if (idx % MINUTE != 0).any() or (np.diff(idx) <= 0).any():
        raise ValueError(f"disordered or misaligned 1m open_time in {path}")
    frame.index = idx
    lane_s._validate_ohlc(frame, path)
    z_vol, z_qvol = lane_s._validate_volumes(frame, path)
    return frame, {"rows": int(len(idx)), "zero_vol": z_vol, "zero_qvol": z_qvol}


def _read_mark_month_strict(path: Path, month_str: str) -> pd.DataFrame:
    """Read 1m mark-price klines strictly within TRAIN (for funding marks / 5d gap sensitivity)."""
    assert_train_month_allowed(month_str)
    path = require_within_trading_data(path)
    p = pd.Period(month_str, freq="M")
    start, end = lane_s.month_range(p)
    if start < START_UM or start > LAST_OPEN:
        raise ValueError(f"mark month {month_str} outside TRAIN window")
    stop = min(end, LAST_OPEN + MINUTE, TRAIN_CUTOFF)
    frame = pq.read_table(
        path,
        columns=["open_time", "open", "high", "low", "close"],
        filters=[("open_time", ">=", start), ("open_time", "<", stop)],
        partitioning=None,
    ).to_pandas()
    if frame.empty:
        return frame
    times = frame.pop("open_time")
    idx = times.to_numpy(dtype=np.int64)
    if (idx < start).any() or (idx >= stop).any() or (idx % MINUTE != 0).any() or (np.diff(idx) <= 0).any():
        raise ValueError(f"invalid mark open_time in {path}")
    frame.index = idx
    lane_s._validate_ohlc(frame, path)
    return frame


def _read_funding_month_strict(path: Path, month_str: str) -> pd.DataFrame:
    """Read UM funding settlements strictly within TRAIN (calc_time < LAST_OPEN + 1001)."""
    assert_train_month_allowed(month_str)
    path = require_within_trading_data(path)
    p = pd.Period(month_str, freq="M")
    start, end = lane_s.month_range(p)
    if start < START_UM or start > LAST_OPEN:
        raise ValueError(f"funding month {month_str} outside TRAIN window")
    stop = min(end, LAST_OPEN + 1001, TRAIN_CUTOFF)
    frame = pq.read_table(
        path,
        columns=["calc_time", "funding_interval_hours", "last_funding_rate"],
        filters=[("calc_time", ">=", start), ("calc_time", "<", stop)],
        partitioning=None,
    ).to_pandas()
    if frame.empty:
        return frame
    times = frame.pop("calc_time")
    if (not pd.api.types.is_integer_dtype(times.dtype) or times.isna().any()
            or (times < start).any() or (times >= stop).any()):
        raise ValueError(f"invalid calc_time in {path}")
    frame.index = times.to_numpy(dtype=np.int64)
    return frame


def aggregate_general_funding(
    fund_df: pd.DataFrame,
    marks_by_ts: pd.Series,
    index_ms: np.ndarray,
    fallback_marks_by_ts: pd.Series | None = None,
    first_kline_ms: int | None = None,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Aggregate arbitrary-interval (2h/4h/8h) UM funding onto (T+1, 3) settlements & (T,) rates.

    Slot semantics (exact parity with hx_coin / lane_s):
      - slot 0: 00:00 UTC settlement (applied BEFORE day open rebalance)
      - slot 1: intraday settlements in (00:00, 16:00) UTC (applied AFTER day open rebalance)
      - slot 2: intraday settlements in [16:00, 24:00) UTC (applied AFTER day open rebalance)
    """
    n_tot = len(index_ms)
    n_comp = n_tot - 1
    settle = np.zeros((n_tot, 3), dtype=float)
    daily_rate = np.zeros(n_comp, dtype=float)
    if fund_df.empty:
        return settle, daily_rate, {"rows": 0, "non_8h_rows": 0, "fallback_mark_used": 0}

    ms_to_day = {int(ms): i for i, ms in enumerate(index_ms)}
    raw_t = fund_df.index.to_numpy(dtype=np.int64)
    t_min = raw_t // MINUTE * MINUTE
    rates = fund_df["last_funding_rate"].to_numpy(dtype=float)
    intervals = fund_df["funding_interval_hours"].to_numpy(dtype=float)

    if ((raw_t < t_min).any() or (raw_t - t_min > 1000).any()
            or (np.diff(t_min) <= 0).any()
            or not np.isfinite(rates).all() or (np.abs(rates) >= 1.0).any()):
        raise ValueError("invalid funding settlement timestamps or rates")

    fallback_used = 0
    non_8h = int(np.sum(intervals != 8))
    used_rows = 0
    skipped_pre_launch = 0
    min_active_ts = max(int(index_ms[0]), int(first_kline_ms)) if first_kline_ms is not None else int(index_ms[0])

    for t_val, rate in zip(t_min, rates):
        t_int = int(t_val)
        # Skip settlement at/before START_UM or symbol's first 1m launch bar (no position can exist)
        if t_int <= min_active_ts:
            skipped_pre_launch += 1
            continue
        if t_int > int(index_ms[-1]):
            continue
        day_ms = (t_int // DAY) * DAY
        d_idx = ms_to_day.get(day_ms)
        if d_idx is None:
            continue
        # Mark price is 1m close immediately before settlement (t_int - MINUTE -> indexed at t_int)
        mark = marks_by_ts.get(t_int, np.nan)
        if not np.isfinite(mark) and fallback_marks_by_ts is not None:
            mark = fallback_marks_by_ts.get(t_int, np.nan)
            if np.isfinite(mark):
                fallback_used += 1
        if not np.isfinite(mark):
            raise ValueError(f"missing pre-settlement mark at {t_int}")
        rem = t_int - day_ms
        if rem == 0:
            slot = 0
        elif rem < 2 * FUNDING_STEP:
            slot = 1
        else:
            slot = 2
        settle[d_idx, slot] += float(mark) * float(rate)
        if d_idx < n_comp:
            daily_rate[d_idx] += float(rate)
        used_rows += 1

    return settle, daily_rate, {
        "rows": used_rows,
        "non_8h_rows": non_8h,
        "fallback_mark_used": fallback_used,
        "skipped_pre_launch_rows": skipped_pre_launch,
    }


def _reduce_daily_ohlcv_and_marks(
    minutes: pd.DataFrame,
    need_hourly_marks: bool,
) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    full = minutes.loc[minutes.index < LAST_OPEN]
    if full.empty:
        empty_days = pd.DataFrame(columns=["open", "high", "low", "close", "volume", "quote_volume", "count"])
        empty_marks = pd.Series(dtype=float)
    else:
        day_ids = full.index // DAY * DAY
        empty_days = full.groupby(day_ids).agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
            quote_volume=("quote_volume", "sum"),
            count=("open", "size"),
        )
        if need_hourly_marks:
            # Capture every UTC hour-end close (covers 2h, 4h, and 8h funding settlements!)
            hour_ms = 60 * MINUTE
            mark_mask = (full.index + MINUTE) % hour_ms == 0
            empty_marks = full.loc[mark_mask, "close"].copy()
            empty_marks.index = empty_marks.index + MINUTE
        else:
            empty_marks = pd.Series(dtype=float)
    final_open = minutes.loc[minutes.index == LAST_OPEN, "open"]
    return empty_days, empty_marks, final_open


def make_signal_frame(panel: H.CryptoPanel) -> H.SignalFrame:
    """Create SignalFrame safely even when BTCUSDT is not in panel.symbols."""
    btc_idx = panel.symbols.index(BTC_SYMBOL) if BTC_SYMBOL in panel.symbols else -1
    return H.SignalFrame(
        universe=panel.universe,
        symbols=panel.symbols,
        dates=panel.dates[:-1],
        opens=panel.opens[:-1],
        highs=panel.highs,
        lows=panel.lows,
        closes=panel.closes[:-1],
        volume=panel.volume,
        qvol_eff=panel.qvol_eff,
        funding=panel.funding,
        btc_idx=btc_idx,
    )


def _load_single_symbol_um(
    root: Path,
    sym: str,
    index_ms: np.ndarray,
    bridge_kline_gaps_with_mark: bool,
) -> dict[str, Any]:
    kdir = root / "um_klines_1m" / sym
    fdir = root / "um_fundingRate" / sym
    mdir = root / "um_markPriceKlines_1m" / sym
    k_months = _list_pre_cutoff_months(kdir, UM_MIN_MONTH_STR)
    f_months = _list_pre_cutoff_months(fdir, UM_MIN_MONTH_STR)

    n_tot = len(index_ms)
    n_comp = n_tot - 1
    if not k_months:
        return {
            "status": "post_cutoff_no_train_data",
            "k_months": 0,
            "f_months": len(f_months),
            "present": False,
        }

    daily_parts: list[pd.DataFrame] = []
    mark_parts: list[pd.Series] = []
    final_parts: list[pd.Series] = []
    first_kline_ms: int | None = None
    qa = {"files": 0, "rows": 0, "zero_vol": 0, "zero_qvol": 0}
    for m in k_months:
        df_m, st = _read_kline_month_strict(kdir / f"{m}.parquet", m, is_um=True)
        qa["files"] += 1
        qa["rows"] += st["rows"]
        qa["zero_vol"] += st["zero_vol"]
        qa["zero_qvol"] += st["zero_qvol"]
        if df_m.empty:
            continue
        if first_kline_ms is None:
            first_kline_ms = int(df_m.index[0])
        d_part, mk_part, fin_part = _reduce_daily_ohlcv_and_marks(df_m, need_hourly_marks=True)
        if not d_part.empty:
            daily_parts.append(d_part)
        if not mk_part.empty:
            mark_parts.append(mk_part)
        if not fin_part.empty:
            final_parts.append(fin_part)

    if not daily_parts:
        return {"status": "empty_before_last_open", "k_months": len(k_months), "present": False}

    daily = pd.concat(daily_parts).sort_index()
    marks = pd.concat(mark_parts).sort_index() if mark_parts else pd.Series(dtype=float)
    final_s = pd.concat(final_parts) if final_parts else pd.Series(dtype=float)

    # Identify internal missing days between symbol's first and last day
    sym_days = daily.index.to_numpy(dtype=np.int64)
    first_ms, last_ms = int(sym_days[0]), int(sym_days[-1])
    exp_sym_days = set(range(first_ms, last_ms + 1, DAY))
    missing_day_ms = sorted(exp_sym_days - set(sym_days.tolist()))
    missing_dates = [pd.Timestamp(m, unit="ms", tz="UTC").strftime("%Y-%m-%d") for m in missing_day_ms]

    # Load mark-price klines ONLY for months covering missing days (for exact funding marks & optional sensitivity)
    fallback_marks = pd.Series(dtype=float)
    bridged_days: dict[int, tuple[float, float, float, float]] = {}
    if missing_day_ms and mdir.is_dir():
        gap_months = sorted({
            pd.Timestamp(ms, unit="ms", tz="UTC").strftime("%Y-%m")
            for ms in missing_day_ms
        })
        # Also include the day right after a gap if 00:00 mark comes from 23:59 of gap day (already in gap_months!)
        fb_mark_parts = []
        for gm in gap_months:
            mp = mdir / f"{gm}.parquet"
            if mp.is_file():
                mdf = _read_mark_month_strict(mp, gm)
                if not mdf.empty:
                    hour_ms = 60 * MINUTE
                    mmask = (mdf.index + MINUTE) % hour_ms == 0
                    ms_ser = mdf.loc[mmask, "close"].copy()
                    ms_ser.index = ms_ser.index + MINUTE
                    fb_mark_parts.append(ms_ser)
                    if bridge_kline_gaps_with_mark:
                        full_m = mdf.loc[mdf.index < LAST_OPEN]
                        d_ids = full_m.index // DAY * DAY
                        m_daily = full_m.groupby(d_ids).agg(
                            open=("open", "first"), high=("high", "max"),
                            low=("low", "min"), close=("close", "last"),
                        )
                        for g_ms in missing_day_ms:
                            if g_ms in m_daily.index:
                                r = m_daily.loc[g_ms]
                                bridged_days[g_ms] = (
                                    float(r["open"]), float(r["high"]),
                                    float(r["low"]), float(r["close"]),
                                )
        if fb_mark_parts:
            fallback_marks = pd.concat(fb_mark_parts).sort_index()

    # Load funding settlements
    fund_parts = []
    for m in f_months:
        fdf = _read_funding_month_strict(fdir / f"{m}.parquet", m)
        if not fdf.empty:
            fund_parts.append(fdf)
    fund_df = pd.concat(fund_parts).sort_index() if fund_parts else pd.DataFrame()
    settle, frate, f_meta = aggregate_general_funding(
        fund_df, marks, index_ms, fallback_marks_by_ts=fallback_marks, first_kline_ms=first_kline_ms,
    )

    # Populate arrays on common index_ms
    ms_to_pos = {int(ms): i for i, ms in enumerate(index_ms)}
    opens = np.full(n_tot, np.nan, dtype=float)
    highs = np.full(n_comp, np.nan, dtype=float)
    lows = np.full(n_comp, np.nan, dtype=float)
    closes = np.full(n_tot, np.nan, dtype=float)
    volume = np.full(n_comp, np.nan, dtype=float)
    qvol_eff = np.full(n_comp, np.nan, dtype=float)
    tradable = np.zeros(n_tot, dtype=bool)
    mark_opens = np.full(n_tot, np.nan, dtype=float)
    mark_closes = np.full(n_tot, np.nan, dtype=float)

    for ms_val, row in daily.iterrows():
        p = ms_to_pos.get(int(ms_val))
        if p is None or p >= n_comp:
            continue
        opens[p] = float(row["open"])
        highs[p] = float(row["high"])
        lows[p] = float(row["low"])
        closes[p] = float(row["close"])
        v = float(row["volume"])
        qv = float(row["quote_volume"])
        volume[p] = v
        qvol_eff[p] = qv if (v > 0.0 and qv > 0.0) else np.nan
        tradable[p] = True
        mark_opens[p] = opens[p]
        mark_closes[p] = closes[p]

    # Optional sensitivity bridge ONLY for 5-day local kline gap (volume/qvol_eff remains NaN)
    if bridge_kline_gaps_with_mark and bridged_days:
        for g_ms, (mo, mh, ml, mc) in bridged_days.items():
            p = ms_to_pos.get(g_ms)
            if p is not None and p < n_comp and not tradable[p]:
                opens[p] = mo
                highs[p] = mh
                lows[p] = ml
                closes[p] = mc
                tradable[p] = True
                mark_opens[p] = mo
                mark_closes[p] = mc

    # Final open at LAST_OPEN
    has_last_open = LAST_OPEN in final_s.index
    if has_last_open:
        lo_px = float(final_s.loc[LAST_OPEN])
        opens[n_comp] = lo_px
        closes[n_comp] = lo_px
        tradable[n_comp] = True
        mark_opens[n_comp] = lo_px
        mark_closes[n_comp] = lo_px

    # Carry mark-to-market across internal missing days (only between first_p and last_p)
    t_positions = np.flatnonzero(tradable)
    first_p, last_p = int(t_positions[0]), int(t_positions[-1])
    last_px = np.nan
    for p in range(first_p, last_p + 1):
        if tradable[p]:
            last_px = mark_closes[p]
        elif np.isfinite(last_px):
            mark_opens[p] = last_px
            mark_closes[p] = last_px

    # Delisting check: ended before LAST_OPEN?
    delist_day = last_p if last_p < n_comp else None

    valid_qv = qvol_eff[np.isfinite(qvol_eff)]
    meta = {
        "status": "active_in_train",
        "present": True,
        "first_date": pd.Timestamp(index_ms[first_p], unit="ms", tz="UTC").strftime("%Y-%m-%d"),
        "last_date": pd.Timestamp(index_ms[min(last_p, n_comp - 1)], unit="ms", tz="UTC").strftime("%Y-%m-%d"),
        "has_last_open_2023_11_06": bool(has_last_open),
        "delisted_before_cutoff": bool(delist_day is not None),
        "n_tradable_complete_days": int(tradable[:n_comp].sum()),
        "n_internal_gap_days": int(len(missing_day_ms)),
        "internal_gap_dates": missing_dates,
        "bridged_gap_days": int(len(bridged_days)) if bridge_kline_gaps_with_mark else 0,
        "mean_daily_qvol_usd": float(np.mean(valid_qv)) if len(valid_qv) else 0.0,
        "median_daily_qvol_usd": float(np.median(valid_qv)) if len(valid_qv) else 0.0,
        "kline_qa": qa,
        "funding_qa": f_meta,
    }
    return {
        "present": True,
        "opens": opens,
        "highs": highs,
        "lows": lows,
        "closes": closes,
        "volume": volume,
        "qvol_eff": qvol_eff,
        "settlements": settle,
        "funding": frate,
        "tradable": tradable,
        "mark_opens": mark_opens,
        "mark_closes": mark_closes,
        "delist_day": delist_day,
        "meta": meta,
    }


def _load_single_symbol_spot(
    root: Path,
    sym: str,
    index_ms: np.ndarray,
) -> dict[str, Any]:
    kdir = root / "spot_klines_1m" / sym
    k_months = _list_pre_cutoff_months(kdir, SPOT_MIN_MONTH_STR)
    n_tot = len(index_ms)
    n_comp = n_tot - 1
    if not k_months:
        return {
            "status": "post_cutoff_no_train_data",
            "k_months": 0,
            "present": False,
        }

    daily_parts: list[pd.DataFrame] = []
    final_parts: list[pd.Series] = []
    qa = {"files": 0, "rows": 0, "zero_vol": 0, "zero_qvol": 0}
    for m in k_months:
        df_m, st = _read_kline_month_strict(kdir / f"{m}.parquet", m, is_um=False)
        qa["files"] += 1
        qa["rows"] += st["rows"]
        qa["zero_vol"] += st["zero_vol"]
        qa["zero_qvol"] += st["zero_qvol"]
        if df_m.empty:
            continue
        d_part, _, fin_part = _reduce_daily_ohlcv_and_marks(df_m, need_hourly_marks=False)
        if not d_part.empty:
            daily_parts.append(d_part)
        if not fin_part.empty:
            final_parts.append(fin_part)

    if not daily_parts:
        return {"status": "empty_before_last_open", "k_months": len(k_months), "present": False}

    daily = pd.concat(daily_parts).sort_index()
    final_s = pd.concat(final_parts) if final_parts else pd.Series(dtype=float)

    sym_days = daily.index.to_numpy(dtype=np.int64)
    first_ms, last_ms = int(sym_days[0]), int(sym_days[-1])
    missing_day_ms = sorted(set(range(first_ms, last_ms + 1, DAY)) - set(sym_days.tolist()))
    min_day_bars = int(daily["count"].min())

    ms_to_pos = {int(ms): i for i, ms in enumerate(index_ms)}
    opens = np.full(n_tot, np.nan, dtype=float)
    highs = np.full(n_comp, np.nan, dtype=float)
    lows = np.full(n_comp, np.nan, dtype=float)
    closes = np.full(n_tot, np.nan, dtype=float)
    volume = np.full(n_comp, np.nan, dtype=float)
    qvol_eff = np.full(n_comp, np.nan, dtype=float)
    tradable = np.zeros(n_tot, dtype=bool)
    mark_opens = np.full(n_tot, np.nan, dtype=float)
    mark_closes = np.full(n_tot, np.nan, dtype=float)

    for ms_val, row in daily.iterrows():
        p = ms_to_pos.get(int(ms_val))
        if p is None or p >= n_comp:
            continue
        if int(row["count"]) < lane_s.SPOT_MIN_DAY_BARS:
            continue
        opens[p] = float(row["open"])
        highs[p] = float(row["high"])
        lows[p] = float(row["low"])
        closes[p] = float(row["close"])
        v = float(row["volume"])
        qv = float(row["quote_volume"])
        volume[p] = v
        qvol_eff[p] = qv if (v > 0.0 and qv > 0.0) else np.nan
        tradable[p] = True
        mark_opens[p] = opens[p]
        mark_closes[p] = closes[p]

    has_last_open = LAST_OPEN in final_s.index
    if has_last_open:
        lo_px = float(final_s.loc[LAST_OPEN])
        opens[n_comp] = lo_px
        closes[n_comp] = lo_px
        tradable[n_comp] = True
        mark_opens[n_comp] = lo_px
        mark_closes[n_comp] = lo_px

    t_positions = np.flatnonzero(tradable)
    first_p, last_p = int(t_positions[0]), int(t_positions[-1])
    last_px = np.nan
    for p in range(first_p, last_p + 1):
        if tradable[p]:
            last_px = mark_closes[p]
        elif np.isfinite(last_px):
            mark_opens[p] = last_px
            mark_closes[p] = last_px

    delist_day = last_p if last_p < n_comp else None
    valid_qv = qvol_eff[np.isfinite(qvol_eff)]
    meta = {
        "status": "active_in_train",
        "present": True,
        "first_date": pd.Timestamp(index_ms[first_p], unit="ms", tz="UTC").strftime("%Y-%m-%d"),
        "last_date": pd.Timestamp(index_ms[min(last_p, n_comp - 1)], unit="ms", tz="UTC").strftime("%Y-%m-%d"),
        "has_last_open_2023_11_06": bool(has_last_open),
        "delisted_before_cutoff": bool(delist_day is not None),
        "n_tradable_complete_days": int(tradable[:n_comp].sum()),
        "n_internal_gap_days": int(len(missing_day_ms)),
        "min_daily_minute_bars": min_day_bars,
        "mean_daily_qvol_usd": float(np.mean(valid_qv)) if len(valid_qv) else 0.0,
        "median_daily_qvol_usd": float(np.median(valid_qv)) if len(valid_qv) else 0.0,
        "kline_qa": qa,
    }
    return {
        "present": True,
        "opens": opens,
        "highs": highs,
        "lows": lows,
        "closes": closes,
        "volume": volume,
        "qvol_eff": qvol_eff,
        "settlements": np.zeros((n_tot, 3), dtype=float),
        "funding": np.zeros(n_comp, dtype=float),
        "tradable": tradable,
        "mark_opens": mark_opens,
        "mark_closes": mark_closes,
        "delist_day": delist_day,
        "meta": meta,
    }


def _cache_key(universe: str, symbols: tuple[str, ...], bridge: bool) -> str:
    raw = json.dumps({"u": universe, "s": list(symbols), "b": bridge, "c": LAST_OPEN}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def build_dynamic_binance_panel(
    universe: str,
    symbols: tuple[str, ...],
    btc_2022: float,
    btc_2018: float | None = None,
    bridge_kline_gaps_with_mark: bool = False,
    broot: Path | None = None,
    use_cache: bool = True,
) -> tuple[h10.DynamicPanel, dict[str, dict[str, Any]]]:
    """Build a DynamicPanel for an arbitrary Binance UM or Spot symbol list (strictly TRAIN <= 2023-11-06).

    Symbols with 0 pre-cutoff files (e.g. post-cutoff listings ENA/POL/TON) are recorded in
    symbol_meta with status='post_cutoff_no_train_data' and kept as all-False/NaN columns
    so panel.symbols preserves exact requested universe membership without leaking post-cutoff data.
    """
    if universe not in ("um", "spot"):
        raise ValueError(f"unsupported universe: {universe}")
    root = require_within_trading_data(broot or binance_root())
    start_ms = START_UM if universe == "um" else START_SPOT
    index_ms = np.arange(start_ms, LAST_OPEN + 1, DAY, dtype=np.int64)
    dates = pd.to_datetime(index_ms, unit="ms", utc=True)
    n_tot = len(index_ms)
    n_comp = n_tot - 1
    n_syms = len(symbols)

    cache_tag = _cache_key(universe, symbols, bridge_kline_gaps_with_mark)
    cdir = c1_cache_dir()
    npz_path = require_within_trading_data(cdir / f"c1_panel_{universe}_{cache_tag}.npz")
    meta_path = require_within_trading_data(cdir / f"c1_panel_{universe}_{cache_tag}.meta.json")

    if use_cache and broot is None and npz_path.is_file() and meta_path.is_file():
        meta_blob = json.loads(meta_path.read_text(encoding="utf-8"))
        if (meta_blob.get("symbols") == list(symbols)
                and meta_blob.get("last_open_ms") == LAST_OPEN
                and meta_blob.get("bridge_kline_gaps_with_mark") == bridge_kline_gaps_with_mark):
            arr = np.load(npz_path)
            panel = H.CryptoPanel(
                universe=universe,
                symbols=symbols,
                index_ms=index_ms,
                dates=dates,
                opens=arr["opens"],
                highs=arr["highs"],
                lows=arr["lows"],
                closes=arr["closes"],
                volume=arr["volume"],
                qvol_eff=arr["qvol_eff"],
                settlements=arr["settlements"],
                funding=arr["funding"],
                btc_2022=btc_2022,
                btc_2018=btc_2018,
            )
            delist_tuple = tuple(meta_blob["delist_days"])
            dp = h10.DynamicPanel(
                panel=panel,
                tradable=arr["tradable"],
                mark_opens=arr["mark_opens"],
                mark_closes=arr["mark_closes"],
                delist_day=delist_tuple,
                injected=symbols,
                coin_meta=meta_blob["symbol_meta"],
            )
            return dp, meta_blob["symbol_meta"]

    opens = np.full((n_tot, n_syms), np.nan, dtype=float)
    highs = np.full((n_comp, n_syms), np.nan, dtype=float)
    lows = np.full((n_comp, n_syms), np.nan, dtype=float)
    closes = np.full((n_tot, n_syms), np.nan, dtype=float)
    volume = np.full((n_comp, n_syms), np.nan, dtype=float)
    qvol_eff = np.full((n_comp, n_syms), np.nan, dtype=float)
    settlements = np.zeros((n_tot, 3, n_syms), dtype=float)
    funding = np.zeros((n_comp, n_syms), dtype=float)
    tradable = np.zeros((n_tot, n_syms), dtype=bool)
    mark_opens = np.full((n_tot, n_syms), np.nan, dtype=float)
    mark_closes = np.full((n_tot, n_syms), np.nan, dtype=float)
    delist_days: list[int | None] = []
    symbol_meta: dict[str, dict[str, Any]] = {}

    for col, sym in enumerate(symbols):
        if universe == "um":
            rec = _load_single_symbol_um(root, sym, index_ms, bridge_kline_gaps_with_mark)
        else:
            rec = _load_single_symbol_spot(root, sym, index_ms)
        if not rec["present"]:
            delist_days.append(None)
            symbol_meta[sym] = {
                "status": rec["status"],
                "present": False,
                "delisted_before_cutoff": False,
                "n_tradable_complete_days": 0,
                "mean_daily_qvol_usd": 0.0,
                "median_daily_qvol_usd": 0.0,
            }
            continue
        opens[:, col] = rec["opens"]
        highs[:, col] = rec["highs"]
        lows[:, col] = rec["lows"]
        closes[:, col] = rec["closes"]
        volume[:, col] = rec["volume"]
        qvol_eff[:, col] = rec["qvol_eff"]
        settlements[:, :, col] = rec["settlements"]
        funding[:, col] = rec["funding"]
        tradable[:, col] = rec["tradable"]
        mark_opens[:, col] = rec["mark_opens"]
        mark_closes[:, col] = rec["mark_closes"]
        delist_days.append(rec["delist_day"])
        symbol_meta[sym] = rec["meta"]

    panel = H.CryptoPanel(
        universe=universe,
        symbols=symbols,
        index_ms=index_ms,
        dates=dates,
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        volume=volume,
        qvol_eff=qvol_eff,
        settlements=settlements,
        funding=funding,
        btc_2022=btc_2022,
        btc_2018=btc_2018,
    )
    dp = h10.DynamicPanel(
        panel=panel,
        tradable=tradable,
        mark_opens=mark_opens,
        mark_closes=mark_closes,
        delist_day=tuple(delist_days),
        injected=symbols,
        coin_meta=symbol_meta,
    )

    if use_cache and broot is None:
        cdir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cdir, suffix=".npz", delete=False) as tf:
            tmp_npz = Path(tf.name)
        try:
            np.savez(
                tmp_npz,
                opens=opens, highs=highs, lows=lows, closes=closes,
                volume=volume, qvol_eff=qvol_eff, settlements=settlements,
                funding=funding, tradable=tradable, mark_opens=mark_opens,
                mark_closes=mark_closes,
            )
            os.replace(tmp_npz, npz_path)
        finally:
            if tmp_npz.exists():
                tmp_npz.unlink()
        blob = {
            "universe": universe,
            "symbols": list(symbols),
            "last_open_ms": LAST_OPEN,
            "bridge_kline_gaps_with_mark": bridge_kline_gaps_with_mark,
            "delist_days": delist_days,
            "symbol_meta": symbol_meta,
        }
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cdir, suffix=".json", delete=False) as tf:
            tmp_meta = Path(tf.name)
            json.dump(blob, tf, allow_nan=False)
            tf.flush()
            os.fsync(tf.fileno())
        try:
            os.replace(tmp_meta, meta_path)
        finally:
            if tmp_meta.exists():
                tmp_meta.unlink()

    return dp, symbol_meta


def subset_dynamic_panel(dp: h10.DynamicPanel, keep_symbols: tuple[str, ...]) -> h10.DynamicPanel:
    """Slice a DynamicPanel to a subset of symbols (strictly preserving column order)."""
    idx = [dp.panel.symbols.index(s) for s in keep_symbols]
    p = dp.panel
    sub_panel = H.CryptoPanel(
        universe=p.universe,
        symbols=tuple(keep_symbols),
        index_ms=p.index_ms,
        dates=p.dates,
        opens=p.opens[:, idx].copy(),
        highs=p.highs[:, idx].copy(),
        lows=p.lows[:, idx].copy(),
        closes=p.closes[:, idx].copy(),
        volume=p.volume[:, idx].copy(),
        qvol_eff=p.qvol_eff[:, idx].copy(),
        settlements=p.settlements[:, :, idx].copy(),
        funding=p.funding[:, idx].copy(),
        btc_2022=p.btc_2022,
        btc_2018=p.btc_2018,
    )
    return h10.DynamicPanel(
        panel=sub_panel,
        tradable=dp.tradable[:, idx].copy(),
        mark_opens=dp.mark_opens[:, idx].copy(),
        mark_closes=dp.mark_closes[:, idx].copy(),
        delist_day=tuple(dp.delist_day[i] for i in idx),
        injected=tuple(keep_symbols),
        coin_meta={s: dp.coin_meta[s] for s in keep_symbols if s in dp.coin_meta},
    )


def attach_btc_hedge_column(dp_oos: h10.DynamicPanel, um_base_panel: H.CryptoPanel) -> h10.DynamicPanel:
    """Prepend BTCUSDT column (from frozen UM base panel) ONLY as market beta-hedge leg for I37-05.

    BTCUSDT is placed at index 0; alt_indices = (1..N) contains strictly the OOS alts (zero overlap
    with USED15 alts).
    """
    if BTC_SYMBOL in dp_oos.panel.symbols:
        raise ValueError("BTCUSDT already present in OOS panel")
    if not np.array_equal(dp_oos.panel.index_ms, um_base_panel.index_ms):
        raise ValueError("index_ms mismatch between OOS UM panel and frozen UM base panel")
    b = um_base_panel.symbols.index(BTC_SYMBOL)
    p = dp_oos.panel
    n_tot = len(p.index_ms)

    def _pre(col_arr: np.ndarray, mat: np.ndarray) -> np.ndarray:
        return np.concatenate([col_arr[:, None], mat], axis=1)

    panel = H.CryptoPanel(
        universe="um",
        symbols=(BTC_SYMBOL,) + p.symbols,
        index_ms=p.index_ms,
        dates=p.dates,
        opens=_pre(um_base_panel.opens[:, b], p.opens),
        highs=_pre(um_base_panel.highs[:, b], p.highs),
        lows=_pre(um_base_panel.lows[:, b], p.lows),
        closes=_pre(um_base_panel.closes[:, b], p.closes),
        volume=_pre(um_base_panel.volume[:, b], p.volume),
        qvol_eff=_pre(um_base_panel.qvol_eff[:, b], p.qvol_eff),
        settlements=np.concatenate([um_base_panel.settlements[:, :, b : b + 1], p.settlements], axis=2),
        funding=_pre(um_base_panel.funding[:, b], p.funding),
        btc_2022=um_base_panel.btc_2022,
        btc_2018=None,
    )
    btc_trad = np.ones((n_tot, 1), dtype=bool)
    return h10.DynamicPanel(
        panel=panel,
        tradable=np.concatenate([btc_trad, dp_oos.tradable], axis=1),
        mark_opens=_pre(um_base_panel.opens[:, b], dp_oos.mark_opens),
        mark_closes=_pre(um_base_panel.closes[:, b], dp_oos.mark_closes),
        delist_day=(None,) + dp_oos.delist_day,
        injected=p.symbols,
        coin_meta=dict(dp_oos.coin_meta),
    )


# ---------------------------------------------------------------------------
# Gap-safe signal wrappers for I37-05 & I06-05 (exact parity on full panels)
# ---------------------------------------------------------------------------
def signals_newi37_c1(
    sf: H.SignalFrame,
    breakout_days: int = 25,
    exit_days: int = 10,
):
    """Exact I37-05 signal state machine safe against internal missing-bar gaps (no state desync).

    On a full panel without internal gaps, output is bit-for-bit identical to
    lane_p.signals_newi37 and h10.signals_newi37_dynamic. On an internal missing day
    (cur_close is NaN), open signal state is preserved until tradable bars resume.
    """
    highs, lows, closes = sf.highs, sf.lows, sf.closes
    n_days, n_syms = closes.shape
    btc_idx = sf.btc_idx
    if btc_idx < 0:
        raise ValueError("I37-05 requires BTCUSDT column as beta-hedge benchmark")
    alt_indices = tuple(i for i in range(n_syms) if i != btc_idx)
    alt_symbols = tuple(sf.symbols[i] for i in alt_indices)
    n_alts = len(alt_indices)
    alt_arr = np.asarray(alt_indices, dtype=int)

    ret = np.full_like(closes, np.nan, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ret[1:] = closes[1:] / closes[:-1] - 1.0
    tr = lane_p._true_range(highs, lows, closes)

    exits = np.zeros((n_days, n_alts), dtype=bool)
    entries = np.zeros((n_days, n_alts), dtype=np.int8)
    entry_betas = np.full((n_days, n_alts), np.nan, dtype=float)
    in_sig_hist = np.zeros((n_days, n_alts), dtype=np.int8)
    beta_hist = np.full((n_days, n_alts), np.nan, dtype=float)
    in_sig = np.zeros(n_alts, dtype=np.int8)

    for t in range(lane_p.BETA_WINDOW_37, n_days):
        exited_today = np.zeros(n_alts, dtype=bool)
        ex_low = lows[t - exit_days : t, alt_arr].min(axis=0)
        ex_high = highs[t - exit_days : t, alt_arr].max(axis=0)
        cur_close = closes[t, alt_arr]
        for a in range(n_alts):
            if not np.isfinite(cur_close[a]):
                # Internal gap or pre-listing: hold existing state (do not desync simulator)
                continue
            if in_sig[a] == 1 and np.isfinite(ex_low[a]) and cur_close[a] < ex_low[a]:
                exits[t, a] = True
                in_sig[a] = 0
                exited_today[a] = True
            elif in_sig[a] == -1 and np.isfinite(ex_high[a]) and cur_close[a] > ex_high[a]:
                exits[t, a] = True
                in_sig[a] = 0
                exited_today[a] = True

        x = ret[t - lane_p.BETA_WINDOW_37 + 1 : t + 1, btc_idx]
        var_x = float(np.var(x, ddof=1)) if np.isfinite(x).all() else np.nan
        if np.isfinite(var_x) and var_x > 0:
            y = ret[t - lane_p.BETA_WINDOW_37 + 1 : t + 1, alt_arr]
            xc = x - x.mean()
            yc = y - y.mean(axis=0)
            raw_beta = (xc[:, None] * yc).sum(axis=0) / ((lane_p.BETA_WINDOW_37 - 1) * var_x)
            beta = np.where(np.isfinite(raw_beta), np.clip(raw_beta, -lane_p.BETA_CLIP_37, lane_p.BETA_CLIP_37), np.nan)
            beta_hist[t] = beta

            active = int(np.count_nonzero(in_sig))
            slots = min(lane_p.MAX_DAILY_ENTRIES_37, lane_p.K_MAX_37 - active)
            if slots > 0:
                atr20 = tr[t - lane_p.ATR_WINDOW_37 + 1 : t + 1, alt_arr].mean(axis=0)
                ch_high = highs[t - breakout_days : t, alt_arr].max(axis=0)
                ch_low = lows[t - breakout_days : t, alt_arr].min(axis=0)
                cands = []
                for a in range(n_alts):
                    if in_sig[a] != 0 or exited_today[a]:
                        continue
                    if not (np.isfinite(cur_close[a]) and np.isfinite(atr20[a]) and atr20[a] > 0
                            and np.isfinite(beta[a]) and np.isfinite(ch_high[a]) and np.isfinite(ch_low[a])):
                        continue
                    if cur_close[a] > ch_high[a]:
                        strength = (cur_close[a] - ch_high[a]) / atr20[a]
                        cands.append((-float(strength), alt_symbols[a], a, 1))
                    elif cur_close[a] < ch_low[a]:
                        strength = (ch_low[a] - cur_close[a]) / atr20[a]
                        cands.append((-float(strength), alt_symbols[a], a, -1))
                cands.sort()
                for _, _, a, direction in cands[:slots]:
                    entries[t, a] = direction
                    entry_betas[t, a] = float(beta[a])
                    in_sig[a] = direction
        in_sig_hist[t] = in_sig
    return exits, entries, entry_betas, alt_indices, alt_symbols, in_sig_hist, beta_hist


def signals_newi06_c1(
    sf: H.SignalFrame,
    vol_accel_min: float = 1.25,
    ami_ratio_max: float = 0.85,
):
    """Exact I06-05 signal state machine safe against internal missing-bar gaps (no state desync)."""
    highs, lows, closes, qvol_eff = sf.highs, sf.lows, sf.closes, sf.qvol_eff
    symbols = sf.symbols
    n_days, n_syms = closes.shape
    ret = np.full_like(closes, np.nan, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ret[1:] = closes[1:] / closes[:-1] - 1.0
    amihud = np.full_like(closes, np.nan, dtype=float)
    valid_ami = np.isfinite(ret[1:]) & np.isfinite(qvol_eff[1:]) & (qvol_eff[1:] > 0)
    amihud[1:][valid_ami] = np.abs(ret[1:][valid_ami]) / qvol_eff[1:][valid_ami]
    tr = lane_s._true_range(highs, lows, closes)

    exits = np.zeros((n_days, n_syms), dtype=bool)
    entries = np.zeros((n_days, n_syms), dtype=bool)
    in_sig_hist = np.zeros((n_days, n_syms), dtype=bool)
    in_sig = np.zeros(n_syms, dtype=bool)

    for t in range(lane_s.SLOW_WINDOW_06, n_days):
        exited_today = np.zeros(n_syms, dtype=bool)
        ex_low = lows[t - lane_s.EXIT_DAYS_06 : t].min(axis=0)
        for i in range(n_syms):
            if not np.isfinite(closes[t, i]):
                continue
            if in_sig[i] and np.isfinite(ex_low[i]) and closes[t, i] < ex_low[i]:
                exits[t, i] = True
                in_sig[i] = False
                exited_today[i] = True

        slots = min(lane_s.MAX_DAILY_ENTRIES_06, lane_s.K_MAX_06 - int(in_sig.sum()))
        if slots > 0:
            atr20 = tr[t - lane_s.ATR_WINDOW_06 + 1 : t + 1].mean(axis=0)
            ch_high = highs[t - lane_s.BREAKOUT_DAYS_06 : t].max(axis=0)
            qv_fast_win = qvol_eff[t - lane_s.FAST_WINDOW_06 + 1 : t + 1]
            qv_slow_win = qvol_eff[t - lane_s.SLOW_WINDOW_06 + 1 : t + 1]
            ami_fast_win = amihud[t - lane_s.FAST_WINDOW_06 + 1 : t + 1]
            ami_slow_win = amihud[t - lane_s.SLOW_WINDOW_06 + 1 : t + 1]

            cands = []
            for i in range(n_syms):
                if in_sig[i] or exited_today[i]:
                    continue
                if not (np.isfinite(closes[t, i]) and np.isfinite(ch_high[i])
                        and np.isfinite(atr20[i]) and atr20[i] > 0 and closes[t, i] > ch_high[i]):
                    continue
                if not (np.isfinite(qv_slow_win[:, i]).all() and np.isfinite(ami_slow_win[:, i]).all()):
                    continue
                q_fast = float(qv_fast_win[:, i].mean())
                q_slow = float(qv_slow_win[:, i].mean())
                a_fast = float(ami_fast_win[:, i].mean())
                a_slow = float(ami_slow_win[:, i].mean())
                if not (np.isfinite(q_fast) and np.isfinite(q_slow) and q_slow > 0
                        and np.isfinite(a_fast) and np.isfinite(a_slow) and a_slow > 0):
                    continue
                vol_accel = q_fast / q_slow
                ami_ratio = a_fast / a_slow
                if (np.isfinite(vol_accel) and vol_accel >= vol_accel_min
                        and np.isfinite(ami_ratio) and ami_ratio <= ami_ratio_max):
                    strength = float((closes[t, i] - ch_high[i]) / atr20[i])
                    cands.append((-strength, symbols[i], i))
            cands.sort()
            for _, _, i in cands[:slots]:
                entries[t, i] = True
                in_sig[i] = True
        in_sig_hist[t] = in_sig
    return exits, entries, in_sig_hist
