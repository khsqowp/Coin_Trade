"""PIT-safe CFTC COT loader and XNYS session aligner for Lane M2 (US TRAIN <= 2018-10-26).

Reads ONLY Legacy COT annual files within TRADING_DATA_DIR/external/equities/cot
for years 2001..2018, strictly filtering as_of_date <= 2018-10-26 (zero holdout reads).

Publication (PIT) rule:
  - CFTC Legacy COT is live-published weekly since 1986 (no post-hoc backfill).
  - Tuesday as-of data is published Friday 15:30 ET (after Friday market close for
    our trading convention) -> usable on Friday close signal -> executed at next
    XNYS session open (Monday open, via frozen lane_t_us_etf lag=1).
  - Non-Tuesday holiday as-of dates map conservatively to >= 3 business days later
    (Mon -> Fri +4d; Tue -> Fri +3d; Wed -> next Mon +5d; Thu/Fri -> +5d).
  - Oct 2013 US federal shutdown catch-up releases (CFTC PR 6745-13) are delayed
    to their actual catch-up release dates (2013-10-25 .. 2013-11-08).
"""
from __future__ import annotations

import csv
import io
import os
import sys
from pathlib import Path
from typing import Mapping

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
for _p in (str(HERE), str(AWS_SPRINT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import lane_t_us_etf as L  # frozen; import-only

TRAIN_CUTOFF = L.CUTOFF  # 2018-10-26
MIN_YEAR = 2001
MAX_YEAR = 2018

# 8 core Legacy COT contracts spanning Equity Index, Treasuries, Gold, and US Dollar
CORE_CONTRACTS: dict[str, tuple[str, str]] = {
    "ES": ("13874A", "E-MINI S&P 500"),
    "NQ": ("209742", "NASDAQ-100 MINI"),
    "YM": ("124603", "DOW JONES AVG x$5"),
    "ZN": ("043602", "10-YEAR US TREASURY NOTE"),
    "ZB": ("020601", "30-YEAR US TREASURY BOND"),
    "ZT": ("042601", "2-YEAR US TREASURY NOTE"),
    "GC": ("088691", "GOLD COMEX"),
    "DX": ("098662", "US DOLLAR INDEX ICE"),
}
CODE_TO_ALIAS: dict[str, str] = {code: alias for alias, (code, _) in CORE_CONTRACTS.items()}

# CFTC Press Release 6745-13 (Oct 2013 US government shutdown catch-up schedule)
SHUTDOWN_2013_RELEASES: dict[pd.Timestamp, pd.Timestamp] = {
    pd.Timestamp("2013-10-01"): pd.Timestamp("2013-10-25"),
    pd.Timestamp("2013-10-08"): pd.Timestamp("2013-10-29"),
    pd.Timestamp("2013-10-15"): pd.Timestamp("2013-11-01"),
    pd.Timestamp("2013-10-22"): pd.Timestamp("2013-11-05"),
    pd.Timestamp("2013-10-29"): pd.Timestamp("2013-11-08"),
}


class HoldoutBoundaryError(ValueError):
    """Raised if any requested cutoff or session date exceeds US TRAIN_CUTOFF."""


def cot_release_date(as_of: pd.Timestamp, extra_lag_days: int = 0) -> pd.Timestamp:
    """Conservative PIT publication date (signal usable at close -> fills next open)."""
    ts = pd.Timestamp(as_of).normalize()
    wd = ts.day_of_week  # Mon=0, Tue=1, Wed=2, Thu=3, Fri=4
    if wd == 1:
        rel = ts + pd.Timedelta(days=3)   # Tue -> Fri (fills Mon open)
    elif wd == 0:
        rel = ts + pd.Timedelta(days=4)   # Mon (Tue holiday) -> Fri
    elif wd == 2:
        rel = ts + pd.Timedelta(days=5)   # Wed -> next Mon (>= 3 bus days)
    else:
        rel = ts + pd.Timedelta(days=5)   # Thu/Fri -> conservative +5d
    if ts in SHUTDOWN_2013_RELEASES:
        rel = max(rel, SHUTDOWN_2013_RELEASES[ts])
    if extra_lag_days:
        rel = rel + pd.Timedelta(days=int(extra_lag_days))
    return rel


def _find_cot_files(cot_dir: Path, kind: str = "futures_only") -> list[Path]:
    """Return sorted verified zst files for MIN_YEAR..MAX_YEAR strictly inside TRADING_DATA_DIR."""
    safe_dir = L.data_path(cot_dir)
    if not safe_dir.is_dir():
        raise FileNotFoundError(f"COT directory not found: {safe_dir}")
    if kind == "futures_only":
        prefix = "deacot"
    elif kind == "futures_options":
        prefix = "deahistfo"
    else:
        raise ValueError(f"unsupported COT kind: {kind}")

    selected: list[Path] = []
    for yr in range(MIN_YEAR, MAX_YEAR + 1):
        matches = sorted(safe_dir.glob(f"{prefix}{yr}__*.[Tt][Xx][Tt].zst"))
        if not matches:
            matches = sorted(safe_dir.glob(f"{prefix}_{yr}__*.[Tt][Xx][Tt].zst"))
        if not matches:
            raise FileNotFoundError(f"missing COT file for {kind} year={yr} in {safe_dir}")
        if len(matches) != 1:
            raise ValueError(f"ambiguous COT files for {kind} year={yr}: {[m.name for m in matches]}")
        selected.append(L.data_path(matches[0]))
    return selected


def load_cot_weekly(
    kind: str = "futures_only",
    extra_lag_days: int = 0,
    cutoff: pd.Timestamp = TRAIN_CUTOFF,
) -> tuple[dict[str, pd.DataFrame], dict]:
    """Load PIT-filtered weekly COT DataFrames keyed by contract alias (ES, NQ, ...)."""
    cutoff_ts = pd.Timestamp(cutoff).normalize()
    if cutoff_ts > TRAIN_CUTOFF:
        raise HoldoutBoundaryError(f"cutoff {cutoff_ts.date()} exceeds US TRAIN_CUTOFF {TRAIN_CUTOFF.date()}")

    cot_root = Path(os.environ.get("TRADING_DATA_DIR", "")) / "external/equities/cot"
    files = _find_cot_files(cot_root, kind=kind)
    records: dict[str, list[dict]] = {alias: [] for alias in CORE_CONTRACTS}

    files_read: list[str] = []
    for fp in files:
        files_read.append(fp.name)
        with pa.input_stream(str(fp), compression="zstd") as stream:
            text = stream.read().decode("utf-8", errors="replace")
        for row in csv.DictReader(io.StringIO(text)):
            code = row["CFTC Contract Market Code"].strip()
            alias = CODE_TO_ALIAS.get(code)
            if alias is None:
                continue
            as_of_str = row["As of Date in Form YYYY-MM-DD"].strip()
            as_of_ts = pd.Timestamp(as_of_str).normalize()
            if as_of_ts > cutoff_ts:
                continue
            oi = float(row["Open Interest (All)"])
            if not np.isfinite(oi) or oi <= 0.0:
                continue
            nc_l = float(row["Noncommercial Positions-Long (All)"])
            nc_s = float(row["Noncommercial Positions-Short (All)"])
            c_l = float(row["Commercial Positions-Long (All)"])
            c_s = float(row["Commercial Positions-Short (All)"])
            nr_l = float(row["Nonreportable Positions-Long (All)"])
            nr_s = float(row["Nonreportable Positions-Short (All)"])
            rel_ts = cot_release_date(as_of_ts, extra_lag_days=extra_lag_days)
            records[alias].append({
                "as_of_date": as_of_ts,
                "release_date": rel_ts,
                "oi": oi,
                "spec_net": (nc_l - nc_s) / oi,
                "comm_net": (c_l - c_s) / oi,
                "small_net": (nr_l - nr_s) / oi,
                "spec_ratio": nc_l / max(nc_l + nc_s, 1.0),
                "comm_spec_div": ((c_l - c_s) - (nc_l - nc_s)) / oi,
            })

    tables: dict[str, pd.DataFrame] = {}
    qa_contracts: dict[str, dict] = {}
    for alias, rows in records.items():
        df = pd.DataFrame(rows)
        if df.empty:
            raise ValueError(f"no COT rows loaded for {alias}")
        df = df.sort_values(["as_of_date", "release_date"]).reset_index(drop=True)
        if df["as_of_date"].duplicated().any():
            raise ValueError(f"duplicate as_of_date in COT {alias}")
        if (df["as_of_date"] > cutoff_ts).any():
            raise HoldoutBoundaryError(f"post-cutoff row detected in {alias}")
        # Ensure release_date is monotonic non-decreasing (guaranteed by weekly order + 2013 schedule)
        if not df["release_date"].is_monotonic_increasing:
            raise ValueError(f"non-monotonic release_date in COT {alias}")
        tables[alias] = df
        qa_contracts[alias] = {
            "cftc_code": CORE_CONTRACTS[alias][0],
            "rows": int(len(df)),
            "first_as_of": df["as_of_date"].iloc[0].date().isoformat(),
            "last_as_of": df["as_of_date"].iloc[-1].date().isoformat(),
            "last_release": df["release_date"].iloc[-1].date().isoformat(),
        }

    qa = {
        "kind": kind,
        "extra_lag_days": int(extra_lag_days),
        "train_cutoff": cutoff_ts.date().isoformat(),
        "files_count": len(files_read),
        "first_file": files_read[0],
        "last_file": files_read[-1],
        "contracts": qa_contracts,
    }
    return tables, qa


def read_legacy_snapshot(payload: bytes, cutoff: pd.Timestamp, contracts: tuple[str, ...],
                         *, with_release_at: bool = False) -> dict[str, pd.DataFrame]:
    """Parse verified Legacy futures-only ratios with strict boundaries."""
    raw = pq.read_table(pa.BufferReader(payload), partitioning=None).to_pandas()
    raw["as_of_date"] = pd.to_datetime(raw["as_of_date"])
    raw["release_date"] = pd.to_datetime(raw["release_date"])
    obs, rel = raw["as_of_date"], raw["release_date"]
    if (set(raw["contract"]) != set(contracts) or obs.isna().any() or rel.isna().any()
            or (obs > cutoff).any() or (rel > cutoff).any() or (rel < obs).any()
            or not obs.equals(obs.dt.normalize()) or not rel.equals(rel.dt.normalize())
            or raw.duplicated(["contract", "as_of_date"]).any()
            or not np.isfinite(raw[["oi", "spec_net"]].to_numpy(dtype=float)).all()
            or (raw["oi"] <= 0).any() or (raw["spec_net"].abs() > 1).any()):
        raise ValueError("invalid Legacy COT snapshot")
    if with_release_at:
        if not isinstance(raw["first_available_at"].dtype, pd.DatetimeTZDtype):
            raise ValueError("COT publication timestamps must carry timezone")
        release_at = pd.to_datetime(raw["first_available_at"], utc=True)
        local = release_at.dt.tz_convert("America/New_York").dt.tz_localize(None)
        if (release_at.isna().any() or (local.dt.normalize() != rel).any()):
            raise ValueError("invalid COT first-publication timestamp")
        raw["first_available_at"] = release_at
    result = {}
    for alias, frame in raw.groupby("contract"):
        ordered = frame.sort_values("as_of_date").reset_index(drop=True)
        if not ordered["release_date"].is_monotonic_increasing or (
                with_release_at and not ordered["first_available_at"].is_monotonic_increasing):
            raise ValueError(f"nonmonotonic COT publication for {alias}")
        result[alias] = ordered
    return result


def scheduled_friday_signals(sessions: pd.DatetimeIndex, warmup: int) -> np.ndarray:
    """Trade on Friday closes only; a closure never moves a signal backward."""
    indices = np.arange(len(sessions))
    return indices[(sessions.day_of_week == 4) & (indices >= warmup) & (indices < len(sessions) - 2)]


def rolling_zscore(series: pd.Series, window: int) -> pd.Series:
    """Strictly backward-looking rolling z-score on weekly COT series."""
    mean = series.rolling(window, min_periods=window).mean()
    std = series.rolling(window, min_periods=window).std(ddof=1)
    return (series - mean) / std.replace(0.0, np.nan)


def rolling_pct_rank(series: pd.Series, window: int) -> pd.Series:
    """Strictly backward-looking rolling percentile rank in [0, 1] on weekly COT series."""
    vals = series.to_numpy(dtype=float)
    out = np.full(len(vals), np.nan, dtype=float)
    for i in range(window - 1, len(vals)):
        win = vals[i - window + 1:i + 1]
        if not np.isfinite(win).all():
            continue
        cur = win[-1]
        less = float(np.sum(win < cur))
        eq = float(np.sum(win == cur))
        out[i] = (less + 0.5 * eq) / float(window)
    return pd.Series(out, index=series.index)


def align_weekly_series_to_sessions(
    release_dates: pd.Series | pd.DatetimeIndex,
    values: pd.Series | np.ndarray,
    sessions: pd.DatetimeIndex,
) -> np.ndarray:
    """PIT-causal alignment: session S receives latest weekly value with release_date <= S.

    Any weekly observation with release_date > S is strictly invisible on session S.
    """
    if len(sessions) == 0:
        return np.array([], dtype=float)
    if pd.Timestamp(sessions.max()) > TRAIN_CUTOFF:
        raise HoldoutBoundaryError(f"session date {sessions.max().date()} exceeds US TRAIN_CUTOFF")
    rel = pd.to_datetime(release_dates).to_numpy(dtype="datetime64[ns]")
    val = np.asarray(values, dtype=float)
    sess = pd.to_datetime(sessions).to_numpy(dtype="datetime64[ns]")
    # searchsorted(..., side='right') - 1 gives last index with rel[idx] <= sess[i]
    idx = np.searchsorted(rel, sess, side="right") - 1
    out = np.full(len(sess), np.nan, dtype=float)
    valid = idx >= 0
    out[valid] = val[idx[valid]]
    return out


def align_table_feature(
    df: pd.DataFrame,
    feature: pd.Series | np.ndarray,
    sessions: pd.DatetimeIndex,
) -> np.ndarray:
    """Convenience wrapper aligning a weekly COT feature computed on df to XNYS sessions."""
    return align_weekly_series_to_sessions(df["release_date"], feature, sessions)


def friday_signal_days(sessions: pd.DatetimeIndex, warmup: int, cadence_weeks: int = 1) -> np.ndarray:
    """Return session indices >= warmup (and < n-2) that are the last XNYS session of each ISO week.

    On normal weeks this is Friday (so Tuesday COT -> Friday release -> Friday close signal
    -> Monday open execution). On Good Friday weeks (Thu is last session), Thu < Fri release
    so Tuesday COT is NOT visible yet (strict PIT safety), and enters the next Friday.
    """
    n = len(sessions)
    if n < 3:
        raise ValueError("insufficient sessions")
    # Session i is last trading day of its week if next session has a different (iso_year, iso_week)
    iso = sessions.isocalendar()
    wk_key = (iso["year"].to_numpy() * 100 + iso["week"].to_numpy())
    is_eow = np.zeros(n, dtype=bool)
    is_eow[:-1] = wk_key[:-1] != wk_key[1:]
    eow_idx = np.flatnonzero(is_eow)
    eow_idx = eow_idx[(eow_idx >= warmup) & (eow_idx < n - 2)]
    return eow_idx[::max(1, int(cadence_weeks))].astype(int)


_CACHE: dict[tuple[str, int], tuple[dict[str, pd.DataFrame], dict]] = {}


def get_cot_weekly(kind: str = "futures_only", extra_lag_days: int = 0) -> dict[str, pd.DataFrame]:
    """Cached read-only accessor for TRAIN COT weekly tables."""
    key = (kind, int(extra_lag_days))
    if key not in _CACHE:
        _CACHE[key] = load_cot_weekly(kind=kind, extra_lag_days=extra_lag_days)
    return _CACHE[key][0]


def get_cot_qa(kind: str = "futures_only", extra_lag_days: int = 0) -> dict:
    """Return QA metadata for cached TRAIN COT tables."""
    key = (kind, int(extra_lag_days))
    if key not in _CACHE:
        _CACHE[key] = load_cot_weekly(kind=kind, extra_lag_days=extra_lag_days)
    return _CACHE[key][1]
