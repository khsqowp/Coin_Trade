"""BA2 universe loaders (survivor_only & with_delisted) and strictly causal PIT liquidity filter.

Imports frozen harness modules read-only (never edits hx_coin, hx_us, lane_t_us_etf, CR2_panel, c1_universe).
Enforces fail-closed TRADING_DATA_DIR and TRAIN cutoff checks:
  - Coin TRAIN <= 2023-11-06 (D1+C1 aligned panel ends at 2023-10-31 close / 2023-11-01 liquidation)
  - US ETF TRAIN <= 2018-10-26
  - KR TRAIN cutoff reference <= 2018-10-26 (verified in REPORT_KR1_20261206.md)
  - Sealed data >= 2026-06-01: strictly forbidden (0 bytes read).
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import struct
import sys
from typing import Any, Sequence
import zipfile

import numpy as np
from numpy.lib import format as npy_format
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir, require_within_trading_data
import c1_universe as C1  # read-only import
import CR2_panel  # read-only import
import hx_us  # read-only import

INTERFACE_VERSION = "ba_interface/v1"
COIN_TRAIN_CUTOFF = "2023-11-06"
COIN_PANEL_LAST_CLOSE = "2023-10-31"
US_TRAIN_CUTOFF = "2018-10-26"
KR_TRAIN_CUTOFF = "2018-10-26"
SEALED_START = "2026-06-01"

COIN_TRAIN_CUTOFF_TS = pd.Timestamp(COIN_TRAIN_CUTOFF, tz="UTC")
US_TRAIN_CUTOFF_TS = pd.Timestamp(US_TRAIN_CUTOFF)
SEALED_START_UTC = pd.Timestamp(SEALED_START, tz="UTC")
SEALED_START_NAIVE = pd.Timestamp(SEALED_START)

# Explicit epoch-millisecond bounds (2000-01-01 .. 2100-01-01) to reject seconds/us/ns units
MIN_VALID_EPOCH_MS = 946_684_800_000
MAX_VALID_EPOCH_MS = 4_102_444_800_000


def _timestamp_to_epoch_ms(ts: pd.Timestamp) -> int:
    """Convert a pandas Timestamp to exact UTC epoch milliseconds (never nanoseconds)."""
    ts_utc = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return int(ts_utc.asm8.astype("datetime64[ms]").astype(np.int64))


def _validate_epoch_ms_scalar(value: Any, label: str) -> int:
    """Reject booleans, non-integers, or non-millisecond units (seconds, microseconds, nanoseconds)."""
    if isinstance(value, bool):
        raise ValueError(f"Boolean is not a valid epoch-ms timestamp for {label}: {value!r}")
    if isinstance(value, (int, np.integer)):
        ival = int(value)
    elif isinstance(value, (float, np.floating)):
        if not np.isfinite(value) or float(int(value)) != float(value):
            raise ValueError(f"Non-integer timestamp for {label}: {value!r}")
        ival = int(value)
    else:
        raise ValueError(f"Expected integer epoch-ms timestamp for {label}, got {type(value).__name__}")
    if ival < MIN_VALID_EPOCH_MS or ival > MAX_VALID_EPOCH_MS:
        raise ValueError(
            f"Invalid timestamp unit for {label}: {ival} outside valid epoch-ms range "
            f"[{MIN_VALID_EPOCH_MS}, {MAX_VALID_EPOCH_MS}]"
        )
    return ival


def _validate_epoch_ms_array(arr: np.ndarray, label: str) -> np.ndarray:
    """Reject empty, non-1D, non-integer, or non-millisecond timestamp arrays."""
    if arr.ndim != 1 or len(arr) == 0:
        raise ValueError(f"Expected non-empty 1D timestamp array for {label}, got shape {arr.shape}")
    if arr.dtype == np.bool_ or not np.issubdtype(arr.dtype, np.integer):
        raise ValueError(f"Expected integer timestamp dtype for {label}, got {arr.dtype}")
    vals = arr.astype(np.int64, copy=False)
    lo = int(vals.min())
    hi = int(vals.max())
    if lo < MIN_VALID_EPOCH_MS or hi > MAX_VALID_EPOCH_MS:
        raise ValueError(
            f"Invalid timestamp unit in {label}: range [{lo}, {hi}] outside valid epoch-ms range "
            f"[{MIN_VALID_EPOCH_MS}, {MAX_VALID_EPOCH_MS}]"
        )
    return vals


COIN_TRAIN_CUTOFF_MS = _timestamp_to_epoch_ms(COIN_TRAIN_CUTOFF_TS)
SEALED_START_MS = _timestamp_to_epoch_ms(SEALED_START_UTC)
if COIN_TRAIN_CUTOFF_MS != 1_699_228_800_000 or SEALED_START_MS != 1_780_272_000_000:
    raise RuntimeError(
        f"Unexpected epoch-ms boundary constants: cutoff={COIN_TRAIN_CUTOFF_MS}, sealed={SEALED_START_MS}"
    )

VALID_COIN_MODES = ("survivor_only", "with_delisted")
VALID_US_MODES = ("survivor_only",)

# Pinned TRAIN-only local coin snapshots (verified <= 2023-11-06; fail-closed before deserializing prices)
PINNED_COIN_INPUTS: dict[str, tuple[int, str]] = {
    "d1_panel_20261206.json": (
        80300,
        "40b8b389970bfc312adad6216bb3a35d95521b11aea04851db04bbd116e98032",
    ),
    "d1_daily_panels_20261206.npz": (
        3816303,
        "1102ba713479fe78f8a9d6d11d95cac534d34c95c872ab9a118dc3d2041bbfc8",
    ),
    "cache/c1_oos/c1_panel_um_e9f138698db9a4b5.meta.json": (
        10975,
        "ffa50c936d5e99b567bb5fc9d62745d454dfb600ffed544a8eeda59a9fb79452",
    ),
    "cache/c1_oos/c1_panel_um_e9f138698db9a4b5.npz": (
        2137876,
        "f30b218961263f628031ebdebc813019b6c1973c5f960d7061c40f6d7729be18",
    ),
    "cache/c1_oos/c1_panel_spot_62f3d5a6ce1eb5da.meta.json": (
        10781,
        "ca6f2886473ee9e4cd06dc1eca3edea28dd04b307b9aafb861bf8d7d13f8ec07",
    ),
    "cache/c1_oos/c1_panel_spot_62f3d5a6ce1eb5da.npz": (
        4742611,
        "4cefefe45c5cf6d1c4755839c9d14140f184e5ba640ba90be186084c0a4c11b3",
    ),
}


def trading_data_root() -> Path:
    """Fail-closed validation of TRADING_DATA_DIR."""
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def assert_train_dates_coin(dates: pd.DatetimeIndex) -> None:
    """Reject any coin timestamp beyond TRAIN cutoff or into sealed region (including NaT)."""
    if len(dates) == 0:
        raise ValueError("Empty coin date index")
    if bool(pd.isna(dates).any()):
        raise ValueError("Coin date index contains NaT/null timestamps")
    dmax = pd.Timestamp(dates.max())
    if pd.isna(dmax):
        raise ValueError("Coin date index max is NaT")
    if dmax.tzinfo is None:
        dmax = dmax.tz_localize("UTC")
    if dmax >= SEALED_START_UTC:
        raise ValueError(f"Sealed data access blocked: max date {dmax} >= {SEALED_START}")
    if dmax > COIN_TRAIN_CUTOFF_TS:
        raise ValueError(f"Coin holdout access blocked: max date {dmax} > {COIN_TRAIN_CUTOFF}")


def assert_train_dates_us(dates: pd.DatetimeIndex) -> None:
    """Reject any US timestamp beyond TRAIN cutoff or into sealed region (including NaT)."""
    if len(dates) == 0:
        raise ValueError("Empty US date index")
    if bool(pd.isna(dates).any()):
        raise ValueError("US date index contains NaT/null timestamps")
    dmax = pd.Timestamp(dates.max())
    if pd.isna(dmax):
        raise ValueError("US date index max is NaT")
    if dmax.tzinfo is not None:
        dmax = dmax.tz_convert("UTC").tz_localize(None)
    if dmax >= SEALED_START_NAIVE:
        raise ValueError(f"Sealed data access blocked: max date {dmax} >= {SEALED_START}")
    if dmax > US_TRAIN_CUTOFF_TS:
        raise ValueError(f"US holdout access blocked: max date {dmax} > {US_TRAIN_CUTOFF}")


def compute_pit_liquidity_mask(
    qvol_eff: np.ndarray,
    closes_or_tradable: np.ndarray,
    tradable_or_min_qvol: np.ndarray | float | None = None,
    *,
    closes: np.ndarray | None = None,
    tradable_complete: np.ndarray | None = None,
    min_qvol_usd: float = 1_000_000.0,
    window: int = 21,
    min_obs_7d: int = 6,
    delist_day: Sequence[int | None] | None = None,
) -> np.ndarray:
    """Strictly causal point-in-time (PIT) liquidity and tradability mask.

    Supports both:
      - BA_INTERFACE.md positional form:
          compute_pit_liquidity_mask(qvol_eff, tradable, min_qvol_usd, window=21, min_obs_7d=6)
      - Explicit 3-array form (positional or keyword):
          compute_pit_liquidity_mask(qvol_eff, closes, tradable_complete, *, min_qvol_usd=..., delist_day=...)

    For each day d and symbol i, eligible[d, i] depends ONLY on rows <= d:
      1. tradable_complete[d, i] is True, closes[d, i] > 0, qvol_eff[d, i] > 0
      2. Count of positive-volume tradable observations in [d-6 .. d] >= min_obs_7d
      3. Rolling median of positive qvol_eff in [d-window+1 .. d] >= min_qvol_usd
         (when min_qvol_usd > 0; if min_qvol_usd == 0, any positive qvol passes)
      4. Past/current delisted symbols (delist_day[i] is not None and d >= delist_day[i]) are False.
    """
    qvol = np.asarray(qvol_eff, dtype=float)
    if closes is not None and tradable_complete is not None:
        cl = np.asarray(closes, dtype=float)
        tr = np.asarray(tradable_complete, dtype=bool)
    elif (
        isinstance(closes_or_tradable, np.ndarray)
        and closes_or_tradable.dtype == np.bool_
        and (tradable_or_min_qvol is None or np.isscalar(tradable_or_min_qvol))
    ):
        # BA_INTERFACE.md 3-arg signature: (qvol_eff, tradable, min_qvol_usd, ...)
        tr = np.asarray(closes_or_tradable, dtype=bool)
        cl = np.ones_like(qvol, dtype=float)
        if tradable_or_min_qvol is not None:
            min_qvol_usd = float(tradable_or_min_qvol)
    else:
        cl = np.asarray(closes_or_tradable, dtype=float)
        if tradable_or_min_qvol is None:
            raise ValueError("tradable_complete array is required when closes is supplied")
        tr = np.asarray(tradable_or_min_qvol, dtype=bool)

    if qvol.shape != cl.shape or qvol.shape != tr.shape or qvol.ndim != 2:
        raise ValueError(f"Mismatched shapes: qvol={qvol.shape}, cl={cl.shape}, tr={tr.shape}")
    if min_qvol_usd < 0 or window < 1 or min_obs_7d < 1:
        raise ValueError("Invalid PIT liquidity filter parameters")

    active_now = tr & np.isfinite(cl) & (cl > 0.0) & np.isfinite(qvol) & (qvol > 0.0)
    q_clean = pd.DataFrame(np.where(active_now, qvol, np.nan))
    obs_7d = q_clean.rolling(7, min_periods=1).count().to_numpy(dtype=float)
    ok_obs = obs_7d >= float(min_obs_7d)
    if min_qvol_usd <= 0.0:
        mask = active_now & ok_obs
    else:
        med_liq = q_clean.rolling(window, min_periods=min(min_obs_7d, window)).median().to_numpy(dtype=float)
        ok_liq = np.isfinite(med_liq) & (med_liq >= float(min_qvol_usd))
        mask = active_now & ok_obs & ok_liq

    if delist_day is not None:
        if len(delist_day) != qvol.shape[1]:
            raise ValueError(f"delist_day length {len(delist_day)} != n_symbols {qvol.shape[1]}")
        for col, dd in enumerate(delist_day):
            if dd is not None:
                dd_i = int(dd)
                if dd_i < mask.shape[0]:
                    mask[max(0, dd_i) :, col] = False
    return mask


@dataclass(frozen=True)
class CoinUniversePanel:
    """Unified crypto UM panel supporting both survivor_only and with_delisted modes."""
    mode: str                                 # "survivor_only" | "with_delisted"
    symbols: tuple[str, ...]
    index_ms: np.ndarray                      # (T+1,) int64
    dates: pd.DatetimeIndex                   # (T+1,) UTC; last row is liquidation open
    opens: np.ndarray                         # (T+1, N)
    highs: np.ndarray                         # (T, N)
    lows: np.ndarray                          # (T, N)
    closes: np.ndarray                        # (T+1, N)
    volume: np.ndarray                        # (T, N)
    qvol_eff: np.ndarray                      # (T, N)
    settlements: np.ndarray                   # (T+1, 3, N)
    funding: np.ndarray                       # (T, N)
    tradable: np.ndarray                      # (T+1, N) bool
    mark_opens: np.ndarray                    # (T+1, N)
    mark_closes: np.ndarray                   # (T+1, N)
    delist_day: tuple[int | None, ...]        # length N
    is_delisted_symbol: tuple[bool, ...]      # length N
    spot_closes: np.ndarray                   # (T, N) float64, NaN where unavailable
    eligible: np.ndarray                      # (T, N) bool (strictly causal PIT mask)
    btc_idx: int
    min_qvol_usd: float
    provenance: dict[str, Any]

    @property
    def n_complete(self) -> int:
        return int(self.highs.shape[0])

    @property
    def n_symbols(self) -> int:
        return len(self.symbols)

    @property
    def scope_label(self) -> str:
        return "TRAIN_ONLY_NOT_G"

    @property
    def g_eligible(self) -> bool:
        return False

    def copy(self) -> "CoinUniversePanel":
        return CoinUniversePanel(
            mode=self.mode,
            symbols=self.symbols,
            index_ms=self.index_ms.copy(),
            dates=self.dates.copy(),
            opens=self.opens.copy(),
            highs=self.highs.copy(),
            lows=self.lows.copy(),
            closes=self.closes.copy(),
            volume=self.volume.copy(),
            qvol_eff=self.qvol_eff.copy(),
            settlements=self.settlements.copy(),
            funding=self.funding.copy(),
            tradable=self.tradable.copy(),
            mark_opens=self.mark_opens.copy(),
            mark_closes=self.mark_closes.copy(),
            delist_day=self.delist_day,
            is_delisted_symbol=self.is_delisted_symbol,
            spot_closes=self.spot_closes.copy(),
            eligible=self.eligible.copy(),
            btc_idx=self.btc_idx,
            min_qvol_usd=self.min_qvol_usd,
            provenance=dict(self.provenance),
        )


@dataclass(frozen=True)
class UsEtfUniversePanel:
    """Approved 11-ETF US panel (TRAIN <= 2018-10-26, read-only wrap of hx_us.load_panel)."""
    mode: str                                 # "survivor_only"
    symbols: tuple[str, ...]
    dates: pd.DatetimeIndex                   # (T,)
    adj_opens: pd.DataFrame                   # (T, N)
    adj_closes: pd.DataFrame                  # (T, N)
    raw_opens: pd.DataFrame                   # (T, N)
    raw_closes: pd.DataFrame                  # (T, N)
    delisted_panel_available: bool
    provenance: dict[str, Any]
    eligible: np.ndarray | None = None        # optional (T, N) bool mask (used for symbol half-split)

    @property
    def n_complete(self) -> int:
        return int(len(self.adj_closes))

    @property
    def n_symbols(self) -> int:
        return len(self.symbols)

    @property
    def scope_label(self) -> str:
        return "TRAIN_ONLY_NOT_G"

    @property
    def g_eligible(self) -> bool:
        return False

    def copy(self) -> "UsEtfUniversePanel":
        return UsEtfUniversePanel(
            mode=self.mode,
            symbols=self.symbols,
            dates=self.dates.copy(),
            adj_opens=self.adj_opens.copy(),
            adj_closes=self.adj_closes.copy(),
            raw_opens=self.raw_opens.copy(),
            raw_closes=self.raw_closes.copy(),
            delisted_panel_available=self.delisted_panel_available,
            provenance=dict(self.provenance),
            eligible=None if self.eligible is None else self.eligible.copy(),
        )


def _read_npy_header_info(zf: zipfile.ZipFile, member_name: str) -> tuple[tuple[int, ...], np.dtype]:
    """Read ONLY the .npy header (shape, dtype) inside an .npz archive without deserializing array body."""
    with zf.open(member_name, "r") as fh:
        version = npy_format.read_magic(fh)
        if version == (1, 0):
            shape, _fortran, dtype = npy_format.read_array_header_1_0(fh)
        elif version == (2, 0):
            shape, _fortran, dtype = npy_format.read_array_header_2_0(fh)
        else:
            shape, _fortran, dtype = npy_format._read_array_header(fh, version)
        return tuple(int(x) for x in shape), np.dtype(dtype)


def _read_npy_header_shape(zf: zipfile.ZipFile, member_name: str) -> tuple[int, ...]:
    """Read ONLY the .npy header tuple shape inside an .npz archive without deserializing array body."""
    shape, _dtype = _read_npy_header_info(zf, member_name)
    return shape


def _read_npy_int64_index_only(zf: zipfile.ZipFile, member_name: str) -> np.ndarray:
    """Read ONLY a 1D int64 timestamp index array from an .npz archive (never price arrays)."""
    with zf.open(member_name, "r") as fh:
        buf = io.BytesIO(fh.read())
    arr = npy_format.read_array(buf, allow_pickle=False)
    if arr.ndim != 1 or arr.dtype == np.bool_ or not np.issubdtype(arr.dtype, np.integer):
        raise ValueError(f"Expected 1D integer index array in {member_name}, got {arr.shape}/{arr.dtype}")
    return arr.astype(np.int64, copy=False)


def _read_npy_index_as_epoch_ms(zf: zipfile.ZipFile, member_name: str) -> np.ndarray:
    """Read ONLY a date/timestamp index member (never price arrays) and convert to validated epoch-ms int64."""
    if member_name == "dates.npy" or member_name.endswith("_dates.npy"):
        with zf.open(member_name, "r") as fh:
            buf = io.BytesIO(fh.read())
        arr = npy_format.read_array(buf, allow_pickle=False)
        if arr.ndim != 1 or len(arr) == 0:
            raise ValueError(f"Expected non-empty 1D dates array in {member_name}, got {arr.shape}")
        if arr.dtype == np.bool_:
            raise ValueError(f"Boolean dates array rejected in {member_name}")
        if np.issubdtype(arr.dtype, np.integer):
            return _validate_epoch_ms_array(arr, member_name)
        if np.issubdtype(arr.dtype, np.datetime64) or arr.dtype.kind in ("U", "S"):
            ts = pd.to_datetime(arr, utc=True, errors="raise")
            if bool(pd.isna(ts).any()):
                raise ValueError(f"NaT date found in {member_name}")
            ms = ts.as_unit("ms").asi8.astype(np.int64, copy=False)
            return _validate_epoch_ms_array(ms, member_name)
        raise ValueError(f"Unsupported dates dtype in {member_name}: {arr.dtype}")
    return _validate_epoch_ms_array(_read_npy_int64_index_only(zf, member_name), member_name)


def _parse_utc_timestamp(raw: Any, label: str) -> pd.Timestamp:
    """Parse a naive or TZ-aware date string into a UTC Timestamp, rejecting NaT/blank values."""
    text = str(raw).strip()
    if not text:
        raise ValueError(f"Empty timestamp for {label}")
    ts = pd.Timestamp(text)
    if pd.isna(ts):
        raise ValueError(f"Invalid/NaT timestamp for {label}: {raw!r}")
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def _discover_index_members(names: set[str], explicit_index_members: tuple[str, ...]) -> tuple[str, ...]:
    """Combine explicit index_members with any auto-discovered timestamp/date index members in the NPZ."""
    discovered = sorted(
        n
        for n in names
        if n.endswith(".npy")
        and (
            n == "index_ms.npy"
            or n.endswith("_index_ms.npy")
            or "index_ms" in n
            or n == "dates.npy"
            or n.endswith("_dates.npy")
        )
    )
    return tuple(dict.fromkeys((*explicit_index_members, *discovered)))


def _paired_member_for_index(
    im: str,
    names: set[str],
    shape_member: str,
    index_shape_map: dict[str, str] | None,
) -> str:
    if index_shape_map and im in index_shape_map:
        return index_shape_map[im]
    if im.endswith("_index_ms.npy"):
        cand = f"{im[:-len('_index_ms.npy')]}_closes.npy"
        if cand in names:
            return cand
    if im.endswith("_dates.npy"):
        cand = f"{im[:-len('_dates.npy')]}_closes.npy"
        if cand in names:
            return cand
    return shape_member


def _validate_npz_zip_partial(
    zf: zipfile.ZipFile,
    npz_name: str,
    *,
    cutoff_val: int,
    sealed_val: int,
    expected_rows: int | None,
    shape_member: str,
    required_members: tuple[str, ...],
    index_members: tuple[str, ...],
    index_shape_map: dict[str, str] | None,
) -> tuple[list[str], dict[str, tuple[tuple[int, ...], str]], dict[str, np.ndarray], int | None]:
    """Validate ZIP directory, date axes FIRST (0 price bytes touched), then .npy headers only."""
    # Step 1: ZIP Central Directory checks (0 member bytes read)
    namelist = zf.namelist()
    names = set(namelist)
    if len(namelist) != len(names):
        seen: set[str] = set()
        dups: set[str] = set()
        for entry in namelist:
            if entry in seen:
                dups.add(entry)
            seen.add(entry)
        raise ValueError(f"Duplicate ZIP entries in {npz_name}: {sorted(dups)}")

    if not shape_member or shape_member not in names:
        raise ValueError(f"Missing required price member {shape_member!r} in {npz_name}")
    for req in required_members:
        if req not in names:
            raise ValueError(f"Missing required member {req!r} in {npz_name}")
    for im in index_members:
        if im not in names:
            raise ValueError(f"Missing required timestamp index {im} in {npz_name}")

    effective_index_members = _discover_index_members(names, index_members)

    # Step 2: Date-axis members FIRST (reads ONLY date-axis members; 0 price bytes read!)
    index_arrays: dict[str, np.ndarray] = {}
    max_ms: int | None = None
    for im in effective_index_members:
        idx_arr = _read_npy_index_as_epoch_ms(zf, im)
        if len(idx_arr) > 1 and not bool(np.all(np.diff(idx_arr) > 0)):
            raise ValueError(f"Date index {im} in {npz_name} is not strictly increasing and unique")
        im_max = int(idx_arr[-1])
        if im_max >= sealed_val:
            raise ValueError(f"Sealed timestamp in {npz_name}:{im}: {im_max} >= {sealed_val}")
        if im_max > cutoff_val:
            raise ValueError(f"Holdout timestamp in {npz_name}:{im}: {im_max} > {cutoff_val}")
        index_arrays[im] = idx_arr
        max_ms = im_max if max_ms is None else max(max_ms, im_max)

    # Step 3: .npy header checks ONLY (shape & non-object dtype; array bodies are never deserialized)
    member_headers: dict[str, tuple[tuple[int, ...], str]] = {}

    def _check_header(member: str) -> tuple[int, ...]:
        if member in member_headers:
            return member_headers[member][0]
        if member not in names:
            raise ValueError(f"Missing member {member!r} in {npz_name}")
        shape, dtype = _read_npy_header_info(zf, member)
        if dtype.kind == "O" or dtype.hasobject:
            raise ValueError(f"Refusing object-dtype member {member!r} in {npz_name}: {dtype}")
        if len(shape) < 1 or any(dim <= 0 for dim in shape):
            raise ValueError(f"Invalid shape for {member} in {npz_name}: {shape}")
        member_headers[member] = (shape, str(dtype))
        return shape

    base_shape = _check_header(shape_member)
    if expected_rows is not None and base_shape[0] != expected_rows:
        raise ValueError(
            f"Row count mismatch in {npz_name}:{shape_member}: {base_shape[0]} != {expected_rows}"
        )

    paired_by_index: dict[str, str] = {}
    family_rows: dict[str, int] = {}
    for im in effective_index_members:
        paired = _paired_member_for_index(im, names, shape_member, index_shape_map)
        paired_by_index[im] = paired
        pshape = _check_header(paired)
        if len(index_arrays[im]) != pshape[0]:
            raise ValueError(
                f"Date index length mismatch in {npz_name}:{im}: "
                f"{len(index_arrays[im])} != {paired} rows ({pshape[0]})"
            )
        if "_" in paired:
            pfx = paired.split("_", 1)[0] + "_"
            family_rows[pfx] = pshape[0]

    for req in required_members:
        rshape = _check_header(req)
        exp_req_rows = base_shape[0]
        if "_" in req:
            pfx = req.split("_", 1)[0] + "_"
            if pfx in family_rows:
                exp_req_rows = family_rows[pfx]
        if rshape[0] != exp_req_rows:
            raise ValueError(
                f"Row count mismatch for required member {req!r} in {npz_name}: "
                f"{rshape[0]} != expected {exp_req_rows}"
            )

    return namelist, member_headers, index_arrays, max_ms


@dataclass(frozen=True)
class VerifiedNpzArchive:
    """Immutable bundle binding verified NPZ and metadata bytes directly to deserialization (no TOCTOU)."""
    npz_path: Path
    meta_path: Path
    npz_bytes: bytes
    meta_bytes: bytes
    npz_sha256: str
    meta_sha256: str
    npz_size: int
    meta: dict[str, Any]
    max_ms: int

    def open_npz(self) -> Any:
        """Deserialize strictly from the already-verified in-memory bytes (never re-opens disk)."""
        return np.load(io.BytesIO(self.npz_bytes), allow_pickle=False)

    def summary(self) -> dict[str, Any]:
        return {
            "npz_sha256": self.npz_sha256,
            "npz_size": self.npz_size,
            "meta_sha256": self.meta_sha256,
            "max_ms": self.max_ms,
        }


def _zip_local_compressed_size(extra: bytes, size: int, uncompressed: int) -> int:
    """Resolve the local ZIP64 size NumPy writes even in small archives."""
    if size != 0xffffffff:
        return size
    while len(extra) >= 4:
        field, length = struct.unpack_from("<HH", extra)
        if length > len(extra) - 4:
            break
        if field == 1:
            start = 8 if uncompressed == 0xffffffff else 0
            if length >= start + 8:
                return struct.unpack_from("<Q", extra, 4 + start)[0]
            break
        extra = extra[4 + length:]
    raise ValueError("Invalid NPZ local ZIP64 size")


def _check_zip_local_layout(handle, offset: int, count: int) -> None:
    """Locate the real directory by skipping local payloads before any directory probe."""
    header = struct.Struct("<4s5H3L2H")
    position = 0
    for _ in range(count):
        if position + header.size > offset:
            raise ValueError("NPZ local header overlaps central directory")
        handle.seek(position)
        raw = handle.read(header.size)
        if len(raw) != header.size:
            raise ValueError("Incomplete NPZ local header")
        signature, _, flags, _, _, _, _, size, uncompressed, name_len, extra_len = header.unpack(raw)
        data_start = position + header.size + name_len + extra_len
        if signature != b"PK\x03\x04" or flags & 8 or data_start > offset:
            raise ValueError("Invalid NPZ local header or missing inline sizes")
        if size == 0xffffffff:
            handle.seek(data_start - extra_len)
            size = _zip_local_compressed_size(handle.read(extra_len), size, uncompressed)
        position = data_start + size
    if position != offset:
        raise ValueError("NPZ central directory does not follow the local member extents")


def require_comment_free_npz(handle) -> None:
    """Validate NPZ metadata without reading data payloads before ZIP discovery."""
    footer = struct.Struct("<4s4H2LH")
    if handle.seek(0, os.SEEK_END) < footer.size:
        raise ValueError("NPZ is missing its ZIP footer")
    handle.seek(-footer.size, os.SEEK_END)
    raw = handle.read(footer.size)
    if len(raw) != footer.size:
        raise ValueError("NPZ ZIP footer changed during verification")
    signature, disk, dir_disk, disk_count, count, size, offset, comment = footer.unpack(raw)
    if (signature != b"PK\x05\x06" or comment or disk or dir_disk or disk_count != count
            or not 0 < count < 0xffff or 0xffffffff in (size, offset)
            or size < count * 46 or size + offset != handle.tell() - footer.size):
        raise ValueError("NPZ requires a single-disk ZIP with an adjacent, comment-free directory")
    _check_zip_local_layout(handle, offset, count)
    handle.seek(offset)
    if handle.read(4) != b"PK\x01\x02":
        raise ValueError("NPZ central-directory signature is missing")


def verify_and_capture_npz(
    *,
    npz_path: Path,
    meta_path: Path,
    expected_sha: str | None = None,
    expected_size: int | None = None,
    expected_meta_sha: str | None = None,
    expected_meta_size: int | None = None,
    cutoff_ms: int = COIN_TRAIN_CUTOFF_MS,
    sealed_ms: int = SEALED_START_MS,
    expected_rows: int | None = None,
    shape_member: str = "closes.npy",
    required_members: tuple[str, ...] = (),
    index_members: tuple[str, ...] = (),
    index_shape_map: dict[str, str] | None = None,
) -> VerifiedNpzArchive:
    """Fail-closed pre-load integrity, unit, axis & TRAIN boundary check binding verified bytes.

    Partial-read guarantee (SA6):
      1. Metadata raw bytes are read ONCE and checked against cutoff_ms/sealed_ms.
      2. NPZ is opened ONCE as a single file handle; ZIP directory, date-axis members, and .npy headers
         are partially read and validated BEFORE reading full file bytes (0 price payload bytes read
         when a holdout/sealed timestamp is present).
      3. Only after passing all boundary/header checks are full bytes captured from the SAME open fd,
         SHA-256 verified, and cross-checked in memory against TOCTOU mutation.
    """
    cutoff_val = _validate_epoch_ms_scalar(cutoff_ms, "cutoff_ms")
    sealed_val = _validate_epoch_ms_scalar(sealed_ms, "sealed_ms")
    if cutoff_val >= sealed_val:
        raise ValueError(f"Invalid boundary configuration: cutoff_ms={cutoff_val} >= sealed_ms={sealed_val}")
    if cutoff_val > COIN_TRAIN_CUTOFF_MS:
        raise ValueError(f"Refusing weakened cutoff_ms={cutoff_val} > {COIN_TRAIN_CUTOFF_MS}")
    if sealed_val > SEALED_START_MS:
        raise ValueError(f"Refusing weakened sealed_ms={sealed_val} > {SEALED_START_MS}")
    cutoff_ts = pd.Timestamp(cutoff_val, unit="ms", tz="UTC")
    sealed_ts = pd.Timestamp(sealed_val, unit="ms", tz="UTC")

    npz_path = require_within_trading_data(npz_path)
    meta_path = require_within_trading_data(meta_path)
    if not npz_path.is_file() or not meta_path.is_file():
        raise FileNotFoundError(f"Missing coin input file: {npz_path} or {meta_path}")

    # Read metadata raw bytes ONCE (preserves exact CRLF/LF digest & size pins)
    meta_bytes = meta_path.read_bytes()
    meta_sha = sha256(meta_bytes).hexdigest()
    if expected_meta_size is not None and len(meta_bytes) != expected_meta_size:
        raise ValueError(f"Meta size mismatch for {meta_path.name}: {len(meta_bytes)} != {expected_meta_size}")
    if expected_meta_sha is not None and meta_sha != expected_meta_sha:
        raise ValueError(
            f"Meta SHA-256 mismatch for {meta_path.name}: {meta_sha[:12]} != {expected_meta_sha[:12]}"
        )
    meta = json.loads(meta_bytes.decode("utf-8"))
    if not isinstance(meta, dict):
        raise ValueError(f"Expected JSON object in {meta_path.name}")

    meta_max_ms: int | None = None
    if "last_open_ms" in meta:
        last_open_ms = _validate_epoch_ms_scalar(meta["last_open_ms"], f"{meta_path.name}:last_open_ms")
        if last_open_ms >= sealed_val:
            raise ValueError(f"Sealed data blocked in meta {meta_path.name}: {last_open_ms} >= {sealed_val}")
        if last_open_ms > cutoff_val:
            raise ValueError(f"Holdout data blocked in meta {meta_path.name}: {last_open_ms} > {cutoff_val}")
        meta_max_ms = last_open_ms
    if "last_price_date" in meta:
        lp = _parse_utc_timestamp(meta["last_price_date"], f"{meta_path.name}:last_price_date")
        if lp >= sealed_ts:
            raise ValueError(f"Sealed last_price_date in {meta_path.name}: {meta['last_price_date']}")
        if lp > cutoff_ts:
            raise ValueError(f"Post-cutoff last_price_date in {meta_path.name}: {meta['last_price_date']}")
        lp_ms = _timestamp_to_epoch_ms(lp)
        meta_max_ms = lp_ms if meta_max_ms is None else max(meta_max_ms, lp_ms)
    if "archive_month_max" in meta and meta["archive_month_max"] is not None:
        am_ts = _parse_utc_timestamp(f"{meta['archive_month_max']}-01", f"{meta_path.name}:archive_month_max")
        if am_ts >= sealed_ts or am_ts > cutoff_ts:
            raise ValueError(
                f"Post-cutoff archive_month_max in {meta_path.name}: {meta['archive_month_max']}"
            )
    for sym, sm in (meta.get("symbol_meta") or {}).items():
        ld = sm.get("last_date")
        if ld is not None:
            ts = _parse_utc_timestamp(ld, f"{meta_path.name}:symbol_meta.{sym}.last_date")
            if ts >= sealed_ts or ts > cutoff_ts:
                raise ValueError(f"Post-cutoff symbol_meta date for {sym} in {meta_path.name}: {ld}")

    # Open NPZ ONCE: validate size, ZIP directory, date-axis members FIRST, then .npy headers;
    # capture full bytes from the SAME open fd ONLY after all boundary/header checks pass.
    with npz_path.open("rb", buffering=0) as fh:
        stat_size = os.fstat(fh.fileno()).st_size
        if expected_size is not None and stat_size != expected_size:
            raise ValueError(f"Size mismatch for {npz_path.name}: {stat_size} != {expected_size}")
        require_comment_free_npz(fh)
        with zipfile.ZipFile(fh, "r") as zf:
            namelist1, headers1, idx1, max_ms = _validate_npz_zip_partial(
                zf,
                npz_path.name,
                cutoff_val=cutoff_val,
                sealed_val=sealed_val,
                expected_rows=expected_rows,
                shape_member=shape_member,
                required_members=required_members,
                index_members=index_members,
                index_shape_map=index_shape_map,
            )
            if not idx1 and meta_max_ms is None:
                raise ValueError(f"Missing date boundary metadata in {meta_path.name} with no index_members")

        # All date-axis and header boundary checks passed -> capture full bytes from the SAME open fd
        fh.seek(0)
        raw_bytes = fh.read()

    actual_size = len(raw_bytes)
    actual_sha = sha256(raw_bytes).hexdigest()
    if actual_size != stat_size or (expected_size is not None and actual_size != expected_size):
        raise ValueError(
            f"Size mismatch for {npz_path.name}: {actual_size} != {expected_size if expected_size is not None else stat_size}"
        )
    if expected_sha is not None and actual_sha != expected_sha:
        raise ValueError(f"SHA-256 mismatch for {npz_path.name}: {actual_sha[:12]} != {expected_sha[:12]}")

    # In-memory consistency check (0 disk I/O) defending against in-place inode overwrite TOCTOU
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf_mem:
        namelist2, headers2, idx2, max_ms2 = _validate_npz_zip_partial(
            zf_mem,
            npz_path.name,
            cutoff_val=cutoff_val,
            sealed_val=sealed_val,
            expected_rows=expected_rows,
            shape_member=shape_member,
            required_members=required_members,
            index_members=index_members,
            index_shape_map=index_shape_map,
        )
    if (
        namelist2 != namelist1
        or headers2 != headers1
        or max_ms2 != max_ms
        or set(idx2.keys()) != set(idx1.keys())
        or any(not np.array_equal(idx2[k], idx1[k]) for k in idx1)
    ):
        raise ValueError(f"TOCTOU modification detected while capturing {npz_path.name}")

    if max_ms is None:
        if meta_max_ms is None:
            raise ValueError(f"Unable to verify date boundary for {npz_path.name}")
        max_ms = meta_max_ms
    return VerifiedNpzArchive(
        npz_path=npz_path,
        meta_path=meta_path,
        npz_bytes=raw_bytes,
        meta_bytes=meta_bytes,
        npz_sha256=actual_sha,
        meta_sha256=meta_sha,
        npz_size=actual_size,
        meta=meta,
        max_ms=int(max_ms),
    )


def verify_npz_boundary_pre_load(
    *,
    npz_path: Path,
    meta_path: Path,
    expected_sha: str | None = None,
    expected_size: int | None = None,
    expected_meta_sha: str | None = None,
    expected_meta_size: int | None = None,
    cutoff_ms: int = COIN_TRAIN_CUTOFF_MS,
    sealed_ms: int = SEALED_START_MS,
    expected_rows: int | None = None,
    shape_member: str = "closes.npy",
    required_members: tuple[str, ...] = (),
    index_members: tuple[str, ...] = (),
    index_shape_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Fail-closed pre-load integrity & TRAIN boundary check BEFORE deserializing any price array."""
    archive = verify_and_capture_npz(
        npz_path=npz_path,
        meta_path=meta_path,
        expected_sha=expected_sha,
        expected_size=expected_size,
        expected_meta_sha=expected_meta_sha,
        expected_meta_size=expected_meta_size,
        cutoff_ms=cutoff_ms,
        sealed_ms=sealed_ms,
        expected_rows=expected_rows,
        shape_member=shape_member,
        required_members=required_members,
        index_members=index_members,
        index_shape_map=index_shape_map,
    )
    return archive.summary()


