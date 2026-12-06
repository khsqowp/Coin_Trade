"""Lane M1 PIT-safe external macro & VIX data loader (TRAIN <= 2018-10-26 only).

Strictly enforces:
  - TRADING_DATA_DIR == /home/noroot/CODE/Coin_Trade/trading_data (via frozen lane_t_us_etf.data_path)
  - Legacy research readers filter returned rows; roster uses preapproved isolated snapshots
  - Non-revised daily market / rate series only (all revised macro series excluded)
  - Explicit Point-In-Time (PIT) publication lag per data source:
      * Treasury Par Yield Curve: shift(1) XNYS session (published ~15:30-18:00 ET, after/near close)
      * Cboe Daily Indices (VIX, VIX1Y, SKEW, VXNCLS, RVXCLS): shift(1) XNYS session (16:15 ET settle)
      * Cboe VX Futures (VX1, VX2 official settle): shift(1) XNYS session (15:15 CT / 16:15 ET settle)
      * FRED H.15 / Moody's (BAA10Y, AAA10Y, DFII5, DFII10, T5YIE, T10YIE, DFF): shift(2) XNYS sessions
        (H.15 releases prior business day values at ~16:15 ET on T+1, 15m after NYSE 16:00 ET close)
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import file_digest
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
for _p in (str(HERE), str(AWS_SPRINT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hx_us  # noqa: E402
import lane_t_us_etf as L  # noqa: E402  (frozen; import-only)

CUTOFF = L.CUTOFF  # 2018-10-26

# Allowed non-revised series with explicit PIT session lags
TREASURY_COLS = ("1_mo", "3_mo", "6_mo", "1_yr", "2_yr", "3_yr", "5_yr", "7_yr", "10_yr", "20_yr")
FRED_H15_SERIES = ("BAA10Y", "AAA10Y", "DFII5", "DFII10", "T5YIE", "T10YIE", "DFF")
FRED_CBOE_SERIES = ("VIXCLS", "VXNCLS", "RVXCLS")
CBOE_INDEX_SERIES = ("VIX", "VIX1Y", "VIX6M", "SKEW")

PIT_LAGS = {
    "treasury": 1,
    "fred_h15": 2,
    "fred_cboe": 1,
    "cboe_index": 1,
    "vx_futures": 1,
}

# Explicitly excluded revised / retrospective / weekly-lagged FRED series (documented for audit)
EXCLUDED_REVISED_FRED = (
    "CPIAUCSL", "PAYEMS", "UNRATE", "M2SL", "ICSA", "WALCL", "WTREGEN",
    "USREC", "USRECD", "NFCI", "STLFSI4", "USEPUINDXD", "EMVOVERALLEMV",
    "DTWEXBGS", "DTWEXEMEGS", "FEDFUNDS", "MORTGAGE30US", "GASREGW",
    "DEXJPUS", "DEXSZUS", "DEXUSEU", "DEXUSUK", "DEXCAUS", "DEXMXUS", "DEXKOUS",
    "DEXBZUS", "DEXCHUS", "DEXINUS",
)


@dataclass(frozen=True)
class M1ExternalRaw:
    """Raw TRAIN-only (<= 2018-10-26) external tables prior to XNYS alignment & PIT shift."""
    treasury: pd.DataFrame       # index: date, cols: TREASURY_COLS
    fred_h15: pd.DataFrame       # index: date, cols: FRED_H15_SERIES
    fred_cboe: pd.DataFrame      # index: date, cols: FRED_CBOE_SERIES
    cboe_index: pd.DataFrame     # index: date, cols: CBOE_INDEX_SERIES
    vx_futures: pd.DataFrame     # index: trade_date, cols: vx1, vx2, vx1_oi, vx2_oi, vx1_vol, vx2_vol, dte1, dte2
    provenance: dict[str, Any]


def _sha256_file(path: Path) -> str:
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def _assert_cutoff(idx: pd.DatetimeIndex, label: str) -> None:
    if len(idx) == 0:
        raise ValueError(f"{label}: empty frame")
    if idx.isna().any():
        raise ValueError(f"{label}: null dates found")
    if (idx > CUTOFF).any():
        raise ValueError(f"{label}: post-cutoff date > {CUTOFF.date()} detected (HOLDOUT VIOLATION)")


def read_tips_snapshot(payload: bytes, cutoff: pd.Timestamp, *, with_vintages: bool = False):
    """Parse a verified, role-bound TIPS snapshot, rejecting every out-of-scope row."""
    frame = pq.read_table(pa.BufferReader(payload), partitioning=None).to_pandas()
    series = {"DFII10", "T10YIE"}
    dates = pd.to_datetime(frame["date"])
    values = frame["value"].to_numpy(dtype=float)
    if (set(frame["series"]) != series or dates.isna().any() or (dates > cutoff).any()
            or not dates.equals(dates.dt.normalize()) or frame.duplicated(["series", "date"]).any()
            or np.isinf(values).any()):
        raise ValueError("invalid TIPS snapshot series, value or date boundary")
    frame["date"] = dates
    wide = frame.pivot(index="date", columns="series", values="value").sort_index().astype(float)
    if wide.dropna(how="all").empty:
        raise ValueError("empty TIPS snapshot")
    if not with_vintages:
        return wide
    if not isinstance(frame["first_available_at"].dtype, pd.DatetimeTZDtype):
        raise ValueError("FRED vintage timestamps must carry timezone")
    release = pd.to_datetime(frame["first_available_at"], utc=True, errors="raise")
    local_day = release.dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    if (release.isna().any() or (local_day < dates).any() or (local_day > cutoff).any()
            or not np.isfinite(values).all()):
        raise ValueError("invalid TIPS first vintage timestamp or value")
    frame["first_available_at"] = release
    return wide, frame


def _read_treasury_raw(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    safe = L.data_path(path)
    tbl = pq.read_table(safe, columns=["date", *TREASURY_COLS], filters=[("date", "<=", CUTOFF)])
    df = tbl.to_pandas()
    if df["date"].duplicated().any():
        raise ValueError("treasury_par_yield_curve: duplicate date rows")
    df = df.set_index("date").sort_index().astype(float)
    _assert_cutoff(df.index, "treasury")
    meta = {"path": str(safe), "sha256_12": _sha256_file(safe)[:12], "train_rows": int(len(df))}
    return df, meta


def _read_fred_raw(path: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    safe = L.data_path(path)
    want = set(FRED_H15_SERIES) | set(FRED_CBOE_SERIES)
    tbl = pq.read_table(
        safe,
        columns=["series", "date", "value"],
        filters=[("date", "<=", CUTOFF), ("series", "in", sorted(want))],
    )
    df = tbl.to_pandas()
    if df.duplicated(["series", "date"]).any():
        raise ValueError("fred_series: duplicate (series, date) rows")
    wide = df.pivot(index="date", columns="series", values="value").sort_index().astype(float)
    _assert_cutoff(wide.index, "fred_series")
    for s in want:
        if s not in wide.columns:
            raise ValueError(f"fred_series: missing required series {s}")
    h15 = wide.loc[:, list(FRED_H15_SERIES)]
    cboe_f = wide.loc[:, list(FRED_CBOE_SERIES)]
    meta = {"path": str(safe), "sha256_12": _sha256_file(safe)[:12], "train_rows_selected": int(len(df))}
    return h15, cboe_f, meta


def _read_cboe_raw(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    safe = L.data_path(path)
    tbl = pq.read_table(
        safe,
        columns=["index", "date", "close"],
        filters=[("date", "<=", CUTOFF), ("index", "in", list(CBOE_INDEX_SERIES))],
    )
    df = tbl.to_pandas()
    if df.duplicated(["index", "date"]).any():
        raise ValueError("cboe_index_history: duplicate (index, date) rows")
    wide = df.pivot(index="date", columns="index", values="close").sort_index().astype(float)
    _assert_cutoff(wide.index, "cboe_index")
    for s in CBOE_INDEX_SERIES:
        if s not in wide.columns:
            raise ValueError(f"cboe_index_history: missing required index {s}")
    meta = {"path": str(safe), "sha256_12": _sha256_file(safe)[:12], "train_rows_selected": int(len(df))}
    return wide.loc[:, list(CBOE_INDEX_SERIES)], meta


def _read_vx_futures_raw(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Build daily unexpired front-2 VX futures term structure strictly from official settle > 0."""
    safe = L.data_path(path)
    cols = ["trade_date", "expiry_file", "settle", "total_volume", "open_interest"]
    tbl = pq.read_table(safe, columns=cols, filters=[("trade_date", "<=", CUTOFF)])
    df = tbl.to_pandas()
    if (df["trade_date"] > CUTOFF).any():
        raise ValueError("vx_futures: post-cutoff trade_date detected")
    df["exp_dt"] = pd.to_datetime(df["expiry_file"])
    # Strict unexpired filter: expiry_date > trade_date AND official settle > 0
    valid = df[(df["exp_dt"] > df["trade_date"]) & (df["settle"] > 0.0)].copy()
    valid = valid.sort_values(["trade_date", "exp_dt"]).drop_duplicates(["trade_date", "exp_dt"])
    rows: list[dict[str, Any]] = []
    for dt, grp in valid.groupby("trade_date", sort=True):
        if len(grp) < 2:
            continue
        r1 = grp.iloc[0]
        r2 = grp.iloc[1]
        rows.append({
            "date": dt,
            "vx1": float(r1["settle"]),
            "vx2": float(r2["settle"]),
            "vx1_oi": float(r1["open_interest"]),
            "vx2_oi": float(r2["open_interest"]),
            "vx1_vol": float(r1["total_volume"]),
            "vx2_vol": float(r2["total_volume"]),
            "dte1": float((r1["exp_dt"] - dt).days),
            "dte2": float((r2["exp_dt"] - dt).days),
        })
    out = pd.DataFrame(rows).set_index("date").sort_index()
    _assert_cutoff(out.index, "vx_futures")
    meta = {
        "path": str(safe),
        "sha256_12": _sha256_file(safe)[:12],
        "train_valid_days_settle_gt0": int(len(out)),
        "start_date": out.index[0].date().isoformat(),
        "end_date": out.index[-1].date().isoformat(),
    }
    return out, meta


