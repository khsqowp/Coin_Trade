"""Bounded U1 historical inputs and synthetic Treasury returns."""
from __future__ import annotations

import csv
import io
import os
from pathlib import Path
import sys
from typing import Any

import exchange_calendars as xcals
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir, require_within_trading_data  # noqa: E402
import lane_t_us_etf as L  # noqa: E402  (frozen; import-only)
import m2_cot_data  # noqa: E402  (import-only)

EXPECTED_DATA_DIR = Path("/home/noroot/CODE/Coin_Trade/trading_data")
TRAIN_CUTOFF = L.CUTOFF  # 2018-10-26 (US holdout >= 2018-10-27 strictly sealed)
ETF_COMMON_START = L.START  # 2004-11-18
PRE_START = pd.Timestamp("1990-01-02")
WARMUP_START = pd.Timestamp("1989-01-03")
OOS_COMMON_START = pd.Timestamp("1990-02-01")  # After 20d TLT corr warmup; well before 1990-07 Gulf War peak

SYMBOLS = L.SYMBOLS  # 11-ETF schema for frozen simulate_fast compatibility

TREASURY_COLS = ("3_mo", "6_mo", "1_yr", "2_yr", "3_yr", "5_yr", "7_yr", "10_yr", "20_yr", "30_yr")
COT_BIMONTHLY_CUTOFF = pd.Timestamp("1992-10-01")  # Pre-Oct 1992 Legacy COT was bi-monthly
COT_BIMONTHLY_LAG_DAYS = 10  # Conservative PIT lag for pre-Oct 1992 mid-month/month-end reports
DEFAULT_BOND_ER = 0.0015  # 15bp/yr ETF expense ratio (IEF/TLT)


class HoldoutBoundaryError(ValueError):
    """Raised if any requested date or loaded row exceeds US TRAIN_CUTOFF (2018-10-26)."""


def require_td_root() -> Path:
    env_val = os.environ.get("TRADING_DATA_DIR")
    if env_val != str(EXPECTED_DATA_DIR):
        raise ValueError(f"TRADING_DATA_DIR must equal {EXPECTED_DATA_DIR}, got {env_val!r}")
    return require_trading_data_dir(env_val)


def safe_data_path(path: Path) -> Path:
    require_td_root()
    return require_within_trading_data(L.data_path(path))


def assert_cutoff(dates: pd.DatetimeIndex | pd.Series, label: str, cutoff: pd.Timestamp = TRAIN_CUTOFF) -> None:
    cut = pd.Timestamp(cutoff)
    if pd.isna(cut) or cut.tz is not None or cut > TRAIN_CUTOFF:
        raise HoldoutBoundaryError(f"{label}: invalid cutoff {cut}")
    idx = pd.DatetimeIndex(dates)
    if len(idx) == 0:
        raise ValueError(f"{label}: empty dates")
    if idx.isna().any():
        raise ValueError(f"{label}: null dates found")
    if (idx > cut).any():
        raise HoldoutBoundaryError(f"{label}: row date > {cut.date()} detected")


def _parquet_date_filter_value(path: Path, col: str, cutoff: pd.Timestamp) -> Any:
    pf = pq.ParquetFile(path)
    dt_type = pf.schema_arrow.field(col).type
    if pa.types.is_timestamp(dt_type):
        return pd.Timestamp(cutoff)
    if pa.types.is_date(dt_type):
        return pd.Timestamp(cutoff).date()
    return pd.Timestamp(cutoff).date().isoformat()


