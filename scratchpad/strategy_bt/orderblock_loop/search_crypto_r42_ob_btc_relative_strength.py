"""Single preregistered R42 OB/BTC-relative-strength TRAIN diagnostic."""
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

REPO = Path("/Users/user/CODE/Coin_Trade")
HERE = Path(__file__).absolute().parent
ROUND = "R42-coin"
PREREG_PATH = HERE / "PREREG_R42_OB_BTC_RELATIVE_STRENGTH.md"
MASTER_PATH = HERE / "PREREG.md"
EXPECTED_ROWS = 4_218
EXPECTED_N = 4_219
EXPECTED_SPLIT_SHA = "3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45"
CUTOFF_MS = 1_699_286_400_000
MIN_FREE_BYTES = 40 * 1024**3
HOUR_MS = 3_600_000
CONFIG = {
    "experiment": "R42-CRYPTO-OB-24H-RELATIVE-RETURN-ALIGNMENT",
    "base": "R14-4h-bos_origin-1h-first-retest-midpoint-next-open",
    "reference": "BTCUSDT",
    "feature": "asset_close[t-1h]/asset_close[t-25h]-1 minus BTC same",
    "availability": "4h BOS zone activation; only completed 1h bars",
    "long_rule": "excess_return > 0",
    "short_rule": "excess_return < 0",
    "zero_or_missing": "reject zone; no interpolation",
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
    "resource_guard.py", "search_crypto_r41_bos_departure_distance.py",
    "PREREG.md", PREREG_PATH.name,
    "search_crypto_r42_ob_btc_relative_strength.py",
    "tests/test_search_crypto_r42_ob_btc_relative_strength.py",
    "universe/CRYPTO_35.csv",
)
common = r14 = r19 = r27 = r29 = r41 = heavy_task = None


def _assert_static_paths():
    data_root = REPO / "trading_data"
    if os.environ.get("TRADING_DATA_DIR") != str(data_root):
        raise RuntimeError("TRADING_DATA_DIR must be canonical Coin_Trade data path")
    if REPO.is_symlink() or REPO.resolve(strict=True) != REPO:
        raise RuntimeError("R42 repository root is symlinked or non-canonical")
    if not HERE.resolve(strict=True).is_relative_to(REPO):
        raise RuntimeError("R42 runner directory resolves outside repository")
    if Path(__file__).is_symlink():
        raise RuntimeError("R42 runner cannot be a symlink")
    if data_root.is_symlink():
        raise RuntimeError("R42 data root cannot be a symlink")
    for name in CODE_FILES:
        path = HERE / name
        current = path
        while current != REPO:
            if current.is_symlink():
                raise RuntimeError(f"R42 source path contains symlink: {name}")
            current = current.parent
        if not path.resolve(strict=True).is_relative_to(REPO):
            raise RuntimeError(f"R42 source path escapes repository: {name}")


_assert_static_paths()


