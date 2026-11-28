"""Single preregistered R44 opposite-1h-BOS early-exit TRAIN diagnostic."""
from __future__ import annotations

import csv
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import uuid
from datetime import datetime, timezone

REPO = Path("/Users/user/CODE/Coin_Trade")
HERE = Path(__file__).resolve().parent
ROUND = "R44-coin"
PREREG_PATH = HERE / "PREREG_R44_OPPOSITE_BOS_EXIT.md"
REVIEW_PATH = HERE / "REVIEW_R44_CODE_REVIEW_FINAL.md"
MASTER_PATH = HERE / "PREREG.md"
EXPECTED_ROWS = 4_271
EXPECTED_N = 4_272
EXPECTED_SPLIT_SHA = "3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45"
MIN_FREE_BYTES = 40 * 1024**3
HOUR_MS = 3_600_000
CONFIG = {
    "experiment": "R44-CRYPTO-OB-OPPOSITE-1H-BOS-EARLY-EXIT",
    "base": "R14-4h-bos_origin-1h-first-retest-midpoint-next-open",
    "entry": "unchanged-R14",
    "initial_stop": "unchanged-R14-distal-plus-0.10x4hATR",
    "target": "unchanged-R14-0.50R; stop-first-OHLC",
    "new_exit": "opposite-direction-confirmed-1h-bos_origin-close-then-next-1h-open",
    "priority": "existing-stop-or-target-on-signal-bar-before-close-confirmed-BOS; next-open-exit-only-if-earlier-than-R14-exit",
    "max_holding_bars": 24,
    "cost": "unchanged-R14-roundtrip-12bp",
    "funding": "unchanged-R14-adverse_only",
    "target_first_metric": "only-original-0.50R-target-before-stop-or-exit; early-BOS-exits-are-not-target-hits",
    "cutoff": "2023-11-06T16:00:00Z",
    "split_manifest_sha256": EXPECTED_SPLIT_SHA,
    "bonferroni_n": EXPECTED_N,
}


class LedgerAppendFailure(RuntimeError):
    def __init__(self, message, *, write_attempted):
        super().__init__(message)
        self.write_attempted = write_attempted


CODE_FILES = (
    "crypto.py", "search_crypto.py", "search_crypto_r14.py",
    "trial_ledger_compaction.py", "search_crypto_r15.py",
    "search_crypto_r18_ob_matched_candle.py",
    "search_crypto_r19_match_attrition_audit.py",
    "search_crypto_r27_bos_fvg_confluence.py",
    "search_crypto_r29_bos_taker_flow.py",
    "search_crypto_r41_bos_departure_distance.py",
    "search_crypto_r43_ob_opposing_zone_barrier.py",
    "data_access.py", "metrics.py", "resource_guard.py",
    "PREREG.md", "PREREG_R14_FIRST_RETEST_MIDPOINT_CONFIRM.md",
    "PREREG_R15_LOCAL_4H_TREND_ALIGNMENT.md",
    "PREREG_R18_OB_MATCHED_CANDLE_DIAGNOSTIC.md",
    "PREREG_R19_R18_MATCHING_ATTRITION.md",
    "PREREG_R27_BOS_FVG_CONFLUENCE.md",
    "PREREG_R29_BOS_TAKER_FLOW.md",
    "PREREG_R41_BOS_DEPARTURE_DISTANCE.md",
    "PREREG_R43_OB_OPPOSING_ZONE_BARRIER.md",
    "PREREG_R44_OPPOSITE_BOS_EXIT.md",
    "search_crypto_r44_opposite_bos_exit.py",
    "tests/test_search_crypto_r44_opposite_bos_exit.py",
    "universe/CRYPTO_35.csv",
)
common = r14 = r19 = r27 = r29 = r41 = data_access = r4_zones = Bar = None