def _read_parquet_cut(
    rel_path: str,
    columns: list[str] | None = None,
    extra_filters: list[tuple] | None = None,
    cutoff: pd.Timestamp = TRAIN_CUTOFF,
    date_col: str = "date",
) -> tuple[pd.DataFrame, dict[str, Any]]:
    cut = pd.Timestamp(cutoff)
    if pd.isna(cut) or cut.tz is not None or cut > TRAIN_CUTOFF:
        raise HoldoutBoundaryError(f"invalid US TRAIN cutoff {cut}")
    td = require_td_root()
    fpath = safe_data_path(td / rel_path)
    fval = _parquet_date_filter_value(fpath, date_col, cut)
    filters: list[tuple] = [(date_col, "<=", fval)]
    if extra_filters:
        filters.extend(extra_filters)
    tbl = pq.read_table(fpath, columns=columns, filters=filters)
    df = tbl.to_pandas()
    df[date_col] = pd.to_datetime(df[date_col]).dt.normalize()
    assert_cutoff(df[date_col], rel_path, cut)
    meta = {
        "path": str(fpath),
        "size_bytes": int(fpath.stat().st_size),
        "rows_loaded": int(len(df)),
        "min_date": df[date_col].min().date().isoformat(),
        "max_date": df[date_col].max().date().isoformat(),
    }
    return df, meta


def load_xnys_sessions(start: pd.Timestamp, end: pd.Timestamp = TRAIN_CUTOFF) -> pd.DatetimeIndex:
    end_ts = pd.Timestamp(end)
    if pd.isna(end_ts) or end_ts.tz is not None or end_ts > TRAIN_CUTOFF:
        raise HoldoutBoundaryError(f"XNYS end {end_ts.date()} exceeds {TRAIN_CUTOFF.date()}")
    cal = xcals.get_calendar("XNYS", start=pd.Timestamp(start).normalize(), end=end_ts)
    sess = cal.sessions_in_range(pd.Timestamp(start).normalize(), end_ts)
    return pd.DatetimeIndex(sess).tz_localize(None)


def load_treasury_curve(cutoff: pd.Timestamp = TRAIN_CUTOFF) -> tuple[pd.DataFrame, dict[str, Any]]:
    df, meta = _read_parquet_cut(
        f"cache/orderblock/train_split/{TRAIN_CUTOFF.date()}/treasury_par_yield_curve_train.parquet",
        columns=["date", *TREASURY_COLS],
        cutoff=cutoff,
    )
    if df["date"].duplicated().any():
        raise ValueError("duplicate date in treasury_par_yield_curve")
    out = df.set_index("date").sort_index().astype(float)
    assert_cutoff(out.index, "treasury_par_yield_curve", cutoff)
    return out, meta


