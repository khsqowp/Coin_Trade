"""Lane H7 cross-market calendar alignment, holdout guards, and dual-TRAIN loaders.

Enforces strict dual-TRAIN boundaries:
  - US TRAIN cutoff:   <= 2018-10-26 (approved us_design_etf.parquet via frozen lane_t_us_etf)
  - Coin TRAIN cutoff: <= 2023-11-06 (CoinMetrics BTC <= 2018-10-26; Binance Spot BTC/ETH <= 2018-10-26)

Any attempt to align US signals onto crypto dates beyond 2018-10-26 (such as Binance UM
2020-11-01..2023-11-06 or frozen NEWI-37) raises HoldoutBoundaryError fail-closed unless
explicitly flagged as synthetic unit-test data.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from hashlib import file_digest
import os
from pathlib import Path
import sys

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
import hx_us  # shared US harness (imports frozen lane_t_us_etf, never edited)
import hx_coin  # shared crypto harness (imports frozen lane_s/lane_p, never edited)


US_TRAIN_CUTOFF = pd.Timestamp("2018-10-26")
COIN_TRAIN_CUTOFF = pd.Timestamp("2023-11-06")
SPOT_OVERLAP_START = pd.Timestamp("2017-08-18T00:00:00Z")
SPOT_OVERLAP_LAST_OPEN = pd.Timestamp("2018-10-26T00:00:00Z")
DAY_MS = 86_400_000
MINUTE_MS = 60_000


class HoldoutBoundaryError(ValueError):
    """Raised fail-closed when cross-market alignment would cross a TRAIN holdout boundary."""


@dataclass(frozen=True)
class AlignedCrossSignal:
    """Result of causal cross-market alignment onto target calendar dates."""
    frame: pd.DataFrame
    source_dates: pd.DatetimeIndex
    staleness_days: np.ndarray
    valid_mask: np.ndarray


def trading_data_root() -> Path:
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def _to_naive_days(dates: pd.DatetimeIndex) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(dates)
    if idx.tz is not None:
        idx = idx.tz_convert("UTC").tz_localize(None)
    return idx.normalize().as_unit("ns")


def _validate_sorted_unique(idx: pd.DatetimeIndex, label: str) -> None:
    if len(idx) == 0:
        raise ValueError(f"empty {label} index")
    if not idx.is_monotonic_increasing or not idx.is_unique:
        raise ValueError(f"{label} index must be strictly increasing and unique")


def align_us_to_crypto(
    us_df: pd.DataFrame,
    crypto_dates: pd.DatetimeIndex,
    lag_days: int = 1,
    allow_synthetic: bool = False,
) -> AlignedCrossSignal:
    """Strictly causal US XNYS -> Crypto 24/7 UTC alignment with >= 1 calendar day lag.

    For each crypto UTC day D (decision at D 23:59 UTC, filled at D+1 00:00 UTC open),
    selects the latest US session date S <= D - lag_days (forward-filled across US weekends
    and NYSE holidays). With lag_days >= 1, US close (16:00 ET = 20:00/21:00 UTC) occurred
    at least ~27 hours prior to the crypto decision boundary.
    """
    if lag_days < 1:
        raise ValueError("lag_days must be >= 1 for US -> Crypto causality")
    us_days = _to_naive_days(us_df.index)
    cr_days = _to_naive_days(crypto_dates)
    _validate_sorted_unique(us_days, "us_df")
    _validate_sorted_unique(cr_days, "crypto_dates")

    if not allow_synthetic:
        if us_days.max() > US_TRAIN_CUTOFF:
            raise HoldoutBoundaryError(
                f"US data exceeds US TRAIN cutoff {US_TRAIN_CUTOFF.date()}: max={us_days.max().date()}"
            )
        if cr_days.max() > US_TRAIN_CUTOFF:
            raise HoldoutBoundaryError(
                f"Crypto target dates ({cr_days.min().date()}..{cr_days.max().date()}) exceed "
                f"US TRAIN cutoff {US_TRAIN_CUTOFF.date()}; aligning US signals here would require "
                f"US holdout data (> {US_TRAIN_CUTOFF.date()})"
            )

    us_ns = us_days.asi8
    cutoff_ns = (cr_days - pd.Timedelta(days=lag_days)).asi8
    pos = np.searchsorted(us_ns, cutoff_ns, side="right") - 1
    valid = pos >= 0

    arr = us_df.to_numpy(dtype=float)
    out = np.full((len(cr_days), arr.shape[1]), np.nan, dtype=float)
    out[valid] = arr[pos[valid]]

    src_dates = pd.DatetimeIndex([us_days[p] if p >= 0 else pd.NaT for p in pos])
    stale = np.full(len(cr_days), -1, dtype=int)
    if valid.any():
        stale[valid] = ((cr_days[valid] - src_dates[valid]).days).to_numpy(dtype=int)

    aligned_df = pd.DataFrame(out, index=crypto_dates, columns=us_df.columns)
    return AlignedCrossSignal(
        frame=aligned_df,
        source_dates=src_dates,
        staleness_days=stale,
        valid_mask=valid,
    )


def align_btc_to_us(
    btc_df: pd.DataFrame,
    us_dates: pd.DatetimeIndex,
    lag_days: int = 1,
    allow_synthetic: bool = False,
) -> AlignedCrossSignal:
    """Strictly causal Crypto UTC -> US XNYS alignment with >= 1 calendar day lag.

    BTC UTC day B closes at (B+1) 00:00 UTC. US session T closes at T 16:00 ET (20:00/21:00 UTC),
    which is 3-4 hours BEFORE BTC UTC day T closes! Therefore US session T must NEVER see
    BTC UTC day T; lag_days >= 1 enforces B <= T - lag_days (closed at T 00:00 UTC, >= 20h
    before US close T 16:00 ET). Monday US sessions naturally capture Saturday/Sunday BTC moves.
    """
    if lag_days < 1:
        raise ValueError("lag_days must be >= 1 for BTC UTC -> US XNYS causality")
    btc_days = _to_naive_days(btc_df.index)
    us_days = _to_naive_days(us_dates)
    _validate_sorted_unique(btc_days, "btc_df")
    _validate_sorted_unique(us_days, "us_dates")

    if not allow_synthetic:
        if us_days.max() > US_TRAIN_CUTOFF:
            raise HoldoutBoundaryError(
                f"US target dates exceed US TRAIN cutoff {US_TRAIN_CUTOFF.date()}: max={us_days.max().date()}"
            )
        if btc_days.max() > COIN_TRAIN_CUTOFF:
            raise HoldoutBoundaryError(
                f"BTC dates exceed Coin TRAIN cutoff {COIN_TRAIN_CUTOFF.date()}: max={btc_days.max().date()}"
            )

    btc_ns = btc_days.asi8
    cutoff_ns = (us_days - pd.Timedelta(days=lag_days)).asi8
    pos = np.searchsorted(btc_ns, cutoff_ns, side="right") - 1
    valid = pos >= 0

    arr = btc_df.to_numpy(dtype=float)
    out = np.full((len(us_days), arr.shape[1]), np.nan, dtype=float)
    out[valid] = arr[pos[valid]]

    src_dates = pd.DatetimeIndex([btc_days[p] if p >= 0 else pd.NaT for p in pos])
    stale = np.full(len(us_days), -1, dtype=int)
    if valid.any():
        stale[valid] = ((us_days[valid] - src_dates[valid]).days).to_numpy(dtype=int)

    aligned_df = pd.DataFrame(out, index=us_dates, columns=btc_df.columns)
    return AlignedCrossSignal(
        frame=aligned_df,
        source_dates=src_dates,
        staleness_days=stale,
        valid_mask=valid,
    )


def load_us_train_panel():
    """Load approved 11-ETF US TRAIN panel (2004-11-18..2018-10-26) via frozen lane_t."""
    raw_o, raw_c, adj_o, adj_c, qa = hx_us.load_panel()
    if adj_c.index.max() > US_TRAIN_CUTOFF:
        raise HoldoutBoundaryError(f"US panel exceeds cutoff: {adj_c.index.max()}")
    return raw_o, raw_c, adj_o, adj_c, qa


def load_btc_coinmetrics_train(cutoff: pd.Timestamp = US_TRAIN_CUTOFF) -> tuple[pd.DataFrame, dict]:
    """Load CoinMetrics community BTC daily USD price strictly <= cutoff (<= 2018-10-26).

    Verifies SHA-256 against external/crypto/misc/MISC_MANIFEST.csv and never reads past cutoff.
    """
    if cutoff > COIN_TRAIN_CUTOFF:
        raise HoldoutBoundaryError(f"cutoff {cutoff} exceeds Coin TRAIN cutoff")
    td = trading_data_root()
    misc_dir = require_within_trading_data(td / "external/crypto/misc")
    manifest = require_within_trading_data(misc_dir / "MISC_MANIFEST.csv")
    csv_path = require_within_trading_data(misc_dir / "coinmetrics_community_btc.csv")

    expected_sha = None
    expected_bytes = None
    with manifest.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["name"] == "coinmetrics_community_btc.csv":
                expected_sha = row["sha256"]
                expected_bytes = int(row["bytes"])
                break
    if expected_sha is None:
        raise ValueError("coinmetrics_community_btc.csv missing from MISC_MANIFEST.csv")
    with csv_path.open("rb") as fh:
        actual_sha = file_digest(fh, "sha256").hexdigest()
    actual_bytes = csv_path.stat().st_size
    if actual_sha != expected_sha or actual_bytes != expected_bytes:
        raise ValueError("coinmetrics_community_btc.csv checksum/size mismatch")

    cutoff_str = cutoff.strftime("%Y-%m-%d")
    rows = []
    with csv_path.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            t = row["time"]
            if t > cutoff_str:
                break
            px_s = row.get("PriceUSD", "")
            if not px_s:
                continue
            px = float(px_s)
            if not np.isfinite(px) or px <= 0.0:
                raise ValueError(f"invalid BTC PriceUSD on {t}: {px_s}")
            rows.append((t, px))

    df = pd.DataFrame(rows, columns=["date", "close"])
    df["date"] = pd.to_datetime(df["date"], utc=True)
    df = df.set_index("date").sort_index()
    diffs = df.index.to_series().diff().dropna()
    if not (diffs == pd.Timedelta(days=1)).all():
        raise ValueError("non-consecutive UTC days in CoinMetrics BTC series")
    qa = {
        "source": "external/crypto/misc/coinmetrics_community_btc.csv",
        "sha256": actual_sha,
        "bytes": actual_bytes,
        "rows": len(df),
        "start_utc": df.index[0].strftime("%Y-%m-%d"),
        "end_utc": df.index[-1].strftime("%Y-%m-%d"),
        "license": "CC BY-NC 4.0 (community)",
    }
    return df, qa


def load_binance_spot_btc_eth_overlap() -> tuple[hx_coin.CryptoPanel, dict]:
    """Load Binance Spot 1m BTCUSDT & ETHUSDT strictly within dual-TRAIN overlap <= 2018-10-26.

    Window: complete UTC days 2017-08-18..2018-10-25 (434 days) + LAST_OPEN 2018-10-26T00:00:00Z.
    Built as an hx_coin.CryptoPanel so hx_coin.simulate_weights executes identically.
    """
    td = trading_data_root()
    symbols = ("BTCUSDT", "ETHUSDT")
    start_ms = int(SPOT_OVERLAP_START.value // 10**6)
    last_open_ms = int(SPOT_OVERLAP_LAST_OPEN.value // 10**6)
    stop_ms = last_open_ms + MINUTE_MS
    months = pd.period_range("2017-08", "2018-10", freq="M")

    expected_days = np.arange(start_ms, last_open_ms, DAY_MS, dtype=np.int64)
    full_idx = np.append(expected_days, last_open_ms)
    n_bars = len(full_idx)
    n_complete = len(expected_days)

    opens = np.empty((n_bars, 2), dtype=float)
    highs = np.empty((n_complete, 2), dtype=float)
    lows = np.empty((n_complete, 2), dtype=float)
    closes = np.empty((n_bars, 2), dtype=float)
    volume = np.empty((n_complete, 2), dtype=float)
    qvol = np.empty((n_complete, 2), dtype=float)
    qa_syms = {}

    for s_i, sym in enumerate(symbols):
        sym_dir = require_within_trading_data(td / "external/crypto/binance/spot_klines_1m" / sym)
        parts = []
        file_count = 0
        for m in months:
            path = require_within_trading_data(sym_dir / f"{m}.parquet")
            tbl = pq.read_table(
                path,
                columns=["open_time", "open", "high", "low", "close", "volume", "quote_volume"],
                filters=[("open_time", ">=", start_ms), ("open_time", "<", stop_ms)],
            ).to_pandas()
            parts.append(tbl)
            file_count += 1
        df = pd.concat(parts, ignore_index=True).sort_values("open_time")
        times = df["open_time"].to_numpy(dtype=np.int64)
        if (times < start_ms).any() or (times >= stop_ms).any() or (np.diff(times) <= 0).any():
            raise ValueError(f"invalid timestamps in {sym} spot overlap")

        ohlc = df[["open", "high", "low", "close"]].to_numpy(dtype=float)
        if not np.isfinite(ohlc).all() or (ohlc[:, 2] <= 0).any():
            raise ValueError(f"invalid OHLC in {sym} spot overlap")

        full = df.loc[df["open_time"] < last_open_ms]
        daily = full.groupby(full["open_time"] // DAY_MS * DAY_MS).agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
            qvol=("quote_volume", "sum"),
            count=("open", "size"),
        )
        if not np.array_equal(daily.index.to_numpy(dtype=np.int64), expected_days):
            raise ValueError(f"missing UTC days in {sym} spot overlap")

        last_row = df.loc[df["open_time"] == last_open_ms]
        if len(last_row) != 1:
            raise ValueError(f"missing LAST_OPEN bar for {sym}")
        last_open_px = float(last_row["open"].iloc[0])

        opens[:n_complete, s_i] = daily["open"].to_numpy(dtype=float)
        opens[n_complete, s_i] = last_open_px
        highs[:, s_i] = daily["high"].to_numpy(dtype=float)
        lows[:, s_i] = daily["low"].to_numpy(dtype=float)
        closes[:n_complete, s_i] = daily["close"].to_numpy(dtype=float)
        closes[n_complete, s_i] = last_open_px
        volume[:, s_i] = daily["volume"].to_numpy(dtype=float)
        qv = daily["qvol"].to_numpy(dtype=float)
        qvol[:, s_i] = np.where(qv > 0, qv, np.nan)
        qa_syms[sym] = {
            "files": file_count,
            "rows_1m": int(len(df)),
            "complete_days": int(n_complete),
            "min_1m_bars_per_day": int(daily["count"].min()),
            "days_lt_60_bars": int((daily["count"] < 60).sum()),
        }

    dates = pd.to_datetime(full_idx, unit="ms", utc=True)
    # 2018 partial BTC return from 2018-01-01 to 2018-10-26 open (consistent with lane_s)
    btc_2018_mask = dates.year == 2018
    btc_2018_nav = closes[btc_2018_mask, 0]
    btc_2017_end = float(closes[dates.year == 2017, 0][-1])
    btc_2018 = float(btc_2018_nav[-1] / btc_2017_end - 1.0)

    panel = hx_coin.CryptoPanel(
        universe="spot_overlap_btc_eth",
        symbols=symbols,
        index_ms=full_idx,
        dates=dates,
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        volume=volume,
        qvol_eff=qvol,
        settlements=np.zeros((n_bars, 3, 2), dtype=float),
        funding=np.zeros((n_complete, 2), dtype=float),
        btc_2022=float("nan"),
        btc_2018=btc_2018,
    )
    qa = {
        "window_utc": [dates[0].strftime("%Y-%m-%d"), dates[-1].strftime("%Y-%m-%d")],
        "complete_days": int(n_complete),
        "btc_2018_partial_return": btc_2018,
        "symbols": qa_syms,
    }
    return panel, qa


def _nav_stats(nav: pd.Series, ann: float) -> dict:
    r = nav.pct_change().dropna()
    peaks = nav.cummax()
    mdd = float((1.0 - nav / peaks).max())
    net = float(nav.iloc[-1] / nav.iloc[0] - 1.0)
    sd = float(r.std(ddof=1)) if len(r) > 1 else 0.0
    sh = float(r.mean() / sd * np.sqrt(ann)) if sd > 0 and np.isfinite(sd) else 0.0
    return {"net_return": net, "mdd": mdd, "sharpe": sh}


def combine_navs(
    nav_a: pd.Series,
    nav_b: pd.Series,
    ann: float = 252.0,
    min_overlap: int = 30,
) -> dict:
    """Compute correlation and 50/50 + inverse-vol combined portfolio metrics on exact overlap.

    Returns fail-closed status='NO_OVERLAP' with None metrics when overlapping days < min_overlap.
    """
    a = pd.Series(nav_a.to_numpy(dtype=float), index=_to_naive_days(nav_a.index))
    b = pd.Series(nav_b.to_numpy(dtype=float), index=_to_naive_days(nav_b.index))
    joined = pd.concat([a.rename("a"), b.rename("b")], axis=1, join="inner").dropna()
    if len(joined) < min_overlap:
        return {
            "status": "NO_OVERLAP",
            "overlap_days": int(len(joined)),
            "corr": None,
            "a": None,
            "b": None,
            "combo_50_50": None,
            "combo_invvol": None,
            "mdd_delta_50_50_vs_b": None,
        }

    ra = joined["a"].pct_change().dropna()
    rb = joined["b"].pct_change().dropna()
    both = pd.concat([ra.rename("a"), rb.rename("b")], axis=1).dropna()
    if len(both) < min_overlap - 1 or both["a"].std(ddof=1) == 0 or both["b"].std(ddof=1) == 0:
        corr = None
    else:
        c = float(both["a"].corr(both["b"]))
        corr = c if np.isfinite(c) else None

    nav_a_ov = joined["a"] / joined["a"].iloc[0]
    nav_b_ov = joined["b"] / joined["b"].iloc[0]

    r_50 = 0.5 * both["a"] + 0.5 * both["b"]
    nav_50 = pd.Series(np.concatenate([[1.0], np.cumprod(1.0 + r_50.to_numpy())]), index=joined.index)

    sa = float(both["a"].std(ddof=1))
    sb = float(both["b"].std(ddof=1))
    if sa > 0 and sb > 0:
        wa = (1.0 / sa) / (1.0 / sa + 1.0 / sb)
    else:
        wa = 0.5
    r_iv = wa * both["a"] + (1.0 - wa) * both["b"]
    nav_iv = pd.Series(np.concatenate([[1.0], np.cumprod(1.0 + r_iv.to_numpy())]), index=joined.index)

    st_a = _nav_stats(nav_a_ov, ann)
    st_b = _nav_stats(nav_b_ov, ann)
    st_50 = _nav_stats(nav_50, ann)
    st_iv = _nav_stats(nav_iv, ann)
    return {
        "status": "OK",
        "overlap_days": int(len(joined)),
        "overlap_range": [joined.index[0].strftime("%Y-%m-%d"), joined.index[-1].strftime("%Y-%m-%d")],
        "corr": corr,
        "a": st_a,
        "b": st_b,
        "combo_50_50": st_50,
        "combo_invvol": {**st_iv, "weight_a": float(wa), "weight_b": float(1.0 - wa)},
        "mdd_delta_50_50_vs_b": float(st_50["mdd"] - st_b["mdd"]),
    }
