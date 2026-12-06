"""Lane H8: US ETF Fixed Roster Runner (PREREG_US_ROSTER_20261206.md).

Fixed 4-item roster (NO grid search; parameters locked from Round 1 H1/H3/H4/H6):
  - ROSTER-01 (B01X_18):    US-VOL-RATIO-REGIME-X (short_w=15, hi_thr=1.15, step=5)
  - ROSTER-02 (B25X_15):    US-PURE-CORR-REGIME-X (corr_win=20, corr_thr=-0.50, step=5)
  - ROSTER-03 (LOWDUR_315): H3-LOWDUR-CADENCE     (lookback=315, thr=0.30, step=10)
  - ROSTER-04 (COMBO_EW):   Equal-Weight (1/3 each) ETF-level netted blend (= H6C-03)

Modes:
  - train:   Pinned TRAIN split (<= 2018-10-26) manifest SHA verification, harness parity
             reproduction, and TRAIN internal era-split (2005-2011 vs 2012-2018) diagnostic
             (cells_counted_in_denominator = 0, scope = TRAIN_ONLY_NOT_G).
  - holdout: Fail-closed gated by approval token file
             $TRADING_DATA_DIR/approvals/US_HOLDOUT_OK (checked BEFORE any data I/O),
             manifest SHA verification, seal cutoff (<= 2026-05-31), and pre-registered
             holdout pass/reject gates (cells_counted_in_denominator = 4).

Frozen runner `lane_t_us_etf.py` is imported read-only and never modified.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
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
import lane_t_us_etf as L  # noqa: E402  (frozen engine; import-only)
import h8_roster_metrics as M  # noqa: E402

# Re-export pure analytics helpers for callers & tests
simulate_fast = M.simulate_fast
window_metrics = M.window_metrics
annual_summary = M.annual_summary
holm_bonferroni = M.holm_bonferroni
ex_best_year_metrics = M.ex_best_year_metrics
evaluate_holdout_gates = M.evaluate_holdout_gates

SYMBOLS = L.SYMBOLS
IDX = {s: i for i, s in enumerate(SYMBOLS)}
SCENARIOS = L.SCENARIOS
BASE_FEE, BASE_LAG = SCENARIOS["base"]

EXPECTED_DATA_DIR = Path("/home/noroot/CODE/Coin_Trade/trading_data")
APPROVAL_TOKEN_REL = Path("approvals/US_HOLDOUT_OK")
PREREG_FILENAME = "PREREG_US_ROSTER_20261206.md"

TRAIN_START = L.START                      # 2004-11-18
TRAIN_CUTOFF = L.CUTOFF                    # 2018-10-26
HOLDOUT_START = pd.Timestamp("2018-10-27")
SEAL_CUTOFF = pd.Timestamp("2026-05-31")   # 2026-06-01+ strictly sealed

TRAIN_COMBO_START_IDX = 455                # 2006-09-11 signal -> 2006-09-12 fill (= H6C-03)
NULL_RUNS_HOLDOUT = 1000
NULL_SEED_HOLDOUT = 202612068
ROSTER_HOLDOUT_CELLS = 4
EXHAUSTED_US_DENOMINATOR_H4 = 2475
EXHAUSTED_US_DENOMINATOR_WITH_H6 = 2483    # 2475 + 8 (H6 combos)

ERA_WINDOWS: dict[str, tuple[str, str]] = {
    "era1_2005_2011_common": ("2006-09-12", "2011-12-30"),
    "era2_2012_2018": ("2012-01-01", "2018-10-26"),
    "y2008": ("2008-01-01", "2008-12-31"),
    "ex2008_2009_2018": ("2009-01-01", "2018-10-26"),
    "full_common": ("2006-09-12", "2018-10-26"),
}

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class HoldoutApprovalError(PermissionError):
    """Raised when holdout execution is attempted without a valid approval token."""


class ManifestValidationError(ValueError):
    """Raised when input manifest or data artifact fails SHA/size/boundary validation."""


@dataclass(frozen=True)
class RosterItemSpec:
    roster_id: str
    slug: str
    origin_cell: str
    family: str
    warmup: int
    step: int
    params: dict[str, Any]


ROSTER_SPECS: tuple[RosterItemSpec, ...] = (
    RosterItemSpec(
        "ROSTER-01", "B01X_18", "B01X-18", "US-VOL-RATIO-REGIME-X",
        253, 5, {"short_w": 15, "long_w": 126, "hi_thr": 1.15, "step": 5},
    ),
    RosterItemSpec(
        "ROSTER-02", "B25X_15", "B25X-15", "US-PURE-CORR-REGIME-X",
        253, 5, {"corr_win": 20, "corr_thr": -0.50, "mom_win": 63, "step": 5},
    ),
    RosterItemSpec(
        "ROSTER-03", "LOWDUR_315", "H3J-14", "H3-LOWDUR-CADENCE",
        385, 10, {"lookback": 315, "thr": 0.30, "vol_win": 63, "step": 10},
    ),
    RosterItemSpec(
        "ROSTER-04", "COMBO_EW", "H6C-03", "US-ROSTER-3SLV-EW",
        455, 5, {"sleeves": ["LOWDUR_315", "B01X_18", "B25X_15"], "scheme": "ew"},
    ),
)

SLEEVE_ORDER = ("LOWDUR_315", "B01X_18", "B25X_15")


def _vec(**alloc: float) -> np.ndarray:
    w = np.zeros(len(SYMBOLS), dtype=float)
    for k, v in alloc.items():
        w[IDX[k]] = v
    if not np.isclose(w.sum(), 1.0, rtol=0.0, atol=1e-12):
        raise ValueError(f"weights must sum to 1: {alloc}")
    return w


def _require_td_root() -> Path:
    env_val = os.environ.get("TRADING_DATA_DIR")
    if env_val != str(EXPECTED_DATA_DIR):
        raise ValueError(f"TRADING_DATA_DIR must equal {EXPECTED_DATA_DIR}, got {env_val!r}")
    return require_trading_data_dir(env_val)


def _safe_data_path(path: Path) -> Path:
    _require_td_root()
    return require_within_trading_data(L.data_path(path))


def _file_sha256(path: Path) -> str:
    with path.open("rb") as fh:
        return file_digest(fh, "sha256").hexdigest()


def _atomic_write_json(path: Path, payload: dict) -> str:
    safe_out = _safe_data_path(path)
    if safe_out.suffix != ".json":
        raise ValueError(f"output path must end with .json: {safe_out}")
    if safe_out.exists():
        raise ValueError(f"output already exists (overwrite forbidden): {safe_out}")
    if not safe_out.parent.is_dir():
        raise ValueError(f"output parent directory does not exist: {safe_out.parent}")
    text = json.dumps(payload, indent=2, allow_nan=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".h8_roster_", suffix=".tmp", dir=safe_out.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.link(tmp_path, safe_out)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return _file_sha256(safe_out)


# ---------------------------------------------------------------------------
# Approval token & manifest verification (fail-closed)
# ---------------------------------------------------------------------------

def verify_holdout_approval_token(
    token_path: Path | None = None,
    prereg_path: Path | None = None,
    manifest_sha: str | None = None,
) -> dict[str, str]:
    """Validate trading_data/approvals/US_HOLDOUT_OK before ANY holdout data I/O."""
    td = _require_td_root()
    raw_tpath = token_path if token_path is not None else td / APPROVAL_TOKEN_REL
    try:
        tpath = _safe_data_path(raw_tpath)
    except (RuntimeError, ValueError) as exc:
        raise HoldoutApprovalError(f"invalid or symlink approval token path: {exc}") from exc
    if not tpath.exists():
        raise HoldoutApprovalError(f"holdout approval token missing: {tpath}")
    if tpath.is_symlink():
        raise HoldoutApprovalError(f"holdout approval token must not be a symlink: {tpath}")
    try:
        raw = L.read_regular(tpath, 65_536)
    except (OSError, ValueError) as exc:
        raise HoldoutApprovalError(f"holdout approval token unreadable/invalid: {exc}") from exc
    if not raw.strip():
        raise HoldoutApprovalError("holdout approval token file is empty")

    kv: dict[str, str] = {}
    for line in raw.decode("utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if "=" not in s:
            raise HoldoutApprovalError(f"malformed approval token line: {s!r}")
        k, v = s.split("=", 1)
        kv[k.strip()] = v.strip()

    if kv.get("APPROVED_US_HOLDOUT") != "1":
        raise HoldoutApprovalError("approval token missing APPROVED_US_HOLDOUT=1")

    ppath = prereg_path if prereg_path is not None else (HERE / PREREG_FILENAME)
    if not ppath.is_file():
        raise HoldoutApprovalError(f"preregistration file missing: {ppath}")
    actual_prereg_sha = _file_sha256(ppath)
    token_prereg_sha = kv.get("PREREG_SHA256", "")
    if not _SHA256_RE.match(token_prereg_sha) or token_prereg_sha != actual_prereg_sha:
        raise HoldoutApprovalError(
            f"approval token PREREG_SHA256 mismatch (token={token_prereg_sha!r}, actual={actual_prereg_sha})"
        )
    if "DRAFT_UNFROZEN" in ppath.read_text(encoding="utf-8"):
        raise HoldoutApprovalError("cannot run holdout while PREREG still contains DRAFT_UNFROZEN marker")

    token_manifest_sha = kv.get("MANIFEST_SHA256")
    if token_manifest_sha is not None:
        if not _SHA256_RE.match(token_manifest_sha):
            raise HoldoutApprovalError("invalid MANIFEST_SHA256 format in approval token")
        if manifest_sha is not None and token_manifest_sha != manifest_sha:
            raise HoldoutApprovalError(
                f"approval token MANIFEST_SHA256 mismatch (token={token_manifest_sha}, actual={manifest_sha})"
            )

    return {
        "token_path": str(tpath),
        "token_sha256": sha256(raw).hexdigest(),
        "prereg_sha256": actual_prereg_sha,
        "approved_by": kv.get("APPROVED_BY", "unspecified"),
        "approved_at": kv.get("APPROVED_AT", "unspecified"),
        "token_manifest_sha256": token_manifest_sha or "",
    }


def verify_manifest_entry(
    data_root: Path, manifest_rel: str = "MANIFEST.csv", target_key: str | None = None,
    max_bytes: int = 128 * 1024 * 1024,
) -> tuple[bytes, str, dict[str, Any]]:
    """Verify MANIFEST.csv and return (parquet_bytes, manifest_sha256, entry_meta)."""
    root = _safe_data_path(data_root)
    mpath = _safe_data_path(root / manifest_rel)
    try:
        mbytes = L.read_regular(mpath, 4 * 1024 * 1024)
    except (OSError, ValueError) as exc:
        raise ManifestValidationError(f"cannot read manifest {mpath}: {exc}") from exc

    reader = csv.DictReader(mbytes.decode("utf-8").splitlines())
    if not {"key", "size_bytes", "sha256"}.issubset(reader.fieldnames or ()):
        raise ManifestValidationError("MANIFEST.csv missing required columns (key,size_bytes,sha256)")

    entries: dict[str, tuple[int, str]] = {}
    for row in reader:
        key = (row["key"] or "").strip()
        if not key or key in entries:
            raise ManifestValidationError(f"blank or duplicate manifest key: {key!r}")
        size_b = int(row["size_bytes"])
        digest_hex = (row["sha256"] or "").strip().lower()
        if size_b <= 0 or not _SHA256_RE.match(digest_hex):
            raise ManifestValidationError(f"invalid size or sha256 in manifest for key: {key}")
        entries[key] = (size_b, digest_hex)

    if target_key is None:
        if len(entries) != 1:
            raise ManifestValidationError("target_key required when manifest has multiple entries")
        target_key = next(iter(entries))
    if target_key not in entries:
        raise ManifestValidationError(f"manifest missing target key: {target_key}")

    exp_size, exp_sha = entries[target_key]
    if exp_size > max_bytes:
        raise ManifestValidationError(f"target file exceeds limit: {exp_size} > {max_bytes}")
    rel_file = target_key[4:] if target_key.startswith("raw/") else target_key
    fpath = _safe_data_path(root / rel_file)
    try:
        snapshot = L.read_regular(fpath, exp_size)
    except (OSError, ValueError) as exc:
        raise ManifestValidationError(f"cannot read target object {fpath}: {exc}") from exc
    actual_sha = sha256(snapshot).hexdigest()
    if len(snapshot) != exp_size or actual_sha != exp_sha:
        raise ManifestValidationError(
            f"SHA/size mismatch for {target_key}: got ({len(snapshot)}, {actual_sha}), "
            f"expected ({exp_size}, {exp_sha})"
        )
    meta = {"key": target_key, "size_bytes": exp_size, "sha256": exp_sha, "path": str(fpath)}
    return snapshot, sha256(mbytes).hexdigest(), meta


def load_train_panel(data_root: Path | None = None) -> tuple[pd.DataFrame, pd.DataFrame, dict, dict]:
    """Load verified pinned TRAIN panel (<= 2018-10-26) via frozen lane_t_us_etf."""
    td = _require_td_root()
    root = _safe_data_path(data_root if data_root is not None else td / "aws_sprint/t/raw")
    snapshot, manifest_sha = L.verify_inputs(root)
    frame = L.read_train_panel(snapshot)
    _, _, adj_o, adj_c, qa = L.aligned_prices(frame)
    if adj_c.index.max() > TRAIN_CUTOFF:
        raise ManifestValidationError("TRAIN panel exceeded 2018-10-26 cutoff")
    prov = {
        "mode": "train",
        "manifest_sha256": manifest_sha,
        "input_key": f"raw/{L.KEY}",
        "input_bytes": L.PANEL_BYTES,
        "input_sha256": L.PANEL_SHA,
    }
    return adj_o, adj_c, qa, prov


def load_holdout_panel(
    data_root: Path, target_key: str | None = None, expected_manifest_sha: str | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, dict, dict]:
    """Load verified full-history + holdout panel (<= 2026-05-31). Caller MUST verify token first."""
    snapshot, manifest_sha, meta = verify_manifest_entry(data_root, target_key=target_key)
    if expected_manifest_sha is not None and manifest_sha != expected_manifest_sha:
        raise ManifestValidationError(
            f"manifest SHA mismatch: got {manifest_sha}, expected {expected_manifest_sha}"
        )
    source = pq.ParquetFile(pa.BufferReader(snapshot))
    if source.schema_arrow.field("date").type != pa.timestamp("ns"):
        raise ManifestValidationError("expected timestamp[ns] date column in holdout parquet")
    cols = ["date", "ticker", "open", "close", "adj_close"]
    frame = pq.read_table(pa.BufferReader(snapshot), columns=cols, partitioning=None).to_pandas()
    dates = frame["date"]
    if dates.isna().any() or (dates != dates.dt.normalize()).any():
        raise ManifestValidationError("null or non-midnight dates in holdout panel")
    if (dates > SEAL_CUTOFF).any():
        raise ManifestValidationError(f"panel contains sealed post-{SEAL_CUTOFF.date()} dates")
    if (dates >= HOLDOUT_START).sum() == 0:
        raise ManifestValidationError("holdout panel has zero rows >= 2018-10-27")

    prices = frame[["open", "close", "adj_close"]].to_numpy(dtype=float)
    if (set(frame["ticker"]) != set(SYMBOLS) or frame.duplicated(["date", "ticker"]).any()
            or (~np.isfinite(prices)).any() or (prices <= 0).any()):
        raise ManifestValidationError("invalid tickers, duplicates, or non-positive/non-finite prices")

    if xcals.__version__ != "4.13.4":
        raise ManifestValidationError(f"expected exchange_calendars 4.13.4, got {xcals.__version__}")
    end_dt = pd.Timestamp(dates.max())
    sessions = xcals.get_calendar("XNYS", start=TRAIN_START, end=end_dt).sessions_in_range(TRAIN_START, end_dt)
    active = frame[frame["date"] >= TRAIN_START]
    piv = active.pivot(index="date", columns="ticker", values=["open", "close", "adj_close"])
    if not piv.index.equals(sessions) or piv.isna().any().any():
        raise ManifestValidationError("incomplete or unexpected XNYS sessions in holdout panel")

    raw_o, raw_c, adj_c = piv["open"].loc[:, SYMBOLS], piv["close"].loc[:, SYMBOLS], piv["adj_close"].loc[:, SYMBOLS]
    adj_o = raw_o * (adj_c / raw_c)
    ao_arr = adj_o.to_numpy(dtype=float)
    if not np.isfinite(ao_arr).all() or (ao_arr <= 0).any():
        raise ManifestValidationError("invalid adjusted opens in holdout panel")

    qa = {
        "physical_rows": int(len(frame)),
        "common_sessions": int(len(sessions)),
        "train_sessions": int((sessions <= TRAIN_CUTOFF).sum()),
        "holdout_sessions": int((sessions >= HOLDOUT_START).sum()),
        "start_date": sessions[0].date().isoformat(),
        "end_date": sessions[-1].date().isoformat(),
        "symbols_count": len(SYMBOLS),
    }
    prov = {
        "mode": "holdout",
        "manifest_sha256": manifest_sha,
        "input_key": meta["key"],
        "input_bytes": meta["size_bytes"],
        "input_sha256": meta["sha256"],
    }
    return adj_o, adj_c, qa, prov


# ---------------------------------------------------------------------------
# Fixed causal signal rules (exact mathematical parity with H1/H3/H6)
# ---------------------------------------------------------------------------

def targets_b01x_18(adj_c: pd.DataFrame, days: np.ndarray) -> np.ndarray:
    """ROSTER-01: B01X-18 (SPY 15d/126d realized vol ratio, hi_thr=1.15)."""
    r = adj_c["SPY"].pct_change()
    rv_s = r.rolling(15, min_periods=15).std(ddof=1)
    rv_l = r.rolling(126, min_periods=126).std(ddof=1)
    ratio = (rv_s / rv_l).to_numpy(dtype=float)
    if not np.isfinite(ratio[days]).all():
        raise ValueError("non-finite volatility ratio in B01X-18")
    hi_thr, lo_thr = 1.15, 1.0 / 1.15
    e_w = _vec(SPY=0.6, QQQ=0.4)
    n_w = _vec(SPY=0.5, IEF=0.3, GLD=0.2)
    s_w = _vec(IEF=0.4, TLT=0.4, GLD=0.2)
    return np.array([s_w if ratio[int(d)] >= hi_thr else e_w if ratio[int(d)] <= lo_thr else n_w for d in days])


def targets_b25x_15(adj_c: pd.DataFrame, days: np.ndarray) -> np.ndarray:
    """ROSTER-02: B25X-15 (SPY-TLT 20d corr <= -0.50 + 63d SPY momentum)."""
    r_s, r_t = adj_c["SPY"].pct_change(), adj_c["TLT"].pct_change()
    rho = r_s.rolling(20, min_periods=20).corr(r_t).to_numpy(dtype=float)
    m63 = (adj_c["SPY"] / adj_c["SPY"].shift(63) - 1.0).to_numpy(dtype=float)
    if not (np.isfinite(rho[days]).all() and np.isfinite(m63[days]).all()):
        raise ValueError("non-finite correlation or momentum in B25X-15")
    w_neg = _vec(SPY=0.45, QQQ=0.25, TLT=0.30)
    w_pos = _vec(SPY=0.35, QQQ=0.25, GLD=0.25, IEF=0.15)
    w_def = _vec(IEF=0.50, GLD=0.50)
    return np.array([w_neg if rho[int(d)] <= -0.50 else (w_pos if m63[int(d)] > 0.0 else w_def) for d in days])


def targets_lowdur_315(adj_c: pd.DataFrame, days: np.ndarray) -> np.ndarray:
    """ROSTER-03: LOWDUR 315/0.30 biweekly (H3J-14, LQD/IEF credit ratio, TLT=0%)."""
    lr = np.log(adj_c["LQD"] / adj_c["IEF"])
    rv = lr.diff().rolling(63, min_periods=63).std(ddof=1)
    c = ((lr - lr.shift(315)) / (rv * np.sqrt(315.0))).to_numpy(dtype=float)
    if not np.isfinite(c[days]).all():
        raise ValueError("non-finite credit score in LOWDUR-315")
    e_w = _vec(SPY=0.6, QQQ=0.4)
    n_w = _vec(SPY=0.6, IEF=0.3, GLD=0.1)
    s_w = _vec(IEF=0.8, GLD=0.2)
    return np.array([e_w if c[int(d)] >= 0.30 else (s_w if c[int(d)] <= -0.30 else n_w) for d in days])


def _validate_targets(targets: np.ndarray, n_days: int, label: str) -> None:
    if (targets.shape != (n_days, len(SYMBOLS)) or not np.isfinite(targets).all()
            or (targets < -1e-15).any()
            or not np.allclose(targets.sum(axis=1), 1.0, rtol=0.0, atol=1e-12)):
        raise ValueError(f"invalid target weights for {label}")


def build_combo_ew_targets(
    sleeve_schedules: dict[str, tuple[np.ndarray, np.ndarray]],
    start_idx: int,
) -> tuple[np.ndarray, np.ndarray]:
    """ROSTER-04: Equal-weight (1/3 each) causal ETF-level blend on union of rebalance days."""
    day_set = {int(start_idx)}
    for name in SLEEVE_ORDER:
        s_days, _ = sleeve_schedules[name]
        if int(s_days[0]) > start_idx:
            raise ValueError(f"sleeve {name} starts at {s_days[0]} > combo start {start_idx}")
        day_set.update(int(d) for d in s_days if int(d) >= start_idx)
    days = np.array(sorted(day_set), dtype=int)
    w_out = np.zeros((len(days), len(SYMBOLS)), dtype=float)
    alpha = 1.0 / len(SLEEVE_ORDER)
    for row_i, d in enumerate(days):
        w = np.zeros(len(SYMBOLS), dtype=float)
        for name in SLEEVE_ORDER:
            s_days, s_tgts = sleeve_schedules[name]
            pos = int(np.searchsorted(s_days, d, side="right")) - 1
            if pos < 0:
                raise ValueError(f"no prior target for {name} at day {d}")
            w += alpha * s_tgts[pos]
        w = np.clip(w, 0.0, 1.0)
        w /= w.sum()
        w_out[row_i] = w
    _validate_targets(w_out, len(days), "COMBO_EW")
    return days, w_out


def build_roster_schedules(
    adj_c: pd.DataFrame, mode: str,
) -> tuple[dict[str, tuple[np.ndarray, np.ndarray]], int]:
    """Build deterministic (days, targets) for all 4 roster items and return benchmark start_idx."""
    n = len(adj_c)
    if mode == "train":
        d_b01 = np.arange(253, n - 2, 5, dtype=int)
        d_b25 = np.arange(253, n - 2, 5, dtype=int)
        d_low = np.arange(385, n - 2, 10, dtype=int)
        combo_start = TRAIN_COMBO_START_IDX
    elif mode == "holdout":
        h_idx = int(adj_c.index.searchsorted(HOLDOUT_START, side="left"))
        if h_idx < 385 or h_idx >= n - 2:
            raise ValueError(f"insufficient warmup or holdout sessions: h_idx={h_idx}, n={n}")
        d_b01 = np.arange(h_idx, n - 2, 5, dtype=int)
        d_b25 = np.arange(h_idx, n - 2, 5, dtype=int)
        d_low = np.arange(h_idx, n - 2, 10, dtype=int)
        combo_start = h_idx
    else:
        raise ValueError(f"unsupported mode: {mode}")

    t_b01 = targets_b01x_18(adj_c, d_b01)
    t_b25 = targets_b25x_15(adj_c, d_b25)
    t_low = targets_lowdur_315(adj_c, d_low)
    _validate_targets(t_b01, len(d_b01), "B01X_18")
    _validate_targets(t_b25, len(d_b25), "B25X_15")
    _validate_targets(t_low, len(d_low), "LOWDUR_315")

    schedules: dict[str, tuple[np.ndarray, np.ndarray]] = {
        "B01X_18": (d_b01, t_b01),
        "B25X_15": (d_b25, t_b25),
        "LOWDUR_315": (d_low, t_low),
    }
    d_cmb, t_cmb = build_combo_ew_targets(schedules, combo_start)
    schedules["COMBO_EW"] = (d_cmb, t_cmb)
    return schedules, combo_start


def simulate_benchmarks(adj_o: pd.DataFrame, adj_c: pd.DataFrame, start_idx: int) -> dict[str, dict[str, pd.Series]]:
    dates = adj_c.index
    op, cl = adj_o.to_numpy(dtype=float), adj_c.to_numpy(dtype=float)
    n = len(adj_c)
    bh_days = np.array([start_idx], dtype=int)
    m_days = np.arange(start_idx, n - 2, 21, dtype=int)
    cfgs = {
        "SPY": (bh_days, np.array([_vec(SPY=1.0)])),
        "BAL_60_40": (m_days, np.tile(_vec(SPY=0.6, IEF=0.4), (len(m_days), 1))),
        "SPY60_QQQ40": (bh_days, np.array([_vec(SPY=0.6, QQQ=0.4)])),
    }
    out: dict[str, dict[str, pd.Series]] = {}
    for name, (days, tgts) in cfgs.items():
        out[name] = {}
        for sc_name, (fee, lag) in SCENARIOS.items():
            nav, _, _, _ = L.simulate(op, cl, days, tgts, fee, lag)
            out[name][sc_name] = pd.Series(nav[start_idx:], index=dates[start_idx:], dtype=float)
    return out


def simulate_non_netted_ew(
    sleeve_navs: dict[str, pd.Series], days: np.ndarray, dates: pd.DatetimeIndex,
    fee: float, lag: int,
) -> pd.Series:
    """Conservative unnetted cost check: each sleeve pays own fees + monthly EW rebalance fee."""
    start_idx, first_fill, final = int(days[0]), int(days[0]) + lag, len(dates) - 1
    k = len(SLEEVE_ORDER)
    s_mat = np.column_stack([sleeve_navs[s].reindex(dates).to_numpy(dtype=float) for s in SLEEVE_ORDER])
    rebal_days = set(int(d) for d in days[::4]) | {start_idx}
    rebal_fills = {d + lag for d in rebal_days if d + lag < final}
    tgt = np.full(k, 1.0 / k, dtype=float)

    nav = np.ones(len(dates), dtype=float)
    val = np.zeros(k, dtype=float)
    for t in range(first_fill, final + 1):
        if t == first_fill:
            val = tgt.copy()
        else:
            val = val * (s_mat[t] / s_mat[t - 1])
            if t in rebal_fills:
                tot = float(val.sum())
                val = tot * (1.0 - fee * float(np.abs(tgt - val / tot).sum())) * tgt
        nav[t] = float(val.sum())
    return pd.Series(nav[start_idx:], index=dates[start_idx:], dtype=float)


# ---------------------------------------------------------------------------
# End-to-end TRAIN diagnostic and HOLDOUT runner
# ---------------------------------------------------------------------------

def run_train_mode(data_root: Path | None = None) -> dict[str, Any]:
    """Run TRAIN parity reproduction + 2005-2011 vs 2012-2018 era-split stability (denominator +0)."""
    adj_o, adj_c, qa, prov = load_train_panel(data_root)
    dates = adj_c.index
    op, cl = adj_o.to_numpy(dtype=float), adj_c.to_numpy(dtype=float)

    schedules, combo_start = build_roster_schedules(adj_c, mode="train")
    benchmarks = simulate_benchmarks(adj_o, adj_c, combo_start)
    spy_c, b6_c = benchmarks["SPY"]["base"], benchmarks["BAL_60_40"]["base"]
    spy_full = pd.Series(adj_c["SPY"].to_numpy(dtype=float) / adj_c["SPY"].iloc[0], index=dates, dtype=float)
    b6040_full = simulate_benchmarks(adj_o, adj_c, 253)["BAL_60_40"]["base"]

    items_out: dict[str, Any] = {}
    base_navs: dict[str, pd.Series] = {}
    sleeve_sc_navs: dict[str, dict[str, pd.Series]] = {sc: {} for sc in SCENARIOS}

    for spec in ROSTER_SPECS:
        days, tgts = schedules[spec.slug]
        start_i = int(days[0])
        paths_out: dict[str, Any] = {}
        nav_series: dict[str, pd.Series] = {}
        for sc_name, (fee, lag) in SCENARIOS.items():
            res, _ = L.run_scenario(op, cl, dates, days, tgts, fee, lag)
            nav, _, _, _ = L.simulate(op, cl, days, tgts, fee, lag)
            ser = pd.Series(nav[start_i:], index=dates[start_i:], dtype=float)
            nav_series[sc_name] = ser
            paths_out[sc_name] = res
            if spec.slug in SLEEVE_ORDER:
                sleeve_sc_navs[sc_name][spec.slug] = ser
        base_navs[spec.slug] = nav_series["base"]

        eras_by_sc = {
            sc_name: {ek: M.window_metrics(nav_series[sc_name], spy_c, b6_c, a, b) for ek, (a, b) in ERA_WINDOWS.items()}
            for sc_name in SCENARIOS
        }
        entry: dict[str, Any] = {
            "roster_id": spec.roster_id,
            "origin_cell": spec.origin_cell,
            "family": spec.family,
            "params": spec.params,
            "paths": paths_out,
            "eras": eras_by_sc,
            "era1_sleeve_full_span": M.window_metrics(
                nav_series["base"], spy_full, b6040_full, paths_out["base"]["first_fill"], "2011-12-30",
            ),
            "annual_common": M.annual_summary(nav_series["base"].loc["2006-09-12":], spy_c, b6_c),
        }
        if spec.slug == "COMBO_EW":
            nn_b = simulate_non_netted_ew(sleeve_sc_navs["base"], days, dates, *SCENARIOS["base"])
            nn_2 = simulate_non_netted_ew(sleeve_sc_navs["cost_2x"], days, dates, *SCENARIOS["cost_2x"])
            entry["non_netted_check"] = {
                "base": {ek: M.window_metrics(nn_b, spy_c, b6_c, a, b) for ek, (a, b) in ERA_WINDOWS.items()},
                "cost_2x": {ek: M.window_metrics(nn_2, spy_c, b6_c, a, b) for ek, (a, b) in ERA_WINDOWS.items()},
            }
        items_out[spec.slug] = entry

    bench_eras = {
        bn: {ek: M.window_metrics(benchmarks[bn]["base"], spy_c, b6_c, a, b) for ek, (a, b) in ERA_WINDOWS.items()}
        for bn in ("SPY", "BAL_60_40", "SPY60_QQQ40")
    }
    corr_labels = list(SLEEVE_ORDER) + ["COMBO_EW", "SPY"]
    nav_with_spy = {**base_navs, "SPY": spy_c}
    corrs = {
        "era1_2006_2011": M.pair_corr_matrix(nav_with_spy, corr_labels, "2006-09-12", "2011-12-30"),
        "era2_2012_2018": M.pair_corr_matrix(nav_with_spy, corr_labels, "2012-01-01", "2018-10-26"),
        "full_common": M.pair_corr_matrix(nav_with_spy, corr_labels, "2006-09-12", "2018-10-26"),
    }
    prereg_path = HERE / PREREG_FILENAME
    return {
        "lane": "H8",
        "mode": "train",
        "scope": "TRAIN_ONLY_NOT_G",
        "cells_counted_in_denominator": 0,
        "exhausted_us_denominator_h4": EXHAUSTED_US_DENOMINATOR_H4,
        "exhausted_us_denominator_with_h6": EXHAUSTED_US_DENOMINATOR_WITH_H6,
        "prereg_file": PREREG_FILENAME,
        "prereg_sha256": _file_sha256(prereg_path) if prereg_path.is_file() else None,
        "code_sha256": _file_sha256(Path(__file__)),
        "metrics_code_sha256": _file_sha256(Path(M.__file__)),
        "provenance": prov,
        "data_quality": qa,
        "train_cutoff": TRAIN_CUTOFF.date().isoformat(),
        "benchmarks": bench_eras,
        "era_correlations": corrs,
        "roster": items_out,
    }


def run_holdout_mode(
    data_root: Path,
    target_key: str | None = None,
    token_path: Path | None = None,
    prereg_path: Path | None = None,
    n_null: int = NULL_RUNS_HOLDOUT,
    null_seed: int = NULL_SEED_HOLDOUT,
) -> dict[str, Any]:
    """Run 1-shot gated holdout evaluation (>= 2018-10-27 .. <= 2026-05-31). Token checked FIRST."""
    token_info = verify_holdout_approval_token(token_path=token_path, prereg_path=prereg_path)
    exp_msha = token_info["token_manifest_sha256"] or None
    adj_o, adj_c, qa, prov = load_holdout_panel(
        data_root, target_key=target_key, expected_manifest_sha=exp_msha,
    )
    dates = adj_c.index
    op, cl = adj_o.to_numpy(dtype=float), adj_c.to_numpy(dtype=float)

    schedules, h_start = build_roster_schedules(adj_c, mode="holdout")
    h_start_dt, h_end_dt = dates[h_start].date().isoformat(), dates[-1].date().isoformat()
    benchmarks = simulate_benchmarks(adj_o, adj_c, h_start)
    spy_b, b6_b = benchmarks["SPY"]["base"], benchmarks["BAL_60_40"]["base"]

    items_out: dict[str, Any] = {}
    sleeve_sc_navs: dict[str, dict[str, pd.Series]] = {sc: {} for sc in SCENARIOS}
    raw_null_p: dict[str, float] = {}

    for i_spec, spec in enumerate(ROSTER_SPECS):
        days, tgts = schedules[spec.slug]
        nav_series: dict[str, pd.Series] = {}
        turns: dict[str, float] = {}
        first_fill = ""
        for sc_name, (fee, lag) in SCENARIOS.items():
            nav, first, _, turn = L.simulate(op, cl, days, tgts, fee, lag)
            ser = pd.Series(nav[h_start:], index=dates[h_start:], dtype=float)
            nav_series[sc_name] = ser
            turns[sc_name] = float(turn)
            if sc_name == "base":
                first_fill = dates[first].date().isoformat()
            if spec.slug in SLEEVE_ORDER:
                sleeve_sc_navs[sc_name][spec.slug] = ser

        h_metrics = {sc: M.window_metrics(nav_series[sc], spy_b, b6_b, h_start_dt, h_end_dt) for sc in SCENARIOS}
        ann_b = M.annual_summary(nav_series["base"], spy_b, b6_b)
        ann_2x = M.annual_summary(nav_series["cost_2x"], spy_b, b6_b)
        null_res = M.circular_shift_null(op, cl, days, tgts, BASE_FEE, BASE_LAG, n_null, null_seed + i_spec)
        raw_null_p[spec.slug] = null_res["emp_p_sharpe"]

        entry: dict[str, Any] = {
            "roster_id": spec.roster_id,
            "origin_cell": spec.origin_cell,
            "family": spec.family,
            "params": spec.params,
            "first_fill": first_fill,
            "turnovers": turns,
            "holdout_metrics": h_metrics,
            "annual_base": ann_b,
            "annual_cost_2x": ann_2x,
            "covid_2020_base": M.window_metrics(nav_series["base"], spy_b, b6_b, "2020-01-01", "2020-12-31"),
            "ex_best_year_base": M.ex_best_year_metrics(nav_series["base"], spy_b, b6_b, ann_b),
            "circular_shift_null": null_res,
        }
        if spec.slug == "COMBO_EW":
            nn_b = simulate_non_netted_ew(sleeve_sc_navs["base"], days, dates, *SCENARIOS["base"])
            nn_2 = simulate_non_netted_ew(sleeve_sc_navs["cost_2x"], days, dates, *SCENARIOS["cost_2x"])
            entry["non_netted_check"] = {
                "base": M.window_metrics(nn_b, spy_b, b6_b, h_start_dt, h_end_dt),
                "cost_2x": M.window_metrics(nn_2, spy_b, b6_b, h_start_dt, h_end_dt),
            }
        items_out[spec.slug] = entry

    holm_p = M.holm_bonferroni(raw_null_p)
    verdicts = M.evaluate_holdout_gates(items_out, holm_p)
    return {
        "lane": "H8",
        "mode": "holdout",
        "scope": "HOLDOUT_1SHOT_FROZEN",
        "cells_counted_in_denominator": ROSTER_HOLDOUT_CELLS,
        "exhausted_us_denominator_h4": EXHAUSTED_US_DENOMINATOR_H4,
        "exhausted_us_denominator_with_h6": EXHAUSTED_US_DENOMINATOR_WITH_H6,
        "approval_token": token_info,
        "code_sha256": _file_sha256(Path(__file__)),
        "metrics_code_sha256": _file_sha256(Path(M.__file__)),
        "provenance": prov,
        "data_quality": qa,
        "holdout_window": {"start_date": h_start_dt, "end_date": h_end_dt},
        "benchmarks": {
            bn: M.window_metrics(benchmarks[bn]["base"], spy_b, b6_b, h_start_dt, h_end_dt)
            for bn in ("SPY", "BAL_60_40", "SPY60_QQQ40")
        },
        "roster": items_out,
        "verdicts": verdicts,
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=("train", "holdout"), required=True)
    ap.add_argument("--out", type=Path, required=True, help="New JSON output path inside TRADING_DATA_DIR")
    ap.add_argument("--data-root", type=Path, default=None, help="Directory containing MANIFEST.csv inside TRADING_DATA_DIR")
    ap.add_argument("--target-key", default=None, help="Manifest key for holdout mode (optional if manifest has 1 entry)")
    args = ap.parse_args(argv)
    try:
        out_path = _safe_data_path(args.out)
        if out_path.exists():
            raise ValueError(f"output already exists: {out_path}")
        if args.mode == "train":
            payload = run_train_mode(data_root=args.data_root)
        else:
            if args.data_root is None:
                raise ValueError("--data-root is required for holdout mode")
            payload = run_holdout_mode(data_root=args.data_root, target_key=args.target_key)
        out_sha = _atomic_write_json(out_path, payload)
        print(f"H8 {args.mode} OK: out={out_path} sha={out_sha[:12]} cells={payload['cells_counted_in_denominator']}")
    except (HoldoutApprovalError, ManifestValidationError, OSError, RuntimeError, ValueError, KeyError) as exc:
        ap.exit(2, f"US-ROSTER: {exc}\n")


if __name__ == "__main__":
    main()
