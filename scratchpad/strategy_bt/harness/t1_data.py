"""Lane T1: Crypto Time-OOS (2018-07 ~ 2020-10 Spot & 2020-01 ~ 2020-10 Real UM) data & simulators.

Imports frozen runners (i_crypto_lane_s, i_crypto_lane_p_r2) and existing harness modules
(hx_coin, h10_delisted_panel, c1_universe, h_d1_panel) read-only without modifying them.

Strict guardrails (fail-closed):
  - TRADING_DATA_DIR must equal /home/noroot/CODE/Coin_Trade/trading_data.
  - Never opens any monthly parquet file > "2023-11" or D1 ZIP > "2023-10".
  - Enforces PyArrow pushdown filters open_time < LAST_OPEN + MINUTE and
    calc_time < LAST_OPEN + 1001 (strictly <= 2023-11-06 00:00 UTC).
  - Supports:
      * Spot 8 (frozen SPOT8) and Spot 33 (all local Binance spot_klines_1m) from 2018-07-01
      * Spot 8 + D1 Binance delisted (56 pairs) and Spot 33 + D1 Binance delisted (89 pairs)
      * Actual local Binance UM futures from 2020-01-01 (earliest local UM month; 0 files in 2019-09..12)
      * Actual local Binance UM + D1 delisted UM (5 pre-2020-11 delisted incl. LENDUSDT)
      * Conservative synthetic short funding model: 0 bp/day and 3 bp/day paid by ALL short legs
        (1 bp per 8h settlement slot on qty < 0 only; long legs pay 0 on spot).
"""
from __future__ import annotations

from dataclasses import replace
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
import c1_universe as C1  # read-only import
import h10_delisted_panel as h10  # read-only import
import h_d1_panel as D1  # read-only import
import hx_coin as H  # read-only import
import i_crypto_lane_p_r2 as lane_p  # frozen runner, read-only import
import i_crypto_lane_s as lane_s  # frozen runner, read-only import

BTC_SYMBOL = lane_s.BTC_SYMBOL
SPOT8_SYMBOLS: tuple[str, ...] = tuple(lane_s.SPOT_SYMBOLS)
UM15_SYMBOLS: tuple[str, ...] = tuple(lane_s.UM_SYMBOLS)

DAY = lane_s.DAY
MINUTE = lane_s.MINUTE
FUNDING_STEP = lane_s.FUNDING_STEP
TRAIN_CUTOFF = lane_s.TRAIN_CUTOFF
LAST_OPEN = lane_s.LAST_OPEN
MAX_MONTH_STR = "2023-11"

