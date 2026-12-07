"""Lane Z6: Bounded Binance Vision 1m daily acquisition for 54-symbol TRAIN coverage.

Strict guardrails:
  - TRADING_DATA_DIR must equal /home/noroot/CODE/Coin_Trade/trading_data (fail-closed).
  - Strictly free, public Binance Vision bulk archive (data.binance.vision), 0 API keys, 0 spend.
  - Holdout & sealed blocked: daily URLs limited to 2020-11-01 .. 2023-11-06 inclusive;
    local monthly archives limited to 2020-11 .. 2023-10 (never opens 2023-11.parquet).
  - Never overwrites existing files (idempotent on identical SHA-256, raises on mismatch).
  - Enforces >= 40 GB free disk space on TRADING_DATA_DIR before writes.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener
import zipfile

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir, require_within_trading_data  # noqa: E402
import ba2_loaders  # noqa: E402  (read-only import)
import hx_coin  # noqa: E402  (read-only import)

START_DAY = "2020-11-01"
TRAIN_END_DAY = "2023-11-06"
SEALED_START_DAY = "2026-06-01"
MONTHLY_MIN = "2020-11"
MONTHLY_MAX = "2023-10"
MONTHS_LOCAL = tuple(str(m) for m in pd.period_range(MONTHLY_MIN, MONTHLY_MAX, freq="M"))

GAP_DATES = (
    "2022-02-26", "2022-02-27", "2022-02-28",
    "2022-04-01", "2022-04-02",
)
TAIL_DATES = (
    "2023-11-01", "2023-11-02", "2023-11-03",
    "2023-11-04", "2023-11-05", "2023-11-06",
)

BASE_URL = "https://data.binance.vision/data/futures/um/daily/klines/"
SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,30}USDT$")
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
SHA_RE = re.compile(r"^[a-f0-9]{64}$")

MINUTE_MS = 60_000
DAY_MS = 86_400_000
MIN_FREE_BYTES = 40 * 1024**3
DOWNLOAD_CAP_BYTES = 2 * 1024**3
OBJECT_LIMIT_BYTES = 2 * 1024**2
MEMBER_LIMIT_BYTES = 5 * 1024**2

KLINE_COLS = (
    "open_time", "open", "high", "low", "close", "volume",
    "close_time", "quote_volume", "count",
    "taker_buy_volume", "taker_buy_quote_volume", "ignore",
)
OHLCV_COLS = ("open", "high", "low", "close", "volume", "quote_volume")


def z6_paths(out_subdir: str = "external/crypto/z6_um_intraday") -> tuple[Path, Path, Path]:
    """Return validated (trading_data_root, external_crypto_base, z6_out_dir)."""
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    base = require_within_trading_data(root / "external/crypto")
    out = require_within_trading_data(root / out_subdir)
    return root, base, out


def check_disk_free(path: Path, min_free_bytes: int = MIN_FREE_BYTES) -> int:
    """Fail closed if disk free space is below min_free_bytes (40 GB default)."""
    target = require_within_trading_data(path)
    probe = target if target.exists() else target.parent
    free = int(shutil.disk_usage(probe).free)
    if free < min_free_bytes:
        raise RuntimeError(f"Insufficient disk space: {free} < {min_free_bytes} bytes")
    return free


def assert_train_day_allowed(day: str, max_day: str = TRAIN_END_DAY) -> pd.Timestamp:
    """Strictly validate a UTC calendar date within [START_DAY, max_day] and < SEALED_START_DAY."""
    if not isinstance(day, str) or not DAY_RE.fullmatch(day):
        raise ValueError(f"Invalid YYYY-MM-DD date string: {day!r}")
    ts = pd.Timestamp(day, tz="UTC")
    if ts.strftime("%Y-%m-%d") != day:
        raise ValueError(f"Non-canonical calendar date: {day!r}")
    if day >= SEALED_START_DAY:
        raise ValueError(f"SEALED BLOCKED: date {day} >= {SEALED_START_DAY}")
    if day > max_day:
        raise ValueError(f"HOLDOUT BLOCKED: date {day} > {max_day}")
    if day < START_DAY:
        raise ValueError(f"OUT_OF_WINDOW: date {day} < {START_DAY}")
    return ts


def assert_local_month_allowed(month: str) -> pd.Period:
    """Reject any local monthly archive outside 2020-11..2023-10 (blocks 2023-11 holdout)."""
    if not isinstance(month, str) or not MONTH_RE.fullmatch(month):
        raise ValueError(f"Invalid YYYY-MM month string: {month!r}")
    if month >= SEALED_START_DAY[:7]:
        raise ValueError(f"SEALED BLOCKED: month {month}")
    if month > MONTHLY_MAX:
        raise ValueError(f"HOLDOUT BLOCKED: monthly file {month} > {MONTHLY_MAX}")
    if month < MONTHLY_MIN:
        raise ValueError(f"OUT_OF_WINDOW: month {month} < {MONTHLY_MIN}")
    return pd.Period(month, freq="M")


def daily_1m_key(symbol: str, day: str, max_day: str = TRAIN_END_DAY) -> str:
    """Build bounded relative archive key for Binance Vision daily 1m klines."""
    if not isinstance(symbol, str) or not SYMBOL_RE.fullmatch(symbol):
        raise ValueError(f"Invalid UM symbol: {symbol!r}")
    assert_train_day_allowed(day, max_day=max_day)
    return f"{symbol}/1m/{symbol}-1m-{day}.zip"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    p = require_within_trading_data(path)
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_checksum_sidecar(sidecar_bytes: bytes, body_bytes: bytes, expected_name: str) -> str:
    """Verify Binance Vision .CHECKSUM sidecar format and SHA-256 digest."""
    fields = sidecar_bytes.decode("ascii").strip().split()
    if len(fields) != 2 or not SHA_RE.fullmatch(fields[0]) or fields[1] != expected_name:
        raise ValueError(f"Invalid checksum sidecar for {expected_name}: {fields!r}")
    actual = sha256_bytes(body_bytes)
    if actual != fields[0]:
        raise ValueError(f"SHA-256 mismatch for {expected_name}: {actual} != {fields[0]}")
    return actual


def validate_1m_frame(frame: pd.DataFrame, low_ms: int, high_ms: int, label: str) -> pd.DataFrame:
    """Validate 1m kline timestamps (bounds, alignment, uniqueness, monotonicity) and OHLCV."""
    if frame.empty:
        raise ValueError(f"Empty 1m kline frame: {label}")
    ts = frame["open_time"].to_numpy(dtype=np.int64)
    if (ts < low_ms).any() or (ts >= high_ms).any():
        raise ValueError(f"Timestamp outside [{low_ms}, {high_ms}) in {label}")
    if (ts % MINUTE_MS != 0).any():
        raise ValueError(f"Misaligned 1m open_time in {label}")
    diffs = np.diff(ts)
    if (diffs == 0).any():
        raise ValueError(f"Duplicate open_time in {label}")
    if (diffs < 0).any():
        raise ValueError(f"Non-monotonic open_time in {label}")
    vals = frame[list(OHLCV_COLS)].to_numpy(dtype=np.float64)
    if not np.isfinite(vals).all():
        raise ValueError(f"Non-finite OHLCV values in {label}")
    o, h, lo, c, v, q = vals.T
    if not ((lo > 0) & (lo <= np.minimum(o, c)) & (h >= np.maximum(o, c)) & (v >= 0) & (q >= 0)).all():
        raise ValueError(f"OHLCV invariant violation in {label}")
    return frame


def parse_daily_1m_zip(
    body: bytes, symbol: str, day: str, max_day: str = TRAIN_END_DAY
) -> pd.DataFrame:
    """Parse and strictly validate a Binance Vision daily 1m kline ZIP archive."""
    key = daily_1m_key(symbol, day, max_day=max_day)
    expected_csv = Path(key).with_suffix(".csv").name
    with zipfile.ZipFile(io.BytesIO(body)) as zf:
        infos = zf.infolist()
        if len(infos) != 1 or infos[0].filename != expected_csv:
            raise ValueError(f"Unexpected ZIP members in {key}: {[i.filename for i in infos]}")
        if infos[0].file_size > MEMBER_LIMIT_BYTES:
            raise ValueError(f"ZIP member exceeds size cap: {infos[0].file_size}")
        with zf.open(infos[0]) as stream:
            rows = list(csv.reader(io.TextIOWrapper(stream, encoding="utf-8-sig")))
    if rows and rows[0] and rows[0][0] == "open_time":
        rows.pop(0)
    if not rows or any(len(r) != len(KLINE_COLS) for r in rows):
        raise ValueError(f"Bad CSV row count or column width in {key}")
    frame = pd.DataFrame(rows, columns=list(KLINE_COLS))
    for col in ("open_time", "close_time", "count", "ignore"):
        frame[col] = pd.to_numeric(frame[col], errors="raise").astype(np.int64)
    for col in ("open", "high", "low", "close", "volume", "quote_volume",
                "taker_buy_volume", "taker_buy_quote_volume"):
        frame[col] = pd.to_numeric(frame[col], errors="raise").astype(np.float64)
    day_ts = assert_train_day_allowed(day, max_day=max_day)
    low_ms = int(day_ts.value // 1_000_000)
    high_ms = low_ms + DAY_MS
    return validate_1m_frame(frame, low_ms, high_ms, label=key)


def write_no_overwrite(path: Path, body: bytes) -> str:
    """Write bytes atomically WITHOUT ever overwriting an existing file with different content."""
    target = require_within_trading_data(path)
    if target.exists():
        if not target.is_file():
            raise FileExistsError(f"Refusing to overwrite non-file path: {target}")
        if sha256_file(target) == sha256_bytes(body):
            return "existing_verified"
        raise FileExistsError(f"Refusing to overwrite existing file with different content: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = require_within_trading_data(target.with_name(f"{target.name}.{os.getpid()}.{threading.get_ident()}.part"))
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp, target)
    except FileExistsError:
        if target.is_file() and sha256_file(target) == sha256_bytes(body):
            return "existing_verified"
        raise
    finally:
        if tmp.exists():
            tmp.unlink()
    return "written"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class Downloader:
    """Rate-limited, byte-capped, redirect-disabled HTTP client for data.binance.vision."""

    def __init__(self, min_interval_s: float = 0.08, cap_bytes: int = DOWNLOAD_CAP_BYTES) -> None:
        self.lock = threading.Lock()
        self.min_interval_s = float(min_interval_s)
        self.cap_bytes = int(cap_bytes)
        self.next_t = 0.0
        self.bytes_downloaded = 0

    def get(self, url: str, limit: int) -> bytes | None:
        if not url.startswith(BASE_URL):
            raise ValueError(f"Refusing non-Binance-Vision URL: {url}")
        for attempt in range(4):
            with self.lock:
                wait = max(0.0, self.next_t - time.monotonic())
                if wait > 0:
                    time.sleep(wait)
                self.next_t = time.monotonic() + self.min_interval_s
            try:
                opener = build_opener(ProxyHandler({}), _NoRedirect())
                with opener.open(url, timeout=20) as resp:
                    payload = resp.read(limit + 1)
                    if len(payload) > limit:
                        raise ValueError(f"Response exceeds object limit ({limit}B): {url}")
                    with self.lock:
                        if self.bytes_downloaded + len(payload) > self.cap_bytes:
                            raise RuntimeError("Download byte cap exceeded")
                        self.bytes_downloaded += len(payload)
                    return payload
            except HTTPError as exc:
                code = exc.code
                retry = exc.headers.get("Retry-After", "")
                exc.close()
                if code == 404:
                    return None
                if code != 429 and code < 500 or attempt == 3:
                    raise
                delay = int(retry) if retry.isdecimal() else 2 ** (attempt + 1)
                with self.lock:
                    self.next_t = max(self.next_t, time.monotonic() + delay)
            except URLError:
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
        raise RuntimeError(f"Retries exhausted for {url}")


def fetch_daily_1m(
    downloader: Downloader,
    out_dir: Path,
    symbol: str,
    day: str,
    *,
    max_day: str = TRAIN_END_DAY,
) -> dict[str, Any]:
    """Download (if absent), checksum-verify, parse-validate, and store one daily 1m ZIP."""
    key = daily_1m_key(symbol, day, max_day=max_day)
    target = require_within_trading_data(out_dir / "raw_daily/klines" / key)
    sidecar = require_within_trading_data(target.with_suffix(".zip.CHECKSUM"))
    url = BASE_URL + key

    if target.is_file() and sidecar.is_file():
        body = target.read_bytes()
        chk = sidecar.read_bytes()
        digest = verify_checksum_sidecar(chk, body, target.name)
        frame = parse_daily_1m_zip(body, symbol, day, max_day=max_day)
        return {
            "symbol": symbol, "day": day, "key": key, "status": "existing_verified",
            "rows": int(len(frame)), "bytes": len(body), "sha256": digest,
        }

    chk = downloader.get(url + ".CHECKSUM", 512)
    if chk is None:
        return {"symbol": symbol, "day": day, "key": key, "status": "not_found_404", "rows": 0, "bytes": 0}
    body = downloader.get(url, OBJECT_LIMIT_BYTES)
    if body is None:
        return {"symbol": symbol, "day": day, "key": key, "status": "zip_missing_404", "rows": 0, "bytes": 0}
    digest = verify_checksum_sidecar(chk, body, target.name)
    frame = parse_daily_1m_zip(body, symbol, day, max_day=max_day)
    w_status = write_no_overwrite(target, body)
    write_no_overwrite(sidecar, chk)
    return {
        "symbol": symbol, "day": day, "key": key, "status": w_status,
        "rows": int(len(frame)), "bytes": len(body), "sha256": digest,
    }


def build_inventory_and_plan() -> dict[str, Any]:
    """Build exact 54-symbol inventory (2020-11-01..2023-11-06) and daily acquisition plan."""
    root, base, _ = z6_paths()
    panel_54 = ba2_loaders.load_coin_universe(mode="with_delisted")
    syms_54 = tuple(panel_54.symbols)
    um_15 = set(hx_coin.UM_SYMBOLS)
    d1_meta = json.loads(require_within_trading_data(root / "d1_panel_20261206.json").read_text())
    delisted_cohorts = d1_meta["cohorts"]["um"]

    um_1m_dir = require_within_trading_data(base / "binance/um_klines_1m")
    delist_dir = require_within_trading_data(base / "binance_delisted/data/futures/um/monthly/klines")
    dates = panel_54.dates[: panel_54.highs.shape[0]]

    inventory: list[dict[str, Any]] = []
    gap_jobs: list[tuple[str, str]] = []
    tail_jobs: list[tuple[str, str]] = []
    inactive_probes: list[tuple[str, str]] = []

    for j, sym in enumerate(syms_54):
        valid_days = np.flatnonzero(np.isfinite(panel_54.closes[: len(dates), j]) & (panel_54.closes[: len(dates), j] > 0))
        d_first = dates[valid_days[0]].strftime("%Y-%m-%d") if len(valid_days) else None
        d_last = dates[valid_days[-1]].strftime("%Y-%m-%d") if len(valid_days) else None
        is_delisted = sym in delisted_cohorts
        in_y5 = sym in um_15

        if is_delisted:
            p_dir = require_within_trading_data(delist_dir / sym / "1m")
            local_months = [m for m in MONTHS_LOCAL if (p_dir / f"{sym}-1m-{m}.zip").is_file()]
            src_kind = "local_delisted_zip"
            last_active = delisted_cohorts[sym]["last_active_utc"]
            active_days = int(delisted_cohorts[sym]["active_days_in_panel"])
        else:
            p_dir = require_within_trading_data(um_1m_dir / sym)
            local_months = [m for m in MONTHS_LOCAL if (p_dir / f"{m}.parquet").is_file()]
            src_kind = "local_um_parquet"
            last_active = None
            active_days = int(len(valid_days))

        if active_days == 0 and is_delisted:
            category = "inactive_pre_window_delisted"
        elif active_days == 0 and not is_delisted:
            category = "inactive_post_train_listed"
            inactive_probes.append((sym, TRAIN_END_DAY))
        elif in_y5:
            category = "in_y5_15"
            for d in TAIL_DATES:
                tail_jobs.append((sym, d))
        elif is_delisted:
            category = "active_delisted_18"
        else:
            category = "active_c1_oos_17"
            for d in TAIL_DATES:
                tail_jobs.append((sym, d))

        # Check missing days strictly inside [d_first, d_last] against BA2 daily panel
        missing_daily: list[str] = []
        if len(valid_days):
            span = range(int(valid_days[0]), int(valid_days[-1]) + 1)
            for idx_d in span:
                if not (np.isfinite(panel_54.closes[idx_d, j]) and panel_54.closes[idx_d, j] > 0):
                    day_s = dates[idx_d].strftime("%Y-%m-%d")
                    missing_daily.append(day_s)
                    gap_jobs.append((sym, day_s))

        # Also check LUNA/YFII delisted symbols whose local 1m monthly archives had the same 5d gap
        if sym in ("LUNAUSDT", "YFIIUSDT"):
            for d in GAP_DATES:
                if (sym, d) not in gap_jobs:
                    gap_jobs.append((sym, d))
                    if d not in missing_daily:
                        missing_daily.append(d)

        inventory.append({
            "symbol": sym,
            "category": category,
            "in_y5_15": in_y5,
            "source_kind": src_kind,
            "daily_active_days_2011_2310": active_days,
            "daily_first": d_first,
            "daily_last": d_last,
            "last_active_utc": last_active,
            "local_monthly_1m_count_2011_2310": len(local_months),
            "internal_gap_dates": sorted(set(missing_daily)),
            "needs_tail_2311_01_06": category in ("in_y5_15", "active_c1_oos_17"),
        })

    return {
        "train_window": {"start": START_DAY, "end_inclusive": TRAIN_END_DAY, "monthly_local_max": MONTHLY_MAX},
        "total_symbols": len(syms_54),
        "inventory": inventory,
        "gap_jobs": sorted(set(gap_jobs)),
        "tail_jobs": sorted(set(tail_jobs)),
        "inactive_probes": sorted(set(inactive_probes)),
    }


def run_acquisition(workers: int = 6) -> dict[str, Any]:
    """Execute bounded daily 1m acquisition and persist acquisition receipt."""
    _, _, out_dir = z6_paths()
    free_before = check_disk_free(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    plan = build_inventory_and_plan()
    dl = Downloader()

    def _run_batch(jobs: list[tuple[str, str]]) -> list[dict[str, Any]]:
        if not jobs:
            return []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(lambda job: fetch_daily_1m(dl, out_dir, job[0], job[1]), jobs))

    gap_results = _run_batch(plan["gap_jobs"])
    tail_results = _run_batch(plan["tail_jobs"])
    probe_results = _run_batch(plan["inactive_probes"])

    free_after = check_disk_free(out_dir)
    receipt = {
        "train_window": plan["train_window"],
        "source_base_url": BASE_URL,
        "disk_free_bytes_before": free_before,
        "disk_free_bytes_after": free_after,
        "downloaded_bytes_this_run": dl.bytes_downloaded,
        "gap_jobs_count": len(plan["gap_jobs"]),
        "gap_ok_count": sum(r["status"] in ("written", "existing_verified") for r in gap_results),
        "tail_jobs_count": len(plan["tail_jobs"]),
        "tail_ok_count": sum(r["status"] in ("written", "existing_verified") for r in tail_results),
        "inactive_probe_404_count": sum(r["status"] == "not_found_404" for r in probe_results),
        "inventory": plan["inventory"],
        "gap_results": gap_results,
        "tail_results": tail_results,
        "inactive_probe_results": probe_results,
    }
    receipt_path = require_within_trading_data(out_dir / "z6_acquisition.json")
    payload = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8")
    tmp = require_within_trading_data(receipt_path.with_name(f"z6_acquisition.{os.getpid()}.part"))
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, receipt_path)
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan-only", action="store_true", help="Inspect inventory and plan without downloading")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.plan_only:
        plan = build_inventory_and_plan()
        print(json.dumps({
            "total_symbols": plan["total_symbols"],
            "gap_jobs": len(plan["gap_jobs"]),
            "tail_jobs": len(plan["tail_jobs"]),
            "inactive_probes": plan["inactive_probes"],
        }, indent=2))
        return
    receipt = run_acquisition(workers=args.workers)
    print(json.dumps({
        "gap_ok": f"{receipt['gap_ok_count']}/{receipt['gap_jobs_count']}",
        "tail_ok": f"{receipt['tail_ok_count']}/{receipt['tail_jobs_count']}",
        "inactive_404": f"{receipt['inactive_probe_404_count']}/{len(receipt['inactive_probe_results'])}",
        "downloaded_bytes": receipt["downloaded_bytes_this_run"],
        "disk_free_gb": round(receipt["disk_free_bytes_after"] / 1024**3, 2),
    }, indent=2))


if __name__ == "__main__":
    main()
