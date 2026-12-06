"""Formal Coin Roster Runner (Lane H9 — PREREG_COIN_ROSTER_20261206.md).

Fixed 4-sleeve crypto portfolio combined with strictly causal Inverse-Volatility (IV):
  1. I37-05        : NEWI-37 BTC-beta-neutral daily breakout (25, 10) [UM 15]
  2. I06-05-A9ATR  : NEWI-06 midpoint (1.25, 0.85) + A9 ATR20x3 trailing stop [UM 15]
  3. C12-08        : CR-DISP-SHARPE-LS dispersion-gated dollar-neutral Sharpe L/S (30, 0.4) [UM 15]
  4. C28-06        : CR-SPOT-SHARPE-DUALMOM vol-targeted Sharpe dual momentum (21, 0.22) [Spot 8]
  Combo            : Causal 60d trailing inverse-volatility, 21d rebalance, vol_floor=0.005 (IV only)

Security & protocol guarantees (fail-closed):
  - All paths enforced within TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data.
  - Verifies SHA-256 of all 7 frozen imported modules before any evaluation.
  - Verifies MANIFEST.csv SHA-256 and per-file size/SHA-256 before reading market data.
  - TRAIN mode refuses any timestamp > 2023-11-06T00:00:00Z (LAST_OPEN).
  - HOLDOUT mode refuses execution unless trading_data/approvals/COIN_HOLDOUT_OK exists as a
    non-empty regular file (no symlink), checked BEFORE any holdout path is touched, and
    enforces the 2026-06-01 data seal.
  - Zero new grid search; frozen runners/harness are imported read-only and never modified.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import sys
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
import i_crypto_lane_s as lane_s  # frozen runner (import only)
import i_crypto_lane_p_r2 as lane_p  # frozen runner (import only)
import a9_crypto_drawdown as lane_a9  # frozen runner (import only)
import hx_coin as H  # exploratory harness (import only)
import plugins_coin as P1  # exploratory plugins (import only)
import plugins_coin_r3 as P3  # exploratory plugins (import only)
import h5_coin_core as C  # H5 core helpers (import only)

# ---------------------------------------------------------------------------
# Frozen protocol constants
# ---------------------------------------------------------------------------
EXPECTED_TRADING_DATA_DIR = Path("/home/noroot/CODE/Coin_Trade/trading_data")
HOLDOUT_TOKEN_REL = Path("approvals/COIN_HOLDOUT_OK")
TRAIN_RAW_REL = Path("aws_sprint/s/raw")
TRAIN_MANIFEST_SHA256 = "8094b7b3061f51c919a7c171078b3f163258cdc0748a8f098c95a8c2852b8a8f"

TRAIN_CUTOFF_MS = lane_s.TRAIN_CUTOFF          # 2023-11-06T16:00:00Z
TRAIN_LAST_OPEN_MS = lane_s.LAST_OPEN          # 2023-11-06T00:00:00Z
HOLDOUT_BOUNDARY_DATE = "2023-11-06"           # First holdout signal day; first fill 2023-11-07 00:00Z
HOLDOUT_SEAL_MS = 1780272000000                # 2026-06-01T00:00:00Z (hard data seal)

FROZEN_DEPENDENCY_SHA256: dict[Path, str] = {
    AWS_SPRINT / "i_crypto_lane_s.py": "2280d0307cd5f0f5d5cf7147c832be375d7b0a68fc6eea33cd246baa592f685a",
    AWS_SPRINT / "i_crypto_lane_p_r2.py": "0ca85ec6dd0c426c6c7e39676b6c08969b91d3420e0789eb2cc19fe92e286696",
    AWS_SPRINT / "a9_crypto_drawdown.py": "1b378ed5560cbe0601b34e89a8341cc52487be81c285fe8c49ccb973726abd31",
    HERE / "hx_coin.py": "efe6b547823cb9768e25f1fb5226e401bed71d5a205a4b40bffe9803eeaed78f",
    HERE / "plugins_coin.py": "ae7d87bf970d5f494b275ded7f1f707184cc9ac90f0c0748652303d67ab2bca4",
    HERE / "plugins_coin_r3.py": "d9e8109adcf6878acbeef152ed917605174b49e4539a3369e18b7d280f103627",
    HERE / "h5_coin_core.py": "1c756fea16a62839d7cd7de58396b0237ed879a267db7e44b690e97d0e308399",
}

SLEEVE_ORDER = ("I37-05", "I06-05-A9ATR", "C12-08", "C28-06")
ROSTER_SPEC: dict[str, Any] = {
    "I37-05": {"family": "NEWI-37", "universe": "um", "breakout_days": 25, "exit_days": 10},
    "I06-05-A9ATR": {
        "family": "NEWI-06+A9-ATR", "universe": "um",
        "vol_accel_min": 1.25, "ami_ratio_max": 0.85, "atr_window": 20, "atr_mult": 3.0,
    },
    "C12-08": {
        "family": "CR-DISP-SHARPE-LS", "universe": "um",
        "lookback": 30, "disp_pct": 0.4, "warmup": 105, "step": 5, "long_only": False,
    },
    "C28-06": {
        "family": "CR-SPOT-SHARPE-DUALMOM", "universe": "spot",
        "lookback": 21, "target_vol": 0.22, "warmup": 50, "step": 5, "long_only": True,
    },
    "combo": {"mode": "iv", "vol_win": 60, "rebal_step": 21, "vol_floor": 0.005},
}
MANIFEST_FIELDS = ("key", "size_bytes", "sha256")
_EPOCH_UTC = pd.Timestamp("1970-01-01", tz="UTC")


# ---------------------------------------------------------------------------
# Fail-closed exceptions
# ---------------------------------------------------------------------------
class RosterSecurityError(RuntimeError):
    """Base error for path, integrity, or holdout-boundary violations."""


class HoldoutApprovalError(RosterSecurityError):
    """Raised when holdout execution is attempted without a valid approval token."""


class ManifestIntegrityError(RosterSecurityError):
    """Raised when MANIFEST.csv or any staged data file fails size/SHA-256 verification."""


class FrozenCodeMismatchError(RosterSecurityError):
    """Raised when any frozen imported runner/harness file SHA-256 does not match."""


# ---------------------------------------------------------------------------
# Path, code, token, and manifest guards
# ---------------------------------------------------------------------------
def trading_data_root() -> Path:
    raw_env = os.environ.get("TRADING_DATA_DIR")
    if raw_env != str(EXPECTED_TRADING_DATA_DIR):
        raise RosterSecurityError(f"TRADING_DATA_DIR must equal {EXPECTED_TRADING_DATA_DIR}, got {raw_env!r}")
    return require_trading_data_dir(raw_env)


def check_frozen_dependencies() -> dict[str, str]:
    verified: dict[str, str] = {}
    for path, expected in FROZEN_DEPENDENCY_SHA256.items():
        if not path.is_file():
            raise FrozenCodeMismatchError(f"missing frozen dependency: {path}")
        actual = lane_s.digest(path)
        if actual != expected:
            raise FrozenCodeMismatchError(f"frozen SHA-256 mismatch for {path.name}: {actual} != {expected}")
        verified[path.name] = actual
    return verified


def require_holdout_approval(td_root: Path | None = None) -> dict[str, Any]:
    """Fail-closed check for trading_data/approvals/COIN_HOLDOUT_OK BEFORE touching any holdout data."""
    root = td_root if td_root is not None else trading_data_root()
    try:
        token_path = require_within_trading_data(root / HOLDOUT_TOKEN_REL)
    except (RuntimeError, ValueError) as exc:
        raise HoldoutApprovalError(f"holdout blocked: invalid approval token path ({exc})") from exc
    try:
        st = token_path.lstat()
    except FileNotFoundError as exc:
        raise HoldoutApprovalError(
            f"holdout blocked: approval token missing at {token_path}"
        ) from exc
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise HoldoutApprovalError(
            f"holdout blocked: approval token must be a regular non-symlink file: {token_path}"
        )
    if st.st_size <= 0 or st.st_size > 65536:
        raise HoldoutApprovalError(
            f"holdout blocked: approval token must be non-empty (<=64KB): size={st.st_size}"
        )
    raw = token_path.read_bytes()
    if not raw.strip():
        raise HoldoutApprovalError("holdout blocked: approval token contains only whitespace")
    return {
        "token_path": str(token_path),
        "size_bytes": int(len(raw)),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def _check_regular_no_symlink(path: Path) -> os.stat_result:
    try:
        st = path.lstat()
    except FileNotFoundError as exc:
        raise ManifestIntegrityError(f"missing required file: {path}") from exc
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise ManifestIntegrityError(f"file must be regular non-symlink: {path}")
    return st


def verify_manifest_and_files(
    raw_root: Path,
    specs: list[tuple[str, str, pd.Period, str, Path]],
    expected_manifest_sha: str | None = None,
    verify_file_hashes: bool = True,
    exact_key_set: bool = False,
) -> dict[str, Any]:
    """Verify MANIFEST.csv integrity and every required file's size and SHA-256."""
    safe_raw = require_within_trading_data(raw_root)
    manifest_path = require_within_trading_data(safe_raw / "MANIFEST.csv")
    _check_regular_no_symlink(manifest_path)

    manifest_sha = lane_s.digest(manifest_path)
    if expected_manifest_sha is not None and manifest_sha != expected_manifest_sha:
        raise ManifestIntegrityError(
            f"MANIFEST.csv SHA-256 mismatch: got {manifest_sha}, expected {expected_manifest_sha}"
        )

    expected_map = {f"raw/{key}": require_within_trading_data(path) for _, _, _, key, path in specs}
    seen_all: set[str] = set()
    verified: dict[str, dict[str, Any]] = {}
    total_bytes = 0

    with manifest_path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(MANIFEST_FIELDS):
            raise ManifestIntegrityError(f"invalid MANIFEST.csv header: {reader.fieldnames}")
        for row in reader:
            key = row["key"]
            if key in seen_all:
                raise ManifestIntegrityError(f"duplicate manifest key: {key}")
            seen_all.add(key)
            if key not in expected_map:
                continue
            target = expected_map[key]
            st = _check_regular_no_symlink(target)
            exp_size = int(row["size_bytes"])
            exp_sha = row["sha256"]
            if st.st_size != exp_size:
                raise ManifestIntegrityError(f"size mismatch for {key}: {st.st_size} != {exp_size}")
            if verify_file_hashes:
                got_sha = lane_s.digest(target)
                if got_sha != exp_sha:
                    raise ManifestIntegrityError(f"SHA-256 mismatch for {key}: {got_sha} != {exp_sha}")
            verified[key] = {"bytes": exp_size, "sha256": exp_sha}
            total_bytes += exp_size

    missing = sorted(set(expected_map) - set(verified))
    if missing:
        raise ManifestIntegrityError(f"missing manifest entries ({len(missing)}): {missing[:5]}")
    if exact_key_set and seen_all != set(expected_map):
        extra = sorted(seen_all - set(expected_map))
        raise ManifestIntegrityError(f"unexpected extra manifest entries ({len(extra)}): {extra[:5]}")

    return {
        "manifest_path": str(manifest_path),
        "manifest_sha256": manifest_sha,
        "verified_files": int(len(verified)),
        "verify_file_hashes": bool(verify_file_hashes),
        "total_bytes": int(total_bytes),
    }