START_SPOT_2018 = lane_s.START_05  # 2018-07-01T00:00:00Z
START_UM_2020 = int(pd.Timestamp("2020-01-01T00:00:00Z").value // 10**6)
START_UM_TRAIN = lane_s.START_06   # 2020-11-01T00:00:00Z
OOS_END_OPEN = START_UM_TRAIN      # 2020-11-01T00:00:00Z (last complete day is 2020-10-31)

# Stablecoin / fiat pairs inside D1's 56 non-leveraged delisted USDT Spot pairs
# (reported both WITH them matching D1 exact cohort and WITHOUT them as sensitivity)
STABLE_FIAT_DELIST_SPOT: frozenset[str] = frozenset({
    "PAXUSDT", "USDSUSDT", "USDSBUSDT", "DAIUSDT", "BKRWUSDT", "AUDUSDT",
    "TUSDUSDT", "BUSDUSDT", "USDCUSDT", "USTUSDT", "SUSDUSDT", "EURUSDT", "GBPUSDT",
})


def trading_data_root() -> Path:
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def binance_root() -> Path:
    return require_within_trading_data(trading_data_root() / "external/crypto/binance")


def t1_cache_dir() -> Path:
    return require_within_trading_data(trading_data_root() / "cache/t1_time_oos")


def assert_train_month_allowed(month_str: str) -> None:
    C1.assert_train_month_allowed(month_str)


def audit_pre_2020_11_um_availability(broot: Path | None = None) -> dict[str, Any]:
    """Audit whether any local UM 1m/funding/mark files exist in 2019-09..2019-12 or 2020-01..2020-10."""
    root = require_within_trading_data(broot or binance_root())
    k_root = root / "um_klines_1m"
    f_root = root / "um_fundingRate"
    m_root = root / "um_markPriceKlines_1m"

    has_2019 = []
    pre_2020_11_symbols: dict[str, dict[str, Any]] = {}
    all_um = sorted(p.name for p in k_root.iterdir() if p.is_dir())
    for sym in all_um:
        k_stems = sorted(p.stem for p in (k_root / sym).glob("*.parquet") if p.stem <= MAX_MONTH_STR)
        f_stems = sorted(p.stem for p in (f_root / sym).glob("*.parquet") if p.stem <= MAX_MONTH_STR) if (f_root / sym).is_dir() else []
        m_stems = sorted(p.stem for p in (m_root / sym).glob("*.parquet") if p.stem <= MAX_MONTH_STR) if (m_root / sym).is_dir() else []
        m2019 = [s for s in k_stems if s < "2020-01"]
        if m2019:
            has_2019.append((sym, m2019))
        pre_k = [s for s in k_stems if s <= "2020-10"]
        if pre_k:
            pre_2020_11_symbols[sym] = {
                "first_kline_month": pre_k[0],
                "last_pre_month": pre_k[-1],
                "n_pre_kline_months": len(pre_k),
                "n_pre_funding_months": len([s for s in f_stems if s <= "2020-10"]),
                "n_pre_mark_months": len([s for s in m_stems if s <= "2020-10"]),
            }

    # Also check D1 delisted UM availability <= 2020-10
    d1_root = require_within_trading_data(trading_data_root() / "external/crypto/binance_delisted")
    d1_um_pre: dict[str, list[str]] = {}
    d1_cohorts, _ = D1.manifest_paths(d1_root)
    for sym, kinds in sorted(d1_cohorts["um"].items()):
        pre_ms = sorted(D1.month(p.name) for p in kinds.get("price", []) if D1.month(p.name) <= "2020-10")
        if pre_ms:
            d1_um_pre[sym] = pre_ms

    return {
        "um_2019_files_found": len(has_2019),
        "um_2019_symbols": has_2019,
        "earliest_local_um_month": min((v["first_kline_month"] for v in pre_2020_11_symbols.values()), default=None),
        "n_local_um_symbols_total": len(all_um),
        "n_local_um_active_pre_2020_11": len(pre_2020_11_symbols),
        "local_um_pre_2020_11": pre_2020_11_symbols,
        "d1_delisted_um_pre_2020_11": d1_um_pre,
    }


def _read_um_kline_month_from_2020(path: Path, month_str: str) -> tuple[pd.DataFrame, dict[str, int]]:
    """Read 1m UM klines strictly within [2020-01-01, LAST_OPEN + MINUTE)."""
    assert_train_month_allowed(month_str)
    path = require_within_trading_data(path)
    p = pd.Period(month_str, freq="M")
    start, end = lane_s.month_range(p)
    if start < START_UM_2020 or start > LAST_OPEN:
        raise ValueError(f"UM month {month_str} outside [2020-01, 2023-11]")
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


def _read_um_mark_month_from_2020(path: Path, month_str: str) -> pd.DataFrame:
    assert_train_month_allowed(month_str)
    path = require_within_trading_data(path)
    p = pd.Period(month_str, freq="M")
    start, end = lane_s.month_range(p)
    if start < START_UM_2020 or start > LAST_OPEN:
        raise ValueError(f"UM mark month {month_str} outside [2020-01, 2023-11]")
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


def _read_um_funding_month_from_2020(path: Path, month_str: str) -> pd.DataFrame:
    assert_train_month_allowed(month_str)
    path = require_within_trading_data(path)
    p = pd.Period(month_str, freq="M")
    start, end = lane_s.month_range(p)
    if start < START_UM_2020 or start > LAST_OPEN:
        raise ValueError(f"UM funding month {month_str} outside [2020-01, 2023-11]")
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


def _load_single_um_from_2020(
    root: Path,
    sym: str,
    index_ms: np.ndarray,
    max_month: str,
) -> dict[str, Any]:
    """Load one local Binance UM symbol from 2020-01 up to max_month (<= 2023-11)."""
    assert_train_month_allowed(max_month)
    kdir = root / "um_klines_1m" / sym
    fdir = root / "um_fundingRate" / sym
    mdir = root / "um_markPriceKlines_1m" / sym
    k_months = sorted(p.stem for p in kdir.glob("*.parquet") if "2020-01" <= p.stem <= max_month) if kdir.is_dir() else []
    f_months = sorted(p.stem for p in fdir.glob("*.parquet") if "2020-01" <= p.stem <= max_month) if fdir.is_dir() else []

    n_tot = len(index_ms)
    n_comp = n_tot - 1
    end_open_ms = int(index_ms[-1])
    if not k_months:
        return {"present": False, "status": "no_data_in_window"}

    daily_parts: list[pd.DataFrame] = []
    mark_parts: list[pd.Series] = []
    final_parts: list[pd.Series] = []
    first_kline_ms: int | None = None
    qa = {"files": 0, "rows": 0, "zero_vol": 0, "zero_qvol": 0}

    for m in k_months:
        df_m, st = _read_um_kline_month_from_2020(kdir / f"{m}.parquet", m)
        qa["files"] += 1
        qa["rows"] += st["rows"]
        qa["zero_vol"] += st["zero_vol"]
        qa["zero_qvol"] += st["zero_qvol"]
        if df_m.empty:
            continue
        if first_kline_ms is None:
            first_kline_ms = int(df_m.index[0])
        full = df_m.loc[df_m.index < end_open_ms]
        if not full.empty:
            day_ids = full.index // DAY * DAY
            d_part = full.groupby(day_ids).agg(
                open=("open", "first"), high=("high", "max"), low=("low", "min"),
                close=("close", "last"), volume=("volume", "sum"),
                quote_volume=("quote_volume", "sum"), count=("open", "size"),
            )
            daily_parts.append(d_part)
            hour_ms = 60 * MINUTE
            mmask = (full.index + MINUTE) % hour_ms == 0
            if mmask.any():
                ms_ser = full.loc[mmask, "close"].copy()
                ms_ser.index = ms_ser.index + MINUTE
                mark_parts.append(ms_ser)
        fin = df_m.loc[df_m.index == end_open_ms, "open"]
        if not fin.empty:
            final_parts.append(fin)

    if not daily_parts:
        return {"present": False, "status": "empty_before_end"}

    daily = pd.concat(daily_parts).sort_index()
    marks = pd.concat(mark_parts).sort_index() if mark_parts else pd.Series(dtype=float)
    final_s = pd.concat(final_parts) if final_parts else pd.Series(dtype=float)

    sym_days = daily.index.to_numpy(dtype=np.int64)
    first_ms, last_ms = int(sym_days[0]), int(sym_days[-1])
    missing_day_ms = sorted(set(range(first_ms, last_ms + 1, DAY)) - set(sym_days.tolist()))

    # Load mark price fallback for any missing day or first-day boundary funding marks
    fallback_marks = pd.Series(dtype=float)
    if mdir.is_dir():
        need_months = sorted({pd.Timestamp(ms, unit="ms", tz="UTC").strftime("%Y-%m") for ms in missing_day_ms})
        # Also include first kline month for potential boundary funding mark
        if k_months:
            need_months = sorted(set(need_months) | {k_months[0]})
        fb_parts = []
        for gm in need_months:
            mp = mdir / f"{gm}.parquet"
            if mp.is_file():
                mdf = _read_um_mark_month_from_2020(mp, gm)
                if not mdf.empty:
                    hour_ms = 60 * MINUTE
                    mmask = (mdf.index + MINUTE) % hour_ms == 0
                    if mmask.any():
                        ms_ser = mdf.loc[mmask, "close"].copy()
                        ms_ser.index = ms_ser.index + MINUTE
                        fb_parts.append(ms_ser)
                    # Also index direct open at settlement timestamp as secondary fallback
                    omask = mdf.index % hour_ms == 0
                    if omask.any():
                        fb_parts.append(mdf.loc[omask, "open"])
        if fb_parts:
            fb_cat = pd.concat(fb_parts)
            fallback_marks = fb_cat[~fb_cat.index.duplicated(keep="first")].sort_index()

    fund_parts = []
    for m in f_months:
        fdf = _read_um_funding_month_from_2020(fdir / f"{m}.parquet", m)
        if not fdf.empty:
            fund_parts.append(fdf)
    fund_df = pd.concat(fund_parts).sort_index() if fund_parts else pd.DataFrame()
    settle, frate, f_meta = C1.aggregate_general_funding(
        fund_df, marks, index_ms, fallback_marks_by_ts=fallback_marks, first_kline_ms=first_kline_ms,
    )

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

    has_end_open = end_open_ms in final_s.index
    if has_end_open:
        lo_px = float(final_s.loc[end_open_ms])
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
        "present": True,
        "status": "active",
        "first_date": pd.Timestamp(index_ms[first_p], unit="ms", tz="UTC").strftime("%Y-%m-%d"),
        "last_date": pd.Timestamp(index_ms[min(last_p, n_comp - 1)], unit="ms", tz="UTC").strftime("%Y-%m-%d"),
        "has_end_open": bool(has_end_open),
        "delisted_in_window": bool(delist_day is not None),
        "n_tradable_complete_days": int(tradable[:n_comp].sum()),
        "n_internal_gap_days": int(len(missing_day_ms)),
        "median_daily_qvol_usd": float(np.median(valid_qv)) if len(valid_qv) else 0.0,
        "kline_qa": qa,
        "funding_qa": f_meta,
    }
    return {
        "present": True,
        "opens": opens, "highs": highs, "lows": lows, "closes": closes,
        "volume": volume, "qvol_eff": qvol_eff,
        "settlements": settle, "funding": frate,
        "tradable": tradable, "mark_opens": mark_opens, "mark_closes": mark_closes,
        "delist_day": delist_day, "meta": meta,
    }


