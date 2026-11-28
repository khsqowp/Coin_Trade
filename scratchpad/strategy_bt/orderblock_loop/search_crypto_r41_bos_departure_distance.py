"""One preregistered R41 TRAIN diagnostic: BOS departure distance filter."""
from __future__ import annotations

import csv
import fcntl
import hashlib
import io
import json
import math
import os
import re
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import search_crypto as common
import search_crypto_r14 as r14
import search_crypto_r19_match_attrition_audit as r19
import search_crypto_r27_bos_fvg_confluence as r27
import search_crypto_r29_bos_taker_flow as r29
from resource_guard import heavy_task

HERE = Path(__file__).resolve().parent
ROUND = "R41-coin"
PREREG_PATH = HERE / "PREREG_R41_BOS_DEPARTURE_DISTANCE.md"
MASTER_PATH = HERE / "PREREG.md"
EXPECTED_ROWS = 4_217
EXPECTED_N = 4_218
EXPECTED_SPLIT_SHA = "3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45"
CUTOFF_MS = 1_699_286_400_000
MIN_FREE_BYTES = 40 * 1024**3
DEPARTURE_ATR_MIN = 1.5
_PREREG_SHA = hashlib.sha256(PREREG_PATH.read_bytes()).hexdigest()
_MASTER_SHA = hashlib.sha256(MASTER_PATH.read_bytes()).hexdigest()
CONFIG = {
    "experiment": "R41-CRYPTO-OB-BOS-CLOSE-TO-PROXIMAL-EDGE-DISTANCE",
    "base": "R14-4h-bos_origin-1h-first-retest-midpoint-next-open",
    "departure_measure": "signed BOS close to directional zone edge / BOS ATR14",
    "long_formula": "(bos_close-zone.high)/zone.atr_at_signal",
    "short_formula": "(zone.low-bos_close)/zone.atr_at_signal",
    "inclusive_minimum_atr": DEPARTURE_ATR_MIN,
    "entry_exit": "fixed R14; 0.50R;24x1h;12bp;adverse_only",
    "cutoff": "2023-11-06T16:00:00Z",
    "split_manifest_sha256": EXPECTED_SPLIT_SHA,
    "bonferroni_n": EXPECTED_N,
}
CODE_FILES = (
    "crypto.py", "search_crypto.py", "search_crypto_r14.py",
    "search_crypto_r19_match_attrition_audit.py",
    "search_crypto_r27_bos_fvg_confluence.py",
    "search_crypto_r29_bos_taker_flow.py", "data_access.py", "metrics.py",
    "resource_guard.py", "PREREG.md", PREREG_PATH.name,
    "search_crypto_r41_bos_departure_distance.py",
    "tests/test_search_crypto_r41_bos_departure_distance.py",
    "universe/CRYPTO_35.csv",
)


class AppendUncertainError(RuntimeError):
    """The append may have reached disk; reconcile before any retry."""


def _valid_bar(bar):
    values = (bar.open, bar.high, bar.low, bar.close)
    return (bar.complete and all(math.isfinite(value) for value in values)
            and bar.low <= min(bar.open, bar.close)
            <= max(bar.open, bar.close) <= bar.high)


def _departure_distance(zone, bars):
    if (not 0 <= zone.signal_index < len(bars)
            or zone.direction not in ("long", "short")
            or not math.isfinite(zone.low) or not math.isfinite(zone.high)
            or zone.low >= zone.high or not math.isfinite(zone.atr_at_signal)
            or zone.atr_at_signal <= 0):
        return None
    bar = bars[zone.signal_index]
    if not _valid_bar(bar):
        return None
    if zone.direction == "long":
        distance = (bar.close - zone.high) / zone.atr_at_signal
    else:
        distance = (zone.low - bar.close) / zone.atr_at_signal
    return distance if math.isfinite(distance) else None


def _departure_pass(zone, bars):
    value = _departure_distance(zone, bars)
    if value is None:
        return False, "invalid_zone_or_signal_bar", None
    if value < DEPARTURE_ATR_MIN:
        return False, "departure_below_threshold", value
    return True, "accepted", value