def load_fred_macro(
    series_list: tuple[str, ...] = ("BAA10Y", "AAA10Y", "DFII10", "T10YIE", "DGS7", "DGS10", "DGS20", "DGS30", "VIXCLS"),
    cutoff: pd.Timestamp = TRAIN_CUTOFF,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    df, meta = _read_parquet_cut(
        "external/equities/macro/fred_series.parquet",
        columns=["series", "date", "value"],
        extra_filters=[("series", "in", list(series_list))],
        cutoff=cutoff,
    )
    if df.duplicated(["series", "date"]).any():
        raise ValueError("duplicate (series, date) in fred_series")
    wide = df.pivot(index="date", columns="series", values="value").sort_index().astype(float)
    assert_cutoff(wide.index, "fred_series", cutoff)
    return wide, meta


def load_yahoo_panel(
    rel_path: str,
    tickers: tuple[str, ...],
    cutoff: pd.Timestamp = TRAIN_CUTOFF,
) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    df, meta = _read_parquet_cut(
        rel_path,
        columns=["ticker", "date", "open", "close", "adj_close"],
        extra_filters=[("ticker", "in", list(tickers))],
        cutoff=cutoff,
    )
    out: dict[str, pd.DataFrame] = {}
    for sym in tickers:
        sub = df[df["ticker"] == sym].dropna(subset=["close", "adj_close"]).sort_values("date")
        if sub["date"].duplicated().any():
            raise ValueError(f"duplicate dates for {sym} in {rel_path}")
        if not sub.empty:
            out[sym] = sub.set_index("date")[["open", "close", "adj_close"]].astype(float)
    return out, meta


# ---------------------------------------------------------------------------
# Synthetic Treasury Bond Total Return (Modified Duration + Convexity + Roll-Down + Carry)
# ---------------------------------------------------------------------------

def _par_bond_duration_convexity(y_dec: pd.Series, maturity_yrs: float) -> tuple[pd.Series, pd.Series]:
    """Semi-annual par-bond modified duration and convexity at annual yield y_dec."""
    ye = y_dec.clip(lower=1e-4)
    half = 1.0 + ye / 2.0
    n_per = 2.0 * float(maturity_yrs)
    disc = half ** (-n_per)
    d_mod = (1.0 / ye) * (1.0 - disc)
    cvx = (2.0 / (ye ** 2)) * (1.0 - disc) - (n_per / (ye * (half ** (n_per + 1.0))))
    return d_mod, cvx


def build_synthetic_bonds(
    tpyc_df: pd.DataFrame,
    sessions: pd.DatetimeIndex,
    include_convexity_and_rolldown: bool = True,
    expense_ratio: float = DEFAULT_BOND_ER,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Synthesize daily close-to-close NAVs for IEF (7-10Y, T=8.5), TLT (20-30Y, T=25), TBILL3M.

    Returns DataFrame indexed by `sessions` with columns ["IEF", "TLT", "TBILL3M", "CASH0"].
    All calculations are strictly causal: day t return depends only on yields at t-1 and t.
    Yield changes dy_t for TLT are computed inside each maturity series before combining so
    maturity-availability transitions (1993-10-01 20Y launch, 2002-02-19..2006-02-08 30Y gap)
    produce ZERO artificial splice jumps.
    """
    assert_cutoff(sessions, "synth_bonds_sessions")
    t_sub = tpyc_df.loc[tpyc_df.index <= sessions[-1]].sort_index()
    t_al = pd.merge_asof(
        pd.DataFrame({"date": sessions}),
        t_sub.reset_index().rename(columns={t_sub.index.name or "index": "date"}),
        on="date",
        direction="backward",
        tolerance=pd.Timedelta(days=5),
    ).set_index("date")
    dt_yr = t_al.index.to_series().diff().dt.days.fillna(0.0) / 365.25

    # --- IEF: 7-10Y Treasury midpoint T = 8.5 ---
    y7 = t_al["7_yr"].ffill(limit=3) / 100.0
    y10 = t_al["10_yr"].ffill(limit=3) / 100.0
    y_ief = 0.5 * (y7 + y10)
    s_ief = (y10 - y7) / 3.0
    y_ief_prev = y_ief.shift(1)
    dy_ief = y_ief.diff()
    dm_ief, cv_ief = _par_bond_duration_convexity(y_ief_prev, 8.5)
    r_ief = -dm_ief * dy_ief + (y_ief_prev - expense_ratio) * dt_yr
    if include_convexity_and_rolldown:
        r_ief = r_ief + 0.5 * cv_ief * (dy_ief ** 2) + dm_ief * s_ief.shift(1).fillna(0.0) * dt_yr
    r_ief = r_ief.fillna(0.0)
    nav_ief = (1.0 + r_ief).cumprod()

    # --- TLT: 20-30Y Treasury midpoint T = 25.0 (splice-free dy) ---
    y20 = t_al["20_yr"].ffill(limit=3) / 100.0
    y30 = t_al["30_yr"].ffill(limit=3) / 100.0
    dy20, dy30 = y20.diff(), y30.diff()

    both_ok = y20.notna() & y20.shift(1).notna() & y30.notna() & y30.shift(1).notna()
    only20 = (~both_ok) & y20.notna() & y20.shift(1).notna()
    only30 = (~both_ok) & (~only20) & y30.notna() & y30.shift(1).notna()

    y_tlt_prev = pd.Series(np.nan, index=t_al.index, dtype=float)
    dy_tlt = pd.Series(0.0, index=t_al.index, dtype=float)
    s_tlt_prev = pd.Series(0.0, index=t_al.index, dtype=float)

    y_tlt_prev[both_ok] = 0.5 * (y20.shift(1)[both_ok] + y30.shift(1)[both_ok])
    dy_tlt[both_ok] = 0.5 * (dy20[both_ok] + dy30[both_ok])
    s_tlt_prev[both_ok] = (y30.shift(1)[both_ok] - y20.shift(1)[both_ok]) / 10.0

    y_tlt_prev[only20] = y20.shift(1)[only20]
    dy_tlt[only20] = dy20[only20]
    s_tlt_prev[only20] = (y20.shift(1)[only20] - y10.shift(1)[only20]) / 10.0

    y_tlt_prev[only30] = y30.shift(1)[only30]
    dy_tlt[only30] = dy30[only30]
    s_tlt_prev[only30] = (y30.shift(1)[only30] - y10.shift(1)[only30]) / 20.0

    dm_tlt, cv_tlt = _par_bond_duration_convexity(y_tlt_prev, 25.0)
    r_tlt = -dm_tlt * dy_tlt + (y_tlt_prev - expense_ratio) * dt_yr
    if include_convexity_and_rolldown:
        r_tlt = r_tlt + 0.5 * cv_tlt * (dy_tlt ** 2) + dm_tlt * s_tlt_prev.fillna(0.0) * dt_yr
    r_tlt = r_tlt.fillna(0.0)
    nav_tlt = (1.0 + r_tlt).cumprod()

    # --- 3M T-Bill carry (zero duration risk) & 0% Cash ---
    y3m = t_al["3_mo"].ffill(limit=5) / 100.0
    r_tbill = (y3m.shift(1).clip(lower=0.0) * dt_yr).fillna(0.0)
    nav_tbill = (1.0 + r_tbill).cumprod()

    out = pd.DataFrame(
        {
            "IEF": nav_ief,
            "TLT": nav_tlt,
            "TBILL3M": nav_tbill,
            "CASH0": np.ones(len(sessions), dtype=float),
        },
        index=sessions,
    )
    if not np.isfinite(out.to_numpy(dtype=float)).all() or (out.to_numpy(dtype=float) <= 0.0).any():
        raise ValueError("non-finite or non-positive synthetic bond NAV detected")

    qa = {
        "include_convexity_and_rolldown": bool(include_convexity_and_rolldown),
        "expense_ratio": float(expense_ratio),
        "sessions": int(len(sessions)),
        "tlt_days_both_20_30": int(both_ok.sum()),
        "tlt_days_only_20": int(only20.sum()),
        "tlt_days_only_30": int(only30.sum()),
        "ief_max_abs_daily_ret": float(r_ief.abs().max()),
        "tlt_max_abs_daily_ret": float(r_tlt.abs().max()),
    }
    return out, qa


# ---------------------------------------------------------------------------
# Historical 1986..2018-10-26 Legacy COT Loader (DX 098661+098662, ZN, ZB)
# ---------------------------------------------------------------------------

def cot_release_date_historical(as_of: pd.Timestamp) -> pd.Timestamp:
    """PIT release date: conservative +10d for pre-Oct 1992 bi-monthly COT; exact M2 rule >= 1992-10."""
    ts = pd.Timestamp(as_of).normalize()
    if ts < COT_BIMONTHLY_CUTOFF:
        return ts + pd.Timedelta(days=COT_BIMONTHLY_LAG_DAYS)
    return m2_cot_data.cot_release_date(ts, extra_lag_days=0)


def load_cot_history(cutoff: pd.Timestamp) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    """Read complete calendar-year archives through 2017 only."""
    cut = pd.Timestamp(cutoff)
    if pd.isna(cut) or cut.tz is not None or cut > TRAIN_CUTOFF:
        raise HoldoutBoundaryError(f"COT cutoff {cut.date()} exceeds {TRAIN_CUTOFF.date()}")
    if cut.year > 2017:
        raise HoldoutBoundaryError("2018 annual COT archive contains holdout rows")
    td = require_td_root()
    cot_dir = safe_data_path(td / "external/equities/cot")

    code_map = {
        "098661": "DX",
        "098662": "DX",
        "043602": "ZN",
        "020601": "ZB",
    }
    # Accumulate by (alias, as_of_date) so overlapping 098661+098662 dates aggregate cleanly
    agg: dict[str, dict[pd.Timestamp, list[float]]] = {"DX": {}, "ZN": {}, "ZB": {}}
    overlap_dx_dates: list[str] = []
    files_read: list[str] = []

    for yr in range(1986, cut.year + 1):
        matches = sorted(cot_dir.glob(f"deacot{yr}__*.[Tt][Xx][Tt].zst"))
        if len(matches) != 1:
            raise FileNotFoundError(f"expected 1 deacot{yr} file in {cot_dir}, found {len(matches)}")
        fp = safe_data_path(matches[0])
        files_read.append(fp.name)
        with pa.input_stream(str(fp), compression="zstd") as stream:
            text = stream.read().decode("utf-8", errors="replace")
        for row in csv.DictReader(io.StringIO(text)):
            code = row["CFTC Contract Market Code"].strip()
            alias = code_map.get(code)
            if alias is None:
                continue
            as_of = pd.Timestamp(row["As of Date in Form YYYY-MM-DD"].strip()).normalize()
            if as_of > cut:
                continue
            oi = float(row["Open Interest (All)"])
            if not np.isfinite(oi) or oi <= 0.0:
                continue
            nc_l = float(row["Noncommercial Positions-Long (All)"])
            nc_s = float(row["Noncommercial Positions-Short (All)"])
            bucket = agg[alias].get(as_of)
            if bucket is None:
                agg[alias][as_of] = [oi, nc_l, nc_s]
            else:
                if alias == "DX":
                    overlap_dx_dates.append(as_of.date().isoformat())
                bucket[0] += oi
                bucket[1] += nc_l
                bucket[2] += nc_s

    tables: dict[str, pd.DataFrame] = {}
    qa_contracts: dict[str, Any] = {}
    for alias in ("DX", "ZN", "ZB"):
        rows = []
        for as_of in sorted(agg[alias]):
            oi, nc_l, nc_s = agg[alias][as_of]
            rows.append(
                {
                    "as_of_date": as_of,
                    "release_date": cot_release_date_historical(as_of),
                    "oi": oi,
                    "spec_net": (nc_l - nc_s) / oi,
                }
            )
        df = pd.DataFrame(rows).sort_values(["as_of_date", "release_date"]).reset_index(drop=True)
        assert_cutoff(df["as_of_date"], f"COT_{alias}", cut)
        # Ensure release_date monotonicity across the 1992-10-01 bi-monthly -> weekly boundary
        df["release_date"] = df["release_date"].cummax()
        gaps = df["as_of_date"].diff().dt.days
        tables[alias] = df
        qa_contracts[alias] = {
            "rows": int(len(df)),
            "first_as_of": df["as_of_date"].iloc[0].date().isoformat(),
            "last_as_of": df["as_of_date"].iloc[-1].date().isoformat(),
            "gaps_gt_21d_1993_2004": int(
                ((df["as_of_date"] >= "1993-01-01") & (df["as_of_date"] <= "2004-11-18") & (gaps > 21)).sum()
            ),
            "max_gap_days_1993_2004": int(
                gaps[(df["as_of_date"] >= "1993-01-01") & (df["as_of_date"] <= "2004-11-18")].max()
            ),
        }

    qa = {
        "files_count": len(files_read),
        "first_file": files_read[0],
        "last_file": files_read[-1],
        "dx_code_transition_overlaps": sorted(set(overlap_dx_dates)),
        "bimonthly_cutoff": COT_BIMONTHLY_CUTOFF.date().isoformat(),
        "bimonthly_lag_days": COT_BIMONTHLY_LAG_DAYS,
        "contracts": qa_contracts,
    }
    return tables, qa


def align_cot_feature_pit(
    df: pd.DataFrame,
    feature: pd.Series,
    sessions: pd.DatetimeIndex,
    max_stale_days: int | None = None,
) -> np.ndarray:
    """PIT-causal alignment of weekly/bi-monthly COT feature to XNYS sessions.

    If `max_stale_days` is set, sessions where (session_date - release_date) > max_stale_days
    receive NaN (used for 2000-2002 DX omission sensitivity check).
    """
    assert_cutoff(sessions, "cot_align_sessions")
    assert_cutoff(df["as_of_date"], "cot_align_df")
    rel = pd.to_datetime(df["release_date"]).to_numpy(dtype="datetime64[ns]")
    val = np.asarray(feature, dtype=float)
    sess = pd.to_datetime(sessions).to_numpy(dtype="datetime64[ns]")
    idx = np.searchsorted(rel, sess, side="right") - 1
    out = np.full(len(sess), np.nan, dtype=float)
    valid = idx >= 0
    if max_stale_days is not None:
        age_ns = sess[valid] - rel[idx[valid]]
        fresh = age_ns <= np.timedelta64(int(max_stale_days), "D")
        v_pos = np.flatnonzero(valid)
        out[v_pos[fresh]] = val[idx[valid][fresh]]
    else:
        out[valid] = val[idx[valid]]
    return out


def load_frozen_etf() -> pd.DataFrame:
    root = require_td_root() / "aws_sprint/t/raw"
    snapshot, _ = L.verify_inputs(safe_data_path(root))
    return L.read_train_panel(snapshot)


def make_equity_chain(
    proxy: pd.DataFrame, etf: pd.DataFrame, sessions: pd.DatetimeIndex,
) -> tuple[pd.Series, pd.Series]:
    """Join on ETF first open with zero assumed overnight return at the splice."""
    switch = etf.index.min()
    old = proxy.reindex(sessions[sessions < switch])
    new = etf.reindex(sessions[sessions >= switch])
    if old.isna().any().any() or new.isna().any().any():
        raise ValueError("missing equity session in proxy/ETF chain")
    adj_open = new["open"] * new["adj_close"] / new["close"]
    scale = old["adj_close"].iloc[-1] / adj_open.iloc[0]
    return (
        pd.concat([old["open"] * old["adj_close"] / old["close"], adj_open * scale]),
        pd.concat([old["adj_close"], new["adj_close"] * scale]),
    )


def make_historical_prices(etf: pd.DataFrame, curve: pd.DataFrame):
    sessions = load_xnys_sessions(WARMUP_START, ETF_COMMON_START)
    equity, equity_meta = load_yahoo_panel(
        "external/equities/us/yahoo_daily_indices.parquet", ("^GSPC", "^NDX"), ETF_COMMON_START,
    )
    futures, futures_meta = load_yahoo_panel(
        "external/equities/us/yahoo_daily_futures.parquet", ("GC=F",), ETF_COMMON_START,
    )
    close = pd.DataFrame(1.0, index=sessions, columns=SYMBOLS)
    opens = close.copy()
    for sym, proxy in (("SPY", "^GSPC"), ("QQQ", "^NDX")):
        actual = etf.loc[etf["ticker"].eq(sym)].set_index("date").sort_index()
        opens[sym], close[sym] = make_equity_chain(equity[proxy], actual, sessions)
    post90 = sessions[sessions >= PRE_START]
    bonds, bond_qa = build_synthetic_bonds(curve, post90)
    close.loc[post90, ["IEF", "TLT"]] = bonds[["IEF", "TLT"]]
    live = etf.loc[etf["ticker"].eq("LQD")].set_index("date").reindex(sessions)
    close["LQD"] = live["adj_close"]
    opens["LQD"] = live["open"] * live["adj_close"] / live["close"]
    gold = futures["GC=F"]["adj_close"]
    active = sessions[sessions >= gold.index.min()]
    close.loc[active, "GLD"] = gold.reindex(active, method="ffill", tolerance=pd.Timedelta(days=7)) / gold.iloc[0]
    for sym in ("GLD", "IEF", "TLT"):
        opens[sym] = close[sym].shift(fill_value=close[sym].iloc[0])
    for f in (opens, close):
        if not np.isfinite(f.drop(columns="LQD").to_numpy()).all() or (f <= 0).any().any():
            raise ValueError("invalid historical prices")
    return opens, close, bonds, bond_qa, {"indices": equity_meta, "gold_futures": futures_meta}
