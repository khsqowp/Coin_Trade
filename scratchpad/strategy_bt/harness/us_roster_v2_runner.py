"""Lane N1: US ETF Fixed Roster v2 Runner (5-Cluster Integration, PREREG_US_ROSTER_V2_20261206.md).

Fixed 7-item roster (NO grid search; parameters locked from H1/H3/M1/M2/N1):
  - ROSTER2-01 (LOWDUR_315):    H3-LOWDUR-CADENCE       (lookback=315, thr=0.30, step=10, TLT=0%)
  - ROSTER2-02 (B01X_18):       US-VOL-RATIO-REGIME-X   (short_w=15, hi_thr=1.15, step=5)
  - ROSTER2-03 (B25X_15):       US-PURE-CORR-REGIME-X   (corr_win=20, corr_thr=-0.50, step=5)
  - ROSTER2-04 (M123_06):       M1-REALYIELD-BE-SPYONLY (lb=42, thr_bp=0.25, step=10, PIT lag=2, QQQ=0%, TLT=0%)
  - ROSTER2-05 (M231_13):       M2-USDBOND-OUTER        (win=78w, thr=1.00, Fri weekly, PIT Tue->Fri->Mon, QQQ=0%, TLT=0%)
  - ROSTER2-06 (COMBO_4CL_EW):  4-Cluster EW (1/4 each: LOWDUR + B01X + B25X + M231) (= N1C-05)
  - ROSTER2-07 (COMBO_5CL_EW):  5-Cluster EW (1/5 each: all 5 clusters incl. M123)   (= N1C-11)

Modes:
  - train:   Pinned TRAIN split (<= 2018-10-26) manifest SHA verification, harness parity
             reproduction, 5-cluster correlations, and era-split (2006-2011 vs 2012-2018)
             diagnostic (cells_counted_in_denominator = 0, scope = TRAIN_ONLY_NOT_G).
  - holdout: Fail-closed gated by approval token file
             $TRADING_DATA_DIR/approvals/US_HOLDOUT_V2_OK (checked BEFORE any data I/O),
             multi-entry manifest SHA verification (ETF + FRED H.15 TIPS + Legacy COT),
             seal cutoff (<= 2026-05-31), and pre-registered 8 holdout gates with
             Holm-Bonferroni (M = 7) (cells_counted_in_denominator = 7).

Frozen runner `lane_t_us_etf.py` and prior lane modules are imported read-only and never modified.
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
import h8_roster_metrics as M  # noqa: E402  (import-only)
import lane_t_us_etf as L  # noqa: E402  (frozen; import-only)
import m1_data  # noqa: E402  (import-only)
import m2_cot_data  # noqa: E402  (import-only)
import us_roster_runner as H8  # noqa: E402  (import-only)

# Re-export pure analytics helpers for callers & tests
simulate_fast = M.simulate_fast
window_metrics = M.window_metrics
annual_summary = M.annual_summary
holm_bonferroni = M.holm_bonferroni
ex_best_year_metrics = M.ex_best_year_metrics

SYMBOLS = L.SYMBOLS
IDX = {s: i for i, s in enumerate(SYMBOLS)}
SCENARIOS = L.SCENARIOS
BASE_FEE, BASE_LAG = SCENARIOS["base"]

EXPECTED_DATA_DIR = Path("/home/noroot/CODE/Coin_Trade/trading_data")
APPROVAL_TOKEN_REL = Path("approvals/US_HOLDOUT_V2_OK")
PREREG_FILENAME = "PREREG_US_ROSTER_V2_20261206.md"

TRAIN_START = L.START                      # 2004-11-18
TRAIN_CUTOFF = L.CUTOFF                    # 2018-10-26
HOLDOUT_START = pd.Timestamp("2018-10-27")
SEAL_CUTOFF = pd.Timestamp("2026-05-31")   # 2026-06-01+ strictly sealed

TRAIN_COMBO_START_IDX = H8.TRAIN_COMBO_START_IDX  # 455 (2006-09-11 signal -> 2006-09-12 fill)
NULL_RUNS_HOLDOUT = 1000
NULL_SEED_HOLDOUT = 202612069
ROSTER_HOLDOUT_CELLS = 7

# Exhausted US cumulative denominators transparently acknowledged:
# H4(2475) + H6(8) + H7(79) + M1(402) + M2(596) + N1_analysis(12) = 3,572
EXHAUSTED_US_DENOMINATOR_WITH_N1 = 3572

FRED_REQUIRED_SERIES = ("DFII10", "T10YIE")
COT_REQUIRED_CONTRACTS = ("DX", "ZN", "ZB")
FRED_PIT_LAG_SESSIONS = 2
FRED_FFILL_LIMIT = 3

# Documented US government shutdown delayed CFTC releases (PR 6745-13 & PR 7866-19 catch-up)
SHUTDOWN_EXTRA_RELEASES: dict[pd.Timestamp, pd.Timestamp] = {
    **m2_cot_data.SHUTDOWN_2013_RELEASES,
    pd.Timestamp("2018-12-24"): pd.Timestamp("2019-02-01"),
    pd.Timestamp("2018-12-25"): pd.Timestamp("2019-02-01"),
    pd.Timestamp("2018-12-31"): pd.Timestamp("2019-02-05"),
    pd.Timestamp("2019-01-01"): pd.Timestamp("2019-02-05"),
    pd.Timestamp("2019-01-08"): pd.Timestamp("2019-02-08"),
    pd.Timestamp("2019-01-15"): pd.Timestamp("2019-02-12"),
    pd.Timestamp("2019-01-22"): pd.Timestamp("2019-02-15"),
    pd.Timestamp("2019-01-29"): pd.Timestamp("2019-02-19"),
    pd.Timestamp("2019-02-05"): pd.Timestamp("2019-02-22"),
    pd.Timestamp("2019-02-12"): pd.Timestamp("2019-02-26"),
    pd.Timestamp("2019-02-19"): pd.Timestamp("2019-03-01"),
    pd.Timestamp("2019-02-26"): pd.Timestamp("2019-03-05"),
}

ERA_WINDOWS: dict[str, tuple[str, str]] = {
    "era1_2006_2011_common": ("2006-09-12", "2011-12-30"),
    "era2_2012_2018": ("2012-01-01", "2018-10-26"),
    "y2008": ("2008-01-01", "2008-12-31"),
    "ex2008_2009_2018": ("2009-01-01", "2018-10-26"),
    "full_common": ("2006-09-12", "2018-10-26"),
}

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

HoldoutApprovalError = H8.HoldoutApprovalError
ManifestValidationError = H8.ManifestValidationError


@dataclass(frozen=True)
class RosterV2Spec:
    roster_id: str
    slug: str
    origin_cell: str
    family: str
    params: dict[str, Any]


ROSTER_V2_SPECS: tuple[RosterV2Spec, ...] = (
    RosterV2Spec(
        "ROSTER2-01", "LOWDUR_315", "H3J-14", "H3-LOWDUR-CADENCE",
        {"lookback": 315, "thr": 0.30, "vol_win": 63, "step": 10},
    ),
    RosterV2Spec(
        "ROSTER2-02", "B01X_18", "B01X-18", "US-VOL-RATIO-REGIME-X",
        {"short_w": 15, "long_w": 126, "hi_thr": 1.15, "step": 5},
    ),
    RosterV2Spec(
        "ROSTER2-03", "B25X_15", "B25X-15", "US-PURE-CORR-REGIME-X",
        {"corr_win": 20, "corr_thr": -0.50, "mom_win": 63, "step": 5},
    ),
    RosterV2Spec(
        "ROSTER2-04", "M123_06", "M123-06", "M1-REALYIELD-BE-SPYONLY",
        {"lb": 42, "thr_bp": 0.25, "step": 10, "pit_lag_sessions": 2},
    ),
    RosterV2Spec(
        "ROSTER2-05", "M231_13", "M231-13", "M2-USDBOND-OUTER",
        {"win_wk": 78, "thr": 1.00, "cadence": "weekly_eow", "pit": "tue_to_fri_to_mon"},
    ),
    RosterV2Spec(
        "ROSTER2-06", "COMBO_4CL_EW", "N1C-05", "US-ROSTER-V2-4CL-EW",
        {"sleeves": ["LOWDUR_315", "B01X_18", "B25X_15", "M231_13"], "scheme": "ew"},
    ),
    RosterV2Spec(
        "ROSTER2-07", "COMBO_5CL_EW", "N1C-11", "US-ROSTER-V2-5CL-EW",
        {"sleeves": ["LOWDUR_315", "B01X_18", "B25X_15", "M123_06", "M231_13"], "scheme": "ew"},
    ),
)

SLEEVE_ORDER_5 = ("LOWDUR_315", "B01X_18", "B25X_15", "M123_06", "M231_13")
COMBO_4_SLEEVES = ("LOWDUR_315", "B01X_18", "B25X_15", "M231_13")
COMBO_5_SLEEVES = SLEEVE_ORDER_5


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
    fd, tmp_name = tempfile.mkstemp(prefix=".n1_roster_v2_", suffix=".tmp", dir=safe_out.parent)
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
# Approval token & multi-file manifest verification (fail-closed)
# ---------------------------------------------------------------------------

def verify_holdout_approval_token(
    token_path: Path | None = None,
    prereg_path: Path | None = None,
    manifest_sha: str | None = None,
) -> dict[str, str]:
    """Validate trading_data/approvals/US_HOLDOUT_V2_OK before ANY holdout data I/O."""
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

    if kv.get("APPROVED_US_HOLDOUT_V2") != "1":
        raise HoldoutApprovalError("approval token missing APPROVED_US_HOLDOUT_V2=1")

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


def verify_manifest_bundle(
    data_root: Path,
    required_keys: dict[str, str],
    manifest_rel: str = "MANIFEST.csv",
    expected_manifest_sha: str | None = None,
    max_bytes: int = 256 * 1024 * 1024,
) -> tuple[dict[str, bytes], str, dict[str, dict[str, Any]]]:
    """Verify multi-entry MANIFEST.csv (ETF + FRED + COT) and return raw bytes + metadata."""
    root = _safe_data_path(data_root)
    mpath = _safe_data_path(root / manifest_rel)
    try:
        mbytes = L.read_regular(mpath, 4 * 1024 * 1024)
    except (OSError, ValueError) as exc:
        raise ManifestValidationError(f"cannot read manifest {mpath}: {exc}") from exc

    manifest_sha = sha256(mbytes).hexdigest()
    if expected_manifest_sha is not None and manifest_sha != expected_manifest_sha:
        raise ManifestValidationError(
            f"manifest SHA mismatch: got {manifest_sha}, expected {expected_manifest_sha}"
        )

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

    snapshots: dict[str, bytes] = {}
    meta: dict[str, dict[str, Any]] = {}
    for label, key in required_keys.items():
        if key not in entries:
            raise ManifestValidationError(f"manifest missing required {label} key: {key}")
        exp_size, exp_sha = entries[key]
        if exp_size > max_bytes:
            raise ManifestValidationError(f"{label} exceeds size limit: {exp_size} > {max_bytes}")
        rel_file = key[4:] if key.startswith("raw/") else key
        fpath = _safe_data_path(root / rel_file)
        try:
            snap = L.read_regular(fpath, exp_size)
        except (OSError, ValueError) as exc:
            raise ManifestValidationError(f"cannot read {label} object {fpath}: {exc}") from exc
        actual_sha = sha256(snap).hexdigest()
        if len(snap) != exp_size or actual_sha != exp_sha:
            raise ManifestValidationError(
                f"SHA/size mismatch for {key}: got ({len(snap)}, {actual_sha}), expected ({exp_size}, {exp_sha})"
            )
        snapshots[label] = snap
        meta[label] = {"key": key, "size_bytes": exp_size, "sha256": exp_sha, "path": str(fpath)}

    return snapshots, manifest_sha, meta


# ---------------------------------------------------------------------------
# Strict PIT data loaders (TRAIN <= 2018-10-26, HOLDOUT <= 2026-05-31)
# ---------------------------------------------------------------------------

def _cot_release_date_v2(as_of: pd.Timestamp) -> pd.Timestamp:
    """PIT release date: CFTC Legacy Tue->Fri + documented 2013 & 2018-19 shutdown schedules."""
    ts = pd.Timestamp(as_of).normalize()
    rel = m2_cot_data.cot_release_date(ts, extra_lag_days=0)
    if ts in SHUTDOWN_EXTRA_RELEASES:
        rel = max(rel, SHUTDOWN_EXTRA_RELEASES[ts])
    return rel


def _align_fred_pit(
    fred_wide: pd.DataFrame, dates: pd.DatetimeIndex, max_allowed_date: pd.Timestamp,
) -> pd.DataFrame:
    """Strictly causal PIT alignment for FRED H.15 TIPS (DFII10, T10YIE) with 2-session lag."""
    if len(dates) == 0 or len(fred_wide) == 0:
        raise ManifestValidationError("empty dates or FRED H.15 frame")
    if (dates > max_allowed_date).any():
        raise ManifestValidationError(f"session dates exceed boundary {max_allowed_date.date()}")
    if (fred_wide.index > max_allowed_date).any():
        raise ManifestValidationError(f"FRED H.15 dates exceed boundary {max_allowed_date.date()}")
    for col in FRED_REQUIRED_SERIES:
        if col not in fred_wide.columns:
            raise ManifestValidationError(f"FRED H.15 missing required series: {col}")

    sub = fred_wide.loc[fred_wide.index <= dates[-1], list(FRED_REQUIRED_SERIES)].sort_index().astype(float)
    left = pd.DataFrame({"date": dates})
    right = sub.reset_index().rename(columns={sub.index.name or "index": "date"})
    merged = pd.merge_asof(
        left, right, on="date", direction="backward", tolerance=pd.Timedelta(days=FRED_FFILL_LIMIT + 3),
    ).set_index("date")
    aligned = merged.ffill(limit=FRED_FFILL_LIMIT)
    return aligned.shift(FRED_PIT_LAG_SESSIONS)


def _align_cot_feature(
    df: pd.DataFrame, feature: pd.Series, dates: pd.DatetimeIndex, max_allowed_date: pd.Timestamp,
) -> np.ndarray:
    """PIT-causal COT alignment: session S sees latest weekly observation with release_date <= S."""
    if len(dates) == 0 or df.empty:
        raise ManifestValidationError("empty dates or COT table")
    if (dates > max_allowed_date).any():
        raise ManifestValidationError(f"session dates exceed boundary {max_allowed_date.date()}")
    if (df["as_of_date"] > max_allowed_date).any():
        raise ManifestValidationError(f"COT as_of_date exceeds boundary {max_allowed_date.date()}")
    rel = pd.to_datetime(df["release_date"]).to_numpy(dtype="datetime64[ns]")
    val = np.asarray(feature, dtype=float)
    sess = pd.to_datetime(dates).to_numpy(dtype="datetime64[ns]")
    idx = np.searchsorted(rel, sess, side="right") - 1
    out = np.full(len(sess), np.nan, dtype=float)
    valid = idx >= 0
    out[valid] = val[idx[valid]]
    return out


def load_train_inputs(
    data_root: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, pd.DataFrame], dict[str, Any], dict[str, Any]]:
    """Load verified TRAIN-only (<= 2018-10-26) ETF, FRED H.15 TIPS, and Legacy COT."""
    adj_o, adj_c, qa, etf_prov = H8.load_train_panel(data_root=data_root)
    raw_m1 = m1_data.load_external_raw()
    fred_wide = raw_m1.fred_h15.loc[:, list(FRED_REQUIRED_SERIES)].copy()
    if (fred_wide.index > TRAIN_CUTOFF).any():
        raise ManifestValidationError("TRAIN FRED H.15 exceeded 2018-10-26 cutoff")

    cot_all = m2_cot_data.get_cot_weekly("futures_only")
    cot_qa = m2_cot_data.get_cot_qa("futures_only")
    cot_tables = {k: cot_all[k].copy() for k in COT_REQUIRED_CONTRACTS}
    for k, df in cot_tables.items():
        if (df["as_of_date"] > TRAIN_CUTOFF).any():
            raise ManifestValidationError(f"TRAIN COT {k} exceeded 2018-10-26 cutoff")

    prov = {
        "mode": "train",
        "etf": etf_prov,
        "fred_h15": raw_m1.provenance["fred"],
        "cot_legacy": cot_qa,
    }
    return adj_o, adj_c, fred_wide, cot_tables, qa, prov


def load_holdout_inputs(
    data_root: Path,
    etf_key: str = "raw/us_holdout_etf.parquet",
    fred_key: str = "raw/fred_h15_tips.parquet",
    cot_key: str = "raw/cot_legacy_dx_zn_zb.parquet",
    expected_manifest_sha: str | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, pd.DataFrame], dict[str, Any], dict[str, Any]]:
    """Load verified full-history + holdout bundle (<= 2026-05-31). Caller MUST verify token first."""
    req_keys = {"etf": etf_key, "fred": fred_key, "cot": cot_key}
    snaps, manifest_sha, meta = verify_manifest_bundle(
        data_root, required_keys=req_keys, expected_manifest_sha=expected_manifest_sha,
    )

    # 1. Validate ETF parquet (exact H8 rules + <= SEAL_CUTOFF)
    etf_src = pq.ParquetFile(pa.BufferReader(snaps["etf"]))
    if etf_src.schema_arrow.field("date").type != pa.timestamp("ns"):
        raise ManifestValidationError("expected timestamp[ns] date column in holdout ETF parquet")
    etf_df = pq.read_table(
        pa.BufferReader(snaps["etf"]), columns=["date", "ticker", "open", "close", "adj_close"], partitioning=None,
    ).to_pandas()
    dates_col = etf_df["date"]
    if dates_col.isna().any() or (dates_col != dates_col.dt.normalize()).any():
        raise ManifestValidationError("null or non-midnight dates in holdout ETF panel")
    if (dates_col > SEAL_CUTOFF).any():
        raise ManifestValidationError(f"ETF panel contains sealed post-{SEAL_CUTOFF.date()} dates")
    if (dates_col >= HOLDOUT_START).sum() == 0:
        raise ManifestValidationError("holdout ETF panel has zero rows >= 2018-10-27")

    prices = etf_df[["open", "close", "adj_close"]].to_numpy(dtype=float)
    if (set(etf_df["ticker"]) != set(SYMBOLS) or etf_df.duplicated(["date", "ticker"]).any()
            or (~np.isfinite(prices)).any() or (prices <= 0).any()):
        raise ManifestValidationError("invalid tickers, duplicates, or non-positive/non-finite ETF prices")
    if xcals.__version__ != "4.13.4":
        raise ManifestValidationError(f"expected exchange_calendars 4.13.4, got {xcals.__version__}")
    end_dt = pd.Timestamp(dates_col.max())
    sessions = xcals.get_calendar("XNYS", start=TRAIN_START, end=end_dt).sessions_in_range(TRAIN_START, end_dt)
    piv = etf_df[etf_df["date"] >= TRAIN_START].pivot(index="date", columns="ticker", values=["open", "close", "adj_close"])
    if not piv.index.equals(sessions) or piv.isna().any().any():
        raise ManifestValidationError("incomplete or unexpected XNYS sessions in holdout ETF panel")
    raw_o, raw_c, adj_c = piv["open"].loc[:, SYMBOLS], piv["close"].loc[:, SYMBOLS], piv["adj_close"].loc[:, SYMBOLS]
    adj_o = raw_o * (adj_c / raw_c)
    if not np.isfinite(adj_o.to_numpy(dtype=float)).all() or (adj_o.to_numpy(dtype=float) <= 0).any():
        raise ManifestValidationError("invalid adjusted opens in holdout ETF panel")

    # 2. Validate FRED H.15 TIPS parquet (DFII10, T10YIE, <= SEAL_CUTOFF)
    fr_df = pq.read_table(
        pa.BufferReader(snaps["fred"]), columns=["series", "date", "value"], partitioning=None,
    ).to_pandas()
    fr_df["date"] = pd.to_datetime(fr_df["date"]).dt.normalize()
    if fr_df["date"].isna().any() or (fr_df["date"] > SEAL_CUTOFF).any():
        raise ManifestValidationError(f"FRED H.15 contains null or sealed post-{SEAL_CUTOFF.date()} dates")
    fr_sub = fr_df[fr_df["series"].isin(FRED_REQUIRED_SERIES)]
    if fr_sub.duplicated(["series", "date"]).any():
        raise ManifestValidationError("duplicate (series, date) in holdout FRED H.15")
    fred_wide = fr_sub.pivot(index="date", columns="series", values="value").sort_index().astype(float)
    for col in FRED_REQUIRED_SERIES:
        if col not in fred_wide.columns or fred_wide[col].dropna().empty:
            raise ManifestValidationError(f"holdout FRED H.15 missing {col}")

    # 3. Validate Legacy COT parquet (DX, ZN, ZB, <= SEAL_CUTOFF)
    cot_tbl = pq.read_table(pa.BufferReader(snaps["cot"]), partitioning=None).to_pandas()
    req_cot_cols = {"contract", "as_of_date", "oi", "spec_net"}
    if not req_cot_cols.issubset(cot_tbl.columns):
        raise ManifestValidationError(f"holdout COT missing columns: {sorted(req_cot_cols - set(cot_tbl.columns))}")
    cot_tbl["as_of_date"] = pd.to_datetime(cot_tbl["as_of_date"]).dt.normalize()
    if cot_tbl["as_of_date"].isna().any() or (cot_tbl["as_of_date"] > SEAL_CUTOFF).any():
        raise ManifestValidationError(f"COT contains null or sealed post-{SEAL_CUTOFF.date()} dates")
    has_rel = "release_date" in cot_tbl.columns
    if has_rel:
        cot_tbl["release_date"] = pd.to_datetime(cot_tbl["release_date"]).dt.normalize()
        if (cot_tbl["release_date"] > SEAL_CUTOFF).any():
            raise ManifestValidationError(f"COT release_date exceeds sealed {SEAL_CUTOFF.date()}")

    cot_tables: dict[str, pd.DataFrame] = {}
    for alias in COT_REQUIRED_CONTRACTS:
        sub = cot_tbl[cot_tbl["contract"] == alias].copy()
        if sub.empty or sub["as_of_date"].duplicated().any():
            raise ManifestValidationError(f"missing or duplicate COT rows for {alias}")
        if (sub["oi"] <= 0).any() or not np.isfinite(sub["spec_net"].to_numpy(dtype=float)).all():
            raise ManifestValidationError(f"invalid oi or spec_net in COT {alias}")
        formula_rel = sub["as_of_date"].map(_cot_release_date_v2)
        if has_rel:
            sub["release_date"] = pd.concat([formula_rel, sub["release_date"]], axis=1).max(axis=1)
        else:
            sub["release_date"] = formula_rel
        sub = sub.sort_values(["as_of_date", "release_date"]).reset_index(drop=True)
        if not sub["release_date"].is_monotonic_increasing:
            raise ManifestValidationError(f"non-monotonic release_date in COT {alias}")
        cot_tables[alias] = sub

    qa = {
        "etf_physical_rows": int(len(etf_df)),
        "common_sessions": int(len(sessions)),
        "train_sessions": int((sessions <= TRAIN_CUTOFF).sum()),
        "holdout_sessions": int((sessions >= HOLDOUT_START).sum()),
        "start_date": sessions[0].date().isoformat(),
        "end_date": sessions[-1].date().isoformat(),
        "symbols_count": len(SYMBOLS),
        "fred_rows": int(len(fred_wide)),
        "cot_rows": {k: int(len(v)) for k, v in cot_tables.items()},
    }
    prov = {
        "mode": "holdout",
        "manifest_sha256": manifest_sha,
        "inputs": meta,
    }
    return adj_o, adj_c, fred_wide, cot_tables, qa, prov


# ---------------------------------------------------------------------------
# Fixed causal signal rules (5 clusters + 4CL & 5CL Equal-Weight blends)
# ---------------------------------------------------------------------------

def targets_m123_06(
    fred_wide: pd.DataFrame, dates: pd.DatetimeIndex, days: np.ndarray, max_allowed_date: pd.Timestamp,
) -> np.ndarray:
    """ROSTER2-04: M123-06 (DFII10 + T10YIE 42d change, thr=0.25, PIT lag 2, QQQ=0%, TLT=0%)."""
    aligned = _align_fred_pit(fred_wide, dates, max_allowed_date=max_allowed_date)
    d_be = (aligned["T10YIE"] - aligned["T10YIE"].shift(42)).to_numpy(dtype=float)
    d_ry = (aligned["DFII10"] - aligned["DFII10"].shift(42)).to_numpy(dtype=float)
    if not (np.isfinite(d_be[days]).all() and np.isfinite(d_ry[days]).all()):
        raise ValueError("non-finite TIPS breakeven/real-yield change in M123-06")
    w_defl = _vec(IEF=0.80, GLD=0.20)
    w_gold_eq = _vec(SPY=0.50, GLD=0.50)
    w_eq = _vec(SPY=1.00)
    return np.array([
        w_defl if d_be[int(d)] <= -0.25 else (w_gold_eq if d_ry[int(d)] <= -0.25 else w_eq)
        for d in days
    ])


def targets_m231_13(
    cot_tables: dict[str, pd.DataFrame], dates: pd.DatetimeIndex, days: np.ndarray, max_allowed_date: pd.Timestamp,
) -> np.ndarray:
    """ROSTER2-05: M231-13 (DX + ZN/ZB 78w spec_net z-score, thr=1.00, QQQ=0%, TLT=0%)."""
    z_dx = _align_cot_feature(
        cot_tables["DX"], m2_cot_data.rolling_zscore(cot_tables["DX"]["spec_net"], 78), dates, max_allowed_date,
    )
    z_zn = _align_cot_feature(
        cot_tables["ZN"], m2_cot_data.rolling_zscore(cot_tables["ZN"]["spec_net"], 78), dates, max_allowed_date,
    )
    z_zb = _align_cot_feature(
        cot_tables["ZB"], m2_cot_data.rolling_zscore(cot_tables["ZB"]["spec_net"], 78), dates, max_allowed_date,
    )
    score = 0.5 * (-z_dx) + 0.25 * (z_zn + z_zb)
    w_hi = _vec(SPY=1.00)
    w_mid = _vec(SPY=0.60, IEF=0.30, GLD=0.10)
    w_lo = _vec(IEF=0.80, GLD=0.20)
    out = np.empty((len(days), len(SYMBOLS)), dtype=float)
    for i, d in enumerate(days):
        v = score[int(d)]
        if not np.isfinite(v):
            out[i] = w_mid
        elif v >= 1.00:
            out[i] = w_hi
        elif v <= -1.00:
            out[i] = w_lo
        else:
            out[i] = w_mid
    return out


def _validate_targets(targets: np.ndarray, n_days: int, label: str) -> None:
    if (targets.shape != (n_days, len(SYMBOLS)) or not np.isfinite(targets).all()
            or (targets < -1e-15).any()
            or not np.allclose(targets.sum(axis=1), 1.0, rtol=0.0, atol=1e-12)):
        raise ValueError(f"invalid target weights for {label}")


def build_combo_ew_targets(
    sleeve_schedules: dict[str, tuple[np.ndarray, np.ndarray]],
    sleeve_names: tuple[str, ...],
    start_idx: int,
    label: str,
) -> tuple[np.ndarray, np.ndarray]:
    """Equal-weight (1/K) causal ETF-level blend on the union of constituent rebalance days."""
    day_set = {int(start_idx)}
    for name in sleeve_names:
        s_days, _ = sleeve_schedules[name]
        if int(s_days[0]) > start_idx:
            raise ValueError(f"sleeve {name} starts at {s_days[0]} > combo start {start_idx}")
        day_set.update(int(d) for d in s_days if int(d) >= start_idx)
    days = np.array(sorted(day_set), dtype=int)
    w_out = np.zeros((len(days), len(SYMBOLS)), dtype=float)
    alpha = 1.0 / len(sleeve_names)
    for row_i, d in enumerate(days):
        w = np.zeros(len(SYMBOLS), dtype=float)
        for name in sleeve_names:
            s_days, s_tgts = sleeve_schedules[name]
            pos = int(np.searchsorted(s_days, d, side="right")) - 1
            if pos < 0:
                raise ValueError(f"no prior target for {name} at day {d}")
            w += alpha * s_tgts[pos]
        w = np.clip(w, 0.0, 1.0)
        w /= w.sum()
        w_out[row_i] = w
    _validate_targets(w_out, len(days), label)
    return days, w_out


def build_roster_v2_schedules(
    adj_c: pd.DataFrame,
    fred_wide: pd.DataFrame,
    cot_tables: dict[str, pd.DataFrame],
    mode: str,
) -> tuple[dict[str, tuple[np.ndarray, np.ndarray]], int]:
    """Build deterministic (days, targets) for all 7 v2 roster items and return benchmark start_idx."""
    dates = adj_c.index
    n = len(adj_c)
    if mode == "train":
        max_dt = TRAIN_CUTOFF
        d_low = np.arange(385, n - 2, 10, dtype=int)
        d_b01 = np.arange(253, n - 2, 5, dtype=int)
        d_b25 = np.arange(253, n - 2, 5, dtype=int)
        d_m1 = np.arange(260, n - 2, 10, dtype=int)
        d_m2 = m2_cot_data.friday_signal_days(dates, warmup=253, cadence_weeks=1)
        combo_start = TRAIN_COMBO_START_IDX
    elif mode == "holdout":
        max_dt = SEAL_CUTOFF
        h_idx = int(dates.searchsorted(HOLDOUT_START, side="left"))
        if h_idx < 385 or h_idx >= n - 2:
            raise ValueError(f"insufficient warmup or holdout sessions: h_idx={h_idx}, n={n}")
        d_low = np.arange(h_idx, n - 2, 10, dtype=int)
        d_b01 = np.arange(h_idx, n - 2, 5, dtype=int)
        d_b25 = np.arange(h_idx, n - 2, 5, dtype=int)
        d_m1 = np.arange(h_idx, n - 2, 10, dtype=int)
        eow = m2_cot_data.friday_signal_days(dates, warmup=h_idx, cadence_weeks=1)
        d_m2 = np.unique(np.concatenate(([h_idx], eow))).astype(int)
        combo_start = h_idx
    else:
        raise ValueError(f"unsupported mode: {mode}")

    t_low = H8.targets_lowdur_315(adj_c, d_low)
    t_b01 = H8.targets_b01x_18(adj_c, d_b01)
    t_b25 = H8.targets_b25x_15(adj_c, d_b25)
    t_m1 = targets_m123_06(fred_wide, dates, d_m1, max_allowed_date=max_dt)
    t_m2 = targets_m231_13(cot_tables, dates, d_m2, max_allowed_date=max_dt)
    for lbl, d_arr, t_arr in (
        ("LOWDUR_315", d_low, t_low), ("B01X_18", d_b01, t_b01), ("B25X_15", d_b25, t_b25),
        ("M123_06", d_m1, t_m1), ("M231_13", d_m2, t_m2),
    ):
        _validate_targets(t_arr, len(d_arr), lbl)

    schedules: dict[str, tuple[np.ndarray, np.ndarray]] = {
        "LOWDUR_315": (d_low, t_low),
        "B01X_18": (d_b01, t_b01),
        "B25X_15": (d_b25, t_b25),
        "M123_06": (d_m1, t_m1),
        "M231_13": (d_m2, t_m2),
    }
    schedules["COMBO_4CL_EW"] = build_combo_ew_targets(schedules, COMBO_4_SLEEVES, combo_start, "COMBO_4CL_EW")
    schedules["COMBO_5CL_EW"] = build_combo_ew_targets(schedules, COMBO_5_SLEEVES, combo_start, "COMBO_5CL_EW")
    return schedules, combo_start


def simulate_non_netted_ew(
    sleeve_navs: dict[str, pd.Series],
    sleeve_names: tuple[str, ...],
    start_idx: int,
    dates: pd.DatetimeIndex,
    fee: float,
    lag: int,
) -> pd.Series:
    """Conservative unnetted cost check: each sleeve pays own fees + monthly EW rebalance fee."""
    first_fill, final = start_idx + lag, len(dates) - 1
    k = len(sleeve_names)
    s_mat = np.column_stack([sleeve_navs[s].reindex(dates).to_numpy(dtype=float) for s in sleeve_names])
    rebal_fills = {d + lag for d in range(start_idx, final, 21) if d + lag < final}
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


def evaluate_holdout_gates_v2(
    item_reports: dict[str, dict[str, Any]],
    holm_p: dict[str, float],
) -> dict[str, dict[str, Any]]:
    """Reuse H8 8-gate evaluator with M=7 Holm-Bonferroni metadata."""
    base_v = M.evaluate_holdout_gates(item_reports, holm_p)
    m = len(holm_p)
    out: dict[str, dict[str, Any]] = {}
    for slug, v in base_v.items():
        out[slug] = {
            "holm_m": m,
            "holm_p": float(holm_p[slug]),
            "checks": v["checks"],
            "pass_all": v["pass_all"],
            "verdict": v["verdict"],
        }
    return out


# ---------------------------------------------------------------------------
# End-to-end TRAIN diagnostic and HOLDOUT runner
# ---------------------------------------------------------------------------

def run_train_mode(data_root: Path | None = None) -> dict[str, Any]:
    """Run TRAIN parity reproduction + 5-cluster correlations + era-split diagnostic (denominator +0)."""
    adj_o, adj_c, fred_wide, cot_tables, qa, prov = load_train_inputs(data_root=data_root)
    dates = adj_c.index
    op, cl = adj_o.to_numpy(dtype=float), adj_c.to_numpy(dtype=float)

    schedules, combo_start = build_roster_v2_schedules(adj_c, fred_wide, cot_tables, mode="train")
    benchmarks = H8.simulate_benchmarks(adj_o, adj_c, combo_start)
    spy_c, b6_c = benchmarks["SPY"]["base"], benchmarks["BAL_60_40"]["base"]

    items_out: dict[str, Any] = {}
    base_navs: dict[str, pd.Series] = {}
    sleeve_sc_navs: dict[str, dict[str, pd.Series]] = {sc: {} for sc in SCENARIOS}

    for spec in ROSTER_V2_SPECS:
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
            if spec.slug in SLEEVE_ORDER_5:
                sleeve_sc_navs[sc_name][spec.slug] = ser
        base_navs[spec.slug] = nav_series["base"]

        eras_by_sc = {
            sc: {ek: M.window_metrics(nav_series[sc], spy_c, b6_c, a, b) for ek, (a, b) in ERA_WINDOWS.items()}
            for sc in SCENARIOS
        }
        entry: dict[str, Any] = {
            "roster_id": spec.roster_id,
            "origin_cell": spec.origin_cell,
            "family": spec.family,
            "params": spec.params,
            "paths": paths_out,
            "eras": eras_by_sc,
            "annual_common": M.annual_summary(nav_series["base"].loc["2006-09-12":], spy_c, b6_c),
        }
        if spec.slug in ("COMBO_4CL_EW", "COMBO_5CL_EW"):
            s_names = COMBO_4_SLEEVES if spec.slug == "COMBO_4CL_EW" else COMBO_5_SLEEVES
            nn_b = simulate_non_netted_ew(sleeve_sc_navs["base"], s_names, combo_start, dates, *SCENARIOS["base"])
            nn_2 = simulate_non_netted_ew(sleeve_sc_navs["cost_2x"], s_names, combo_start, dates, *SCENARIOS["cost_2x"])
            entry["non_netted_check"] = {
                "base": {ek: M.window_metrics(nn_b, spy_c, b6_c, a, b) for ek, (a, b) in ERA_WINDOWS.items()},
                "cost_2x": {ek: M.window_metrics(nn_2, spy_c, b6_c, a, b) for ek, (a, b) in ERA_WINDOWS.items()},
            }
        items_out[spec.slug] = entry

    bench_eras = {
        bn: {ek: M.window_metrics(benchmarks[bn]["base"], spy_c, b6_c, a, b) for ek, (a, b) in ERA_WINDOWS.items()}
        for bn in ("SPY", "BAL_60_40", "SPY60_QQQ40")
    }
    corr_labels = list(SLEEVE_ORDER_5) + ["COMBO_4CL_EW", "COMBO_5CL_EW", "SPY"]
    nav_with_spy = {**base_navs, "SPY": spy_c}
    corrs = {
        "era1_2006_2011": M.pair_corr_matrix(nav_with_spy, corr_labels, "2006-09-12", "2011-12-30"),
        "era2_2012_2018": M.pair_corr_matrix(nav_with_spy, corr_labels, "2012-01-01", "2018-10-26"),
        "full_common": M.pair_corr_matrix(nav_with_spy, corr_labels, "2006-09-12", "2018-10-26"),
    }
    prereg_path = HERE / PREREG_FILENAME
    return {
        "lane": "N1",
        "mode": "train",
        "scope": "TRAIN_ONLY_NOT_G",
        "cells_counted_in_denominator": 0,
        "exhausted_us_denominator_with_n1": EXHAUSTED_US_DENOMINATOR_WITH_N1,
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
    etf_key: str = "raw/us_holdout_etf.parquet",
    fred_key: str = "raw/fred_h15_tips.parquet",
    cot_key: str = "raw/cot_legacy_dx_zn_zb.parquet",
    token_path: Path | None = None,
    prereg_path: Path | None = None,
    n_null: int = NULL_RUNS_HOLDOUT,
    null_seed: int = NULL_SEED_HOLDOUT,
) -> dict[str, Any]:
    """Run 1-shot gated holdout evaluation (>= 2018-10-27 .. <= 2026-05-31). Token checked FIRST."""
    token_info = verify_holdout_approval_token(token_path=token_path, prereg_path=prereg_path)
    exp_msha = token_info["token_manifest_sha256"] or None
    adj_o, adj_c, fred_wide, cot_tables, qa, prov = load_holdout_inputs(
        data_root, etf_key=etf_key, fred_key=fred_key, cot_key=cot_key, expected_manifest_sha=exp_msha,
    )
    dates = adj_c.index
    op, cl = adj_o.to_numpy(dtype=float), adj_c.to_numpy(dtype=float)

    schedules, h_start = build_roster_v2_schedules(adj_c, fred_wide, cot_tables, mode="holdout")
    h_start_dt, h_end_dt = dates[h_start].date().isoformat(), dates[-1].date().isoformat()
    benchmarks = H8.simulate_benchmarks(adj_o, adj_c, h_start)
    spy_b, b6_b = benchmarks["SPY"]["base"], benchmarks["BAL_60_40"]["base"]

    items_out: dict[str, Any] = {}
    sleeve_sc_navs: dict[str, dict[str, pd.Series]] = {sc: {} for sc in SCENARIOS}
    raw_null_p: dict[str, float] = {}

    for i_spec, spec in enumerate(ROSTER_V2_SPECS):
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
            if spec.slug in SLEEVE_ORDER_5:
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
        if spec.slug in ("COMBO_4CL_EW", "COMBO_5CL_EW"):
            s_names = COMBO_4_SLEEVES if spec.slug == "COMBO_4CL_EW" else COMBO_5_SLEEVES
            nn_b = simulate_non_netted_ew(sleeve_sc_navs["base"], s_names, h_start, dates, *SCENARIOS["base"])
            nn_2 = simulate_non_netted_ew(sleeve_sc_navs["cost_2x"], s_names, h_start, dates, *SCENARIOS["cost_2x"])
            entry["non_netted_check"] = {
                "base": M.window_metrics(nn_b, spy_b, b6_b, h_start_dt, h_end_dt),
                "cost_2x": M.window_metrics(nn_2, spy_b, b6_b, h_start_dt, h_end_dt),
            }
        items_out[spec.slug] = entry

    holm_p = M.holm_bonferroni(raw_null_p)
    verdicts = evaluate_holdout_gates_v2(items_out, holm_p)
    return {
        "lane": "N1",
        "mode": "holdout",
        "scope": "HOLDOUT_1SHOT_FROZEN",
        "cells_counted_in_denominator": ROSTER_HOLDOUT_CELLS,
        "exhausted_us_denominator_with_n1": EXHAUSTED_US_DENOMINATOR_WITH_N1,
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
    ap.add_argument("--etf-key", default="raw/us_holdout_etf.parquet")
    ap.add_argument("--fred-key", default="raw/fred_h15_tips.parquet")
    ap.add_argument("--cot-key", default="raw/cot_legacy_dx_zn_zb.parquet")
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
            payload = run_holdout_mode(
                data_root=args.data_root, etf_key=args.etf_key, fred_key=args.fred_key, cot_key=args.cot_key,
            )
        out_sha = _atomic_write_json(out_path, payload)
        print(f"N1 v2 {args.mode} OK: out={out_path} sha={out_sha[:12]} cells={payload['cells_counted_in_denominator']}")
    except (HoldoutApprovalError, ManifestValidationError, OSError, RuntimeError, ValueError, KeyError) as exc:
        ap.exit(2, f"US-ROSTER-V2: {exc}\n")


if __name__ == "__main__":
    main()