def _verify_coin_inputs_and_capture(root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Verify all pinned D1 + C1 coin TRAIN snapshots ONCE and retain exact verified bytes (no TOCTOU)."""
    root = require_within_trading_data(root)
    d1_meta_path = require_within_trading_data(root / "d1_panel_20261206.json")
    d1_npz_path = require_within_trading_data(root / "d1_daily_panels_20261206.npz")

    # 1. Verify D1 meta + npz ONCE and capture verified bytes
    d1_meta_exp_sz, d1_meta_exp_sha = PINNED_COIN_INPUTS["d1_panel_20261206.json"]
    d1_exp_sz, d1_exp_sha = PINNED_COIN_INPUTS["d1_daily_panels_20261206.npz"]
    d1_archive = verify_and_capture_npz(
        npz_path=d1_npz_path,
        meta_path=d1_meta_path,
        expected_sha=d1_exp_sha,
        expected_size=d1_exp_sz,
        expected_meta_sha=d1_meta_exp_sha,
        expected_meta_size=d1_meta_exp_sz,
        expected_rows=1096,
        shape_member="um_closes.npy",
        required_members=("um_opens.npy", "um_closes.npy", "spot_opens.npy", "spot_closes.npy"),
        index_members=("um_index_ms.npy", "spot_index_ms.npy"),
        index_shape_map={"um_index_ms.npy": "um_closes.npy", "spot_index_ms.npy": "spot_closes.npy"},
    )

    # 2. Verify C1 UM & Spot cache metadata + NPZ ONCE and capture verified bytes
    universes = C1.discover_binance_universes()
    c1_archives: dict[str, VerifiedNpzArchive] = {}
    c1_infos: dict[str, dict[str, Any]] = {}
    c1_extras: dict[str, tuple[str, ...]] = {}
    day_ms = 86_400_000
    for kind, used_syms, start_ms in (
        ("um", C1.USED_UM_SYMBOLS, int(C1.START_UM)),
        ("spot", C1.USED_SPOT_SYMBOLS, int(C1.START_SPOT)),
    ):
        extra = tuple(s for s in universes[f"all_{kind}"] if s not in used_syms)
        c1_extras[kind] = extra
        tag = C1._cache_key(kind, extra, False)
        rel_meta = f"cache/c1_oos/c1_panel_{kind}_{tag}.meta.json"
        rel_npz = f"cache/c1_oos/c1_panel_{kind}_{tag}.npz"
        meta_p = require_within_trading_data(root / rel_meta)
        npz_p = require_within_trading_data(root / rel_npz)
        if rel_meta not in PINNED_COIN_INPUTS or rel_npz not in PINNED_COIN_INPUTS:
            raise ValueError(f"Unpinned C1 {kind} cache path: {rel_npz}")
        exp_m_sz, exp_m_sha = PINNED_COIN_INPUTS[rel_meta]
        exp_n_sz, exp_n_sha = PINNED_COIN_INPUTS[rel_npz]
        expected_rows = (int(C1.LAST_OPEN) - start_ms) // day_ms + 1
        arch = verify_and_capture_npz(
            npz_path=npz_p,
            meta_path=meta_p,
            expected_sha=exp_n_sha,
            expected_size=exp_n_sz,
            expected_meta_sha=exp_m_sha,
            expected_meta_size=exp_m_sz,
            expected_rows=expected_rows,
            shape_member="closes.npy",
            required_members=("opens.npy", "closes.npy", "tradable.npy"),
        )
        c1_archives[kind] = arch
        info = arch.summary()
        info["rel_npz"] = rel_npz
        c1_infos[kind] = info

    max_ms = max(d1_archive.max_ms, c1_archives["um"].max_ms, c1_archives["spot"].max_ms)
    max_date_str = str(pd.Timestamp(max_ms, unit="ms", tz="UTC").date())
    summary = {
        "pre_load_verified": True,
        "max_verified_ms": max_ms,
        "max_verified_date": max_date_str,
        "d1": d1_archive.summary(),
        "c1_um": c1_infos["um"],
        "c1_spot": c1_infos["spot"],
    }
    captured = {
        "d1": d1_archive,
        "c1_um": c1_archives["um"],
        "c1_spot": c1_archives["spot"],
        "universes": universes,
        "extras": c1_extras,
    }
    return summary, captured


def verify_coin_inputs_pre_load(root: Path) -> dict[str, Any]:
    """Verify all pinned D1 + C1 coin TRAIN snapshots BEFORE deserializing any price array."""
    summary, _captured = _verify_coin_inputs_and_capture(root)
    return summary


def _assemble_cr2_arrays_from_verified(
    d1_archive: VerifiedNpzArchive,
    c1_um_archive: VerifiedNpzArchive,
    cohort_um: tuple[str, ...],
    extra_um: tuple[str, ...],
    root: Path,
) -> tuple[dict[str, Any], pd.DataFrame, dict[str, str]]:
    """Deserialize D1 + C1 UM strictly from verified in-memory bytes (reproduces CR2_panel with zero re-open)."""
    meta = d1_archive.meta
    if meta.get("last_price_date") != COIN_PANEL_LAST_CLOSE or meta.get("archive_month_max") != "2023-10":
        raise ValueError("Unexpected D1 provenance")
    provenance = c1_um_archive.meta
    if (
        provenance.get("symbols") != list(extra_um)
        or provenance.get("last_open_ms") != C1.LAST_OPEN
        or provenance.get("bridge_kline_gaps_with_mark")
        or len(cohort_um) != 35
    ):
        raise ValueError("Unexpected local UM roster or C1 provenance")

    dates = pd.date_range(CR2_panel.FIRST, CR2_panel.STOP, tz="UTC")
    index = dates.as_unit("ms").asi8.copy()
    n = len(index) - 1
    with d1_archive.open_npz() as d, c1_um_archive.open_npz() as c:
        if not np.array_equal(d["um_index_ms"], index):
            raise ValueError("D1 grid mismatch")
        symbols = tuple(str(s) for s in d["um_symbols"]) + tuple(extra_um)
        if set(symbols) != set(cohort_um) | set(meta["cohorts"]["um"]) or len(set(symbols)) != len(symbols):
            raise ValueError("Duplicate or missing UM contract")
        arrays = {
            key: np.concatenate((d[f"um_{key}"][:n], c[key][:n]), axis=-1)
            for key in CR2_panel.FIELDS
        }
        final = np.where(arrays["tradable"][-1], arrays["closes"][-1], arrays["mark_closes"][-1])
        for key in ("opens", "closes", "mark_opens", "mark_closes"):
            arrays[key] = np.vstack((arrays[key], final))
        arrays["settlements"] = np.concatenate((arrays["settlements"], np.zeros_like(arrays["settlements"][:1])))
        valid = np.vstack((arrays.pop("tradable"), np.zeros((1, len(symbols)), dtype=bool)))
        end_days = tuple(None if int(i) < 0 else int(i) for i in d["um_delist_day"]) + (None,) * len(extra_um)
        mark_opens, mark_closes = arrays.pop("mark_opens"), arrays.pop("mark_closes")
        spot_grid = d["spot_index_ms"]
        offset = int(np.searchsorted(spot_grid, index[0]))
        if not np.array_equal(spot_grid[offset : offset + n + 1], index):
            raise ValueError("D1 spot grid does not cover the UM calendar")
        spot = pd.DataFrame(d["spot_closes"][offset : offset + n], columns=d["spot_symbols"]).reindex(columns=symbols)

    for prices in (mark_opens, mark_closes):
        prices[:] = pd.DataFrame(prices).ffill().to_numpy()

    assembled = {
        "dates": dates,
        "index_ms": index,
        "symbols": symbols,
        "arrays": arrays,
        "tradable": valid,
        "mark_opens": mark_opens,
        "mark_closes": mark_closes,
        "delist_day": end_days,
        "injected": tuple(meta["cohorts"]["um"]),
    }
    sources = {
        str(d1_archive.npz_path.relative_to(root)): d1_archive.npz_sha256,
        str(d1_archive.meta_path.relative_to(root)): d1_archive.meta_sha256,
        str(c1_um_archive.npz_path.relative_to(root)): c1_um_archive.npz_sha256,
        str(c1_um_archive.meta_path.relative_to(root)): c1_um_archive.meta_sha256,
    }
    return assembled, spot, sources


def _load_extended_spot_closes(
    um_symbols: tuple[str, ...],
    um_index_ms: np.ndarray,
    d1_spot_df: pd.DataFrame,
    pre_verified_spot: VerifiedNpzArchive | dict[str, Any] | None = None,
    *,
    extra_spot: tuple[str, ...] | None = None,
) -> tuple[np.ndarray, dict[str, str]]:
    """Align D1 spot (64 syms) + C1 OOS spot (25 syms) strictly <= 2023-10-31 onto UM grid (no re-open)."""
    n_complete = len(um_index_ms) - 1
    spot_df = d1_spot_df.copy()
    spot_df.index = um_index_ms[:-1]
    extra_sources: dict[str, str] = {}

    if extra_spot is None:
        cohort_spot = C1.discover_binance_universes()["all_spot"]
        extra_spot = tuple(s for s in cohort_spot if s not in C1.USED_SPOT_SYMBOLS)

    verified_arch: VerifiedNpzArchive | None = None
    if isinstance(pre_verified_spot, VerifiedNpzArchive):
        verified_arch = pre_verified_spot
    else:
        tag = C1._cache_key("spot", extra_spot, False)
        c1_spot_npz = require_within_trading_data(C1.c1_cache_dir() / f"c1_panel_spot_{tag}.npz")
        c1_spot_meta = require_within_trading_data(C1.c1_cache_dir() / f"c1_panel_spot_{tag}.meta.json")
        if c1_spot_npz.is_file() and c1_spot_meta.is_file():
            verified_arch = verify_and_capture_npz(
                npz_path=c1_spot_npz,
                meta_path=c1_spot_meta,
                cutoff_ms=COIN_TRAIN_CUTOFF_MS,
                sealed_ms=SEALED_START_MS,
                required_members=("opens.npy", "closes.npy", "tradable.npy"),
            )

    if verified_arch is not None:
        meta = verified_arch.meta
        if meta.get("symbols") == list(extra_spot) and meta.get("last_open_ms") == C1.LAST_OPEN:
            with verified_arch.open_npz() as cspot:
                sp_cl = cspot["closes"][:-1]
                sp_tr = cspot["tradable"][:-1]
                n_sp_total = int(cspot["closes"].shape[0])
                day_ms = 86_400_000
                sp_idx = int(C1.LAST_OPEN) - np.arange(n_sp_total - 1, -1, -1, dtype=np.int64) * day_ms
                if int(sp_idx.max()) > COIN_TRAIN_CUTOFF_MS or int(sp_idx.max()) >= SEALED_START_MS:
                    raise ValueError("C1 spot index exceeded TRAIN cutoff")
                offset = int(np.searchsorted(sp_idx, um_index_ms[0]))
                if offset + n_complete <= len(sp_idx) - 1 and np.array_equal(
                    sp_idx[offset : offset + n_complete], um_index_ms[:-1]
                ):
                    for col_i, sym in enumerate(extra_spot):
                        if sym in um_symbols and (sym not in spot_df.columns or spot_df[sym].isna().all()):
                            vals = np.where(
                                sp_tr[offset : offset + n_complete, col_i],
                                sp_cl[offset : offset + n_complete, col_i],
                                np.nan,
                            )
                            spot_df[sym] = vals
            root = trading_data_root()
            extra_sources[str(verified_arch.npz_path.relative_to(root))] = verified_arch.npz_sha256

    aligned = spot_df.reindex(columns=um_symbols).to_numpy(dtype=float)
    aligned = np.where(np.isfinite(aligned) & (aligned > 0.0), aligned, np.nan)
    return aligned, extra_sources


def _verify_delisted_manifest(root: Path, d1_meta_or_path: dict[str, Any] | Path) -> dict[str, Any]:
    """Verify trading_data/external/crypto/binance_delisted/MANIFEST.csv matches verified D1 metadata."""
    delist_manifest = require_within_trading_data(
        root / "external/crypto/binance_delisted/MANIFEST.csv"
    )
    if not delist_manifest.is_file():
        raise FileNotFoundError(f"Missing Binance delisted manifest: {delist_manifest}")
    actual_sha = sha256(delist_manifest.read_bytes()).hexdigest()
    meta = (
        d1_meta_or_path
        if isinstance(d1_meta_or_path, dict)
        else json.loads(d1_meta_or_path.read_text(encoding="utf-8"))
    )
    expected_sha = meta.get("manifest_sha256")
    if actual_sha != expected_sha:
        raise ValueError(
            f"binance_delisted/MANIFEST.csv SHA mismatch: {actual_sha[:12]} != {str(expected_sha)[:12]}"
        )
    if meta.get("last_price_date") != COIN_PANEL_LAST_CLOSE or meta.get("archive_month_max") != "2023-10":
        raise ValueError("Unexpected D1 archive month / last_price_date")
    return {
        "binance_delisted_manifest": str(delist_manifest.relative_to(root)),
        "binance_delisted_manifest_sha256": actual_sha,
        "verified_archives": int(meta.get("verified_archives", 0)),
        "last_price_date": meta["last_price_date"],
    }


def load_coin_universe(
    mode: str = "with_delisted",
    *,
    min_qvol_usd: float = 1_000_000.0,
    liq_window: int = 21,
    min_obs_7d: int = 6,
) -> CoinUniversePanel:
    """Load TRAIN-only Binance UM coin universe in survivor_only or with_delisted mode.

    Both modes share the exact same UTC calendar (2020-11-01..2023-10-31 complete days +
    2023-11-01 liquidation row), enabling exact apples-to-apples paired survivorship comparison.
    Every snapshot is read and hash/boundary-verified ONCE and deserialized directly from the
    verified byte buffer (zero TOCTOU re-opening).
    """
    if mode not in VALID_COIN_MODES:
        raise ValueError(f"Unsupported coin universe mode: {mode!r} (expected {VALID_COIN_MODES})")
    root = trading_data_root()
    preload_info, captured = _verify_coin_inputs_and_capture(root)
    d1_archive: VerifiedNpzArchive = captured["d1"]
    c1_um_archive: VerifiedNpzArchive = captured["c1_um"]
    c1_spot_archive: VerifiedNpzArchive = captured["c1_spot"]
    manifest_info = _verify_delisted_manifest(root, d1_archive.meta)

    assembled, spot_df, sources = _assemble_cr2_arrays_from_verified(
        d1_archive,
        c1_um_archive,
        tuple(captured["universes"]["all_um"]),
        captured["extras"]["um"],
        root,
    )
    assert_train_dates_coin(assembled["dates"])

    delisted_set = set(assembled["injected"])
    all_symbols = tuple(assembled["symbols"])
    spot_full, spot_sources = _load_extended_spot_closes(
        all_symbols,
        assembled["index_ms"],
        spot_df,
        pre_verified_spot=c1_spot_archive,
        extra_spot=captured["extras"]["spot"],
    )
    sources.update(spot_sources)

    if mode == "survivor_only":
        keep_idx = np.array([i for i, s in enumerate(all_symbols) if s not in delisted_set], dtype=int)
    else:
        keep_idx = np.arange(len(all_symbols), dtype=int)

    symbols = tuple(all_symbols[i] for i in keep_idx)
    if "BTCUSDT" not in symbols:
        raise ValueError("BTCUSDT missing from coin universe")
    btc_idx = symbols.index("BTCUSDT")

    arr = assembled["arrays"]
    opens = arr["opens"][:, keep_idx].copy()
    highs = arr["highs"][:, keep_idx].copy()
    lows = arr["lows"][:, keep_idx].copy()
    closes = arr["closes"][:, keep_idx].copy()
    volume = arr["volume"][:, keep_idx].copy()
    qvol_eff = arr["qvol_eff"][:, keep_idx].copy()
    settlements = arr["settlements"][:, :, keep_idx].copy()
    funding = arr["funding"][:, keep_idx].copy()
    tradable = assembled["tradable"][:, keep_idx].copy()
    mark_opens = assembled["mark_opens"][:, keep_idx].copy()
    mark_closes = assembled["mark_closes"][:, keep_idx].copy()
    delist_day = tuple(assembled["delist_day"][i] for i in keep_idx)
    is_delisted_symbol = tuple(symbols[k] in delisted_set for k in range(len(symbols)))
    spot_closes = spot_full[:, keep_idx].copy()

    eligible = compute_pit_liquidity_mask(
        qvol_eff,
        closes[:-1],
        tradable[:-1],
        min_qvol_usd=min_qvol_usd,
        window=liq_window,
        min_obs_7d=min_obs_7d,
        delist_day=delist_day,
    )
    spot_missing = [symbols[i] for i in range(len(symbols)) if not np.isfinite(spot_closes[:, i]).any()]
    dates_out = assembled["dates"]

    provenance = {
        "interface_version": INTERFACE_VERSION,
        "mode": mode,
        "train_cutoff": COIN_TRAIN_CUTOFF,
        "panel_start": str(dates_out[0].date()),
        "panel_last_complete_close": str(dates_out[-2].date()),
        "panel_liquidation_open": str(dates_out[-1].date()),
        "n_symbols": len(symbols),
        "n_survivor_symbols": sum(not x for x in is_delisted_symbol),
        "n_delisted_symbols": sum(is_delisted_symbol),
        "n_spot_basis_covered": int(np.isfinite(spot_closes).any(axis=0).sum()),
        "spot_basis_missing_symbols": spot_missing,
        "min_qvol_usd": float(min_qvol_usd),
        "liq_window": int(liq_window),
        "min_obs_7d": int(min_obs_7d),
        "pre_load_verified": True,
        "verified_bytes_bound_no_toctou": True,
        "pre_load_max_verified_date": preload_info["max_verified_date"],
        "population_scope": (
            "partial_delisted_cohort_not_full_exchange"
            if mode == "with_delisted"
            else "survivor_only_local_subset"
        ),
        "full_exchange_pit_verified": False,
        "delist_settlement_price_proxy": "last_observed_kline_close_unverified_official_settlement",
        "final_liquidation_row_policy": "synthetic_prev_close_zero_00utc_funding_from_CR2_panel",
        "delisted_manifest": manifest_info,
        "sources_sha256": sources,
    }
    return CoinUniversePanel(
        mode=mode,
        symbols=symbols,
        index_ms=assembled["index_ms"].copy(),
        dates=dates_out.copy(),
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        volume=volume,
        qvol_eff=qvol_eff,
        settlements=settlements,
        funding=funding,
        tradable=tradable,
        mark_opens=mark_opens,
        mark_closes=mark_closes,
        delist_day=delist_day,
        is_delisted_symbol=is_delisted_symbol,
        spot_closes=spot_closes,
        eligible=eligible,
        btc_idx=btc_idx,
        min_qvol_usd=float(min_qvol_usd),
        provenance=provenance,
    )


def load_us_etf_universe(mode: str = "survivor_only") -> UsEtfUniversePanel:
    """Load approved 11-ETF US TRAIN panel (<= 2018-10-26) via frozen hx_us.load_panel."""
    if mode not in VALID_US_MODES:
        raise ValueError(f"Unsupported US ETF mode: {mode!r} (expected {VALID_US_MODES})")
    _ = trading_data_root()
    raw_o, raw_c, adj_o, adj_c, qa = hx_us.load_panel()
    assert_train_dates_us(adj_c.index)
    assert_train_dates_us(adj_o.index)
    symbols = tuple(str(c) for c in adj_c.columns)
    provenance = {
        "interface_version": INTERFACE_VERSION,
        "mode": mode,
        "train_cutoff": US_TRAIN_CUTOFF,
        "kr_train_cutoff_ref": KR_TRAIN_CUTOFF,
        "panel_start": str(adj_c.index[0].date()),
        "panel_end": str(adj_c.index[-1].date()),
        "n_sessions": int(len(adj_c)),
        "n_symbols": len(symbols),
        "delisted_panel_available": False,
        "population_scope": "survivor_only_fixed_etf_11",
        "full_exchange_pit_verified": False,
        "note": "No local US delisted ETF panel; labeled TRAIN_ONLY_NOT_G.",
        "qa": qa,
    }
    return UsEtfUniversePanel(
        mode=mode,
        symbols=symbols,
        dates=adj_c.index.copy(),
        adj_opens=adj_o.copy(),
        adj_closes=adj_c.copy(),
        raw_opens=raw_o.copy(),
        raw_closes=raw_c.copy(),
        delisted_panel_available=False,
        provenance=provenance,
    )


def slice_coin_panel_prefix(panel: CoinUniversePanel, end_day_inclusive: int) -> CoinUniversePanel:
    """Truncate a CoinUniversePanel to complete days [0 .. end_day_inclusive] with recomputed PIT mask.

    Used by automated prefix-truncation causality tests to verify that no plugin or filter
    depends on any information after end_day_inclusive.
    """
    m = int(end_day_inclusive) + 1
    if m < 1 or m > panel.n_complete:
        raise ValueError(f"Invalid end_day_inclusive={end_day_inclusive} for n_complete={panel.n_complete}")
    opens = np.vstack([panel.opens[:m], panel.closes[m - 1 : m]])
    closes = np.vstack([panel.closes[:m], panel.closes[m - 1 : m]])
    mark_opens = np.vstack([panel.mark_opens[:m], panel.mark_closes[m - 1 : m]])
    mark_closes = np.vstack([panel.mark_closes[:m], panel.mark_closes[m - 1 : m]])
    tradable = np.vstack([panel.tradable[:m], np.zeros((1, panel.n_symbols), dtype=bool)])
    settlements = np.concatenate([panel.settlements[:m], np.zeros((1, 3, panel.n_symbols), dtype=float)])
    delist_day = tuple(d if (d is not None and d < m) else None for d in panel.delist_day)
    liq_win = int(panel.provenance.get("liq_window", 21))
    min_obs_7d = int(panel.provenance.get("min_obs_7d", 6))
    eligible = compute_pit_liquidity_mask(
        panel.qvol_eff[:m],
        panel.closes[:m],
        panel.tradable[:m],
        min_qvol_usd=panel.min_qvol_usd,
        window=liq_win,
        min_obs_7d=min_obs_7d,
        delist_day=delist_day,
    )
    return CoinUniversePanel(
        mode=panel.mode,
        symbols=panel.symbols,
        index_ms=panel.index_ms[: m + 1].copy(),
        dates=panel.dates[: m + 1].copy(),
        opens=opens,
        highs=panel.highs[:m].copy(),
        lows=panel.lows[:m].copy(),
        closes=closes,
        volume=panel.volume[:m].copy(),
        qvol_eff=panel.qvol_eff[:m].copy(),
        settlements=settlements,
        funding=panel.funding[:m].copy(),
        tradable=tradable,
        mark_opens=mark_opens,
        mark_closes=mark_closes,
        delist_day=delist_day,
        is_delisted_symbol=panel.is_delisted_symbol,
        spot_closes=panel.spot_closes[:m].copy(),
        eligible=eligible,
        btc_idx=panel.btc_idx,
        min_qvol_usd=panel.min_qvol_usd,
        provenance=dict(panel.provenance),
    )


def slice_us_panel_prefix(panel: UsEtfUniversePanel, end_day_inclusive: int) -> UsEtfUniversePanel:
    """Truncate a UsEtfUniversePanel to sessions [0 .. end_day_inclusive] for causality testing."""
    m = int(end_day_inclusive) + 1
    if m < 1 or m > panel.n_complete:
        raise ValueError(f"Invalid end_day_inclusive={end_day_inclusive} for n_complete={panel.n_complete}")
    return UsEtfUniversePanel(
        mode=panel.mode,
        symbols=panel.symbols,
        dates=panel.dates[:m].copy(),
        adj_opens=panel.adj_opens.iloc[:m].copy(),
        adj_closes=panel.adj_closes.iloc[:m].copy(),
        raw_opens=panel.raw_opens.iloc[:m].copy(),
        raw_closes=panel.raw_closes.iloc[:m].copy(),
        delisted_panel_available=panel.delisted_panel_available,
        provenance=dict(panel.provenance),
        eligible=None if panel.eligible is None else panel.eligible[:m].copy(),
    )


def slice_panel_prefix(
    panel: CoinUniversePanel | UsEtfUniversePanel,
    end_day_inclusive: int,
) -> CoinUniversePanel | UsEtfUniversePanel:
    """BA_INTERFACE.md canonical prefix slicer dispatching to coin or US ETF panel."""
    if isinstance(panel, CoinUniversePanel):
        return slice_coin_panel_prefix(panel, end_day_inclusive)
    if isinstance(panel, UsEtfUniversePanel):
        return slice_us_panel_prefix(panel, end_day_inclusive)
    raise TypeError(f"Unsupported panel type for slice_panel_prefix: {type(panel)!r}")


def extract_survivor_panel(panel: CoinUniversePanel) -> CoinUniversePanel:
    """Extract a survivor_only CoinUniversePanel from a with_delisted panel with bit-identical survivors."""
    keep_idx = np.array([i for i, is_del in enumerate(panel.is_delisted_symbol) if not is_del], dtype=int)
    if len(keep_idx) == 0:
        raise ValueError("No surviving symbols in CoinUniversePanel")
    symbols = tuple(panel.symbols[i] for i in keep_idx)
    if "BTCUSDT" not in symbols:
        raise ValueError("BTCUSDT missing from survivor subset")
    prov = dict(panel.provenance)
    prov["mode"] = "survivor_only"
    prov["n_symbols"] = len(symbols)
    prov["n_survivor_symbols"] = len(symbols)
    prov["n_delisted_symbols"] = 0
    return CoinUniversePanel(
        mode="survivor_only",
        symbols=symbols,
        index_ms=panel.index_ms.copy(),
        dates=panel.dates.copy(),
        opens=panel.opens[:, keep_idx].copy(),
        highs=panel.highs[:, keep_idx].copy(),
        lows=panel.lows[:, keep_idx].copy(),
        closes=panel.closes[:, keep_idx].copy(),
        volume=panel.volume[:, keep_idx].copy(),
        qvol_eff=panel.qvol_eff[:, keep_idx].copy(),
        settlements=panel.settlements[:, :, keep_idx].copy(),
        funding=panel.funding[:, keep_idx].copy(),
        tradable=panel.tradable[:, keep_idx].copy(),
        mark_opens=panel.mark_opens[:, keep_idx].copy(),
        mark_closes=panel.mark_closes[:, keep_idx].copy(),
        delist_day=tuple(panel.delist_day[i] for i in keep_idx),
        is_delisted_symbol=tuple(False for _ in keep_idx),
        spot_closes=panel.spot_closes[:, keep_idx].copy(),
        eligible=panel.eligible[:, keep_idx].copy(),
        btc_idx=symbols.index("BTCUSDT"),
        min_qvol_usd=panel.min_qvol_usd,
        provenance=prov,
    )


def make_synthetic_coin_panel(
    *,
    n_days: int = 180,
    n_survivors: int = 10,
    n_delisted: int = 3,
    seed: int = 20261207,
    mode: str = "with_delisted",
    min_qvol_usd: float = 1_000_000.0,
) -> CoinUniversePanel:
    """Deterministic synthetic CoinUniversePanel with realistic delisting collapses for tests.

    Generates the full (n_survivors + n_delisted) panel first, then extracts the survivor subset
    when mode='survivor_only' so both modes share BIT-IDENTICAL survivor prices, volumes, funding,
    spot closes, and PIT eligibility masks for apples-to-apples survivorship testing.
    """
    if mode not in VALID_COIN_MODES:
        raise ValueError(f"Invalid mode: {mode}")
    rng = np.random.default_rng(seed)
    n_tot = n_survivors + max(0, int(n_delisted))
    surv_names = ["BTCUSDT"] + [f"SURV{i:02d}USDT" for i in range(1, n_survivors)]
    delist_names = [f"DELIST{i:02d}USDT" for i in range(max(0, int(n_delisted)))]
    symbols = tuple(surv_names + delist_names)

    dates = pd.date_range("2021-01-01", periods=n_days + 1, freq="D", tz="UTC")
    index_ms = dates.as_unit("ms").asi8.copy()
    rets = rng.normal(0.0005, 0.03, size=(n_days + 1, n_tot))
    opens = 100.0 * np.exp(np.cumsum(rets, axis=0))
    closes = opens * np.exp(rng.normal(0.0, 0.015, size=(n_days + 1, n_tot)))
    closes[-1] = opens[-1]
    highs = np.maximum(opens[:-1], closes[:-1]) * (1.0 + rng.uniform(0.002, 0.03, size=(n_days, n_tot)))
    lows = np.minimum(opens[:-1], closes[:-1]) * (1.0 - rng.uniform(0.002, 0.03, size=(n_days, n_tot)))
    qvol_eff = rng.uniform(2_000_000.0, 50_000_000.0, size=(n_days, n_tot))
    volume = qvol_eff / closes[:-1]
    funding = rng.normal(0.0003, 0.0006, size=(n_days, n_tot))
    settlements = np.zeros((n_days + 1, 3, n_tot), dtype=float)
    settlements[:-1, :, :] = (funding / 3.0)[:, None, :] * closes[:-1, None, :]
    spot_closes = closes[:-1] * np.exp(rng.normal(0.0, 0.003, size=(n_days, n_tot)))
    tradable = np.ones((n_days + 1, n_tot), dtype=bool)
    tradable[-1, :] = False

    delist_day_list: list[int | None] = [None] * n_tot
    is_delisted_list = [False] * n_tot
    for j in range(max(0, int(n_delisted))):
        col = n_survivors + j
        is_delisted_list[col] = True
        dd = min(n_days - 10, max(50, int(n_days * (0.45 + 0.15 * j))))
        delist_day_list[col] = dd
        # Simulate severe collapse over the 5 days leading into delisting
        for k in range(max(1, dd - 4), dd + 1):
            opens[k, col] = closes[k - 1, col] * 0.72
            closes[k, col] = opens[k, col] * 0.65
            highs[k, col] = max(opens[k, col], closes[k, col]) * 1.02
            lows[k, col] = min(opens[k, col], closes[k, col]) * 0.95
            spot_closes[k, col] = closes[k, col] * 1.01
        tradable[dd + 1 :, col] = False
        opens[dd + 1 :, col] = np.nan
        closes[dd + 1 :, col] = np.nan
        highs[dd + 1 :, col] = np.nan
        lows[dd + 1 :, col] = np.nan
        qvol_eff[dd + 1 :, col] = np.nan
        volume[dd + 1 :, col] = np.nan
        funding[dd + 1 :, col] = 0.0
        settlements[dd + 1 :, :, col] = 0.0
        spot_closes[dd + 1 :, col] = np.nan

    mark_opens = pd.DataFrame(opens).ffill().to_numpy(dtype=float)
    mark_closes = pd.DataFrame(closes).ffill().to_numpy(dtype=float)
    eligible = compute_pit_liquidity_mask(
        qvol_eff,
        closes[:-1],
        tradable[:-1],
        min_qvol_usd=min_qvol_usd,
        window=21,
        min_obs_7d=6,
        delist_day=delist_day_list,
    )
    full_panel = CoinUniversePanel(
        mode="with_delisted",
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
        tradable=tradable,
        mark_opens=mark_opens,
        mark_closes=mark_closes,
        delist_day=tuple(delist_day_list),
        is_delisted_symbol=tuple(is_delisted_list),
        spot_closes=spot_closes,
        eligible=eligible,
        btc_idx=0,
        min_qvol_usd=float(min_qvol_usd),
        provenance={
            "synthetic": True,
            "mode": "with_delisted",
            "seed": seed,
            "min_qvol_usd": float(min_qvol_usd),
            "liq_window": 21,
            "min_obs_7d": 6,
            "population_scope": "synthetic_controlled_panel",
            "full_exchange_pit_verified": False,
            "delist_settlement_price_proxy": "synthetic_last_bar_close",
            "final_liquidation_row_policy": "synthetic_prev_open_zero_00utc_funding",
        },
    )
    if mode == "survivor_only":
        return extract_survivor_panel(full_panel)
    return full_panel