def load_external_raw() -> M1ExternalRaw:
    """Load all TRAIN-only (<= 2018-10-26) non-revised external macro & VIX series."""
    treasury, m_tr = _read_treasury_raw(Path("external/equities/macro/treasury_par_yield_curve.parquet"))
    fred_h15, fred_cboe, m_fr = _read_fred_raw(Path("external/equities/macro/fred_series.parquet"))
    cboe_idx, m_cb = _read_cboe_raw(Path("external/equities/vix/cboe_index_history.parquet"))
    vx_fut, m_vx = _read_vx_futures_raw(Path("external/equities/vix/cboe_vx_futures_by_expiry.parquet"))
    return M1ExternalRaw(
        treasury=treasury,
        fred_h15=fred_h15,
        fred_cboe=fred_cboe,
        cboe_index=cboe_idx,
        vx_futures=vx_fut,
        provenance={
            "cutoff": CUTOFF.date().isoformat(),
            "pit_lags_xnys_sessions": dict(PIT_LAGS),
            "treasury": m_tr,
            "fred": m_fr,
            "cboe_index": m_cb,
            "vx_futures": m_vx,
            "excluded_revised_fred": list(EXCLUDED_REVISED_FRED),
        },
    )


def align_pit_frame(
    raw_df: pd.DataFrame, dates: pd.DatetimeIndex, pit_lag: int, ffill_limit: int = 3,
) -> pd.DataFrame:
    """Strictly causal PIT alignment onto XNYS session dates with explicit publication lag.

    For each XNYS session date `dates[d]`:
      1. Only raw observations with timestamp <= dates[d] are visible (via reindex/asof on dates).
      2. Short bond-market holidays (<= ffill_limit sessions) are forward-filled causally.
      3. Shifted forward by `pit_lag` XNYS sessions so row `d` uses raw observations dated
         at most `dates[d - pit_lag]`.
    """
    if pit_lag < 1:
        raise ValueError(f"pit_lag must be >= 1, got {pit_lag}")
    _assert_cutoff(dates, "target_dates")
    _assert_cutoff(raw_df.index, "raw_external")
    # Restrict raw rows strictly to <= dates[-1]
    sub = raw_df.loc[raw_df.index <= dates[-1]].sort_index()
    # Map each raw date onto the XNYS calendar:
    # For non-XNYS dates (e.g. Sunday DFF), merge_asof backward onto dates ensures exact causality!
    left = pd.DataFrame({"date": dates})
    right = sub.reset_index().rename(columns={sub.index.name or "index": "date"})
    merged = pd.merge_asof(
        left, right, on="date", direction="backward", tolerance=pd.Timedelta(days=ffill_limit + 3),
    ).set_index("date")
    # Also do per-column causal ffill up to ffill_limit sessions for sparse individual columns
    aligned = merged.ffill(limit=ffill_limit)
    return aligned.shift(pit_lag)