def _ensure_dependencies():
    global common, r14, r19, r27, r29, r41, data_access, r4_zones, Bar
    if r14 is not None:
        return
    import search_crypto as loaded_common
    import search_crypto_r14 as loaded_r14
    import search_crypto_r19_match_attrition_audit as loaded_r19
    import search_crypto_r27_bos_fvg_confluence as loaded_r27
    import search_crypto_r29_bos_taker_flow as loaded_r29
    import search_crypto_r41_bos_departure_distance as loaded_r41
    import data_access as loaded_data_access
    from crypto import Bar as loaded_bar, r4_zones as loaded_r4_zones
    common, r14, r19, r27, r29, r41 = (
        loaded_common, loaded_r14, loaded_r19, loaded_r27, loaded_r29, loaded_r41
    )
    data_access = loaded_data_access
    r4_zones, Bar = loaded_r4_zones, loaded_bar


def _code_hash():
    digest = hashlib.sha256()
    for name in CODE_FILES:
        digest.update(name.encode("utf-8"))
        digest.update((HERE / name).read_bytes())
    return digest.hexdigest()


def _file_sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _assert_static_paths():
    data_root = REPO / "trading_data"
    if os.environ.get("TRADING_DATA_DIR") != str(data_root):
        raise RuntimeError("R44 requires the canonical Coin_Trade data root")
    if REPO.is_symlink() or REPO.resolve(strict=True) != REPO:
        raise RuntimeError("R44 repository root is not canonical")
    if data_root.is_symlink() or data_root.resolve(strict=True) != data_root:
        raise RuntimeError("R44 data root is symlinked or outside Coin_Trade")
    for name in CODE_FILES:
        path = HERE / name
        if path.is_symlink() or not path.resolve(strict=True).is_relative_to(REPO):
            raise RuntimeError(f"R44 source path escapes Coin_Trade: {name}")
    if (REVIEW_PATH.is_symlink() or not REVIEW_PATH.is_file()
            or not REVIEW_PATH.resolve(strict=True).is_relative_to(REPO)):
        raise RuntimeError("R44 review artifact is missing, symlinked, or outside repository")


def _assert_review_artifact(code_hash):
    """Require an independent approval tied to the exact composite source hash."""
    content = REVIEW_PATH.read_text(encoding="utf-8")
    decisions = [line.strip() for line in content.splitlines()
                 if line.strip().startswith("decision:")]
    reviewer_types = [line.strip() for line in content.splitlines()
                      if line.strip().startswith("reviewer_type:")]
    reviewed_hashes = [line.strip() for line in content.splitlines()
                       if line.strip().startswith("reviewed_source_sha256:")]
    if (decisions != ["decision: APPROVE"]
            or reviewer_types != ["reviewer_type: independent"]
            or reviewed_hashes != [f"reviewed_source_sha256: {code_hash}"]):
        raise RuntimeError("R44 requires an approved review artifact for exact source hash")


def simulate_with_opposite_bos(original_simulator, bars, setup, funding,
                               opposite_bos_indices, **kwargs):
    """Preserve R14 barriers; exit at next open after earlier opposite BOS close."""
    horizon_last = setup.entry_index + kwargs.get("max_holding_bars", 24) - 1
    for signal_index in sorted(opposite_bos_indices):
        exit_index = signal_index + 1
        if signal_index < setup.entry_index or signal_index >= horizon_last:
            continue
        long = setup.zone.direction == "long"
        prior_barrier = False
        for index in range(setup.entry_index, signal_index + 1):
            bar = bars[index]
            stop_gap = bar.open <= setup.stop if long else bar.open >= setup.stop
            stop_hit = bar.low <= setup.stop if long else bar.high >= setup.stop
            target_hit = bar.high >= setup.target if long else bar.low <= setup.target
            if stop_gap or stop_hit or target_hit:
                prior_barrier = True
                break
        if prior_barrier:
            return original_simulator(bars, setup, funding=funding, **kwargs), "unchanged"
        if exit_index >= len(bars) or not bars[exit_index].complete:
            return None, "censored"
        exit_bar = bars[exit_index]
        exit_funding = {ts: event for ts, event in funding.items()
                        if ts <= exit_bar.timestamp}
        trade = original_simulator(
            bars, setup, funding=exit_funding,
            forced_exit=(exit_index, exit_bar.open), **kwargs)
        if (trade is None or trade.exit_index != exit_index
                or trade.exit_price != exit_bar.open
                or trade.exit_reason != "time"):
            raise RuntimeError("R44 forced next-open exit did not execute as registered")
        return trade, "executed"
    return original_simulator(bars, setup, funding=funding, **kwargs), "unchanged"