def _read_repo_file(path):
    """Read a repository file through no-follow directory/file descriptors."""
    relative = path.relative_to(REPO)
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory = getattr(os, "O_DIRECTORY", 0)
    if not nofollow or not directory:
        raise RuntimeError("R42 requires no-follow directory and file opens")
    fd = os.open(REPO, os.O_RDONLY | directory | nofollow)
    try:
        for part in relative.parts[:-1]:
            next_fd = os.open(part, os.O_RDONLY | directory | nofollow, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        file_fd = os.open(relative.parts[-1], os.O_RDONLY | nofollow, dir_fd=fd)
        try:
            chunks = []
            while True:
                chunk = os.read(file_fd, 1024 * 1024)
                if not chunk:
                    return b"".join(chunks)
                chunks.append(chunk)
        finally:
            os.close(file_fd)
    finally:
        os.close(fd)


def _file_sha256(path):
    return hashlib.sha256(_read_repo_file(path)).hexdigest()


_PREREG_SHA = _file_sha256(PREREG_PATH)
_MASTER_SHA = _file_sha256(MASTER_PATH)


def _ensure_dependencies():
    """Import reviewed local helpers only after static path/hash validation."""
    global common, r14, r19, r27, r29, r41, heavy_task
    if r14 is not None:
        return
    import search_crypto as loaded_common
    import search_crypto_r14 as loaded_r14
    import search_crypto_r19_match_attrition_audit as loaded_r19
    import search_crypto_r27_bos_fvg_confluence as loaded_r27
    import search_crypto_r29_bos_taker_flow as loaded_r29
    import search_crypto_r41_bos_departure_distance as loaded_r41
    from resource_guard import heavy_task as loaded_heavy_task
    common, r14, r19, r27, r29, r41 = (
        loaded_common, loaded_r14, loaded_r19, loaded_r27, loaded_r29, loaded_r41)
    heavy_task = loaded_heavy_task


def _returns_by_activation(bars):
    """Map activation t to 24h return using 25 contiguous completed 1h bars."""
    result = {}
    for segment in r14._segments(bars, HOUR_MS)[0]:
        for end in range(24, len(segment)):
            start_bar, end_bar = segment[end - 24], segment[end]
            if start_bar.timestamp + 24 * HOUR_MS != end_bar.timestamp:
                continue
            window = segment[end - 24:end + 1]
            if (len(window) != 25 or any(not bar.complete for bar in window)
                    or any(not math.isfinite(bar.close) or bar.close <= 0
                           for bar in window)):
                continue
            result[end_bar.timestamp + HOUR_MS] = end_bar.close / start_bar.close - 1.0
    return result


def _filter_confirmation_zones(segments_1h, segments_4h, btc_returns, audit,
                               mapper=None):
    mapper = mapper or r14._zones_on_confirmation_segments
    mapped, unaligned = mapper(segments_1h, segments_4h)
    kept_maps = []
    for segment, zones in zip(segments_1h, mapped):
        asset_returns = _returns_by_activation(segment)
        kept = {}
        for index, zone in zones.items():
            audit["r42_zones_seen"] += 1
            timestamp = segment[index].timestamp
            asset_return = asset_returns.get(timestamp)
            btc_return = btc_returns.get(timestamp)
            if asset_return is None or btc_return is None:
                audit["r42_missing_or_discontinuous"] += 1
                continue
            excess = asset_return - btc_return
            if ((zone.direction == "long" and excess > 0)
                    or (zone.direction == "short" and excess < 0)):
                kept[index] = zone
                audit["r42_accepted"] += 1
            else:
                audit["r42_wrong_or_flat_relative_direction"] += 1
        kept_maps.append(kept)
    return kept_maps, unaligned


def _candidate_universe(expected_symbols):
    return expected_symbols() - {"BTCUSDT"}


def _trial_without_reference(barsets_1h, barsets_4h):
    expected = r14._expected_symbols
    r14._expected_symbols = lambda: _candidate_universe(expected)
    try:
        result = r14._trial(
            [row for row in barsets_1h if row[0] != "BTCUSDT"],
            [row for row in barsets_4h if row[0] != "BTCUSDT"],
        )
    finally:
        r14._expected_symbols = expected
    _validate_result(result)
    return result


def _trial_with_filter(barsets_1h, barsets_4h):
    btc = next((bars for symbol, bars, _funding, _excluded in barsets_1h
                if symbol == "BTCUSDT"), None)
    if btc is None:
        raise ValueError("R42 requires BTCUSDT 1h reference bars")
    btc_returns = _returns_by_activation(btc)
    audit = {"r42_zones_seen": 0, "r42_accepted": 0,
             "r42_missing_or_discontinuous": 0,
             "r42_wrong_or_flat_relative_direction": 0}
    original = r14._zones_on_confirmation_segments

    def filtered(segments_1h, segments_4h):
        return _filter_confirmation_zones(segments_1h, segments_4h,
                                          btc_returns, audit, mapper=original)

    expected = r14._expected_symbols
    r14._expected_symbols = lambda: _candidate_universe(expected)
    r14._zones_on_confirmation_segments = filtered
    try:
        result = r14._trial(
            [row for row in barsets_1h if row[0] != "BTCUSDT"],
            [row for row in barsets_4h if row[0] != "BTCUSDT"],
        )
    finally:
        r14._zones_on_confirmation_segments = original
        r14._expected_symbols = expected
    result.update(audit)
    result["detail"] = (
        "R14 matched first-retest TRAIN; one 24h asset-minus-BTC direction filter; "
        "dependent hypothesis; not OOS/G evidence"
    )
    _validate_result(result)
    return result


def _validate_result(result):
    total, scoreable = result.get("total_trades"), result.get("trades")
    unscorable = result.get("unscorable_funding_trades")
    signals, hits = result.get("m2_signal_count"), result.get("m2_target_hits")
    if not all(isinstance(value, int) and not isinstance(value, bool) and value >= 0 for value in
               (total, scoreable, unscorable, signals, hits)):
        raise ValueError("R42 missing or invalid trade counts")
    if total != signals or total != scoreable + unscorable or hits > signals:
        raise ValueError("R42 funding and target-first counts do not reconcile")
    rate = result.get("m2_target_first_rate")
    if signals == 0:
        if rate is not None:
            raise ValueError("empty R42 sample must have null M2")
    elif (not isinstance(rate, (int, float)) or isinstance(rate, bool)
          or not math.isfinite(rate)
          or abs(rate - hits / signals) > 1e-12):
        raise ValueError("R42 M2 does not match target-first counts")
    zone_keys = ("r42_zones_seen", "r42_accepted", "r42_missing_or_discontinuous",
                 "r42_wrong_or_flat_relative_direction")
    if any(key in result for key in zone_keys):
        if not all(isinstance(result.get(key), int) and not isinstance(result.get(key), bool)
                   and result[key] >= 0 for key in zone_keys):
            raise ValueError("R42 zone counts are invalid")
        if result["r42_zones_seen"] != sum(result[key] for key in zone_keys[1:]):
            raise ValueError("R42 zone disposition counts do not reconcile")
    for key in ("win_rate", "profit_factor", "expectancy_bps", "cumulative_return",
                "max_drawdown", "annualized_sharpe", "m2_wilson_lower_95"):
        value = result.get(key)
        if value is None:
            continue
        valid_infinite_pf = key == "profit_factor" and value == math.inf
        if not valid_infinite_pf and (
                not isinstance(value, (int, float)) or isinstance(value, bool)
                or not math.isfinite(value)):
            raise ValueError(f"R42 metric is invalid: {key}")
    if scoreable:
        required = ("win_rate", "profit_factor", "expectancy_bps", "cumulative_return",
                    "max_drawdown", "annualized_sharpe", "m2_wilson_lower_95")
        if any(result.get(key) is None for key in required):
            raise ValueError("R42 completed scoreable result is missing required metric")


def _configured_data_root():
    repo = Path("/Users/user/CODE/Coin_Trade")
    expected = repo / "trading_data"
    if os.environ.get("TRADING_DATA_DIR") != str(expected):
        raise RuntimeError("TRADING_DATA_DIR must be canonical Coin_Trade data path")
    if HERE.parents[2].resolve(strict=True) != repo:
        raise RuntimeError("R42 checkout is not canonical Coin_Trade repository")
    if expected.is_symlink() or expected.resolve(strict=True) != expected:
        raise RuntimeError("R42 data root is symlinked or resolves outside repository")
    return expected


def _assert_result_paths(data_root):
    for path in (common.CSV_PATH, PREREG_PATH, MASTER_PATH):
        if path.is_symlink() or not path.resolve(strict=True).is_relative_to(HERE):
            raise RuntimeError("R42 output or prereg path escapes repository")
    r41._assert_data_paths_contained(data_root)


def _check_cutoff(barsets, timeframe):
    duration = HOUR_MS if timeframe == "1h" else 4 * HOUR_MS
    for symbol, bars, _funding, _excluded in barsets:
        if any(not bar.complete or bar.timestamp + duration > CUTOFF_MS for bar in bars):
            raise ValueError(f"R42 non-complete or post-cutoff bar: {symbol}")


def _ledger_rows():
    previous = csv.field_size_limit()
    csv.field_size_limit(sys.maxsize)
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow:
        csv.field_size_limit(previous)
        raise RuntimeError("R42 requires O_NOFOLLOW for ledger reads")
    fd = os.open(common.CSV_PATH, os.O_RDONLY | nofollow)
    try:
        opened = os.fstat(fd)
        current = common.CSV_PATH.stat(follow_symlinks=False)
        if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("R42 ledger path changed during read open")
        with os.fdopen(fd, "r", newline="", encoding="utf-8") as stream:
            fd = -1
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != common.FIELDS:
                raise ValueError("TRAIN_TRIALS.csv schema mismatch")
            return list(reader)
    finally:
        if fd >= 0:
            os.close(fd)
        csv.field_size_limit(previous)


def _code_hash():
    digest = hashlib.sha256()
    for name in CODE_FILES:
        digest.update(name.encode())
        digest.update(_read_repo_file(HERE / name))
    return digest.hexdigest()


def _append(result, fingerprint, code_hash, code_files):
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow:
        raise RuntimeError("R42 requires O_NOFOLLOW for ledger append")
    if common.CSV_PATH.is_symlink():
        raise RuntimeError("R42 refuses symlinked ledger")
    from ledger_writer_lock import acquire_process_writer_lock
    acquire_process_writer_lock(nonblocking=True)
    fd = os.open(common.CSV_PATH, os.O_WRONLY | os.O_APPEND | nofollow)
    attempted = False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        opened = os.fstat(fd)
        current = common.CSV_PATH.stat(follow_symlinks=False)
        if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("R42 ledger path changed during open")
        r19._assert_no_ledger_writer()
        rows = _ledger_rows()
        if len(rows) + 1 != EXPECTED_N or any(row.get("round") == ROUND for row in rows):
            raise RuntimeError("R42 denominator changed or duplicate exists")
        record = {
            "trial_id": f"R42-crypto-{uuid.uuid4().hex}", "round": ROUND,
            "market_group": "crypto", "utc_timestamp": datetime.now(timezone.utc).isoformat(),
            "definition": json.dumps(CONFIG, sort_keys=True, separators=(",", ":")),
            "parameter_grid_hash": hashlib.sha256(json.dumps(
                [CONFIG], sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "code_sha256": code_hash,
            "train_period": "4h/1h bar close <=2023-11-06T16:00:00Z",
            "metric": json.dumps({"filtered": result.get("filtered", result),
                "baseline": result.get("baseline"), "train_input_fingerprint": fingerprint,
                "bonferroni_denominator": EXPECTED_N,
                "prereg_sha256": _PREREG_SHA,
                "master_prereg_sha256": _MASTER_SHA,
                "code_file_sha256": code_files}, sort_keys=True, separators=(",", ":")),
            "rank": "", "notes": "single R42 TRAIN diagnostic; R14/F4/C2 dependent; not G",
        }
        buffer = io.StringIO(newline="")
        csv.DictWriter(buffer, fieldnames=common.FIELDS).writerow(record)
        payload = buffer.getvalue().encode()
        current = common.CSV_PATH.stat(follow_symlinks=False)
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("R42 ledger path changed before append")
        attempted = True
        if os.write(fd, payload) != len(payload):
            raise RuntimeError("R42 append short write; reconcile and never retry")
        os.fsync(fd)
    except OSError as exc:
        if attempted:
            raise RuntimeError("R42 append outcome uncertain; reconcile and never retry") from exc
        raise
    finally:
        os.close(fd)


def run():
    _assert_static_paths()
    data_root = _configured_data_root()
    reviewed = os.environ.get("R42_REVIEWED_CODE_SHA256", "")
    if not re.fullmatch(r"[0-9a-f]{64}", reviewed) or _code_hash() != reviewed:
        raise RuntimeError("R42 requires matching independently reviewed code hash")
    _ensure_dependencies()
    _assert_result_paths(data_root)
    run_dir = data_root / "cache/orderblock/runs"
    if not run_dir.is_dir() or not run_dir.resolve(strict=True).is_relative_to(data_root):
        raise RuntimeError("R42 run lock directory is absent or outside data root")
    lock_paths = (run_dir / ".cointrade_train_trials.lock",
                  run_dir / ".ob_attrition_train_trials.lock")
    opened = []
    try:
        for path in lock_paths:
            nofollow = getattr(os, "O_NOFOLLOW", 0)
            if not nofollow:
                raise RuntimeError("R42 requires O_NOFOLLOW for run locks")
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | nofollow, 0o600)
            opened.append((path, fd))
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if _code_hash() != reviewed:
            raise RuntimeError("R42 reviewed source changed before writer preflight")
        r19._assert_no_ledger_writer()
        rows = _ledger_rows()
        if len(rows) != EXPECTED_ROWS or any(row.get("round") == ROUND for row in rows):
            raise RuntimeError("R42 preregistered ledger denominator mismatch or duplicate")
        if (_file_sha256(PREREG_PATH) != _PREREG_SHA
                or _file_sha256(MASTER_PATH) != _MASTER_SHA):
            raise RuntimeError("R42 preregistration changed since import")
        if shutil.disk_usage(data_root).free < MIN_FREE_BYTES:
            raise RuntimeError("R42 requires 40 GiB free disk space")
        import data_access
        split_sha, split_mtime = r29._split_cache_state(data_root, data_access)
        if split_sha != EXPECTED_SPLIT_SHA:
            raise RuntimeError("R42 TRAIN split manifest mismatch")
        metadata_usable = r41._metadata_usable(data_root) - {"BTCUSDT"}
        if len(metadata_usable) < 30:
            raise RuntimeError("R42 metadata-only cutoff-safe cohort is below 30 symbols")
        if _code_hash() != reviewed:
            raise RuntimeError("R42 reviewed source changed before data access")
        data_started = False
        append_started = False
        fingerprint = "UNAVAILABLE_BEFORE_TRAIN_INPUT"
        code_hash = _code_hash()
        code_files = {name: _file_sha256(HERE / name) for name in CODE_FILES}
        split_mtime = r29._split_cache_state(data_root, data_access)[1]
        try:
            with heavy_task("R42"):
                data_started = True
                bars1 = r14._load_barsets(data_access.iter_train_bars, "1h")
                bars4 = r14._load_barsets(data_access.iter_train_bars, "4h")
                _check_cutoff(bars1, "1h")
                _check_cutoff(bars4, "4h")
                usable = r27._usable_symbols(bars1, bars4) - {"BTCUSDT"}
                if len(usable) < 30 or len(usable) != len(metadata_usable):
                    raise ValueError("R42 loaded cohort differs from metadata eligibility")
                expected = r14._expected_symbols()
                if "BTCUSDT" not in expected:
                    raise ValueError("R42 frozen universe lacks BTCUSDT reference")
                fingerprint = common._train_input_fingerprint(
                    "R42-r14-ob-btc-relative-strength",
                    [(f"{symbol}:1h", bars, funding, excluded)
                     for symbol, bars, funding, excluded in bars1]
                    + [(f"{symbol}:4h", bars, {}, excluded)
                       for symbol, bars, _funding, excluded in bars4])
                baseline = _trial_without_reference(bars1, bars4)
                filtered = _trial_with_filter(bars1, bars4)
                if (baseline.get("status") != "completed" or baseline.get("symbols", 0) < 30
                        or filtered.get("status") != "completed"
                        or filtered.get("symbols", 0) < 30):
                    raise ValueError("R42 baseline or filtered TRAIN result incomplete")
                result = {"filtered": filtered, "baseline": baseline,
                          "metadata_eligible_symbols": len(metadata_usable),
                          "loaded_symbols": len(usable)}
                if r29._split_cache_state(data_root, data_access) != (split_sha, split_mtime):
                    raise RuntimeError("R42 TRAIN split changed during run")
                if (_code_hash() != code_hash
                        or {name: _file_sha256(HERE / name) for name in CODE_FILES} != code_files
                        or _file_sha256(PREREG_PATH) != _PREREG_SHA
                        or _file_sha256(MASTER_PATH) != _MASTER_SHA):
                    raise RuntimeError("R42 source or preregistration changed during run")
                append_started = True
                _append(result, fingerprint, code_hash, code_files)
        except Exception as exc:
            if data_started and not append_started:
                append_started = True
                _append({"status": "failed", "failure_type": type(exc).__name__,
                         "failure_stage": "r42_train",
                         "detail": "single preregistered R42 attempt failed; do not retry"},
                        fingerprint, code_hash, code_files)
            raise
        print(json.dumps({"R42": result, "code_sha256": code_hash,
                          "train_input_fingerprint": fingerprint,
                          "bonferroni_denominator": EXPECTED_N}, sort_keys=True), flush=True)
        return 0
    finally:
        for path, fd in reversed(opened):
            opened_stat = os.fstat(fd)
            os.close(fd)
            try:
                current = path.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            if (opened_stat.st_dev, opened_stat.st_ino) == (current.st_dev, current.st_ino):
                path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(run())