# ---------------------------------------------------------------------------
# Panel loading: TRAIN (frozen lane_s / hx_coin) & HOLDOUT (token-gated)
# ---------------------------------------------------------------------------
def load_train_panels(
    raw_root: Path | None = None,
    use_cache: bool = True,
    verify_file_hashes: bool = True,
) -> tuple[dict[str, H.CryptoPanel], dict[str, Any], dict[str, Any]]:
    td = trading_data_root()
    default_raw = require_within_trading_data(td / TRAIN_RAW_REL)
    target_raw = require_within_trading_data(raw_root) if raw_root is not None else default_raw
    specs = list(lane_s.input_specs(target_raw))
    expected_sha = TRAIN_MANIFEST_SHA256 if target_raw == default_raw else None
    manifest_info = verify_manifest_and_files(
        target_raw, specs, expected_manifest_sha=expected_sha,
        verify_file_hashes=verify_file_hashes, exact_key_set=False,
    )
    panels, qa = H.load_panels(raw_root=target_raw, use_cache=use_cache)
    for key, pan in panels.items():
        if int(pan.index_ms[-1]) > TRAIN_LAST_OPEN_MS:
            raise RosterSecurityError(f"TRAIN panel {key} exceeds TRAIN_LAST_OPEN_MS: {pan.index_ms[-1]}")
    return panels, qa, manifest_info


