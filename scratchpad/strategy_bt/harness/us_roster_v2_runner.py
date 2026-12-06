"""Lane N1: US ETF Fixed Roster v2 Runner (historical TRAIN replay and four-sleeve evaluation, PREREG_US_ROSTER_V2_20261206.md).

Historical TRAIN roster (planned evaluation uses 01, 03, 04 and 05):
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
             seal cutoff (<= 2026-05-31), and 10 gates with Holm-Bonferroni (M = 4).
             The four-sleeve equal-weight combination is reported as a diagnostic.

Frozen runner `lane_t_us_etf.py` and prior lane modules are imported read-only and never modified.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime
from importlib.metadata import version
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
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
HOLDOUT_ROOT_REL = Path("us_roster_v2_holdout")
TRAIN_ROOT_REL = Path("us_roster_v2_train")
# Set only after provenance review of already physically separated TRAIN inputs.
TRAIN_MANIFEST_SHA = None
HOLDOUT_KEYS = {
    "etf": "raw/us_holdout_etf.parquet",
    "fred": "raw/fred_h15_tips.parquet",
    "cot": "raw/cot_legacy_dx_zn_zb.parquet",
    "pit": "raw/pit_evidence.json",
}
TRAIN_KEYS = {"fred": "raw/fred_h15_tips.parquet", "cot": "raw/cot_legacy_dx_zn_zb.parquet"}
RUNTIME_DISTRIBUTIONS = ("exchange-calendars", "numpy", "pandas", "pyarrow")
RUNTIME_FILES = (
    "harness/us_roster_v2_runner.py", "harness/us_roster_runner.py", "harness/h8_roster_metrics.py",
    "harness/m1_data.py", "harness/m2_cot_data.py", "harness/hx_us.py",
    "aws_sprint/lane_t_us_etf.py", "orderblock_loop/research_paths.py",
)
PREREG_FILENAME = "PREREG_US_ROSTER_V2_20261206.md"

TRAIN_START = L.START                      # 2004-11-18
TRAIN_CUTOFF = L.CUTOFF                    # 2018-10-26
HOLDOUT_START = pd.Timestamp("2018-10-27")
BEAR_2018_SIGNAL = pd.Timestamp("2017-12-29")
EVALUATION_END = pd.Timestamp("2026-05-29")
SEAL_CUTOFF = pd.Timestamp("2026-05-31")   # 2026-06-01+ strictly sealed

TRAIN_COMBO_START_IDX = H8.TRAIN_COMBO_START_IDX  # 455 (2006-09-11 signal -> 2006-09-12 fill)
NULL_RUNS_HOLDOUT = 1000
NULL_SEED_HOLDOUT = 202612069

# Exhausted US cumulative denominators transparently acknowledged:
# H4(2475) + H6(8) + H7(79) + M1(402) + M2(596) + N1_analysis(12) = 3,572
EXHAUSTED_US_DENOMINATOR_WITH_N1 = 3572

FRED_REQUIRED_SERIES = ("DFII10", "T10YIE")
COT_REQUIRED_CONTRACTS = ("DX", "ZN", "ZB")
FRED_PIT_LAG_SESSIONS = 2
FRED_FFILL_LIMIT = 3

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
        {"lookback": 315, "volatility_scale_sqrt_sessions": 315, "thr": 0.30, "vol_win": 63, "step": 10},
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
        {"win_wk": 78, "thr": 1.00, "cadence": "train_week_end_holdout_friday", "pit": "holdout_first_publication_at_close"},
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

HOLDOUT_SLEEVES = ("LOWDUR_315", "B25X_15", "M123_06", "M231_13")
HOLDOUT_SPECS = tuple(spec for spec in ROSTER_V2_SPECS if spec.slug in HOLDOUT_SLEEVES)
ROSTER_HOLDOUT_CELLS = len(HOLDOUT_SPECS)
HOLDOUT_COMBO = "COMBO_4CL_NO_B01X_EW"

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
    payload_bytes = (json.dumps(payload, indent=2, allow_nan=False) + "\n").encode()
    H8.write_data_file(safe_out, payload_bytes, atomic=True)
    return sha256(payload_bytes).hexdigest()


# ---------------------------------------------------------------------------
# Approval token & multi-file manifest verification (fail-closed)
# ---------------------------------------------------------------------------

def _freeze_contract(document: str) -> dict:
    match = re.search(r"```json freeze-contract\n(.*?)\n```", document, re.S)
    if "DRAFT_UNFROZEN" in document or not match:
        raise ValueError("draft or missing freeze contract")
    contract = json.loads(match[1])
    expected = {
        "status": "FROZEN",
        "evaluation_end": EVALUATION_END.date().isoformat(),
        "null_runs": NULL_RUNS_HOLDOUT,
        "null_seed": NULL_SEED_HOLDOUT,
        "roles": HOLDOUT_KEYS,
        "roster_slugs": list(HOLDOUT_SLEEVES),
        "diagnostic_combo": HOLDOUT_COMBO,
        "python_version": ".".join(map(str, sys.version_info[:3])),
        "dependencies": {name: version(name) for name in RUNTIME_DISTRIBUTIONS},
        "runtime_sha256": {name: _file_sha256(HERE.parent / name) for name in RUNTIME_FILES},
    }
    if contract != expected:
        raise ValueError("freeze contract mismatch (status, runtime hashes or fixed evaluation settings)")
    return contract


def verify_holdout_approval_token() -> dict[str, str]:
    """Read only the fixed approval and preregistration paths and check the freeze."""
    try:
        root = _require_td_root()
        token = root / APPROVAL_TOKEN_REL
        try:
            raw = H8.read_data_file(token, 65_536)
        except FileNotFoundError as exc:
            raise ValueError("approval token missing") from exc
        fields = {}
        for line in raw.decode("utf-8").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, value = (field.strip() for field in line.split("=", 1))
            if key in fields or not value:
                raise ValueError("duplicate or empty approval field")
            fields[key] = value
        if fields.get("APPROVED_US_HOLDOUT_V2") != "1":
            raise ValueError("missing explicit v2 approval")
        for key in ("MANIFEST_SHA256", "PREREG_SHA256"):
            if not _SHA256_RE.fullmatch(fields.get(key, "")):
                raise ValueError(f"missing or malformed {key}")
        if not fields.get("APPROVED_BY"):
            raise ValueError("missing approver")
        approved_at = datetime.fromisoformat(fields.get("APPROVED_AT", ""))
        if approved_at.utcoffset() is None:
            raise ValueError("approval timestamp must include timezone")
        doc = (HERE / PREREG_FILENAME).read_bytes()
        if sha256(doc).hexdigest() != fields["PREREG_SHA256"]:
            raise ValueError("preregistration SHA mismatch")
        _freeze_contract(doc.decode("utf-8"))
    except (OSError, ValueError, RuntimeError, TypeError) as exc:
        raise HoldoutApprovalError(str(exc)) from exc
    return {
        "token_sha256": sha256(raw).hexdigest(),
        "prereg_sha256": fields["PREREG_SHA256"],
        "token_manifest_sha256": fields["MANIFEST_SHA256"],
        "approved_by": fields["APPROVED_BY"],
        "approved_at": fields["APPROVED_AT"],
    }


@contextmanager
def _consume_approval(approval: dict[str, str]):
    # One permanent reservation per roster version, including failed/aborted runs.
    path = _require_td_root() / APPROVAL_TOKEN_REL.with_name("US_HOLDOUT_V2_CONSUMED")
    record = json.dumps(approval).encode()
    try:
        H8.write_data_file(path, record)
    except FileExistsError as exc:
        raise HoldoutApprovalError("v2 holdout has already been consumed") from exc
    status = b"aborted"
    try:
        yield
        status = b"completed"
    finally:
        H8.write_data_file(path.with_suffix(".status"), status, atomic=True)


def _verify_manifest_bundle(
    data_root: Path,
    required_keys: dict[str, str],
    manifest_rel: str = "MANIFEST.csv",
    *, expected_manifest_sha: str,
    max_bytes: int = 256 * 1024 * 1024,
) -> tuple[dict[str, bytes], str, dict[str, dict[str, Any]]]:
    """Verify multi-entry MANIFEST.csv (ETF + FRED + COT) and return raw bytes + metadata."""
    root = _safe_data_path(data_root)
    mpath = _safe_data_path(root / manifest_rel)
    try:
        mbytes = H8.read_data_file(mpath, 4 * 1024 * 1024)
    except (OSError, ValueError) as exc:
        raise ManifestValidationError(f"cannot read manifest {mpath}: {exc}") from exc

    manifest_sha = sha256(mbytes).hexdigest()
    if manifest_sha != expected_manifest_sha:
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

    if set(entries) != set(required_keys.values()):
        raise ManifestValidationError("manifest roles do not match fixed contract")

    meta: dict[str, dict[str, Any]] = {}
    for label, key in required_keys.items():
        exp_size, exp_sha = entries[key]
        if exp_size > max_bytes:
            raise ManifestValidationError(f"{label} exceeds size limit: {exp_size} > {max_bytes}")
        fpath = _safe_data_path(root / key.removeprefix("raw/"))
        meta[label] = {"key": key, "size_bytes": exp_size, "sha256": exp_sha, "path": str(fpath)}

    snapshots: dict[str, bytes] = {}
    for label, entry in meta.items():
        try:
            snap = H8.read_data_file(Path(entry["path"]), entry["size_bytes"])
        except (OSError, ValueError) as exc:
            raise ManifestValidationError(f"cannot read {label} object: {exc}") from exc
        if len(snap) != entry["size_bytes"] or sha256(snap).hexdigest() != entry["sha256"]:
            raise ManifestValidationError(f"SHA/size mismatch for {entry['key']}")
        snapshots[label] = snap
    return snapshots, manifest_sha, meta


# ---------------------------------------------------------------------------
# Strict PIT data loaders (TRAIN <= 2018-10-26, HOLDOUT <= 2026-05-31)
# ---------------------------------------------------------------------------

def _verify_pit_evidence(raw: bytes, meta: dict) -> None:
    evidence = json.loads(raw)
    required = {"fred": "ALFRED_FIRST_VINTAGE", "cot": "CFTC_ACTUAL_FIRST_PUBLICATION",
                "etf": "PIT_ADJUSTMENT_AND_RESEARCH_RIGHTS"}
    if set(evidence) != set(required):
        raise ManifestValidationError("PIT evidence roles missing")
    for role, standard in required.items():
        item = evidence[role]
        if (item.get("standard") != standard or item.get("sha256") != meta[role]["sha256"]
                or not item.get("source_record") or not item.get("reviewed_by")):
            raise ManifestValidationError(f"missing approved PIT evidence for {role}")


def _market_closes(start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    cal = xcals.get_calendar("XNYS", start=start, end=end)
    return cal.schedule.loc[start:end, "close"]


def _first_vintage_asof(vintages: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    closes = _market_closes(dates[0], dates[-1]).loc[dates]
    result = {}
    for series, frame in vintages.groupby("series"):
        # Minimum two XNYS sessions after the observation, AND actual release before close.
        delayed = np.asarray(dates.searchsorted(frame["date"], side="left")) + 2
        released = np.asarray(closes.searchsorted(frame["first_available_at"], side="left"))
        usable = np.maximum(delayed, released)
        # Pre-panel history has already served its lag once two sessions have elapsed.
        order = np.lexsort((frame["date"].to_numpy(), usable))
        pos = np.searchsorted(usable[order], np.arange(len(dates)), side="right") - 1
        # Late arrival of an older observation must not roll the usable observation backward.
        obs = frame["date"].to_numpy()[order]
        newest = np.maximum.accumulate(obs.astype("int64"))
        selected = np.searchsorted(newest, newest[np.maximum(pos, 0)], side="left")
        age = dates - pd.DatetimeIndex(obs[selected])
        values = frame["value"].to_numpy()[order][selected]
        result[series] = np.where((pos >= 0) & (age.days <= 10), values, np.nan)
    return pd.DataFrame(result, index=dates)


def _check_pit_coverage(fred, vintages, cot, sessions, holdout):
    aligned = _first_vintage_asof(vintages, sessions)
    if not np.isfinite(aligned.loc["2017-11-01":holdout[-1]].to_numpy()).all():
        raise ManifestValidationError("FRED vintage coverage gap in fixed holdout")
    # Both the 2018 comparison and the holdout need the public COT history.
    evaluation_sessions = sessions[(sessions >= BEAR_2018_SIGNAL) & (sessions <= holdout[-1])]
    closes = _market_closes(evaluation_sessions[0], evaluation_sessions[-1]).loc[evaluation_sessions]
    for alias, frame in cot.items():
        obs = frame["as_of_date"]
        if (obs.iloc[0] > TRAIN_START - pd.Timedelta(weeks=78)
                or (obs.diff().dropna().dt.days > 10).any()
                or (holdout[-1] - obs.iloc[-1]).days > 10):
            raise ManifestValidationError(f"COT observation coverage gap: {alias}")
        release = frame["first_available_at"]
        pos = release.searchsorted(closes, side="right") - 1
        # Historic shutdowns may delay public reporting, while observation weeks remain required.
        exceptions = (("2018-12-22", "2019-03-05"), ("2025-10-01", "2025-12-31"))
        max_age = np.full(len(evaluation_sessions), 14)
        for start, end in exceptions:
            max_age[(evaluation_sessions >= start) & (evaluation_sessions <= end)] = 91
        age = (closes.dt.as_unit("ns").astype("int64").to_numpy() - release.dt.as_unit("ns").astype("int64").to_numpy()[np.maximum(pos, 0)]) / 86_400e9
        if (pos < 77).any() or (age > max_age).any():
            raise ManifestValidationError(f"COT publication coverage gap: {alias}")
    fred.attrs["aligned_first_vintages"] = aligned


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

    if "aligned_first_vintages" in fred_wide.attrs:
        return fred_wide.attrs["aligned_first_vintages"].reindex(dates)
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
    if "first_available_at" in df:
        closes = _market_closes(dates[0], dates[-1]).loc[dates]
        idx = df["first_available_at"].searchsorted(closes, side="right") - 1
    else:
        idx = np.searchsorted(rel, sess, side="right") - 1
    out = np.full(len(sess), np.nan, dtype=float)
    valid = idx >= 0
    out[valid] = val[idx[valid]]
    return out


def load_train_inputs(
    data_root: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, pd.DataFrame], dict[str, Any], dict[str, Any]]:
    """Load verified TRAIN-only (<= 2018-10-26) ETF, FRED H.15 TIPS, and Legacy COT."""
    if not _SHA256_RE.fullmatch(TRAIN_MANIFEST_SHA or ""):
        raise ManifestValidationError("approved physically separated TRAIN FRED/COT manifest is missing")
    root = _require_td_root() / TRAIN_ROOT_REL
    snaps, manifest_sha, meta = _verify_manifest_bundle(root, TRAIN_KEYS, expected_manifest_sha=TRAIN_MANIFEST_SHA)
    fred_wide = m1_data.read_tips_snapshot(snaps["fred"], TRAIN_CUTOFF)
    cot_tables = m2_cot_data.read_legacy_snapshot(snaps["cot"], TRAIN_CUTOFF, COT_REQUIRED_CONTRACTS)
    adj_o, adj_c, qa, etf_prov = H8.load_train_panel(data_root=data_root)
    prov = {"mode": "train", "etf": etf_prov, "manifest_sha256": manifest_sha, "inputs": meta}
    return adj_o, adj_c, fred_wide, cot_tables, qa, prov


def load_holdout_inputs(*args, **kwargs):
    """The public execution entry point owns the only holdout reservation."""
    raise HoldoutApprovalError("direct holdout loading is disabled; use run_holdout_mode")


def _decode_holdout_inputs(snaps: dict[str, bytes], manifest_sha: str, meta: dict):
    """Decode already approved, role-bound byte snapshots."""
    _verify_pit_evidence(snaps["pit"], meta)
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
    end_dt = EVALUATION_END
    if dates_col.max() != end_dt or dates_col.min() != TRAIN_START:
        raise ManifestValidationError("ETF panel does not span the fixed evaluation period")
    sessions = xcals.get_calendar("XNYS", start=TRAIN_START, end=end_dt).sessions_in_range(TRAIN_START, end_dt)
    piv = etf_df[etf_df["date"] >= TRAIN_START].pivot(index="date", columns="ticker", values=["open", "close", "adj_close"])
    if not piv.index.equals(sessions) or piv.isna().any().any():
        raise ManifestValidationError("incomplete or unexpected XNYS sessions in holdout ETF panel")
    raw_o, raw_c, adj_c = piv["open"].loc[:, SYMBOLS], piv["close"].loc[:, SYMBOLS], piv["adj_close"].loc[:, SYMBOLS]
    adj_o = raw_o * (adj_c / raw_c)
    if not np.isfinite(adj_o.to_numpy(dtype=float)).all() or (adj_o.to_numpy(dtype=float) <= 0).any():
        raise ManifestValidationError("invalid adjusted opens in holdout ETF panel")

    fred_wide, vintages = m1_data.read_tips_snapshot(snaps["fred"], SEAL_CUTOFF, with_vintages=True)
    cot_tables = m2_cot_data.read_legacy_snapshot(
        snaps["cot"], SEAL_CUTOFF, COT_REQUIRED_CONTRACTS, with_release_at=True,
    )
    holdout = sessions[sessions >= HOLDOUT_START]
    _check_pit_coverage(fred_wide, vintages, cot_tables, sessions, holdout)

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
    mode: str, *, start_at: pd.Timestamp = HOLDOUT_START,
) -> tuple[dict[str, tuple[np.ndarray, np.ndarray]], int]:
    """Build schedules for historical TRAIN replay or the four-sleeve evaluation."""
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
        h_idx = int(dates.searchsorted(start_at, side="left"))
        if h_idx < 385 or h_idx >= n - 2:
            raise ValueError(f"insufficient warmup or holdout sessions: h_idx={h_idx}, n={n}")
        d_low = np.arange(h_idx, n - 2, 10, dtype=int)
        d_b25 = np.arange(h_idx, n - 2, 5, dtype=int)
        d_m1 = np.arange(h_idx, n - 2, 10, dtype=int)
        eow = m2_cot_data.scheduled_friday_signals(dates, warmup=h_idx)
        d_m2 = np.unique(np.concatenate(([h_idx], eow))).astype(int)
        combo_start = h_idx
    else:
        raise ValueError(f"unsupported mode: {mode}")

    t_low = H8.targets_lowdur_315(adj_c, d_low)
    t_b25 = H8.targets_b25x_15(adj_c, d_b25)
    t_m1 = targets_m123_06(fred_wide, dates, d_m1, max_allowed_date=max_dt)
    t_m2 = targets_m231_13(cot_tables, dates, d_m2, max_allowed_date=max_dt)
    for lbl, d_arr, t_arr in (
        ("LOWDUR_315", d_low, t_low), ("B25X_15", d_b25, t_b25),
        ("M123_06", d_m1, t_m1), ("M231_13", d_m2, t_m2),
    ):
        _validate_targets(t_arr, len(d_arr), lbl)

    schedules: dict[str, tuple[np.ndarray, np.ndarray]] = {
        "LOWDUR_315": (d_low, t_low),
        "B25X_15": (d_b25, t_b25),
        "M123_06": (d_m1, t_m1),
        "M231_13": (d_m2, t_m2),
    }
    if mode == "train":
        t_b01 = H8.targets_b01x_18(adj_c, d_b01)
        _validate_targets(t_b01, len(d_b01), "B01X_18")
        schedules["B01X_18"] = (d_b01, t_b01)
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
    """Historical 21-session close-NAV approximation used in TRAIN diagnostics."""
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


def _simulate_unnetted(op, cl, dates, schedules, names, start, fee, lag):
    """Separate ETF sleeve books and calendar-month capital transfers, all at the open."""
    count = len(names)
    equal = np.full(count, 1.0 / count)
    cash = equal.copy()
    shares = np.zeros((count, op.shape[1]))
    orders = [dict(zip(days + lag, targets, strict=True)) for days, targets in (schedules[n] for n in names)]
    transfers = set(H8.month_end_signals(dates, start)[1:] + lag)
    first = start + lag
    nav = np.ones(len(op))
    for i in range(first, len(op) - 1):
        if i in transfers:
            capital = shares @ op[i] + cash
            desired, _ = L.rebalance(capital, equal, fee)
            scale = desired / capital
            shares *= scale[:, None]
            cash *= scale
        for j, book in enumerate(orders):
            if i in book:
                holdings = shares[j] * op[i]
                if cash[j] > 0:
                    desired = cash[j] * book[i] / (1.0 + fee)
                    cash[j] = 0.0
                else:
                    desired, _ = L.rebalance(holdings, book[i], fee)
                shares[j] = desired / op[i]
        nav[i] = float((shares @ cl[i]).sum() + cash.sum())
    nav[-1] = float((shares @ op[-1]).sum() * (1.0 - fee) + cash.sum())
    return pd.Series(nav[start:], index=dates[start:])


def evaluate_holdout_gates_v2(
    item_reports: dict[str, dict[str, Any]],
    holm_p: dict[str, float],
) -> dict[str, dict[str, Any]]:
    """Reuse H8 8-gate evaluator with M=4 Holm-Bonferroni metadata."""
    if set(item_reports) != set(HOLDOUT_SLEEVES) or set(holm_p) != set(item_reports):
        raise ValueError("exactly four fixed hypotheses required")
    if any(not np.isfinite(p) or not 0 <= p <= 1 for p in holm_p.values()):
        raise ValueError("invalid Holm p-value")
    base_v = M.evaluate_holdout_gates(item_reports, holm_p)
    m = len(holm_p)
    out: dict[str, dict[str, Any]] = {}
    for slug, v in base_v.items():
        report = item_reports[slug]
        checks = {**v["checks"],
                  "bear_2018_relative": bool(report["bear_2018_vs_spy"] >= 0),
                  "random_entry_null": bool(report["random_entry_null"]["net_return_p"] <= 0.05)}
        passed = all(checks.values())
        out[slug] = {
            "holm_m": m,
            "holm_p": float(holm_p[slug]),
            "checks": checks,
            "pass_all": passed,
            "verdict": "HOLDOUT_PASS_FORWARD_CANDIDATE" if passed else "REJECT_FINAL_NO_RETUNE",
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


def run_holdout_mode(data_root: Path | None = None, *, out_path: Path | None = None) -> dict[str, Any]:
    """Reserve this frozen evaluation before reading the approved bundle."""
    approval = verify_holdout_approval_token()
    root = _require_td_root() / HOLDOUT_ROOT_REL
    if data_root is not None and _safe_data_path(data_root) != root:
        raise HoldoutApprovalError("holdout bundle path differs from fixed contract")
    if out_path is not None:
        out_path = _safe_data_path(out_path)
        if out_path.suffix != ".json" or out_path.exists() or not out_path.parent.is_dir():
            raise ValueError("holdout output must be a new JSON in an existing data directory")
    with _consume_approval(approval):
        try:
            args = _verify_manifest_bundle(root, HOLDOUT_KEYS, expected_manifest_sha=approval["token_manifest_sha256"])
        except ManifestValidationError as exc:
            if "manifest SHA mismatch" in str(exc):
                raise HoldoutApprovalError("holdout manifest SHA differs from approval") from exc
            raise
        result = _evaluate_holdout(_decode_holdout_inputs(*args), approval)
        if out_path is not None:
            _atomic_write_json(out_path, result)
        return result


def _evaluate_holdout(inputs, token_info: dict[str, str]) -> dict[str, Any]:
    adj_o, adj_c, fred_wide, cot_tables, qa, prov = inputs
    dates = adj_c.index
    op, cl = adj_o.to_numpy(dtype=float), adj_c.to_numpy(dtype=float)

    schedules, h_start = build_roster_v2_schedules(adj_c, fred_wide, cot_tables, mode="holdout")
    h_start_dt, h_end_dt = dates[h_start].date().isoformat(), dates[-1].date().isoformat()
    benchmarks = H8.simulate_benchmarks(adj_o, adj_c, h_start, calendar_monthly=True)
    spy_b, b6_b = benchmarks["SPY"]["base"], benchmarks["BAL_60_40"]["base"]

    bear_schedules, bear_start = build_roster_v2_schedules(
        adj_c, fred_wide, cot_tables, mode="holdout", start_at=BEAR_2018_SIGNAL,
    )
    dec_end = dates.get_loc(pd.Timestamp("2018-12-31"))
    spy_2018 = L.simulate(op, cl, np.array([bear_start]), np.array([_vec(SPY=1.0)]), BASE_FEE, BASE_LAG)[0][dec_end]

    items_out: dict[str, Any] = {}
    raw_null_p: dict[str, float] = {}

    for i_spec, spec in enumerate(HOLDOUT_SPECS):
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


        h_metrics = {sc: M.window_metrics(nav_series[sc], spy_b, b6_b, h_start_dt, h_end_dt) for sc in SCENARIOS}
        ann_b = M.annual_summary(nav_series["base"], spy_b, b6_b)
        ann_2x = M.annual_summary(nav_series["cost_2x"], spy_b, b6_b)
        null_res = M.circular_shift_null(op, cl, days, tgts, BASE_FEE, BASE_LAG, NULL_RUNS_HOLDOUT, NULL_SEED_HOLDOUT + i_spec,
                                         distinct=True)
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
            "ex_best_year_base": M.ex_best_year_metrics(nav_series["base"], spy_b, b6_b, ann_b, require_full=True),
            "circular_shift_null": null_res,
            "random_entry_null": M.random_entry_null(
                op, cl, days, tgts, BASE_FEE, BASE_LAG, NULL_SEED_HOLDOUT + 100 + i_spec,
            ),
        }
        bear_nav = L.simulate(op, cl, *bear_schedules[spec.slug], BASE_FEE, BASE_LAG)[0]
        entry["bear_2018_vs_spy"] = float(bear_nav[dec_end] - spy_2018)
        items_out[spec.slug] = entry

    combo_days, combo_targets = build_combo_ew_targets(schedules, HOLDOUT_SLEEVES, h_start, HOLDOUT_COMBO)
    combo_diagnostic = {"slug": HOLDOUT_COMBO, "sleeves": list(HOLDOUT_SLEEVES), "metrics": {}, "non_netted_check": {}}
    for sc, (fee, lag) in SCENARIOS.items():
        nav = L.simulate(op, cl, combo_days, combo_targets, fee, lag)[0]
        combo_diagnostic["metrics"][sc] = M.window_metrics(
            pd.Series(nav[h_start:], index=dates[h_start:]), spy_b, b6_b, h_start_dt, h_end_dt,
        )
        if sc in ("base", "cost_2x"):
            combo_diagnostic["non_netted_check"][sc] = M.window_metrics(
                _simulate_unnetted(op, cl, dates, schedules, HOLDOUT_SLEEVES, h_start, fee, lag),
                spy_b, b6_b, h_start_dt, h_end_dt,
            )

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
        "combo_diagnostic": combo_diagnostic,
        "verdicts": verdicts,
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=("train", "holdout"), required=True)
    ap.add_argument("--out", type=Path, required=True, help="New JSON output path inside TRADING_DATA_DIR")
    ap.add_argument("--data-root", type=Path, default=None, help="Directory containing MANIFEST.csv inside TRADING_DATA_DIR")
    args = ap.parse_args(argv)
    try:
        out_path = _safe_data_path(args.out)
        if out_path.exists():
            raise ValueError(f"output already exists: {out_path}")
        if args.mode == "train":
            payload = run_train_mode(data_root=args.data_root)
        else:
            payload = run_holdout_mode(data_root=args.data_root, out_path=out_path)
        out_sha = (sha256((json.dumps(payload, indent=2, allow_nan=False) + "\n").encode()).hexdigest()
                   if args.mode == "holdout" else _atomic_write_json(out_path, payload))
        print(f"N1 v2 {args.mode} OK: out={out_path} sha={out_sha[:12]} cells={payload['cells_counted_in_denominator']}")
    except (HoldoutApprovalError, ManifestValidationError, OSError, RuntimeError, ValueError, KeyError) as exc:
        ap.exit(2, f"US-ROSTER-V2: {exc}\n")


if __name__ == "__main__":
    main()