def _filter_zones(bars, zones, audit):
    kept = []
    for zone in zones:
        passed, reason, _distance = _departure_pass(zone, bars)
        audit["r41_bos_zones_seen"] = audit.get("r41_bos_zones_seen", 0) + 1
        if passed:
            audit["r41_zones_accepted"] = audit.get("r41_zones_accepted", 0) + 1
            kept.append(zone)
        else:
            audit["r41_zones_rejected"] = audit.get("r41_zones_rejected", 0) + 1
            reasons = audit.setdefault("r41_rejection_reasons", {})
            reasons[reason] = reasons.get(reason, 0) + 1
    return kept


def _validate_result(result):
    total = result.get("total_trades")
    scoreable = result.get("trades")
    unscorable = result.get("unscorable_funding_trades")
    signals = result.get("m2_signal_count")
    hits = result.get("m2_target_hits")
    if not all(isinstance(value, int) and value >= 0
               for value in (total, scoreable, unscorable, signals, hits)):
        raise ValueError("R41 missing or invalid trade scoring counts")
    if (total != signals or total != scoreable + unscorable or hits > signals):
        raise ValueError("R41 trade, M2, and funding denominators do not reconcile")
    if (result["r41_bos_zones_seen"]
            != result["r41_zones_accepted"] + result["r41_zones_rejected"]):
        raise ValueError("R41 zone filter audit does not reconcile")
    nonoverlap = result.get("m2_nonoverlap_signal_count")
    nonoverlap_hits = result.get("m2_nonoverlap_target_hits")
    if (not isinstance(nonoverlap, int) or not isinstance(nonoverlap_hits, int)
            or nonoverlap < 0 or nonoverlap_hits < 0
            or nonoverlap_hits > nonoverlap or nonoverlap > signals):
        raise ValueError("R41 non-overlap M2 counts are invalid")
    observed_rate = result.get("m2_target_first_rate")
    if signals == 0:
        if observed_rate is not None:
            raise ValueError("R41 empty M2 sample must have no rate")
    elif (not isinstance(observed_rate, (int, float))
          or not math.isfinite(observed_rate)
          or not math.isclose(observed_rate, hits / signals, rel_tol=0, abs_tol=1e-12)):
        raise ValueError("R41 M2 rate does not match its numerator and denominator")
    for key in ("expectancy_bps", "profit_factor", "annualized_sharpe",
                "max_drawdown", "cumulative_return"):
        value = result.get(key)
        valid_infinite_pf = key == "profit_factor" and value == math.inf
        if value is not None and not valid_infinite_pf and (
                not isinstance(value, (int, float)) or not math.isfinite(value)):
            raise ValueError(f"R41 result metric is invalid: {key}")


def _trial_with_filter(barsets_1h, barsets_4h):
    audit = {"r41_bos_zones_seen": 0, "r41_zones_accepted": 0,
             "r41_zones_rejected": 0, "r41_rejection_reasons": {}}
    original_r4_zones = r14.r4_zones

    def filtered_r4_zones(bars, definition):
        zones = original_r4_zones(bars, definition)
        if definition != "bos_origin":
            return zones
        return _filter_zones(bars, zones, audit)

    r14.r4_zones = filtered_r4_zones
    try:
        result = r14._trial(barsets_1h, barsets_4h)
    finally:
        r14.r4_zones = original_r4_zones
    result.update(audit)
    result["detail"] = (
        "R14 matched first-retest diagnostic; only 4h BOS-close distance to "
        "directional proximal zone edge >=1.5 ATR; TRAIN only; not independent G evidence"
    )
    _validate_result(result)
    return result


def _configured_data_root():
    expected_repo = Path("/Users/user/CODE/Coin_Trade")
    expected = expected_repo / "trading_data"
    if os.environ.get("TRADING_DATA_DIR") != str(expected):
        raise RuntimeError("TRADING_DATA_DIR must be the canonical Coin_Trade data path")
    repo_root = HERE.parents[2].resolve(strict=True)
    if repo_root != expected_repo:
        raise RuntimeError("R41 checkout is not the canonical Coin_Trade repository")
    if expected.is_symlink():
        raise RuntimeError("Coin_Trade trading_data must not be a symlink")
    root = expected.resolve(strict=True)
    if root != expected or not root.is_dir():
        raise RuntimeError("resolved data root is outside the Coin_Trade repository")
    return root