def build_pit_features(raw: M1ExternalRaw, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """Build single PIT-aligned DataFrame on XNYS dates with all non-revised macro/VIX columns."""
    tr = align_pit_frame(raw.treasury, dates, pit_lag=PIT_LAGS["treasury"], ffill_limit=3)
    h15 = align_pit_frame(raw.fred_h15, dates, pit_lag=PIT_LAGS["fred_h15"], ffill_limit=3)
    fcb = align_pit_frame(raw.fred_cboe, dates, pit_lag=PIT_LAGS["fred_cboe"], ffill_limit=3)
    cb = align_pit_frame(raw.cboe_index, dates, pit_lag=PIT_LAGS["cboe_index"], ffill_limit=3)
    vx = align_pit_frame(raw.vx_futures, dates, pit_lag=PIT_LAGS["vx_futures"], ffill_limit=2)

    out = pd.DataFrame(index=dates)
    # Treasury par yields (PIT lag 1)
    for c in TREASURY_COLS:
        out[f"ty_{c}"] = tr[c]
    out["yc_10_3m"] = tr["10_yr"] - tr["3_mo"]
    out["yc_10_2y"] = tr["10_yr"] - tr["2_yr"]
    out["yc_fly_2_5_10"] = 2.0 * tr["5_yr"] - (tr["2_yr"] + tr["10_yr"])
    # Policy gap: use 2Y Treasury lagged by 2 sessions too so y2 and DFF share exact PIT lag 2
    ty_lag2 = align_pit_frame(raw.treasury[["2_yr", "10_yr"]], dates, pit_lag=2, ffill_limit=3)
    out["fed_gap_2y_dff"] = ty_lag2["2_yr"] - h15["DFF"]
    out["dff"] = h15["DFF"]
    # Credit spreads (FRED H.15, PIT lag 2)
    out["baa10y"] = h15["BAA10Y"]
    out["aaa10y"] = h15["AAA10Y"]
    out["baa_aaa"] = h15["BAA10Y"] - h15["AAA10Y"]
    # Real yields & breakeven inflation (FRED H.15, PIT lag 2)
    out["dfii5"] = h15["DFII5"]
    out["dfii10"] = h15["DFII10"]
    out["t5yie"] = h15["T5YIE"]
    out["t10yie"] = h15["T10YIE"]
    out["be_slope"] = h15["T10YIE"] - h15["T5YIE"]
    # Cboe spot indices & cross-equity vol (PIT lag 1)
    out["vix"] = cb["VIX"]
    out["vix1y"] = cb["VIX1Y"]
    out["vix6m"] = cb["VIX6M"]
    out["skew"] = cb["SKEW"]
    out["vix_1y_ratio"] = cb["VIX"] / cb["VIX1Y"]
    out["vix_6m_ratio"] = cb["VIX"] / cb["VIX6M"]
    out["vix_cls"] = fcb["VIXCLS"]
    out["vxn_cls"] = fcb["VXNCLS"]
    out["rvx_cls"] = fcb["RVXCLS"]
    out["rvx_vix_ratio"] = fcb["RVXCLS"] / fcb["VIXCLS"]
    out["vxn_vix_ratio"] = fcb["VXNCLS"] / fcb["VIXCLS"]
    # Cboe VX futures (PIT lag 1, official settle > 0 from 2013-05-20)
    out["vx1"] = vx["vx1"]
    out["vx2"] = vx["vx2"]
    out["vx_ratio"] = vx["vx1"] / vx["vx2"]
    out["vix_vx1_basis"] = cb["VIX"] / vx["vx1"]
    out["vx_oi_sum"] = vx["vx1_oi"] + vx["vx2_oi"]
    out["vx_oi_front_share"] = vx["vx1_oi"] / (vx["vx1_oi"] + vx["vx2_oi"]).replace(0.0, np.nan)
    return out