def _date_to_utc_ms(date_str: str) -> int:
    ts = pd.Timestamp(date_str, tz="UTC")
    return int((ts - _EPOCH_UTC) // pd.Timedelta(1, "ms"))


def _holdout_specs(
    raw_root: Path,
    months: pd.PeriodIndex,
    spot_symbols: tuple[str, ...] = H.SPOT_SYMBOLS,
    um_symbols: tuple[str, ...] = H.UM_SYMBOLS,
) -> list[tuple[str, str, pd.Period, str, Path]]:
    specs: list[tuple[str, str, pd.Period, str, Path]] = []
    for sym in spot_symbols:
        for m in months:
            key = f"crypto/binance/{lane_s.SPOT_PRICE}/{sym}/{m}.parquet"
            specs.append((lane_s.SPOT_PRICE, sym, m, key, require_within_trading_data(raw_root / key)))
    for kind in (lane_s.UM_PRICE, lane_s.UM_FUNDING):
        for sym in um_symbols:
            for m in months:
                key = f"crypto/binance/{kind}/{sym}/{m}.parquet"
                specs.append((kind, sym, m, key, require_within_trading_data(raw_root / key)))
    return specs


def _read_spot_window(path: Path, month: pd.Period, start_ms: int, end_open_ms: int) -> tuple[pd.DataFrame, dict]:
    m_start, m_end = lane_s.month_range(month)
    lo = max(m_start, start_ms)
    stop = min(m_end, end_open_ms + lane_s.MINUTE)
    frame = pq.read_table(
        path, columns=lane_s.KLINE_COLS,
        filters=[("open_time", ">=", lo), ("open_time", "<", stop)],
        partitioning=None,
    ).to_pandas()
    times = frame.pop("open_time")
    if (not pd.api.types.is_integer_dtype(times.dtype) or times.isna().any()
            or (times < lo).any() or (times >= stop).any()):
        raise ValueError(f"invalid spot open_time in {path.name}")
    idx = times.to_numpy(dtype=np.int64)
    exp_mins = (stop - lo) // lane_s.MINUTE
    ratio = len(idx) / exp_mins if exp_mins > 0 else 0.0
    if (len(idx) < lane_s.SPOT_MIN_MONTH_RATIO * exp_mins
            or (idx % lane_s.MINUTE != 0).any() or (np.diff(idx) <= 0).any()):
        raise ValueError(f"spot QA failed: {path}")
    frame.index = idx
    lane_s._validate_ohlc(frame, path)
    z_vol, z_qvol = lane_s._validate_volumes(frame, path)
    return frame, {"rows": int(len(idx)), "zero_vol": z_vol, "zero_qvol": z_qvol, "ratio": float(ratio)}


def _read_um_window(path: Path, month: pd.Period, start_ms: int, end_open_ms: int) -> tuple[pd.DataFrame, dict]:
    m_start, m_end = lane_s.month_range(month)
    lo = max(m_start, start_ms)
    stop = min(m_end, end_open_ms + lane_s.MINUTE)
    frame = pq.read_table(
        path, columns=lane_s.KLINE_COLS,
        filters=[("open_time", ">=", lo), ("open_time", "<", stop)],
        partitioning=None,
    ).to_pandas()
    times = frame.pop("open_time")
    if (not pd.api.types.is_integer_dtype(times.dtype) or times.isna().any()
            or (times < lo).any() or (times >= stop).any()):
        raise ValueError(f"invalid UM open_time in {path.name}")
    idx = times.to_numpy(dtype=np.int64)
    if not np.array_equal(idx, np.arange(lo, stop, lane_s.MINUTE)):
        raise ValueError(f"missing or disordered UM minutes: {path}")
    frame.index = idx
    lane_s._validate_ohlc(frame, path)
    z_vol, z_qvol = lane_s._validate_volumes(frame, path)
    return frame, {"rows": int(len(idx)), "zero_vol": z_vol, "zero_qvol": z_qvol}


def _read_funding_window(path: Path, month: pd.Period, start_ms: int, end_open_ms: int) -> pd.DataFrame:
    m_start, m_end = lane_s.month_range(month)
    lo = max(m_start, start_ms)
    stop = min(m_end, end_open_ms + 1001)
    frame = pq.read_table(
        path, columns=["calc_time", "funding_interval_hours", "last_funding_rate"],
        filters=[("calc_time", ">=", lo), ("calc_time", "<", stop)],
        partitioning=None,
    ).to_pandas()
    times = frame.pop("calc_time")
    if (not pd.api.types.is_integer_dtype(times.dtype) or times.isna().any()
            or (times < lo).any() or (times >= stop).any()):
        raise ValueError(f"invalid calc_time in {path.name}")
    frame.index = times.to_numpy(dtype=np.int64)
    return frame


def _funding_cashflow_window(
    frame: pd.DataFrame, marks: pd.Series, start_ms: int, end_open_ms: int
) -> tuple[pd.Series, pd.Series]:
    raw_t = frame.index.to_numpy(dtype=np.int64)
    t = raw_t // lane_s.MINUTE * lane_s.MINUTE
    rates = frame["last_funding_rate"].to_numpy(dtype=float)
    expected = np.arange(start_ms + lane_s.FUNDING_STEP, end_open_ms + 1, lane_s.FUNDING_STEP)
    mask = t != start_ms
    if ((raw_t < t).any() or (raw_t - t > 1000).any()
            or (np.diff(t) <= 0).any() or not np.array_equal(t[mask], expected)
            or not (frame["funding_interval_hours"] == 8).all()
            or not np.isfinite(rates).all() or (np.abs(rates) >= 1).any()):
        raise ValueError("missing or invalid 8-hour funding settlement in holdout window")
    aligned = marks.reindex(expected).to_numpy(dtype=float)
    if not np.isfinite(aligned).all():
        raise ValueError("missing pre-settlement trade close in holdout window")
    return pd.Series(aligned * rates[mask], index=expected), pd.Series(rates[mask], index=expected)


def load_holdout_panels(
    raw_root: Path,
    warmup_start_date: str,
    holdout_end_date: str,
    expected_manifest_sha: str | None = None,
    td_root: Path | None = None,
    spot_symbols: tuple[str, ...] = H.SPOT_SYMBOLS,
    um_symbols: tuple[str, ...] = H.UM_SYMBOLS,
) -> tuple[dict[str, H.CryptoPanel], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Token-gated, manifest-verified loader for holdout period (> 2023-11-06, < 2026-06-01)."""
    # 1) HARD GATE: require approval token BEFORE touching any holdout path
    token_info = require_holdout_approval(td_root)

    # 2) Validate temporal bounds (must be > 2023-11-06 and strictly < 2026-06-01 seal)
    start_ms = _date_to_utc_ms(warmup_start_date)
    end_open_ms = _date_to_utc_ms(holdout_end_date)
    if end_open_ms <= TRAIN_LAST_OPEN_MS:
        raise RosterSecurityError(f"holdout_end_date must be > {HOLDOUT_BOUNDARY_DATE}: {holdout_end_date}")
    if end_open_ms >= HOLDOUT_SEAL_MS:
        raise RosterSecurityError(f"holdout_end_date violates 2026-06-01 data seal: {holdout_end_date}")
    if start_ms > TRAIN_LAST_OPEN_MS - 110 * lane_s.DAY:
        raise RosterSecurityError("warmup_start_date must provide >= 110 days before 2023-11-06")

    # 3) Verify MANIFEST.csv & every file SHA-256
    months = pd.period_range(warmup_start_date[:7], holdout_end_date[:7], freq="M")
    safe_raw = require_within_trading_data(raw_root)
    specs = _holdout_specs(safe_raw, months, spot_symbols=spot_symbols, um_symbols=um_symbols)
    manifest_info = verify_manifest_and_files(
        safe_raw, specs, expected_manifest_sha=expected_manifest_sha,
        verify_file_hashes=True, exact_key_set=True,
    )

    by_key = {(k, s, m): p for k, s, m, _, p in specs}
    exp_days = np.arange(start_ms, end_open_ms, lane_s.DAY)
    full_idx = np.append(exp_days, end_open_ms)
    dates = pd.to_datetime(full_idx, unit="ms", utc=True)

    # 4) Build Spot panel
    spot_qa = lane_s._init_spot_qa()
    spot_qa["by_symbol"] = {s: 0 for s in spot_symbols}
    sp_bars = {}
    for sym in spot_symbols:
        daily_parts, final_parts = [], []
        for m in months:
            frame, st = _read_spot_window(by_key[(lane_s.SPOT_PRICE, sym, m)], m, start_ms, end_open_ms)
            full = frame.loc[frame.index < end_open_ms]
            if len(full):
                daily_parts.append(full.groupby(full.index // lane_s.DAY * lane_s.DAY).agg(
                    open=("open", "first"), high=("high", "max"), low=("low", "min"),
                    close=("close", "last"), volume=("volume", "sum"),
                    quote_volume=("quote_volume", "sum"), count=("open", "size"),
                ))
            fin = frame.loc[frame.index == end_open_ms, "open"]
            if len(fin):
                final_parts.append(fin)
            spot_qa["total_files"] += 1
            spot_qa["total_rows_read"] += st["rows"]
            spot_qa["zero_volume_1m_rows"] += st["zero_vol"]
            spot_qa["zero_quote_volume_1m_rows"] += st["zero_qvol"]
            spot_qa["by_symbol"][sym] += st["zero_qvol"]
            spot_qa["min_month_coverage_ratio"] = min(spot_qa["min_month_coverage_ratio"], st["ratio"])
        daily = pd.concat(daily_parts).sort_index()
        final_s = pd.concat(final_parts) if final_parts else pd.Series(dtype=float)
        if (not np.array_equal(daily.index.to_numpy(dtype=np.int64), exp_days)
                or (daily["count"] < lane_s.SPOT_MIN_DAY_BARS).any()
                or end_open_ms not in final_s.index or len(final_s) != 1):
            raise ValueError(f"incomplete holdout spot daily grid: {sym}")
        vol = daily["volume"].to_numpy(dtype=float)
        qvol = daily["quote_volume"].to_numpy(dtype=float)
        out = daily[[*lane_s.OHLC, *lane_s.VOL_COLS]].copy()
        out["quote_volume_eff"] = np.where((vol > 0) & (qvol > 0), qvol, np.nan)
        out.loc[end_open_ms, "open"] = float(final_s.loc[end_open_ms])
        sp_bars[sym] = out

    sp_opens = np.column_stack([sp_bars[s]["open"].to_numpy(dtype=float) for s in spot_symbols])
    sp_highs = np.column_stack([sp_bars[s]["high"].to_numpy(dtype=float)[:-1] for s in spot_symbols])
    sp_lows = np.column_stack([sp_bars[s]["low"].to_numpy(dtype=float)[:-1] for s in spot_symbols])
    sp_closes = np.column_stack([sp_bars[s]["close"].to_numpy(dtype=float) for s in spot_symbols])
    sp_closes[-1] = sp_opens[-1]
    sp_vol = np.column_stack([sp_bars[s]["volume"].to_numpy(dtype=float)[:-1] for s in spot_symbols])
    sp_qvol = np.column_stack([sp_bars[s]["quote_volume_eff"].to_numpy(dtype=float)[:-1] for s in spot_symbols])
    spot_panel = H.CryptoPanel(
        universe="spot", symbols=spot_symbols, index_ms=full_idx, dates=dates,
        opens=sp_opens, highs=sp_highs, lows=sp_lows, closes=sp_closes,
        volume=sp_vol, qvol_eff=sp_qvol,
        settlements=np.zeros((len(full_idx), 3, len(spot_symbols)), dtype=float),
        funding=np.zeros((len(full_idx) - 1, len(spot_symbols)), dtype=float),
        btc_2022=0.0, btc_2018=None,
    )

    # 5) Build UM panel
    um_qa = lane_s._init_um_qa()
    um_qa["by_symbol"] = {s: 0 for s in um_symbols}
    um_bars, cf_map, rate_map = {}, {}, {}
    for sym in um_symbols:
        daily_parts, mark_parts, final_parts, fund_parts = [], [], [], []
        for m in months:
            frame, st = _read_um_window(by_key[(lane_s.UM_PRICE, sym, m)], m, start_ms, end_open_ms)
            full = frame.loc[frame.index < end_open_ms]
            if len(full):
                daily_parts.append(full.groupby(full.index // lane_s.DAY * lane_s.DAY).agg(
                    open=("open", "first"), high=("high", "max"), low=("low", "min"),
                    close=("close", "last"), volume=("volume", "sum"), quote_volume=("quote_volume", "sum"),
                ))
                mm = (full.index + lane_s.MINUTE) % lane_s.FUNDING_STEP == 0
                mk = full.loc[mm, "close"].copy()
                mk.index += lane_s.MINUTE
                mark_parts.append(mk)
            fin = frame.loc[frame.index == end_open_ms, "open"]
            if len(fin):
                final_parts.append(fin)
            fund_parts.append(_read_funding_window(by_key[(lane_s.UM_FUNDING, sym, m)], m, start_ms, end_open_ms))
            um_qa["total_files"] += 1
            um_qa["total_rows_read"] += st["rows"]
            um_qa["zero_volume_1m_rows"] += st["zero_vol"]
            um_qa["zero_quote_volume_1m_rows"] += st["zero_qvol"]
            um_qa["by_symbol"][sym] += st["zero_qvol"]
        daily = pd.concat(daily_parts).sort_index()
        marks = pd.concat(mark_parts).sort_index()
        final_s = pd.concat(final_parts) if final_parts else pd.Series(dtype=float)
        if (not np.array_equal(daily.index.to_numpy(dtype=np.int64), exp_days)
                or end_open_ms not in final_s.index or len(final_s) != 1):
            raise ValueError(f"incomplete holdout UM daily grid: {sym}")
        vol = daily["volume"].to_numpy(dtype=float)
        qvol = daily["quote_volume"].to_numpy(dtype=float)
        out = daily[[*lane_s.OHLC, *lane_s.VOL_COLS]].copy()
        out["quote_volume_eff"] = np.where((vol > 0) & (qvol > 0), qvol, np.nan)
        out.loc[end_open_ms, "open"] = float(final_s.loc[end_open_ms])
        um_bars[sym] = out
        cf, rt = _funding_cashflow_window(pd.concat(fund_parts).sort_index(), marks, start_ms, end_open_ms)
        cf_map[sym], rate_map[sym] = cf, rt

    um_opens = np.column_stack([um_bars[s]["open"].to_numpy(dtype=float) for s in um_symbols])
    um_highs = np.column_stack([um_bars[s]["high"].to_numpy(dtype=float)[:-1] for s in um_symbols])
    um_lows = np.column_stack([um_bars[s]["low"].to_numpy(dtype=float)[:-1] for s in um_symbols])
    um_closes = np.column_stack([um_bars[s]["close"].to_numpy(dtype=float) for s in um_symbols])
    um_closes[-1] = um_opens[-1]
    um_vol = np.column_stack([um_bars[s]["volume"].to_numpy(dtype=float)[:-1] for s in um_symbols])
    um_qvol = np.column_stack([um_bars[s]["quote_volume_eff"].to_numpy(dtype=float)[:-1] for s in um_symbols])
    um_settle = np.stack([
        np.column_stack([
            cf_map[s].reindex(full_idx + step * lane_s.FUNDING_STEP, fill_value=0.0).to_numpy(dtype=float)
            for s in um_symbols
        ])
        for step in range(3)
    ], axis=1)
    um_frates = np.zeros((len(exp_days), len(um_symbols)), dtype=float)
    for s_i, sym in enumerate(um_symbols):
        s_sum = np.zeros(len(exp_days), dtype=float)
        for step in range(3):
            s_sum += rate_map[sym].reindex(exp_days + step * lane_s.FUNDING_STEP, fill_value=0.0).to_numpy(dtype=float)
        um_frates[:, s_i] = s_sum

    um_panel = H.CryptoPanel(
        universe="um", symbols=um_symbols, index_ms=full_idx, dates=dates,
        opens=um_opens, highs=um_highs, lows=um_lows, closes=um_closes,
        volume=um_vol, qvol_eff=um_qvol, settlements=um_settle, funding=um_frates,
        btc_2022=0.0, btc_2018=None,
    )
    qa = {"spot_klines_volume_zero": spot_qa, "um_klines_volume_zero": um_qa}
    return {"um": um_panel, "spot": spot_panel}, qa, manifest_info, token_info


# ---------------------------------------------------------------------------
# Fixed 4-sleeve evaluation (bit-exact parity with frozen runners & harness)
# ---------------------------------------------------------------------------
def _slice_nav_from_date(nav: pd.Series | None, start_date: str | None) -> pd.Series | None:
    if nav is None or start_date is None:
        return nav
    ts = pd.Timestamp(start_date, tz="UTC")
    sub = nav.loc[nav.index >= ts]
    if len(sub) < 2 or float(sub.iloc[0]) <= 0:
        return None
    return sub / float(sub.iloc[0])


def _summary_from_nav(nav: pd.Series | None) -> dict[str, Any]:
    if nav is None or len(nav) < 2:
        return {"status": "NAV_FAIL", "net_return": None, "mdd": None, "sharpe": None, "annual_returns": None}
    arr = np.r_[1.0, nav.to_numpy(dtype=float)] if abs(float(nav.iloc[0]) - 1.0) > 1e-12 else nav.to_numpy(dtype=float)
    mdd = float((1.0 - arr / np.maximum.accumulate(arr)).max())
    net_ret = float(nav.iloc[-1] / nav.iloc[0] - 1.0)
    sh = H.daily_sharpe(nav)
    ann = nav.groupby(nav.index.year).last()
    prev = ann.shift(fill_value=float(nav.iloc[0]))
    ann_ret = {str(int(y)): float(v) for y, v in (ann / prev - 1.0).items()}
    return {
        "status": "OK",
        "start_date": str(nav.index[0].date()),
        "end_date": str(nav.index[-1].date()),
        "n_days": int(len(nav) - 1),
        "net_return": net_ret,
        "mdd": mdd,
        "sharpe": sh,
        "annual_returns": ann_ret,
    }


def evaluate_fixed_sleeves(
    panels: dict[str, H.CryptoPanel],
    start_signal_date: str | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, pd.Series | None]], dict[str, dict[str, float]]]:
    """Run the 4 fixed sleeves across base / cost_2x / delay_1bar plus funding attribution."""
    um, spot = panels["um"], panels["spot"]
    sf_um, sf_sp = um.signal_frame(), spot.signal_frame()
    um_start_idx = 0
    sp_start_idx = 0
    if start_signal_date is not None:
        ts = pd.Timestamp(start_signal_date, tz="UTC")
        um_matches = np.where(sf_um.dates >= ts)[0]
        sp_matches = np.where(sf_sp.dates >= ts)[0]
        if len(um_matches) == 0 or len(sp_matches) == 0:
            raise ValueError(f"start_signal_date {start_signal_date} not present in panels")
        um_start_idx = int(um_matches[0])
        sp_start_idx = int(sp_matches[0])

    alt_syms = tuple(s for s in um.symbols if s != H.BTC_SYMBOL)
    zero_settle = np.zeros_like(um.settlements)

    sleeve_metrics: dict[str, dict[str, Any]] = {}
    sleeve_navs: dict[str, dict[str, pd.Series | None]] = {}
    funding_attr: dict[str, dict[str, float]] = {}

    # 1) I37-05
    ex37, en37, bt37 = lane_p.signals_newi37(sf_um.highs, sf_um.lows, sf_um.closes, 25, 10)
    if um_start_idx > 0:
        ex37, en37 = ex37.copy(), en37.copy()
        ex37[:um_start_idx] = False
        en37[:um_start_idx] = False
    m37, n37 = {}, {}
    for scen, (fee, lag) in H.SCENARIOS.items():
        path = lane_p.simulate_newi37(um.opens, um.closes, ex37, en37, bt37, um.settlements, fee, lag)
        ns = H.nav_series(path, um.dates)
        sc = lane_p.score(path, um.dates, alt_syms, um.btc_2022)
        sc["sharpe"] = H.daily_sharpe(ns)
        m37[scen] = sc
        n37[scen] = _slice_nav_from_date(ns, start_signal_date)
    p37_nf = lane_p.simulate_newi37(um.opens, um.closes, ex37, en37, bt37, zero_settle, *H.SCENARIOS["base"])
    funding_attr["I37-05"] = _funding_delta(
        n37["base"], _slice_nav_from_date(H.nav_series(p37_nf, um.dates), start_signal_date),
    )
    sleeve_metrics["I37-05"], sleeve_navs["I37-05"] = m37, n37

    # 2) I06-05-A9ATR (NEWI-06 midpoint + A9 ATR20x3 trailing stop)
    ex06, en06 = lane_s.signals_newi06(sf_um.highs, sf_um.lows, sf_um.closes, sf_um.qvol_eff, 1.25, 0.85)
    if um_start_idx > 0:
        ex06, en06 = ex06.copy(), en06.copy()
        ex06[:um_start_idx] = False
        en06[:um_start_idx] = False
    ex06_atr, en06_atr = lane_a9.overlays(ex06, en06, sf_um.highs, sf_um.lows, sf_um.closes)["A9-ATR"]
    m06, n06 = {}, {}
    for scen, (fee, lag) in H.SCENARIOS.items():
        path = lane_s.simulate_newi06(um.opens, um.closes, ex06_atr, en06_atr, um.settlements, fee, lag)
        ns = H.nav_series(path, um.dates)
        sc = lane_s.score(path, um.dates, um.symbols, um.btc_2022, None)
        sc["sharpe"] = H.daily_sharpe(ns)
        m06[scen] = sc
        n06[scen] = _slice_nav_from_date(ns, start_signal_date)
    p06_nf = lane_s.simulate_newi06(um.opens, um.closes, ex06_atr, en06_atr, zero_settle, *H.SCENARIOS["base"])
    funding_attr["I06-05-A9ATR"] = _funding_delta(
        n06["base"], _slice_nav_from_date(H.nav_series(p06_nf, um.dates), start_signal_date),
    )
    sleeve_metrics["I06-05-A9ATR"], sleeve_navs["I06-05-A9ATR"] = m06, n06

    # 3) C12-08 (UM dispersion-gated dollar-neutral Sharpe L/S)
    c12_days = np.arange(max(105, um_start_idx), um.n_complete, 5, dtype=int)
    c12_targets = P1.c12_disp_sharpe_ls(sf_um, c12_days, 30, 0.4)
    m12, n12 = {}, {}
    for scen, (fee, lag) in H.SCENARIOS.items():
        path, ann_turn, active_frac = H.simulate_weights(um, c12_days, c12_targets, fee, lag, long_only=False)
        ns = H.nav_series(path, um.dates)
        sc = lane_s.score(path, um.dates, um.symbols, um.btc_2022, None)
        sc["sharpe"] = H.daily_sharpe(ns)
        sc["annualized_turnover"] = ann_turn
        sc["active_days_frac"] = active_frac
        m12[scen] = sc
        n12[scen] = _slice_nav_from_date(ns, start_signal_date)
    um_nf = H.CryptoPanel(
        universe=um.universe, symbols=um.symbols, index_ms=um.index_ms, dates=um.dates,
        opens=um.opens, highs=um.highs, lows=um.lows, closes=um.closes,
        volume=um.volume, qvol_eff=um.qvol_eff, settlements=zero_settle, funding=um.funding,
        btc_2022=um.btc_2022, btc_2018=um.btc_2018,
    )
    p12_nf, _, _ = H.simulate_weights(um_nf, c12_days, c12_targets, *H.SCENARIOS["base"], long_only=False)
    funding_attr["C12-08"] = _funding_delta(
        n12["base"], _slice_nav_from_date(H.nav_series(p12_nf, um.dates), start_signal_date),
    )
    sleeve_metrics["C12-08"], sleeve_navs["C12-08"] = m12, n12

    # 4) C28-06 (Spot Sharpe-ranked Dual Momentum + Vol-Target)
    c28_days = np.arange(max(50, sp_start_idx), spot.n_complete, 5, dtype=int)
    c28_targets = P3.c28_spot_sharpe_dualmom_vt(sf_sp, c28_days, 21, 0.22)
    m28, n28 = {}, {}
    for scen, (fee, lag) in H.SCENARIOS.items():
        path, ann_turn, active_frac = H.simulate_weights(spot, c28_days, c28_targets, fee, lag, long_only=True)
        ns = H.nav_series(path, spot.dates)
        sc = lane_s.score(path, spot.dates, spot.symbols, spot.btc_2022, spot.btc_2018)
        sc["sharpe"] = H.daily_sharpe(ns)
        sc["annualized_turnover"] = ann_turn
        sc["active_days_frac"] = active_frac
        m28[scen] = sc
        n28[scen] = _slice_nav_from_date(ns, start_signal_date)
    c28_net = float(n28["base"].iloc[-1] / n28["base"].iloc[0] - 1.0) if n28["base"] is not None else None
    funding_attr["C28-06"] = {"net_with_funding": c28_net, "net_ex_funding": c28_net, "funding_drag_or_gain": 0.0}
    sleeve_metrics["C28-06"], sleeve_navs["C28-06"] = m28, n28

    return sleeve_metrics, sleeve_navs, funding_attr


def _funding_delta(nav_with: pd.Series | None, nav_ex: pd.Series | None) -> dict[str, float | None]:
    net_with = float(nav_with.iloc[-1] / nav_with.iloc[0] - 1.0) if nav_with is not None else None
    net_ex = float(nav_ex.iloc[-1] / nav_ex.iloc[0] - 1.0) if nav_ex is not None else None
    diff = float(net_with - net_ex) if (net_with is not None and net_ex is not None) else None
    return {"net_with_funding": net_with, "net_ex_funding": net_ex, "funding_drag_or_gain": diff}


def evaluate_iv_roster(
    sleeve_navs: dict[str, dict[str, pd.Series | None]],
) -> tuple[dict[str, Any], dict[str, pd.Series], pd.DataFrame]:
    """Combine the 4 fixed sleeves using strictly causal Inverse-Volatility (IV) only."""
    combo_cfg = ROSTER_SPEC["combo"]
    combo_stats: dict[str, Any] = {}
    combo_navs: dict[str, pd.Series] = {}
    base_weights = pd.DataFrame()
    for scen in H.SCENARIOS:
        s_map = {k: sleeve_navs[k][scen] for k in SLEEVE_ORDER}
        if any(v is None for v in s_map.values()):
            combo_stats[scen] = {"status": "NAV_FAIL"}
            continue
        nav, w_df, st = C.combine_sleeves_causal(
            s_map, mode=combo_cfg["mode"], vol_win=combo_cfg["vol_win"],
            rebal_step=combo_cfg["rebal_step"], vol_floor=combo_cfg["vol_floor"],
        )
        st["status"] = "OK"
        combo_stats[scen] = st
        combo_navs[scen] = nav
        if scen == "base":
            base_weights = w_df
    return combo_stats, combo_navs, base_weights


# ---------------------------------------------------------------------------
# Zero-denominator diagnostics: annual breakdown, 2021 concentration, worst 30d
# ---------------------------------------------------------------------------
def worst_30d_windows(
    nav: pd.Series,
    window: int = 30,
    top_k: int = 3,
    peers: dict[str, pd.Series] | None = None,
) -> dict[str, Any]:
    """Compute worst rolling 30-day return window(s) and simultaneous peer returns."""
    full = nav.iloc[:-1]  # complete UTC days only (excludes final forced-liquidation open)
    if len(full) <= window:
        return {"window_days": window, "worst": None, "top_non_overlapping": []}
    vals = full.to_numpy(dtype=float)
    dates = full.index
    ret30 = vals[window:] / vals[:-window] - 1.0
    order = np.argsort(ret30)  # ascending (most negative first)

    picked: list[tuple[int, int, float]] = []
    for idx_end_rel in order:
        i_start = int(idx_end_rel)
        i_end = i_start + window
        if any(not (i_end <= p_s or i_start >= p_e) for p_s, p_e, _ in picked):
            continue
        picked.append((i_start, i_end, float(ret30[idx_end_rel])))
        if len(picked) >= top_k:
            break

    def _describe(i_s: int, i_e: int, r_val: float) -> dict[str, Any]:
        d_s, d_e = dates[i_s], dates[i_e]
        entry: dict[str, Any] = {
            "start_date": str(d_s.date()),
            "end_date": str(d_e.date()),
            "return_30d": float(r_val),
        }
        if peers:
            p_rets = {}
            for pname, pnav in peers.items():
                if d_s in pnav.index and d_e in pnav.index:
                    p_rets[pname] = float(pnav.loc[d_e] / pnav.loc[d_s] - 1.0)
                else:
                    p_rets[pname] = None
            entry["simultaneous_peers_30d"] = p_rets
        return entry

    rows = [_describe(s, e, r) for s, e, r in picked]
    return {
        "window_days": window,
        "n_windows": int(len(ret30)),
        "worst": rows[0] if rows else None,
        "top_non_overlapping": rows,
    }


def annual_and_2021_diagnostics(nav: pd.Series, btc_nav: pd.Series) -> dict[str, Any]:
    """Annual return contribution, BTC-relative, and 2021 concentration diagnostics."""
    ann = nav.groupby(nav.index.year).last()
    prev = ann.shift(fill_value=float(nav.iloc[0]))
    ann_ret = ann / prev - 1.0
    ann_gain = ann - prev
    pos_gain_sum = float(ann_gain.clip(lower=0.0).sum())

    btc_aligned = btc_nav.reindex(nav.index).ffill()
    btc_ann = btc_aligned.groupby(btc_aligned.index.year).last()
    btc_prev = btc_ann.shift(fill_value=float(btc_aligned.iloc[0]))
    btc_ret = btc_ann / btc_prev - 1.0

    net_total = float(nav.iloc[-1] / nav.iloc[0] - 1.0)
    log_total = math.log(1.0 + net_total) if (1.0 + net_total) > 0 else None
    pos_logs = {int(y): math.log(1.0 + float(r)) for y, r in ann_ret.items() if float(r) > 0}
    pos_log_sum = sum(pos_logs.values())

    by_year = {}
    for y in ann_ret.index:
        yi = int(y)
        r_y = float(ann_ret.loc[y])
        b_y = float(btc_ret.loc[y]) if y in btc_ret.index else None
        g_y = float(ann_gain.loc[y])
        by_year[str(yi)] = {
            "return": r_y,
            "btc_return": b_y,
            "btc_relative": float(r_y - b_y) if b_y is not None else None,
            "nav_gain": g_y,
            "pos_gain_share": float(max(0.0, g_y) / pos_gain_sum) if pos_gain_sum > 0 else None,
            "pos_log_share": float(pos_logs.get(yi, 0.0) / pos_log_sum) if pos_log_sum > 0 else None,
        }

    # 2021 concentration metrics
    r2021 = float(ann_ret.loc[2021]) if 2021 in ann_ret.index else None
    ex2021_net = float((1.0 + net_total) / (1.0 + r2021) - 1.0) if (r2021 is not None and (1.0 + r2021) > 0) else None
    dr = H.daily_returns(nav).dropna()
    dr_ex21 = dr[dr.index.year != 2021]
    ex21_sh = _sharpe_from_rets(dr_ex21)

    # 2022 + 2023 combined post-2021 performance
    y2223_net = None
    y2223_btc = None
    if 2022 in ann_ret.index and 2023 in ann_ret.index:
        y2223_net = float((1.0 + float(ann_ret.loc[2022])) * (1.0 + float(ann_ret.loc[2023])) - 1.0)
        if 2022 in btc_ret.index and 2023 in btc_ret.index:
            y2223_btc = float((1.0 + float(btc_ret.loc[2022])) * (1.0 + float(btc_ret.loc[2023])) - 1.0)
    dr_2223 = dr[dr.index.year.isin([2022, 2023])]
    sh_2223 = _sharpe_from_rets(dr_2223)

    return {
        "net_return": net_total,
        "by_year": by_year,
        "concentration_2021": {
            "return_2021": r2021,
            "dollar_share_of_pos_gains": by_year.get("2021", {}).get("pos_gain_share"),
            "log_share_of_pos_years": by_year.get("2021", {}).get("pos_log_share"),
            "log_share_of_total": (
                float(math.log(1.0 + r2021) / log_total)
                if (r2021 is not None and (1.0 + r2021) > 0 and log_total and log_total > 0)
                else None
            ),
            "ex_2021_net_return": ex2021_net,
            "ex_2021_sharpe": ex21_sh,
            "y2022_2023_net_return": y2223_net,
            "y2022_2023_btc_return": y2223_btc,
            "y2022_2023_btc_relative": (
                float(y2223_net - y2223_btc) if (y2223_net is not None and y2223_btc is not None) else None
            ),
            "y2022_2023_sharpe": sh_2223,
        },
    }


def _sharpe_from_rets(r: pd.Series) -> float | None:
    if len(r) < 30:
        return None
    sd = float(r.std(ddof=1))
    if not np.isfinite(sd) or sd <= 0:
        return None
    return float(r.mean() / sd * math.sqrt(365.0))


def funding_regime_diagnostics(um_panel: H.CryptoPanel) -> dict[str, Any]:
    """Summarize annual and high-funding regime statistics across the 15 UM symbols."""
    sf = um_panel.signal_frame()
    dates = sf.dates
    ann_rates = sf.funding * 365.0  # daily sum of 3x 8h rates annualized
    btc_ann = ann_rates[:, sf.btc_idx]
    mean_cs = np.nanmean(ann_rates, axis=1)

    by_year = {}
    for yr in sorted(set(dates.year.tolist())):
        mask = dates.year == yr
        by_year[str(yr)] = {
            "n_days": int(mask.sum()),
            "btc_mean_ann_funding": float(np.nanmean(btc_ann[mask])),
            "btc_median_ann_funding": float(np.nanmedian(btc_ann[mask])),
            "um15_mean_ann_funding": float(np.nanmean(mean_cs[mask])),
            "pct_days_btc_ann_gt_10pct": float(np.mean(btc_ann[mask] > 0.10)),
            "pct_days_btc_ann_neg": float(np.mean(btc_ann[mask] < 0.0)),
        }
    return {"by_year": by_year}


def correlation_matrix(navs: dict[str, pd.Series]) -> dict[str, dict[str, float | None]]:
    keys = list(navs.keys())
    return {a: {b: H.nav_correlation(navs[a], navs[b]) for b in keys} for a in keys}


# ---------------------------------------------------------------------------
# Pre-registered Holdout Gate Evaluation (PREREG_COIN_ROSTER_20261206.md)
# ---------------------------------------------------------------------------
def evaluate_holdout_gates(
    combo_stats: dict[str, Any],
    sleeve_metrics: dict[str, dict[str, Any]],
    btc_holdout_nav: pd.Series,
    funding_attr: dict[str, dict[str, float | None]],
    combo_base_nav: pd.Series,
    um_panel: H.CryptoPanel,
    delisted_panel_verified: bool = False,
) -> dict[str, Any]:
    """Mechanical pass/fail evaluation for holdout (> 2023-11-06) per PREREG_COIN_ROSTER_20261206."""
    base = combo_stats.get("base", {})
    c2x = combo_stats.get("cost_2x", {})
    dly = combo_stats.get("delay_1bar", {})
    btc_net = float(btc_holdout_nav.iloc[-1] / btc_holdout_nav.iloc[0] - 1.0)
    btc_arr = btc_holdout_nav.to_numpy(dtype=float)
    btc_mdd = float((1.0 - btc_arr / np.maximum.accumulate(btc_arr)).max())
    btc_sh = H.daily_sharpe(btc_holdout_nav)

    # Bear-year relative check across any holdout calendar year where BTC < 0
    ann_diag = annual_and_2021_diagnostics(combo_base_nav, btc_holdout_nav)["by_year"]
    bear_years_ok = all(
        (info["btc_relative"] is not None and info["btc_relative"] >= 0.0)
        for info in ann_diag.values()
        if info["btc_return"] is not None and info["btc_return"] < 0.0
    )

    # 2024+ funding regime check: UM sleeves remain net-positive on average after 8h funding
    # and funding drag does not wipe out > 50% of positive pre-funding UM returns
    um_sleeves = ("I37-05", "I06-05-A9ATR", "C12-08")
    um_with_pos = sum(1 for k in um_sleeves if (funding_attr[k].get("net_with_funding") or -1.0) > 0.0)
    sf_um = um_panel.signal_frame()
    btc_ann_fund = pd.Series(sf_um.funding[:, sf_um.btc_idx] * 365.0, index=sf_um.dates)
    btc_f30 = btc_ann_fund.rolling(30, min_periods=30).mean()
    post24_hi = btc_f30.loc[(btc_f30.index >= pd.Timestamp("2024-01-01", tz="UTC")) & (btc_f30 > 0.10)]
    combo_rets = H.daily_returns(combo_base_nav)
    hi_fund_rets = combo_rets.reindex(post24_hi.index).dropna()
    hi_fund_cum = float((1.0 + hi_fund_rets).prod() - 1.0) if len(hi_fund_rets) > 0 else 0.0
    funding_regime_ok = bool(um_with_pos >= 2 and hi_fund_cum > -0.15)

    gates = {
        "G1_base_positive_and_sharpe": bool(
            base.get("status") == "OK"
            and (base.get("net_return") or -1.0) > 0.0
            and (base.get("sharpe") or -1.0) >= 0.70
        ),
        "G2_cost_2x_positive": bool(c2x.get("status") == "OK" and (c2x.get("net_return") or -1.0) > 0.0),
        "G3_delay_1bar_positive": bool(dly.get("status") == "OK" and (dly.get("net_return") or -1.0) > 0.0),
        "G4_mdd_cap_0_30_and_below_btc": bool(
            base.get("status") == "OK"
            and (base.get("mdd") is not None and base["mdd"] <= 0.30)
            and (c2x.get("mdd") is not None and c2x["mdd"] <= 0.35)
            and (base["mdd"] <= 0.75 * btc_mdd if btc_mdd > 0 else True)
        ),
        "G5_btc_risk_adjusted_and_bear_years": bool(
            base.get("status") == "OK"
            and base.get("sharpe") is not None
            and btc_sh is not None
            and base["sharpe"] >= btc_sh
            and bear_years_ok
        ),
        "G6_funding_regime_2024plus": funding_regime_ok,
        "G7_sleeve_breadth_at_least_3_of_4_positive_2x": bool(
            sum(
                1 for k in SLEEVE_ORDER
                if sleeve_metrics[k]["cost_2x"].get("status") == "OK"
                and (sleeve_metrics[k]["cost_2x"].get("net_return") or -1.0) > 0.0
            ) >= 3
        ),
        "G8_no_sleeve_catastrophic_mdd_gt_0_55": bool(
            all(
                sleeve_metrics[k]["base"].get("status") == "OK"
                and (sleeve_metrics[k]["base"].get("mdd") or 1.0) <= 0.55
                for k in SLEEVE_ORDER
            )
        ),
    }
    all_passed = all(gates.values())
    if not all_passed:
        verdict = "HOLDOUT_FAIL_RETIRE"
    elif not delisted_panel_verified:
        verdict = "HOLDOUT_PASS_SURVIVOR_ONLY_NOT_G"
    else:
        verdict = "HOLDOUT_PASS_ELIGIBLE_FOR_FORWARD"
    return {
        "verdict": verdict,
        "all_numeric_gates_passed": all_passed,
        "delisted_panel_verified": bool(delisted_panel_verified),
        "btc_holdout_benchmark": {"net_return": btc_net, "mdd": btc_mdd, "sharpe": btc_sh},
        "funding_2024plus_high_regime_days": int(len(hi_fund_rets)),
        "funding_2024plus_high_regime_cum_ret": hi_fund_cum,
        "um_sleeves_positive_after_funding": int(um_with_pos),
        "bear_years_ok": bear_years_ok,
        "gates": gates,
    }


# ---------------------------------------------------------------------------
# End-to-end execution orchestrators
# ---------------------------------------------------------------------------
def run_train_mode(
    raw_root: Path | None = None,
    use_cache: bool = True,
    verify_file_hashes: bool = True,
) -> dict[str, Any]:
    dep_sha = check_frozen_dependencies()
    panels, qa, manifest_info = load_train_panels(
        raw_root=raw_root, use_cache=use_cache, verify_file_hashes=verify_file_hashes,
    )
    sleeve_metrics, sleeve_navs, funding_attr = evaluate_fixed_sleeves(panels, start_signal_date=None)
    combo_stats, combo_navs, _ = evaluate_iv_roster(sleeve_navs)

    um, spot = panels["um"], panels["spot"]
    btc_um_nav = pd.Series(um.closes[:, H.UM_IDX[H.BTC_SYMBOL]] / um.opens[0, H.UM_IDX[H.BTC_SYMBOL]], index=um.dates)
    btc_sp_nav = pd.Series(spot.closes[:, H.SPOT_IDX[H.BTC_SYMBOL]] / spot.opens[0, H.SPOT_IDX[H.BTC_SYMBOL]], index=spot.dates)

    # Common UM-period rebased NAVs for fair 2021-2023 comparison & simultaneous worst-30d checks
    common_idx = um.dates
    c28_common_nav = sleeve_navs["C28-06"]["base"].reindex(common_idx)
    c28_common_nav = c28_common_nav / float(c28_common_nav.iloc[0])
    peer_common = {
        "I37-05": sleeve_navs["I37-05"]["base"],
        "I06-05-A9ATR": sleeve_navs["I06-05-A9ATR"]["base"],
        "C12-08": sleeve_navs["C12-08"]["base"],
        "C28-06": c28_common_nav,
        "ROSTER-IV": combo_navs["base"],
        "BTC-UM": btc_um_nav,
    }

    diag_annual = {
        "I37-05": annual_and_2021_diagnostics(sleeve_navs["I37-05"]["base"], btc_um_nav),
        "I06-05-A9ATR": annual_and_2021_diagnostics(sleeve_navs["I06-05-A9ATR"]["base"], btc_um_nav),
        "C12-08": annual_and_2021_diagnostics(sleeve_navs["C12-08"]["base"], btc_um_nav),
        "C28-06_full_spot": annual_and_2021_diagnostics(sleeve_navs["C28-06"]["base"], btc_sp_nav),
        "C28-06_common_um": annual_and_2021_diagnostics(c28_common_nav, btc_um_nav),
        "ROSTER-IV": annual_and_2021_diagnostics(combo_navs["base"], btc_um_nav),
        "BTC-UM": annual_and_2021_diagnostics(btc_um_nav, btc_um_nav),
    }
    diag_worst30 = {
        name: worst_30d_windows(nav, window=30, top_k=3, peers={k: v for k, v in peer_common.items() if k != name})
        for name, nav in peer_common.items()
    }
    diag_worst30["C28-06_full_spot"] = worst_30d_windows(
        sleeve_navs["C28-06"]["base"], window=30, top_k=3, peers={"BTC-SPOT": btc_sp_nav}
    )

    return {
        "runner": "coin_roster_runner",
        "mode": "train",
        "scope": "TRAIN_ONLY_NOT_G",
        "cells_counted_in_denominator": 0,
        "train_cutoff_ms": TRAIN_CUTOFF_MS,
        "last_open_ms": TRAIN_LAST_OPEN_MS,
        "code_sha256": lane_s.digest(Path(__file__)),
        "frozen_dependencies_sha256": dep_sha,
        "input_manifest": manifest_info,
        "roster_spec": ROSTER_SPEC,
        "data_quality": qa,
        "sleeves": sleeve_metrics,
        "roster_iv": combo_stats,
        "correlations_common_um": correlation_matrix(peer_common),
        "diagnostics_zero_denom": {
            "annual_and_2021_concentration": diag_annual,
            "worst_30d_windows": diag_worst30,
            "funding_attribution_um": funding_attr,
            "funding_regime_um": funding_regime_diagnostics(um),
        },
    }


def run_holdout_mode(
    raw_root: Path,
    warmup_start_date: str,
    holdout_end_date: str,
    expected_manifest_sha: str | None = None,
    delisted_panel_verified: bool = False,
) -> dict[str, Any]:
    """Token-gated one-shot holdout evaluation (> 2023-11-06, < 2026-06-01)."""
    # Hard token gate runs FIRST inside load_holdout_panels before any holdout path access
    td = trading_data_root()
    require_holdout_approval(td)
    dep_sha = check_frozen_dependencies()
    panels, qa, manifest_info, token_info = load_holdout_panels(
        raw_root=raw_root,
        warmup_start_date=warmup_start_date,
        holdout_end_date=holdout_end_date,
        expected_manifest_sha=expected_manifest_sha,
        td_root=td,
    )
    sleeve_metrics, sleeve_navs, funding_attr = evaluate_fixed_sleeves(
        panels, start_signal_date=HOLDOUT_BOUNDARY_DATE,
    )
    combo_stats, combo_navs, _ = evaluate_iv_roster(sleeve_navs)

    um = panels["um"]
    btc_idx = um.symbols.index(H.BTC_SYMBOL)
    btc_full = pd.Series(um.closes[:, btc_idx] / um.opens[0, btc_idx], index=um.dates)
    btc_ho = _slice_nav_from_date(btc_full, HOLDOUT_BOUNDARY_DATE)
    peer_ho = {k: sleeve_navs[k]["base"] for k in SLEEVE_ORDER}
    peer_ho["ROSTER-IV"] = combo_navs["base"]
    peer_ho["BTC-UM"] = btc_ho

    # Recompute holdout-only summary per sleeve (fresh 1.0 at boundary)
    sleeve_ho_summary = {
        k: {scen: _summary_from_nav(sleeve_navs[k][scen]) for scen in H.SCENARIOS}
        for k in SLEEVE_ORDER
    }
    gates = evaluate_holdout_gates(
        combo_stats, sleeve_ho_summary, btc_ho,
        funding_attr=funding_attr, combo_base_nav=combo_navs["base"], um_panel=um,
        delisted_panel_verified=delisted_panel_verified,
    )
    return {
        "runner": "coin_roster_runner",
        "mode": "holdout",
        "scope": gates["verdict"],
        "holdout_boundary_date": HOLDOUT_BOUNDARY_DATE,
        "holdout_end_date": holdout_end_date,
        "approval_token": token_info,
        "code_sha256": lane_s.digest(Path(__file__)),
        "frozen_dependencies_sha256": dep_sha,
        "input_manifest": manifest_info,
        "roster_spec": ROSTER_SPEC,
        "data_quality": qa,
        "sleeves_holdout_summary": sleeve_ho_summary,
        "sleeves_full_window": sleeve_metrics,
        "roster_iv": combo_stats,
        "holdout_gates": gates,
        "correlations_holdout": correlation_matrix(peer_ho),
        "diagnostics": {
            "annual_breakdown": {k: annual_and_2021_diagnostics(v, btc_ho) for k, v in peer_ho.items()},
            "worst_30d_windows": {
                k: worst_30d_windows(v, window=30, top_k=3, peers={p: n for p, n in peer_ho.items() if p != k})
                for k, v in peer_ho.items()
            },
            "funding_attribution_um": funding_attr,
            "funding_regime_um": funding_regime_diagnostics(um),
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=("train", "holdout"), required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--raw-root", type=Path, default=None)
    ap.add_argument("--manifest-sha256", default=None)
    ap.add_argument("--no-cache", action="store_true", help="rebuild TRAIN panels from 1m parquets")
    ap.add_argument("--warmup-start-date", default="2023-06-01", help="holdout warmup start (<= 2023-07-19)")
    ap.add_argument("--holdout-end-date", default=None, help="holdout end date (> 2023-11-06, < 2026-06-01)")
    ap.add_argument("--delisted-panel-verified", action="store_true")
    args = ap.parse_args(argv)

    try:
        td = trading_data_root()
        out_path = require_within_trading_data(args.out)
        if out_path.exists():
            raise FileExistsError(f"refusing to overwrite existing output: {out_path}")

        if args.mode == "train":
            payload = run_train_mode(
                raw_root=args.raw_root,
                use_cache=not args.no_cache,
                verify_file_hashes=True,
            )
        else:
            # Token gate BEFORE parsing/checking holdout args or touching any holdout files
            require_holdout_approval(td)
            if args.raw_root is None or args.holdout_end_date is None or not args.manifest_sha256:
                raise ValueError("--mode holdout requires --raw-root, --holdout-end-date, and --manifest-sha256")
            if len(args.manifest_sha256) != 64:
                raise ValueError("--manifest-sha256 must be a 64-character SHA-256 hex digest")
            payload = run_holdout_mode(
                raw_root=args.raw_root,
                warmup_start_date=args.warmup_start_date,
                holdout_end_date=args.holdout_end_date,
                expected_manifest_sha=args.manifest_sha256,
                delisted_panel_verified=args.delisted_panel_verified,
            )

        lane_s.write_output(out_path, json.dumps(payload, indent=2, allow_nan=False) + "\n")
        base_iv = payload["roster_iv"]["base"]
        print(
            f"mode={args.mode} scope={payload['scope']} "
            f"iv_net={base_iv.get('net_return'):.4f} iv_mdd={base_iv.get('mdd'):.4f} "
            f"iv_sh={base_iv.get('sharpe'):.4f} out={out_path}"
        )
        return 0
    except (RosterSecurityError, FileExistsError, OSError, RuntimeError, ValueError, KeyError) as exc:
        print(f"coin_roster_runner ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