def build_real_um_2020_panel(
    symbols: tuple[str, ...],
    end_open_ms: int = OOS_END_OPEN,
    include_d1_delisted: bool = False,
    broot: Path | None = None,
    use_cache: bool = True,
) -> tuple[h10.DynamicPanel, dict[str, dict[str, Any]]]:
    """Build real Binance UM futures DynamicPanel starting 2020-01-01 up to end_open_ms (<= LAST_OPEN)."""
    if end_open_ms > LAST_OPEN:
        raise ValueError("HOLDOUT BLOCKED: end_open_ms > LAST_OPEN")
    root = require_within_trading_data(broot or binance_root())
    max_month = pd.Timestamp(end_open_ms, unit="ms", tz="UTC").strftime("%Y-%m")
    assert_train_month_allowed(max_month)

    index_ms = np.arange(START_UM_2020, end_open_ms + 1, DAY, dtype=np.int64)
    dates = pd.to_datetime(index_ms, unit="ms", utc=True)
    n_tot = len(index_ms)
    n_comp = n_tot - 1

    cache_key = hashlib.sha256(
        json.dumps({"s": list(symbols), "e": end_open_ms, "d": include_d1_delisted}, sort_keys=True).encode()
    ).hexdigest()[:16]
    cdir = t1_cache_dir()
    npz_path = require_within_trading_data(cdir / f"t1_um2020_{cache_key}.npz")
    meta_path = require_within_trading_data(cdir / f"t1_um2020_{cache_key}.meta.json")

    if use_cache and broot is None and npz_path.is_file() and meta_path.is_file():
        blob = json.loads(meta_path.read_text(encoding="utf-8"))
        if blob.get("end_open_ms") == end_open_ms and blob.get("include_d1_delisted") == include_d1_delisted:
            arr = np.load(npz_path)
            all_syms = tuple(blob["all_symbols"])
            panel = H.CryptoPanel(
                universe="um", symbols=all_syms, index_ms=index_ms, dates=dates,
                opens=arr["opens"], highs=arr["highs"], lows=arr["lows"], closes=arr["closes"],
                volume=arr["volume"], qvol_eff=arr["qvol_eff"],
                settlements=arr["settlements"], funding=arr["funding"],
                btc_2022=float(blob["btc_2022"]), btc_2018=None,
            )
            dp = h10.DynamicPanel(
                panel=panel, tradable=arr["tradable"],
                mark_opens=arr["mark_opens"], mark_closes=arr["mark_closes"],
                delist_day=tuple(blob["delist_days"]),
                injected=tuple(blob["injected"]), coin_meta=blob["symbol_meta"],
            )
            return dp, blob["symbol_meta"]

    n_base = len(symbols)
    opens = np.full((n_tot, n_base), np.nan, dtype=float)
    highs = np.full((n_comp, n_base), np.nan, dtype=float)
    lows = np.full((n_comp, n_base), np.nan, dtype=float)
    closes = np.full((n_tot, n_base), np.nan, dtype=float)
    volume = np.full((n_comp, n_base), np.nan, dtype=float)
    qvol_eff = np.full((n_comp, n_base), np.nan, dtype=float)
    settlements = np.zeros((n_tot, 3, n_base), dtype=float)
    funding = np.zeros((n_comp, n_base), dtype=float)
    tradable = np.zeros((n_tot, n_base), dtype=bool)
    mark_opens = np.full((n_tot, n_base), np.nan, dtype=float)
    mark_closes = np.full((n_tot, n_base), np.nan, dtype=float)
    delist_days: list[int | None] = []
    symbol_meta: dict[str, dict[str, Any]] = {}

    for col, sym in enumerate(symbols):
        rec = _load_single_um_from_2020(root, sym, index_ms, max_month)
        if not rec["present"]:
            delist_days.append(None)
            symbol_meta[sym] = {"present": False, "status": rec["status"]}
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

    btc_col = symbols.index(BTC_SYMBOL)
    btc_2022 = 0.0
    if np.any(dates[:-1].year == 2022):
        y22 = np.flatnonzero(dates[:-1].year == 2022)
        btc_2022 = float(closes[y22[-1], btc_col] / opens[y22[0], btc_col] - 1.0)

    all_syms = list(symbols)
    injected: list[str] = []

    if include_d1_delisted:
        d1_root = require_within_trading_data(trading_data_root() / "external/crypto/binance_delisted")
        cohorts, _ = D1.manifest_paths(d1_root)
        # Filter D1 UM symbols with any file <= max_month
        del_syms = sorted(
            s for s, kinds in cohorts["um"].items()
            if s not in set(all_syms) and any(D1.month(p.name) <= max_month for p in kinds.get("price", []))
        )
        if del_syms:
            n_add = len(del_syms)
            opens = D1.pad(opens, n_add, np.nan)
            highs = D1.pad(highs, n_add, np.nan)
            lows = D1.pad(lows, n_add, np.nan)
            closes = D1.pad(closes, n_add, np.nan)
            volume = D1.pad(volume, n_add, np.nan)
            qvol_eff = D1.pad(qvol_eff, n_add, np.nan)
            settlements = D1.pad(settlements, n_add, 0.0)
            funding = D1.pad(funding, n_add, 0.0)
            tradable = D1.pad(tradable, n_add, False)
            mark_opens = D1.pad(mark_opens, n_add, np.nan)
            mark_closes = D1.pad(mark_closes, n_add, np.nan)

            for offset, sym in enumerate(del_syms):
                col = n_base + offset
                all_syms.append(sym)
                injected.append(sym)
                kinds = cohorts["um"][sym]
                # Only read ZIPs up to min(max_month, D1.LAST_MONTH)
                p_files = [p for p in sorted(kinds.get("price", [])) if D1.month(p.name) <= max_month]
                m_files = [p for p in sorted(kinds.get("mark", [])) if D1.month(p.name) <= max_month]
                f_files = [p for p in sorted(kinds.get("funding", [])) if D1.month(p.name) <= max_month]
                daily, trade, first_ms, last_ms = D1.read_price_history(p_files, None)
                marks_s = pd.concat([D1.read_bars(p, {0: "time", 1: "open"})["open"] for p in m_files]) if m_files else pd.Series(dtype=float)
                by_day, sources = D1.cashflows(f_files, marks_s, trade, first_ms, last_ms)

                paired = daily.reindex(index_ms[:-1])
                valid = paired["volume"].notna().to_numpy()
                d_day: int | None = None
                if valid.any():
                    tradable[:-1, col] = valid
                    opens[:n_comp, col] = paired["open"].to_numpy(dtype=float)
                    highs[:n_comp, col] = paired["high"].to_numpy(dtype=float)
                    lows[:n_comp, col] = paired["low"].to_numpy(dtype=float)
                    closes[:n_comp, col] = paired["close"].to_numpy(dtype=float)
                    volume[:n_comp, col] = paired["volume"].to_numpy(dtype=float)
                    qvol_eff[:n_comp, col] = paired["quote"].to_numpy(dtype=float)
                    first_i, last_i = np.flatnonzero(valid)[[0, -1]]
                    carried = paired["close"].ffill().to_numpy(dtype=float)
                    mark_opens[first_i : last_i + 1, col] = np.where(valid, paired["open"], carried)[first_i : last_i + 1]
                    mark_closes[first_i : last_i + 1, col] = carried[first_i : last_i + 1]
                    for i in range(int(first_i), int(last_i) + 1):
                        ms_i = int(index_ms[i])
                        if ms_i in by_day:
                            slots, rates = by_day[ms_i]
                            settlements[i, :, col] = slots
                            funding[i, col] = float(sum(rates))
                    # Check if symbol is still alive past end_open_ms
                    all_price_months = sorted(D1.month(p.name) for p in kinds.get("price", []))
                    alive_after_window = any(m > pd.Timestamp(end_open_ms - DAY, unit="ms", tz="UTC").strftime("%Y-%m") for m in all_price_months)
                    if alive_after_window and valid[-1]:
                        # Still active at window end -> liquidate normally at final open (use last close if no next-month open)
                        end_px = float(closes[n_comp - 1, col])
                        opens[n_comp, col] = end_px
                        closes[n_comp, col] = end_px
                        mark_opens[n_comp, col] = end_px
                        mark_closes[n_comp, col] = end_px
                        tradable[n_comp, col] = True
                        d_day = None
                    else:
                        d_day = int(last_i)
                delist_days.append(d_day)
                symbol_meta[sym] = {
                    "present": bool(valid.any()),
                    "status": "d1_delisted_um",
                    "first_active_utc": pd.Timestamp(first_ms, unit="ms", tz="UTC").isoformat(),
                    "last_active_utc": pd.Timestamp(last_ms, unit="ms", tz="UTC").isoformat(),
                    "n_tradable_complete_days": int(valid.sum()),
                    "delist_day_idx": d_day,
                    "delisted_in_window": bool(d_day is not None),
                    "funding_events": sources,
                }

    panel = H.CryptoPanel(
        universe="um", symbols=tuple(all_syms), index_ms=index_ms, dates=dates,
        opens=opens, highs=highs, lows=lows, closes=closes,
        volume=volume, qvol_eff=qvol_eff, settlements=settlements, funding=funding,
        btc_2022=btc_2022, btc_2018=None,
    )
    dp = h10.DynamicPanel(
        panel=panel, tradable=tradable, mark_opens=mark_opens, mark_closes=mark_closes,
        delist_day=tuple(delist_days), injected=tuple(injected), coin_meta=symbol_meta,
    )

    if use_cache and broot is None:
        cdir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cdir, suffix=".npz", delete=False) as tf:
            tmp_npz = Path(tf.name)
        try:
            np.savez(
                tmp_npz, opens=opens, highs=highs, lows=lows, closes=closes,
                volume=volume, qvol_eff=qvol_eff, settlements=settlements, funding=funding,
                tradable=tradable, mark_opens=mark_opens, mark_closes=mark_closes,
            )
            os.replace(tmp_npz, npz_path)
        finally:
            if tmp_npz.exists():
                tmp_npz.unlink()
        blob = {
            "all_symbols": list(all_syms), "end_open_ms": end_open_ms,
            "include_d1_delisted": include_d1_delisted, "btc_2022": btc_2022,
            "delist_days": delist_days, "injected": injected, "symbol_meta": symbol_meta,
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


def slice_dynamic_panel_time(
    dp: h10.DynamicPanel,
    start_ms: int,
    end_open_ms: int,
) -> h10.DynamicPanel:
    """Slice a DynamicPanel cleanly onto [start_ms, end_open_ms] (complete days < end_open_ms).

    - Preserves exact opens[end_open_ms] as terminal liquidation price (sets closes[-1] = opens[-1]).
    - Any coin whose delisting occurs strictly inside the slice retains its shifted delist_day.
    - Any coin delisting AFTER end_open_ms is still alive at end_open_ms -> delist_day becomes None.
    """
    p = dp.panel
    if end_open_ms > int(p.index_ms[-1]) or start_ms < int(p.index_ms[0]):
        raise ValueError("requested slice outside panel bounds")
    i0 = int(np.searchsorted(p.index_ms, start_ms))
    i1 = int(np.searchsorted(p.index_ms, end_open_ms))
    if p.index_ms[i0] != start_ms or p.index_ms[i1] != end_open_ms:
        raise ValueError("start_ms or end_open_ms not found on panel index_ms")
    if i1 <= i0 + 1:
        raise ValueError("slice too short")

    n_comp = i1 - i0
    new_idx = p.index_ms[i0 : i1 + 1].copy()
    new_dates = pd.to_datetime(new_idx, unit="ms", utc=True)

    opens = p.opens[i0 : i1 + 1].copy()
    closes = p.closes[i0 : i1 + 1].copy()
    closes[-1] = opens[-1]
    highs = p.highs[i0:i1].copy()
    lows = p.lows[i0:i1].copy()
    volume = p.volume[i0:i1].copy()
    qvol_eff = p.qvol_eff[i0:i1].copy()
    settlements = p.settlements[i0 : i1 + 1].copy()
    # Terminal day only applies slot 0 (00:00 UTC before liquidation); zero out slots 1..2 defensively
    settlements[-1, 1:, :] = 0.0
    funding = p.funding[i0:i1].copy()

    tradable = dp.tradable[i0 : i1 + 1].copy()
    mark_opens = dp.mark_opens[i0 : i1 + 1].copy()
    mark_closes = dp.mark_closes[i0 : i1 + 1].copy()
    mark_closes[-1] = mark_opens[-1]

    new_delist: list[int | None] = []
    for col, dd in enumerate(dp.delist_day):
        if dd is None:
            new_delist.append(None)
        elif dd < i0:
            # Already delisted before slice start
            new_delist.append(None)
        elif dd < i1:
            # Delisted inside complete days of slice -> keep shifted forced-liquidation day
            new_delist.append(int(dd - i0))
        else:
            # Alive through end_open_ms -> normal terminal liquidation at opens[-1]
            # Ensure terminal mark_opens/opens are valid if tradable at i1 - 1
            if not tradable[-1, col] and np.isfinite(mark_closes[-2, col]):
                fallback_px = float(mark_closes[-2, col])
                opens[-1, col] = fallback_px
                closes[-1, col] = fallback_px
                mark_opens[-1, col] = fallback_px
                mark_closes[-1, col] = fallback_px
                tradable[-1, col] = True
            new_delist.append(None)

    # Recompute btc_2018 / btc_2022 if BTCUSDT is present and year exists in slice
    btc_2018 = p.btc_2018 if np.any(new_dates[:-1].year == 2018) else None
    btc_2022 = p.btc_2022 if np.any(new_dates[:-1].year == 2022) else 0.0

    sub_panel = H.CryptoPanel(
        universe=p.universe, symbols=p.symbols, index_ms=new_idx, dates=new_dates,
        opens=opens, highs=highs, lows=lows, closes=closes,
        volume=volume, qvol_eff=qvol_eff, settlements=settlements, funding=funding,
        btc_2022=btc_2022, btc_2018=btc_2018,
    )
    return h10.DynamicPanel(
        panel=sub_panel, tradable=tradable, mark_opens=mark_opens, mark_closes=mark_closes,
        delist_day=tuple(new_delist), injected=dp.injected, coin_meta=dict(dp.coin_meta),
    )


def load_d1_spot_delisted_panel(
    base_spot_dp: h10.DynamicPanel,
    exclude_stable_fiat: bool = False,
) -> tuple[h10.DynamicPanel, dict[str, Any]]:
    """Attach D1 verified Binance Spot delisted coins (56 pairs) onto a base Spot DynamicPanel.

    Reads directly from verified trading_data/d1_daily_panels_20261206.npz (already <= 2023-10-31).
    base_spot_dp can be SPOT8 or SPOT33 starting 2018-07-01 (sliced <= 2023-11-01).
    """
    td = trading_data_root()
    d1_npz = require_within_trading_data(td / "d1_daily_panels_20261206.npz")
    d1_json = require_within_trading_data(td / "d1_panel_20261206.json")
    d1_meta_blob = json.loads(d1_json.read_text(encoding="utf-8"))
    d1_spot_cohorts = d1_meta_blob["cohorts"]["spot"]

    with np.load(d1_npz, allow_pickle=False) as src:
        d1_idx = src["spot_index_ms"]
        d1_syms = [str(s) for s in src["spot_symbols"]]
        d1_opens = src["spot_opens"]
        d1_highs = src["spot_highs"]
        d1_lows = src["spot_lows"]
        d1_closes = src["spot_closes"]
        d1_volume = src["spot_volume"]
        d1_qvol = src["spot_qvol_eff"]
        d1_trad = src["spot_tradable"]
        d1_m_opens = src["spot_mark_opens"]
        d1_m_closes = src["spot_mark_closes"]
        d1_dday = src["spot_delist_day"]

    # Base panel index must be a prefix of or equal to d1_idx (<= 2023-11-01)
    p = base_spot_dp.panel
    if int(p.index_ms[0]) != int(d1_idx[0]) or int(p.index_ms[-1]) > int(d1_idx[-1]):
        raise ValueError("base_spot_dp index must lie inside D1 spot index [2018-07-01 .. 2023-11-01]")
    n_tot = len(p.index_ms)
    n_comp = n_tot - 1
    if not np.array_equal(p.index_ms, d1_idx[:n_tot]):
        raise ValueError("base_spot_dp index_ms misaligned with D1 spot index_ms")

    base_set = set(p.symbols)
    keep_cols = []
    add_syms = []
    for col, sym in enumerate(d1_syms):
        if sym in base_set:
            continue
        if exclude_stable_fiat and sym in STABLE_FIAT_DELIST_SPOT:
            continue
        keep_cols.append(col)
        add_syms.append(sym)

    k = np.asarray(keep_cols, dtype=int)
    opens = np.concatenate([p.opens, d1_opens[:n_tot, k]], axis=1)
    closes = np.concatenate([p.closes, d1_closes[:n_tot, k]], axis=1)
    closes[-1] = opens[-1]
    highs = np.concatenate([p.highs, d1_highs[:n_comp, k]], axis=1)
    lows = np.concatenate([p.lows, d1_lows[:n_comp, k]], axis=1)
    volume = np.concatenate([p.volume, d1_volume[:n_comp, k]], axis=1)
    qvol_eff = np.concatenate([p.qvol_eff, d1_qvol[:n_comp, k]], axis=1)
    settlements = np.concatenate([p.settlements, np.zeros((n_tot, 3, len(add_syms)), dtype=float)], axis=2)
    funding = np.concatenate([p.funding, np.zeros((n_comp, len(add_syms)), dtype=float)], axis=1)

    tradable = np.concatenate([base_spot_dp.tradable, d1_trad[:n_tot, k]], axis=1)
    mark_opens = np.concatenate([base_spot_dp.mark_opens, d1_m_opens[:n_tot, k]], axis=1)
    mark_closes = np.concatenate([base_spot_dp.mark_closes, d1_m_closes[:n_tot, k]], axis=1)
    mark_closes[-1] = mark_opens[-1]

    delist_days = list(base_spot_dp.delist_day)
    coin_meta = dict(base_spot_dp.coin_meta)
    n_base = len(p.symbols)
    for offset, (src_col, sym) in enumerate(zip(keep_cols, add_syms)):
        dst_col = n_base + offset
        raw_dd = int(d1_dday[src_col])
        if raw_dd >= 0 and raw_dd < n_comp:
            dd: int | None = raw_dd
        else:
            dd = None
            if not tradable[-1, dst_col] and np.isfinite(mark_closes[-2, dst_col]):
                fb = float(mark_closes[-2, dst_col])
                opens[-1, dst_col] = fb
                closes[-1, dst_col] = fb
                mark_opens[-1, dst_col] = fb
                mark_closes[-1, dst_col] = fb
                tradable[-1, dst_col] = True
        delist_days.append(dd)
        c_info = dict(d1_spot_cohorts.get(sym, {}))
        c_info["delisted_in_slice"] = bool(dd is not None)
        c_info["delist_day_in_slice"] = dd
        c_info["n_tradable_in_slice"] = int(tradable[:n_comp, dst_col].sum())
        c_info["is_stable_fiat"] = bool(sym in STABLE_FIAT_DELIST_SPOT)
        coin_meta[sym] = c_info

    panel = H.CryptoPanel(
        universe="spot", symbols=p.symbols + tuple(add_syms),
        index_ms=p.index_ms, dates=p.dates,
        opens=opens, highs=highs, lows=lows, closes=closes,
        volume=volume, qvol_eff=qvol_eff, settlements=settlements, funding=funding,
        btc_2022=p.btc_2022, btc_2018=p.btc_2018,
    )
    dp = h10.DynamicPanel(
        panel=panel, tradable=tradable, mark_opens=mark_opens, mark_closes=mark_closes,
        delist_day=tuple(delist_days), injected=tuple(add_syms), coin_meta=coin_meta,
    )
    summary = {
        "n_base_symbols": n_base,
        "n_added_delisted_total": len(add_syms),
        "n_added_active_in_slice": sum(1 for s in add_syms if coin_meta[s]["n_tradable_in_slice"] > 0),
        "n_delisted_inside_slice": sum(1 for s in add_syms if coin_meta[s]["delisted_in_slice"]),
        "delisted_inside_slice_symbols": sorted(s for s in add_syms if coin_meta[s]["delisted_in_slice"]),
        "exclude_stable_fiat": exclude_stable_fiat,
        "d1_npz_sha256_12": lane_s.digest(d1_npz)[:12],
    }
    return dp, summary


# ---------------------------------------------------------------------------
# Gap- & Delist-safe I37-05 signal generator + Synthetic-short-funding simulators
# ---------------------------------------------------------------------------
def signals_newi37_t1(
    sf: H.SignalFrame,
    delist_day: tuple[int | None, ...],
    breakout_days: int = 25,
    exit_days: int = 10,
):
    """Exact I37-05 state machine handling BOTH internal gaps AND permanent delistings.

    - Bit-for-bit identical to lane_p.signals_newi37 on full panels.
    - On permanent delisting (delist_day[col] is not None and t > delist_day[col]), resets
      signal slot cleanly (matching h10.signals_newi37_dynamic) so closed delisted coins do
      not permanently consume K_MAX_37=5 slots.
    - On transient internal missing days (before delist_day or non-delisted), holds state
      (matching c1_universe.signals_newi37_c1) so simulator and signal machine never desync.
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
            col = alt_indices[a]
            dd = delist_day[col]
            is_post_delist = dd is not None and t > dd
            if not np.isfinite(cur_close[a]):
                if in_sig[a] != 0 and is_post_delist:
                    exits[t, a] = True
                    in_sig[a] = 0
                    exited_today[a] = True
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


def simulate_newi37_t1(
    dp: h10.DynamicPanel,
    exits: np.ndarray,
    entries: np.ndarray,
    entry_betas: np.ndarray,
    alt_indices: tuple[int, ...],
    fee: float,
    lag: int,
    short_funding_bps_day: float = 0.0,
) -> tuple[lane_p.PathResult, list[dict[str, Any]]]:
    """Delisting-aware I37 simulator with optional conservative short funding cost (bps/day).

    When short_funding_bps_day == 0.0, delegates directly to h10.simulate_newi37_dynamic for
    guaranteed bit-for-bit parity.
    When short_funding_bps_day > 0.0 (e.g., 3.0 bp/day on synthetic spot shorts):
      - Every open SHORT leg (alt_qty < 0 OR btc_qty < 0) PAYS 1/3 * rate at 00:00 open
        (slot 0, before rebalance) and 2/3 * rate across 08:00/16:00 (slots 1..2, after rebalance).
      - Long legs pay 0 (conservative: shorts always pay borrow/adverse funding; longs get no credit).
    """
    if short_funding_bps_day == 0.0:
        return h10.simulate_newi37_dynamic(dp, exits, entries, entry_betas, alt_indices, fee, lag, 0.0)
    if short_funding_bps_day < 0.0:
        raise ValueError("short_funding_bps_day must be >= 0")

    rate_day = float(short_funding_bps_day) * 1e-4
    rate_slot0 = rate_day / 3.0
    rate_slot12 = rate_day * (2.0 / 3.0)

    panel = dp.panel
    btc_idx = panel.symbols.index(BTC_SYMBOL)
    opens, settlements = panel.opens, panel.settlements
    m_opens, m_closes = dp.mark_opens, dp.mark_closes
    tradable = dp.tradable
    delist_day = dp.delist_day

    cash = 1.0
    positions: dict[int, lane_p.PairedPosition] = {}
    result = lane_p.PathResult([], [], [])
    delist_events: list[dict[str, Any]] = []
    final = len(opens) - 1
    n_alts = len(alt_indices)

    def _close_p(alt_pos_idx: int, alt_p: float, btc_p: float, day: int) -> float:
        pos = positions.pop(alt_pos_idx)
        exit_fee = (abs(pos.alt_qty) * alt_p + abs(pos.btc_qty) * btc_p) * fee
        val = (pos.total_margin
               + pos.alt_qty * (alt_p - pos.alt_entry)
               + pos.btc_qty * (btc_p - pos.btc_entry))
        pnl = (pos.alt_qty * (alt_p - pos.alt_entry)
               + pos.btc_qty * (btc_p - pos.btc_entry)
               - pos.funding - pos.entry_fee - exit_fee)
        result.trades.append((pnl, pos.total_margin, alt_pos_idx))
        result.fills.append((day, alt_pos_idx, "exit", alt_p, pos.alt_qty, btc_p, pos.btc_qty))
        return val - exit_fee

    def _pos_val(pos: lane_p.PairedPosition, px_row: np.ndarray) -> float:
        return (pos.total_margin
                + pos.alt_qty * (float(px_row[pos.alt_idx]) - pos.alt_entry)
                + pos.btc_qty * (float(px_row[btc_idx]) - pos.btc_entry))

    for day in range(final + 1):
        for pos in positions.values():
            pay = pos.alt_qty * settlements[day, 0, pos.alt_idx] + pos.btc_qty * settlements[day, 0, btc_idx]
            if pos.alt_qty < 0.0:
                pay += abs(pos.alt_qty) * float(m_opens[day, pos.alt_idx]) * rate_slot0
            if pos.btc_qty < 0.0:
                pay += abs(pos.btc_qty) * float(m_opens[day, btc_idx]) * rate_slot0
            pos.funding += pay
            cash -= pay

        if day == final:
            for a in sorted(list(positions)):
                pos = positions[a]
                cash += _close_p(a, float(m_opens[day, pos.alt_idx]), float(m_opens[day, btc_idx]), day)
            result.nav.append(cash)
            if cash <= 0 or not np.isfinite(cash):
                result.failed = True
            return result, delist_events

        sig_day = day - lag
        if sig_day >= 0:
            for a in sorted(list(positions)):
                pos = positions[a]
                if exits[sig_day, a] and tradable[day, pos.alt_idx]:
                    cash += _close_p(a, float(opens[day, pos.alt_idx]), float(opens[day, btc_idx]), day)

        nav = cash + sum(_pos_val(pos, m_opens[day]) for pos in positions.values())
        if nav <= 0 or not np.isfinite(nav):
            result.failed = True
            return result, delist_events

        if sig_day >= 0:
            reqs = []
            m_alt_t = nav / (2 * lane_p.K_MAX_37)
            for a in range(n_alts):
                alt_idx = alt_indices[a]
                direction = int(entries[sig_day, a])
                if direction != 0 and a not in positions and tradable[day, alt_idx]:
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
                    alt_idx = alt_indices[a]
                    alt_p, btc_p = float(opens[day, alt_idx]), float(opens[day, btc_idx])
                    alt_qty = direction * m_alt / alt_p
                    btc_qty = (-direction * beta) * m_alt / btc_p
                    entry_fee = m_tot * fee
                    positions[a] = lane_p.PairedPosition(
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
                   + pos.btc_qty * settlements[day, 1:, btc_idx].sum())
            if pos.alt_qty < 0.0:
                pay += abs(pos.alt_qty) * float(m_closes[day, pos.alt_idx]) * rate_slot12
            if pos.btc_qty < 0.0:
                pay += abs(pos.btc_qty) * float(m_closes[day, btc_idx]) * rate_slot12
            pos.funding += pay
            cash -= pay

        for a in sorted(list(positions)):
            pos = positions[a]
            if delist_day[pos.alt_idx] == day:
                last_c = float(m_closes[day, pos.alt_idx])
                btc_c = float(m_closes[day, btc_idx])
                side = "long" if pos.alt_qty > 0 else "short"
                cash += _close_p(a, last_c, btc_c, day)
                delist_events.append({
                    "symbol": panel.symbols[pos.alt_idx], "day": int(day),
                    "date": panel.dates[day].strftime("%Y-%m-%d"), "side": side,
                    "last_close": last_c, "exec_price": last_c, "haircut": 0.0,
                })

        closing = cash + sum(_pos_val(pos, m_closes[day]) for pos in positions.values())
        result.nav.append(closing)
        if closing <= 0 or not np.isfinite(closing):
            result.failed = True
            return result, delist_events
    return result, delist_events


def simulate_weights_t1(
    dp: h10.DynamicPanel,
    days: np.ndarray,
    targets: np.ndarray,
    fee: float,
    lag: int,
    long_only: bool = False,
    short_funding_bps_day: float = 0.0,
) -> tuple[lane_s.PathResult, float, float, list[dict[str, Any]]]:
    """Delisting-aware weight simulator with optional conservative short funding cost (bps/day).

    When short_funding_bps_day == 0.0, delegates directly to h10.simulate_weights_dynamic for
    guaranteed bit-for-bit parity.
    When short_funding_bps_day > 0.0 (e.g. 3.0 bp/day for C12-08 synthetic spot shorts):
      - Every open short leg (qty[i] < 0) PAYS 1/3 * rate at 00:00 open and 2/3 * rate across 08/16h.
    """
    if short_funding_bps_day == 0.0:
        return h10.simulate_weights_dynamic(dp, days, targets, fee, lag, long_only=long_only, delist_long_haircut=0.0)
    if short_funding_bps_day < 0.0:
        raise ValueError("short_funding_bps_day must be >= 0")

    rate_day = float(short_funding_bps_day) * 1e-4
    rate_slot0 = rate_day / 3.0
    rate_slot12 = rate_day * (2.0 / 3.0)

    panel = dp.panel
    opens, settlements = panel.opens, panel.settlements
    tradable = dp.tradable
    m_opens, m_closes = dp.mark_opens, dp.mark_closes
    delist_day = dp.delist_day
    final = len(opens) - 1
    n_syms = opens.shape[1]

    targets = np.asarray(targets, dtype=float)
    if targets.shape != (len(days), n_syms) or not np.isfinite(targets).all():
        raise ValueError("invalid target weights shape or non-finite values")
    if long_only:
        if (targets < -1e-12).any() or (targets.sum(axis=1) > 1.0 + 1e-9).any():
            raise ValueError("long_only weights must be >= 0 and sum <= 1")
    else:
        if (np.abs(targets).sum(axis=1) > 1.0 + 1e-9).any():
            raise ValueError("gross weight sum(|w|) must be <= 1")

    orders = {int(d) + lag: targets[k] for k, d in enumerate(days) if int(d) + lag < final}
    realized_equity = 1.0
    qty = np.zeros(n_syms, dtype=float)
    result = lane_s.PathResult([], [], [])
    turnover = 0.0
    active_days = 0
    delist_events: list[dict[str, Any]] = []

    ep_active = [False] * n_syms
    ep_cf = [0.0] * n_syms
    ep_fund = [0.0] * n_syms
    ep_peak = [0.0] * n_syms

    def _close_ep(i: int, old_q: float, price: float) -> None:
        ep_cf[i] += old_q * price - abs(old_q) * price * fee
        pnl = ep_cf[i] - ep_fund[i]
        margin = max(ep_peak[i], 1e-12)
        result.trades.append((float(pnl), float(margin), i))
        ep_active[i] = False
        ep_cf[i] = 0.0
        ep_fund[i] = 0.0
        ep_peak[i] = 0.0

    for day in range(final + 1):
        if np.any(qty != 0.0):
            nz = qty != 0.0
            pay0 = np.zeros(n_syms, dtype=float)
            pay0[nz] = qty[nz] * settlements[day, 0, nz]
            sh = qty < 0.0
            if sh.any():
                pay0[sh] += np.abs(qty[sh]) * m_opens[day, sh] * rate_slot0
            realized_equity -= float(pay0.sum())
            for i in range(n_syms):
                if ep_active[i]:
                    ep_fund[i] += float(pay0[i])

        if day == final:
            nz = qty != 0.0
            liq_notional = float(np.abs(qty[nz] * m_opens[day, nz]).sum()) if nz.any() else 0.0
            nav_open_pre = realized_equity + h10._safe_dot(qty, m_opens[day])
            if nav_open_pre > 0:
                turnover += liq_notional / nav_open_pre
            nav_final = nav_open_pre - liq_notional * fee
            for i in range(n_syms):
                if ep_active[i]:
                    _close_ep(i, float(qty[i]), float(m_opens[day, i]))
            result.nav.append(float(nav_final))
            if nav_final <= 0 or not np.isfinite(nav_final):
                result.failed = True
            break

        nav_open = realized_equity + h10._safe_dot(qty, m_opens[day])
        if nav_open <= 0 or not np.isfinite(nav_open):
            result.failed = True
            return result, 0.0, 0.0, delist_events

        if day in orders:
            raw_tw = orders[day].copy()
            cur_notional = np.zeros(n_syms, dtype=float)
            for i in range(n_syms):
                if qty[i] != 0.0:
                    cur_notional[i] = qty[i] * m_opens[day, i]
            cur_w = cur_notional / nav_open

            target_w = raw_tw.copy()
            for i in range(n_syms):
                if not tradable[day, i]:
                    target_w[i] = cur_w[i] if qty[i] != 0.0 else 0.0

            rem = H._rebalance_fixed_point(cur_w, target_w, fee)
            if rem <= 0 or not np.isfinite(rem):
                result.failed = True
                return result, 0.0, 0.0, delist_events

            new_qty = qty.copy()
            traded = 0.0
            for i in range(n_syms):
                if tradable[day, i]:
                    dn = (rem * nav_open) * target_w[i]
                    traded += abs(dn - cur_notional[i])
                    new_qty[i] = dn / opens[day, i]

            turnover += traded / nav_open
            entries_now = 0
            for i in range(n_syms):
                if not tradable[day, i]:
                    continue
                oq, nq, px = float(qty[i]), float(new_qty[i]), float(opens[day, i])
                if not ep_active[i]:
                    if abs(nq) > 1e-12:
                        ep_active[i] = True
                        ep_cf[i] = -nq * px - abs(nq) * px * fee
                        ep_fund[i] = 0.0
                        ep_peak[i] = abs(nq) * px
                        entries_now += 1
                else:
                    if abs(nq) <= 1e-12:
                        _close_ep(i, oq, px)
                    elif oq * nq < 0.0:
                        _close_ep(i, oq, px)
                        ep_active[i] = True
                        ep_cf[i] = -nq * px - abs(nq) * px * fee
                        ep_fund[i] = 0.0
                        ep_peak[i] = abs(nq) * px
                        entries_now += 1
                    else:
                        dq = nq - oq
                        ep_cf[i] += -dq * px - abs(dq) * px * fee
                        ep_peak[i] = max(ep_peak[i], abs(nq) * px)

            qty = new_qty
            nav_after = nav_open - fee * traded
            realized_equity = nav_after - h10._safe_dot(qty, m_opens[day])
            if entries_now > result.max_bar_entries:
                result.max_bar_entries = entries_now
            conc = int(np.count_nonzero(np.abs(qty) > 1e-12))
            if conc > result.max_concurrent:
                result.max_concurrent = conc

        if np.any(qty != 0.0):
            active_days += 1
            nz = qty != 0.0
            pay12 = np.zeros(n_syms, dtype=float)
            pay12[nz] = qty[nz] * (settlements[day, 1, nz] + settlements[day, 2, nz])
            sh = qty < 0.0
            if sh.any():
                pay12[sh] += np.abs(qty[sh]) * m_closes[day, sh] * rate_slot12
            realized_equity -= float(pay12.sum())
            for i in range(n_syms):
                if ep_active[i]:
                    ep_fund[i] += float(pay12[i])

        for i in range(n_syms):
            if delist_day[i] == day and abs(qty[i]) > 1e-12:
                oq = float(qty[i])
                last_c = float(m_closes[day, i])
                liq_notional = abs(oq) * last_c
                realized_equity += oq * last_c - liq_notional * fee
                if ep_active[i]:
                    _close_ep(i, oq, last_c)
                delist_events.append({
                    "symbol": panel.symbols[i], "day": int(day),
                    "date": panel.dates[day].strftime("%Y-%m-%d"),
                    "side": "long" if oq > 0 else "short",
                    "last_close": last_c, "exec_price": last_c, "haircut": 0.0,
                })
                qty[i] = 0.0

        closing = realized_equity + h10._safe_dot(qty, m_closes[day])
        result.nav.append(float(closing))
        if closing <= 0 or not np.isfinite(closing):
            result.failed = True
            return result, 0.0, 0.0, delist_events

    first_day = min(orders) if orders else 0
    span = max(1, final - first_day)
    ann_turn = float(turnover / 2.0 * 365.0 / span)
    active_frac = float(active_days / max(1, final))
    return result, ann_turn, active_frac, delist_events