def run_trials(barsets_1h, barsets_4h):
    base = r14._trial(barsets_1h, barsets_4h)
    original_segment = r14._simulate_segment
    original_simulator = r14.simulate_trade
    exits = censored_exits = 0

    def guarded_segment(bars, funding, zones_by_index):
        nonlocal exits, censored_exits
        bos_directions = {
            zone.signal_index: zone.direction
            for zone in r4_zones(bars, "bos_origin")
            if zone.direction in ("long", "short")
        }

        def dynamic_simulator(series, setup, *, funding, **kwargs):
            nonlocal exits, censored_exits
            opposing = {i for i, direction in bos_directions.items()
                        if direction != setup.zone.direction}
            trade, outcome = simulate_with_opposite_bos(
                original_simulator, series, setup, funding, opposing, **kwargs)
            exits += int(outcome == "executed")
            censored_exits += int(outcome == "censored")
            return trade

        r14.simulate_trade = dynamic_simulator
        try:
            return original_segment(bars, funding, zones_by_index)
        finally:
            r14.simulate_trade = original_simulator

    try:
        r14._simulate_segment = guarded_segment
        filtered = r14._trial(barsets_1h, barsets_4h)
    finally:
        r14._simulate_segment = original_segment
        r14.simulate_trade = original_simulator
    filtered["opposite_bos_early_exits"] = exits
    filtered["opposite_bos_censored_signals"] = censored_exits
    return {"baseline": base, "filtered": filtered}


def _assert_data_paths_contained(data_root):
    """Fail closed if any configured dataset tree has symlinks or walk errors."""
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

    def walk_error(error):
        raise RuntimeError("R44 cannot verify every input subtree") from error

    for path in paths:
        current = path
        while current != data_root:
            if current.is_symlink():
                raise RuntimeError("R44 data path contains a symlink")
            current = current.parent
        if not path.exists():
            continue
        try:
            path.resolve(strict=True).relative_to(data_root)
        except (OSError, ValueError) as exc:
            raise RuntimeError("R44 input path escapes canonical data root") from exc
        if path.is_dir():
            for directory, child_dirs, child_files in os.walk(
                    path, followlinks=False, onerror=walk_error):
                for name in (*child_dirs, *child_files):
                    child = Path(directory) / name
                    if child.is_symlink():
                        raise RuntimeError("R44 input subtree contains a symlink")
                    try:
                        child.resolve(strict=True).relative_to(data_root)
                    except (OSError, ValueError) as exc:
                        raise RuntimeError("R44 input subtree escapes canonical data root") from exc


def _check_cutoff(barsets, timeframe):
    duration = HOUR_MS if timeframe == "1h" else 4 * HOUR_MS
    cutoff = 1_699_286_400_000
    for symbol, bars, _funding, _excluded in barsets:
        if any(not bar.complete or bar.timestamp + duration > cutoff for bar in bars):
            raise ValueError(f"R44 incomplete or post-cutoff {timeframe} bar: {symbol}")