def _assert_data_paths_contained(data_root):
    """Reject symlink escapes in every R41 bar, funding, and mark-data tree."""
    binance = data_root / "external/crypto/binance"
    paths = [data_root / "cache/orderblock/bars/1h",
             data_root / "cache/orderblock/bars/4h",
             data_root / "cache/orderblock/runs",
             data_root / "cache/orderblock/crypto_splits_close_boundary.json"]
    for symbol in r14._expected_symbols():
        paths.extend(binance / dataset / symbol for dataset in (
            "um_fundingRate", "um_markPriceKlines_1m", "um_klines_1m"))
        paths.extend(data_root / "cache/orderblock/bars" / timeframe / symbol
                     for timeframe in ("1h", "4h"))
        paths.extend(data_root / "cache/orderblock/bars" / timeframe / f"{symbol}.parquet"
                     for timeframe in ("1h", "4h"))
    for path in paths:
        current = path
        while current != data_root:
            if current.is_symlink():
                raise RuntimeError(f"R41 data path contains a symlink: {current.name}")
            current = current.parent
        if not path.exists():
            continue
        resolved = path.resolve(strict=True)
        try:
            resolved.relative_to(data_root)
        except ValueError as exc:
            raise RuntimeError("R41 data path resolves outside Coin_Trade/trading_data") from exc
        if path.is_dir():
            for directory, child_dirs, child_files in os.walk(path, followlinks=False):
                for name in (*child_dirs, *child_files):
                    child = Path(directory) / name
                    if child.is_symlink():
                        raise RuntimeError("R41 dataset tree contains a symlink")
                    try:
                        child.resolve(strict=True).relative_to(data_root)
                    except (OSError, ValueError) as exc:
                        raise RuntimeError("R41 dataset path escapes Coin_Trade/trading_data") from exc


def _ledger_rows():
    old_limit = csv.field_size_limit()
    csv.field_size_limit(sys.maxsize)
    try:
        with common.CSV_PATH.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != common.FIELDS:
                raise ValueError("TRAIN_TRIALS.csv schema mismatch")
            return list(reader)
    finally:
        csv.field_size_limit(old_limit)


def _code_manifest():
    return {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            for name in CODE_FILES}


def _code_hash():
    digest = hashlib.sha256()
    for name in CODE_FILES:
        digest.update(name.encode())
        digest.update((HERE / name).read_bytes())
    return digest.hexdigest()


def _assert_reviewed_code_hash():
    expected = os.environ.get("R41_REVIEWED_CODE_SHA256", "")
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or _code_hash() != expected:
        raise RuntimeError("R41 source differs from independently reviewed SHA-256")


def _append(result, denominator, grid_hash, code_hash, code_files, fingerprint):
    fd = None
    write_attempted = False
    try:
        _assert_repo_ledger_path()
        from ledger_writer_lock import acquire_process_writer_lock
        acquire_process_writer_lock(nonblocking=True)
        fd = os.open(common.CSV_PATH, os.O_WRONLY | os.O_APPEND)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Serialize participating writers before rechecking the denominator.
        # lsof rejects currently active legacy writers that do not take flock.
        r19._assert_no_ledger_writer()
        rows = _ledger_rows()
        if (len(rows) + 1 != denominator
                or any(row.get("round") == ROUND for row in rows)):
            raise RuntimeError("R41 ledger denominator changed or duplicate exists")
        row = {
            "trial_id": f"R41-crypto-{uuid.uuid4().hex}",
            "round": ROUND,
            "market_group": "crypto",
            "utc_timestamp": datetime.now(timezone.utc).isoformat(),
            "definition": json.dumps(CONFIG, sort_keys=True, separators=(",", ":")),
            "parameter_grid_hash": grid_hash,
            "code_sha256": code_hash,
            "train_period": "4h/1h bar close <=2023-11-06T16:00:00Z",
            "metric": json.dumps({
                "result": result,
                "train_input_fingerprint": fingerprint,
                "bonferroni_denominator": denominator,
                "prereg_sha256": _PREREG_SHA,
                "master_prereg_sha256": _MASTER_SHA,
                "code_file_sha256": code_files,
            }, sort_keys=True, separators=(",", ":")),
            "rank": "",
            "notes": "single R41 TRAIN diagnostic; R14-derived; not independent strategy or G",
        }
        buffer = io.StringIO(newline="")
        csv.DictWriter(buffer, fieldnames=common.FIELDS).writerow(row)
        payload = buffer.getvalue().encode()
        write_attempted = True
        if os.write(fd, payload) != len(payload):
            raise AppendUncertainError("short R41 append; reconcile before retry")
        os.fsync(fd)
    except AppendUncertainError:
        raise
    except OSError as exc:
        if write_attempted:
            raise AppendUncertainError("R41 append uncertain; reconcile before any retry") from exc
        raise RuntimeError("R41 ledger lock or pre-append validation failed") from exc
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError as exc:
                if write_attempted:
                    raise AppendUncertainError("R41 close uncertain; reconcile before retry") from exc
                raise RuntimeError("R41 ledger close failed before append") from exc


def _assert_repo_ledger_path():
    expected = HERE / "TRAIN_TRIALS.csv"
    if common.CSV_PATH != expected or common.CSV_PATH.is_symlink():
        raise RuntimeError("R41 refuses a non-canonical or symlinked research ledger")
    try:
        if common.CSV_PATH.resolve(strict=True) != expected:
            raise RuntimeError("R41 research ledger resolves outside the repository")
    except OSError as exc:
        raise RuntimeError("R41 research ledger path cannot be verified") from exc


def _metadata_usable(data_root):
    import pyarrow.parquet as pq

    eligible_by_tf = []
    base = data_root / "cache/orderblock/bars"
    for timeframe, duration in (("1h", r14.DURATION_MS),
                                ("4h", r14.ZONE_DURATION_MS)):
        eligible = set()
        for symbol in r14._expected_symbols():
            path = base / timeframe / f"{symbol}.parquet"
            if not path.is_file():
                continue
            table = pq.read_table(
                path, columns=["open_time", "complete"],
                filters=[("open_time", "<=", CUTOFF_MS - duration)],
            )
            for timestamp, complete in zip(
                    table.column("open_time").to_pylist(),
                    table.column("complete").to_pylist()):
                if (isinstance(timestamp, int) and not isinstance(timestamp, bool)
                        and complete is True and timestamp + duration <= CUTOFF_MS):
                    eligible.add(symbol)
                    break
        eligible_by_tf.append(eligible)
    return eligible_by_tf[0] & eligible_by_tf[1]


def _preflight(data_root, reviewed_hash):
    if _code_hash() != reviewed_hash:
        raise RuntimeError("R41 reviewed source hash changed before data access")
    r19._assert_no_ledger_writer()
    _assert_repo_ledger_path()
    rows = _ledger_rows()
    if len(rows) != EXPECTED_ROWS or len(rows) + 1 != EXPECTED_N:
        raise RuntimeError(f"R41 preregistered ledger row count mismatch: {len(rows)}")
    if any(row.get("round") == ROUND for row in rows):
        raise RuntimeError("R41 already exists; this single attempt cannot repeat")
    if (hashlib.sha256(PREREG_PATH.read_bytes()).hexdigest() != _PREREG_SHA
            or hashlib.sha256(MASTER_PATH.read_bytes()).hexdigest() != _MASTER_SHA):
        raise RuntimeError("R41 preregistration changed after import")
    if shutil.disk_usage(data_root).free < MIN_FREE_BYTES:
        raise RuntimeError("R41 requires 40 GiB free disk space")
    import data_access
    split_sha, split_mtime = r29._split_cache_state(data_root, data_access)
    if split_sha != EXPECTED_SPLIT_SHA:
        raise RuntimeError("R41 TRAIN split manifest differs from preregistration")
    metadata_usable = _metadata_usable(data_root)
    if len(metadata_usable) < 30:
        raise RuntimeError("fewer than 30 cutoff-safe symbols before OHLCV access")
    return len(rows), split_sha, split_mtime, metadata_usable