def _append(result, fingerprint, code_hash, code_files, trial_id):
    ledger = common.CSV_PATH
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow or ledger.is_symlink():
        raise RuntimeError("R44 requires a non-symlink ledger and O_NOFOLLOW")
    fd = -1
    attempted = False
    try:
        from ledger_writer_lock import acquire_process_writer_lock
        acquire_process_writer_lock(nonblocking=True)
        fd = os.open(ledger, os.O_WRONLY | os.O_APPEND | nofollow)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        opened, current = os.fstat(fd), ledger.stat(follow_symlinks=False)
        if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("R44 ledger inode changed during append open")
        r19._assert_no_ledger_writer()
        row_count, round_seen = _ledger_summary()
        if row_count + 1 != EXPECTED_N or round_seen:
            raise RuntimeError("R44 denominator changed or duplicate round exists")
        record = {
            "trial_id": trial_id,
            "round": ROUND,
            "market_group": "crypto",
            "utc_timestamp": datetime.now(timezone.utc).isoformat(),
            "definition": json.dumps(CONFIG, sort_keys=True, separators=(",", ":")),
            "parameter_grid_hash": hashlib.sha256(json.dumps(
                [CONFIG], sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "code_sha256": code_hash,
            "train_period": "4h/1h bar close <=2023-11-06T16:00:00Z",
            "metric": json.dumps({
                **result,
                "train_input_fingerprint": fingerprint,
                "bonferroni_denominator": EXPECTED_N,
                "prereg_sha256": _file_sha256(PREREG_PATH),
                "master_prereg_sha256": _file_sha256(MASTER_PATH),
                "code_file_sha256": code_files,
            }, sort_keys=True, separators=(",", ":")),
            "rank": "",
            "notes": "single R44 TRAIN exit diagnostic; not independent G evidence",
        }
        output = io.StringIO(newline="")
        csv.DictWriter(output, fieldnames=common.FIELDS).writerow(record)
        payload = output.getvalue().encode("utf-8")
        opened, current = os.fstat(fd), ledger.stat(follow_symlinks=False)
        if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("R44 ledger inode changed before append")
        attempted = True
        if os.write(fd, payload) != len(payload):
            raise RuntimeError("R44 short ledger write; reconcile without retry")
        os.fsync(fd)
    except BaseException as exc:
        label = "outcome uncertain" if attempted else "rejected before write"
        raise LedgerAppendFailure(
            f"R44 ledger append {label}; reconcile without retry",
            write_attempted=attempted,
        ) from exc
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError as exc:
                label = "uncertain" if attempted else "rejected before write"
                raise LedgerAppendFailure(
                    f"R44 ledger append {label} during close; reconcile without retry",
                    write_attempted=attempted,
                ) from exc


def _write_reconciliation_artifact(run_dir, trial_id, result, fingerprint,
                                   code_hash, code_files, error):
    data_root = REPO / "trading_data"
    if (run_dir.is_symlink() or not run_dir.is_dir()
            or not run_dir.resolve(strict=True).is_relative_to(data_root)):
        raise RuntimeError("R44 reconciliation directory is outside data root")
    path = run_dir / f"{trial_id}-reconcile.json"
    payload = json.dumps({
        "trial_id": trial_id,
        "round": ROUND,
        "status": "append_outcome_uncertain" if error.write_attempted
                 else "append_rejected_before_write",
        "ledger_write_attempted": error.write_attempted,
        "result": result,
        "train_input_fingerprint": fingerprint,
        "code_sha256": code_hash,
        "code_file_sha256": code_files,
        "prereg_sha256": _file_sha256(PREREG_PATH),
        "master_prereg_sha256": _file_sha256(MASTER_PATH),
        "error_type": type(error.__cause__ or error).__name__,
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }, sort_keys=True, separators=(",", ":")).encode("utf-8")
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow:
        raise RuntimeError("R44 requires O_NOFOLLOW for recovery artifacts")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow, 0o600)
    try:
        offset = 0
        while offset < len(payload):
            written = os.write(fd, payload[offset:])
            if written <= 0:
                raise RuntimeError("R44 recovery artifact short write")
            offset += written
        os.fsync(fd)
    finally:
        os.close(fd)
    return path


def _append_or_reconcile(run_dir, trial_id, result, fingerprint, code_hash,
                         code_files):
    try:
        _append(result, fingerprint, code_hash, code_files, trial_id)
    except BaseException as exc:
        error = exc if isinstance(exc, LedgerAppendFailure) else LedgerAppendFailure(
            "R44 ledger append rejected before write", write_attempted=False)
        try:
            artifact = _write_reconciliation_artifact(
                run_dir, trial_id, result, fingerprint, code_hash, code_files, error)
        except BaseException as recovery_error:
            raise RuntimeError(
                "R44 append status requires manual reconciliation; recovery write failed"
            ) from recovery_error
        interrupt = exc.__cause__ if isinstance(exc, LedgerAppendFailure) else exc
        if isinstance(interrupt, (KeyboardInterrupt, SystemExit)):
            raise interrupt
        raise RuntimeError(
            f"R44 ledger append requires reconciliation: {artifact.name}"
        ) from exc


def _ledger_summary():
    """Count ledger rows and detect R44 without retaining row contents."""
    previous_limit = csv.field_size_limit()
    csv.field_size_limit(sys.maxsize)
    fd = -1
    try:
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        if not nofollow or common.CSV_PATH.is_symlink():
            raise RuntimeError("R44 refuses symlinked ledger or missing O_NOFOLLOW")
        fd = os.open(common.CSV_PATH, os.O_RDONLY | nofollow)
        opened = os.fstat(fd)
        current = common.CSV_PATH.stat(follow_symlinks=False)
        if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("R44 ledger changed during read open")
        with os.fdopen(fd, "r", newline="", encoding="utf-8") as stream:
            fd = -1
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != common.FIELDS:
                raise ValueError("R44 ledger schema mismatch")
            count = 0
            round_seen = False
            for row in reader:
                if None in row or any(row.get(field) is None for field in common.FIELDS):
                    raise ValueError("R44 ledger row has missing or extra fields")
                count += 1
                round_seen = round_seen or row.get("round") == ROUND
            return count, round_seen
    finally:
        if fd >= 0:
            os.close(fd)
        csv.field_size_limit(previous_limit)


def run():
    _assert_static_paths()
    data_root = REPO / "trading_data"
    reviewed = os.environ.get("R44_REVIEWED_CODE_SHA256", "")
    current_hash = _code_hash()
    if not re.fullmatch(r"[0-9a-f]{64}", reviewed) or current_hash != reviewed:
        raise RuntimeError("R44 requires independently reviewed exact source hash")
    _assert_review_artifact(current_hash)
    _ensure_dependencies()
    if _code_hash() != reviewed:
        raise RuntimeError("R44 local dependencies changed during verified import")
    # Validate every data/cache/lock path before resolving the ledger or creating
    # either lock file; a symlinked run directory must fail before any write.
    _assert_data_paths_contained(data_root)
    if common.CSV_PATH.is_symlink() or not common.CSV_PATH.resolve(strict=True).is_relative_to(REPO):
        raise RuntimeError("R44 ledger path escapes Coin_Trade")
    run_dir = data_root / "cache/orderblock/runs"
    if not run_dir.is_dir() or not run_dir.resolve(strict=True).is_relative_to(data_root):
        raise RuntimeError("R44 run-lock directory is absent or outside data root")
    lock_paths = (run_dir / ".cointrade_train_trials.lock",
                  run_dir / ".ob_attrition_train_trials.lock")
    opened = []
    try:
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        if not nofollow:
            raise RuntimeError("R44 requires O_NOFOLLOW for shared locks")
        for path in lock_paths:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY
                         | nofollow, 0o600)
            opened.append((path, fd))
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if _code_hash() != reviewed:
            raise RuntimeError("R44 source changed before preflight")
        r19._assert_no_ledger_writer()
        row_count, round_seen = _ledger_summary()
        if row_count != EXPECTED_ROWS or round_seen:
            raise RuntimeError("R44 denominator mismatch or duplicate round exists")
        if shutil.disk_usage(data_root).free < MIN_FREE_BYTES:
            raise RuntimeError("R44 requires at least 40 GiB free on data volume")
        split_sha, split_mtime = r29._split_cache_state(data_root, data_access)
        if split_sha != EXPECTED_SPLIT_SHA:
            raise RuntimeError("R44 TRAIN split manifest mismatch")
        metadata_symbols = r41._metadata_usable(data_root)
        if len(metadata_symbols) < 30:
            raise RuntimeError("R44 cutoff-safe metadata cohort is below 30 symbols")
        if _code_hash() != reviewed:
            raise RuntimeError("R44 source changed before data access")

        data_started = append_started = False
        fingerprint = "UNAVAILABLE_BEFORE_TRAIN_INPUT"
        trial_id = f"R44-crypto-{uuid.uuid4().hex}"
        code_files = {name: _file_sha256(HERE / name) for name in CODE_FILES}
        try:
            data_started = True
            loader = lambda *, timeframe: data_access.iter_train_bars(
                timeframe=timeframe, data_dir=data_root)
            bars_1h = r14._load_barsets(loader, "1h")
            bars_4h = r14._load_barsets(loader, "4h")
            _check_cutoff(bars_1h, "1h")
            _check_cutoff(bars_4h, "4h")
            loaded = r27._usable_symbols(bars_1h, bars_4h)
            if len(loaded) < 30 or loaded != metadata_symbols:
                raise ValueError("R44 loaded cohort differs from cutoff metadata")
            fingerprint = common._train_input_fingerprint(
                "R44-opposite-1h-bos-exit",
                [(f"{s}:1h", b, f, e) for s, b, f, e in bars_1h]
                + [(f"{s}:4h", b, {}, e) for s, b, _f, e in bars_4h])
            trial_pair = run_trials(bars_1h, bars_4h)
            baseline, filtered = trial_pair["baseline"], trial_pair["filtered"]
            if (baseline.get("status") != "completed"
                    or filtered.get("status") != "completed"
                    or baseline.get("symbols", 0) < 30
                    or filtered.get("symbols", 0) < 30):
                raise ValueError("R44 baseline or filtered TRAIN result is incomplete")
            if r29._split_cache_state(data_root, data_access) != (split_sha, split_mtime):
                raise RuntimeError("R44 TRAIN split changed during run")
            if _code_hash() != reviewed or code_files != {
                    name: _file_sha256(HERE / name) for name in CODE_FILES}:
                raise RuntimeError("R44 reviewed source changed during run")
            result = {"baseline": baseline, "filtered": filtered}
            append_started = True
            _append_or_reconcile(
                run_dir, trial_id, result, fingerprint, reviewed, code_files)
        except BaseException as exc:
            if data_started and not append_started:
                append_started = True
                failure = {"status": "failed", "failure_type": type(exc).__name__,
                           "failure_stage": "r44_train",
                           "detail": "single registered attempt failed; do not rerun"}
                _append_or_reconcile(
                    run_dir, trial_id, failure, fingerprint, reviewed, code_files)
            raise
        print(json.dumps({"R44": result, "code_sha256": reviewed,
                          "train_input_fingerprint": fingerprint,
                          "bonferroni_denominator": EXPECTED_N}, sort_keys=True), flush=True)
        return 0
    finally:
        for path, fd in reversed(opened):
            try:
                try:
                    opened_stat = os.fstat(fd)
                    current = path.stat(follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    if (opened_stat.st_dev, opened_stat.st_ino) == (current.st_dev, current.st_ino):
                        path.unlink(missing_ok=True)
            finally:
                os.close(fd)


if __name__ == "__main__":
    run()