def _check_cutoff(barsets, timeframe):
    duration = r14.ZONE_DURATION_MS if timeframe == "4h" else r14.DURATION_MS
    for symbol, bars, _funding, _excluded in barsets:
        if any(not bar.complete or bar.timestamp + duration > CUTOFF_MS for bar in bars):
            raise ValueError(f"R41 received incomplete or post-cutoff {timeframe} data: {symbol}")


def run():
    data_root = _configured_data_root()
    _assert_data_paths_contained(data_root)
    run_dir = data_root / "cache/orderblock/runs"
    if not run_dir.is_dir():
        raise FileNotFoundError("in-repository research lock directory is absent")
    lock_paths = (run_dir / ".cointrade_train_trials.lock",
                  run_dir / ".ob_attrition_train_trials.lock")
    opened = []
    try:
        for path in lock_paths:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            opened.append((path, fd))
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        reviewed_hash = os.environ.get("R41_REVIEWED_CODE_SHA256", "")
        if not re.fullmatch(r"[0-9a-f]{64}", reviewed_hash):
            raise RuntimeError("R41 reviewed code SHA-256 is required")
        rows, split_sha, split_mtime, metadata_usable = _preflight(
            data_root, reviewed_hash)
        denominator = rows + 1
        code_files, code_hash = _code_manifest(), _code_hash()
        grid_hash = hashlib.sha256(json.dumps(
            [CONFIG], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        import data_access
        fingerprint = "UNAVAILABLE_BEFORE_TRAIN_INPUT"
        data_started = False
        append_started = False
        try:
            with heavy_task("R41"):
                data_started = True
                bars1 = r14._load_barsets(data_access.iter_train_bars, "1h")
                bars4 = r14._load_barsets(data_access.iter_train_bars, "4h")
                _check_cutoff(bars1, "1h")
                _check_cutoff(bars4, "4h")
                usable = r27._usable_symbols(bars1, bars4)
                if len(usable) < 30:
                    raise ValueError("loaded cutoff-safe symbols below 30")
                fingerprint = common._train_input_fingerprint(
                    "R41-r14-bos-departure-distance",
                    [(f"{symbol}:1h", bars, funding, excluded)
                     for symbol, bars, funding, excluded in bars1]
                    + [(f"{symbol}:4h", bars, {}, excluded)
                       for symbol, bars, _funding, excluded in bars4])
                result = _trial_with_filter(bars1, bars4)
                if result.get("status") != "completed" or result.get("symbols", 0) < 30:
                    raise ValueError("R41 result is not a complete 30-symbol TRAIN calculation")
                result.update({"split_manifest_sha256": split_sha,
                               "cutoff_safe_symbols": len(usable),
                               "metadata_eligible_symbols": len(metadata_usable),
                               "bonferroni_denominator": denominator})
                if r29._split_cache_state(data_root, data_access) != (split_sha, split_mtime):
                    raise RuntimeError("R41 TRAIN split changed during execution")
                if (_code_manifest() != code_files or _code_hash() != code_hash
                        or hashlib.sha256(PREREG_PATH.read_bytes()).hexdigest() != _PREREG_SHA
                        or hashlib.sha256(MASTER_PATH.read_bytes()).hexdigest() != _MASTER_SHA):
                    raise RuntimeError("R41 source or preregistration changed during execution")
                append_started = True
                _append(result, denominator, grid_hash, code_hash, code_files, fingerprint)
        except Exception as exc:
            if data_started and not append_started:
                _append({"status": "failed", "failure_type": type(exc).__name__,
                         "failure_stage": "r41_train",
                         "detail": "single preregistered R41 attempt failed; not G evidence"},
                        denominator, grid_hash, code_hash, code_files, fingerprint)
            raise
        print(json.dumps({"R41": result, "code_sha256": code_hash,
                          "train_input_fingerprint": fingerprint,
                          "bonferroni_denominator": denominator}, sort_keys=True), flush=True)
        return 0
    finally:
        for path, fd in reversed(opened):
            os.close(fd)
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(run())
