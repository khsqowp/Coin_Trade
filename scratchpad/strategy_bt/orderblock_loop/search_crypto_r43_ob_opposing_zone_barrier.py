"""Single preregistered R43 opposing-zone barrier TRAIN diagnostic."""
from __future__ import annotations
from dataclasses import dataclass
import csv
import fcntl
import hashlib
import io
import json
from pathlib import Path
import shutil
import os
import math
import re
import sys
import uuid
from datetime import datetime, timezone
REPO = Path("/Users/user/CODE/Coin_Trade")
HERE=Path(__file__).resolve().parent
ROUND = "R43-coin"
PREREG_PATH = HERE / "PREREG_R43_OB_OPPOSING_ZONE_BARRIER.md"
MASTER_PATH = HERE / "PREREG.md"
REVIEW_PATH = HERE / "REVIEW_R43_CODE_REVIEW.md"
RECONCILIATION_DIR = REPO / "trading_data/cache/orderblock/runs"
EXPECTED_ROWS = 4_270
EXPECTED_N = 4_271
EXPECTED_SPLIT_SHA = "3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45"
CUTOFF_MS = 1_699_286_400_000
MIN_FREE_BYTES = 40 * 1024**3
HOUR_MS=3_600_000
FOUR_HOURS_MS=4*HOUR_MS
MAX_BARRIER_BARS=24
CONFIG = {
    "experiment": "R43-CRYPTO-OB-OPPOSING-ZONE-PATH-BARRIER",
    "base": "R14-4h-bos_origin-1h-first-retest-midpoint-next-open",
    "barrier_definition": "all r4_zones(4h_segment,'bos_origin'); no deadline",
    "source_id": "symbol,bos_close_timestamp,origin_timestamp",
    "activation": "BOS signal bar timestamp +4h; strict activation < entry",
    "state": "completed 1h bars; invalidation then first-overlap then 24-bar expiry",
    "entry_state_time": "next 1h bar open; only bars with close_time <= entry_time",
    "same_bar_priority": "invalidation before overlap",
    "overlap": "positive-length intersection of opposing zone and entry-target segment",
    "unknown": "fail closed on 1h/4h gap, incomplete bar, segment boundary, or unaligned time",
    "blocked_setup_replacement": False,
    "entry_exit": "fixed R14; 0.50R;24x1h;12bp;adverse_only",
    "cutoff": "2023-11-06T16:00:00Z",
    "split_manifest_sha256": EXPECTED_SPLIT_SHA,
    "bonferroni_n": EXPECTED_N,
}
CODE_FILES = (
    "crypto.py", "search_crypto.py", "search_crypto_r14.py",
    "trial_ledger_compaction.py", "search_crypto_r15.py",
    "search_crypto_r18_ob_matched_candle.py",
    "search_crypto_r19_match_attrition_audit.py",
    "search_crypto_r27_bos_fvg_confluence.py",
    "search_crypto_r29_bos_taker_flow.py",
    "search_crypto_r41_bos_departure_distance.py", "data_access.py",
    "metrics.py", "resource_guard.py", "PREREG.md",
    "PREREG_R14_FIRST_RETEST_MIDPOINT_CONFIRM.md",
    "PREREG_R15_LOCAL_4H_TREND_ALIGNMENT.md",
    "PREREG_R18_OB_MATCHED_CANDLE_DIAGNOSTIC.md",
    "PREREG_R19_R18_MATCHING_ATTRITION.md",
    "PREREG_R27_BOS_FVG_CONFLUENCE.md",
    "PREREG_R29_BOS_TAKER_FLOW.md",
    "PREREG_R41_BOS_DEPARTURE_DISTANCE.md",
    "PREREG_R43_OB_OPPOSING_ZONE_BARRIER.md",
    "search_crypto_r43_ob_opposing_zone_barrier.py",
    "tests/test_search_crypto_r43_ob_opposing_zone_barrier.py",
    "universe/CRYPTO_35.csv",
)
common = r14 = r19 = r27 = r29 = r41 = data_access = heavy_task = r4_zones = None


class LedgerAppendFailure(RuntimeError):
    def __init__(self, message, *, write_attempted):
        super().__init__(message)
        self.write_attempted = write_attempted


def _ensure_dependencies():
    """Import local code only after canonical paths and every source hash pass."""
    global common, r14, r19, r27, r29, r41, data_access, heavy_task, r4_zones
    if r14 is not None:
        return
    import search_crypto as loaded_common
    import search_crypto_r14 as loaded_r14
    import search_crypto_r19_match_attrition_audit as loaded_r19
    import search_crypto_r27_bos_fvg_confluence as loaded_r27
    import search_crypto_r29_bos_taker_flow as loaded_r29
    import search_crypto_r41_bos_departure_distance as loaded_r41
    import data_access as loaded_data_access
    from crypto import r4_zones as loaded_r4_zones
    from resource_guard import heavy_task as loaded_heavy_task
    common, r14, r19, r27, r29, r41 = (
        loaded_common, loaded_r14, loaded_r19, loaded_r27, loaded_r29, loaded_r41
    )
    data_access = loaded_data_access
    heavy_task = loaded_heavy_task
    r4_zones = loaded_r4_zones

@dataclass(frozen=True)
class SourceZone:
    key: tuple
    activation_ms: int
    zone: object

def _path_intersects(direction, entry, target, low, high):
    if direction=="long": return low < target and high > entry
    if direction=="short": return low < entry and high > target
    raise ValueError("invalid direction")


def _candidate_overlaps_setup(setup, source: SourceZone) -> bool:
    """Return whether an opposing zone has positive overlap on the target path."""
    if setup.zone.direction == source.zone.direction:
        return False
    return _path_intersects(setup.zone.direction, setup.entry_price, setup.target,
                            source.zone.low, source.zone.high)

def _zone_survives(source, entry_ms, bars):
    if source.activation_ms % HOUR_MS:
        return False, False
    if entry_ms <= source.activation_ms:
        return False, True
    by_time = {bar.timestamp: bar for bar in bars}
    completed = min(
        MAX_BARRIER_BARS,
        max(0, (entry_ms - source.activation_ms) // HOUR_MS),
    )
    for age in range(completed):
        timestamp = source.activation_ms + age * HOUR_MS
        bar = by_time.get(timestamp)
        if bar is None or not bar.complete:
            return False, False
        invalid = (
            bar.low <= source.zone.low
            if source.zone.direction == "long"
            else bar.high >= source.zone.high
        )
        if invalid:
            return False, True
        overlap = bar.low <= source.zone.high and bar.high >= source.zone.low
        if overlap:
            return False, True
    if completed >= MAX_BARRIER_BARS:
        return False, True
    next_expected = source.activation_ms + completed * HOUR_MS
    if next_expected < entry_ms:
        return False, False
    return True, True

def _continuous_window(entry_ms,bars_1h,bars_4h):
    start = entry_ms - 24 * HOUR_MS
    hourly = {bar.timestamp: bar for bar in bars_1h}
    predecessor_1h = hourly.get(start - HOUR_MS)
    if predecessor_1h is None or not predecessor_1h.complete:
        return False
    if any(timestamp not in hourly or not hourly[timestamp].complete
           for timestamp in range(start, entry_ms, HOUR_MS)):
        return False
    four_hourly = {bar.timestamp: bar for bar in bars_4h}
    first_4h = (start // FOUR_HOURS_MS) * FOUR_HOURS_MS
    # A 4h candle is observable only when its close timestamp is <= entry.
    last_4h = ((entry_ms - FOUR_HOURS_MS) // FOUR_HOURS_MS) * FOUR_HOURS_MS
    predecessor_4h = four_hourly.get(first_4h - FOUR_HOURS_MS)
    if predecessor_4h is None or not predecessor_4h.complete:
        return False
    return all(timestamp in four_hourly and four_hourly[timestamp].complete
               for timestamp in range(first_4h, last_4h + 1, FOUR_HOURS_MS))

class _SegmentGuard:
    def __init__(self,symbol,bars_1h,bars_4h,sources):
        self.symbol=symbol; self.bars_1h=bars_1h; self.bars_4h=bars_4h; self.sources=sources
        self.allowed=self.blocked=self.unscorable=self.source_events_seen=0
    def decide(self, setup, entry_ms):
        entry = entry_ms
        if not _continuous_window(entry,self.bars_1h,self.bars_4h):
            self.unscorable+=1; return "barrier_state_unscorable"
        unknown=False
        for src in self.sources:
            if src.activation_ms>=entry: continue
            if not _candidate_overlaps_setup(setup, src): continue
            self.source_events_seen+=1; alive,known=_zone_survives(src,entry,self.bars_1h)
            if alive: self.blocked+=1; return "barrier_blocked"
            unknown |= not known
        if unknown: self.unscorable+=1; return "barrier_state_unscorable"
        self.allowed+=1; return "setup"

def run_trials(barsets_1h,barsets_4h):
    four_by_symbol = {symbol: bars for symbol, bars, *_ in barsets_4h}
    guards = []
    for symbol, bars_1h, _funding, _excluded in barsets_1h:
        bars_4h = four_by_symbol.get(symbol)
        if not bars_1h or not bars_4h:
            continue
        segments_1h, _ = r14._segments(bars_1h, HOUR_MS)
        segments_4h, _ = r14._segments(bars_4h, FOUR_HOURS_MS)
        sources = []
        for segment in segments_4h:
            for zone in r4_zones(segment, "bos_origin"):
                activation = segment[zone.signal_index].timestamp + FOUR_HOURS_MS
                origin = segment[zone.origin_index].timestamp
                sources.append(SourceZone((symbol, activation, origin), activation, zone))
        timeline_1h = [bar for segment in segments_1h for bar in segment]
        timeline_4h = [bar for segment in segments_4h for bar in segment]
        guards.extend(_SegmentGuard(symbol, timeline_1h, timeline_4h, sources)
                      for _ in segments_1h)

    baseline = r14._trial(barsets_1h, barsets_4h)
    original_simulate = r14._simulate_segment
    original_setup = r14._make_setup
    guard_index = 0

    def guarded_simulate(bars, funding, zones_by_index):
        nonlocal guard_index
        if guard_index >= len(guards):
            raise RuntimeError("R43 segment/guard order mismatch")
        guard = guards[guard_index]
        guard_index += 1

        def guarded_setup(zone, confirmation_bar, next_bar, confirmation_index):
            setup, reason = original_setup(zone, confirmation_bar, next_bar,
                                           confirmation_index)
            if setup is None:
                return None, reason
            state = guard.decide(setup, next_bar.timestamp)
            return (setup, reason) if state == "setup" else (None, state)

        r14._make_setup = guarded_setup
        try:
            return original_simulate(bars, funding, zones_by_index)
        finally:
            r14._make_setup = original_setup

    try:
        r14._simulate_segment = guarded_simulate
        filtered = r14._trial(barsets_1h, barsets_4h)
    finally:
        r14._simulate_segment = original_simulate
        r14._make_setup = original_setup

    if guard_index != len(guards):
        raise RuntimeError("R43 did not consume every prepared segment guard")
    funnel = {
        "r43_allowed_setups": sum(guard.allowed for guard in guards),
        "r43_blocked_setups": sum(guard.blocked for guard in guards),
        "r43_unscorable_setups": sum(guard.unscorable for guard in guards),
        "r43_intersecting_source_events": sum(
            guard.source_events_seen for guard in guards
        ),
        "r43_candidate_zones": sum(len(guard.sources) for guard in guards),
    }
    return {"baseline": baseline, "filtered": filtered, "funnel": funnel}

def _assert_static_paths():
    data_root = REPO / "trading_data"
    if os.environ.get("TRADING_DATA_DIR") != str(data_root):
        raise RuntimeError("R43 requires the canonical Coin_Trade data root")
    if REPO.is_symlink() or REPO.resolve(strict=True) != REPO:
        raise RuntimeError("R43 repository root is not canonical")
    if data_root.is_symlink() or not data_root.resolve(strict=True).is_relative_to(REPO):
        raise RuntimeError("R43 data root escapes Coin_Trade")
    for name in CODE_FILES:
        path = HERE / name
        if path.is_symlink() or not path.resolve(strict=True).is_relative_to(REPO):
            raise RuntimeError(f"R43 source path is symlinked or outside repository: {name}")


def _file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _code_hash():
    digest = hashlib.sha256()
    for name in CODE_FILES:
        digest.update(name.encode("utf-8"))
        digest.update((HERE / name).read_bytes())
    return digest.hexdigest()


def _assert_review_artifact(code_hash):
    """Require an independent approval artifact tied to this exact source hash."""
    if (REVIEW_PATH.is_symlink() or not REVIEW_PATH.is_file()
            or not REVIEW_PATH.resolve(strict=True).is_relative_to(REPO)):
        raise RuntimeError("R43 review artifact is missing, symlinked, or outside repository")
    text = REVIEW_PATH.read_text(encoding="utf-8")
    decisions = [line.strip() for line in text.splitlines()
                 if line.strip().startswith("decision:")]
    reviewer_types = [line.strip() for line in text.splitlines()
                      if line.strip().startswith("reviewer_type:")]
    reviewed_hashes = [line.strip() for line in text.splitlines()
                       if line.strip().startswith("reviewed_source_sha256:")]
    if (decisions != ["decision: APPROVE"]
            or reviewer_types != ["reviewer_type: independent"]
            or reviewed_hashes != [f"reviewed_source_sha256: {code_hash}"]):
        raise RuntimeError("R43 requires an approved review artifact for the exact source hash")


def _ledger_summary():
    """Validate and count ledger rows without retaining the full ledger in memory."""
    previous_limit = csv.field_size_limit()
    csv.field_size_limit(sys.maxsize)
    fd = -1
    try:
        if common.CSV_PATH.is_symlink():
            raise RuntimeError("R43 refuses a symlinked trial ledger")
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        if not nofollow:
            raise RuntimeError("R43 requires O_NOFOLLOW for ledger reads")
        fd = os.open(common.CSV_PATH, os.O_RDONLY | nofollow)
        opened = os.fstat(fd)
        current = common.CSV_PATH.stat(follow_symlinks=False)
        if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("R43 ledger path changed during read open")
        with os.fdopen(fd, "r", newline="", encoding="utf-8") as stream:
            fd = -1
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != common.FIELDS:
                raise ValueError("TRAIN_TRIALS.csv schema mismatch")
            row_count = 0
            round_seen = False
            for row in reader:
                row_count += 1
                round_seen = round_seen or row.get("round") == ROUND
            return row_count, round_seen
    finally:
        if fd >= 0:
            os.close(fd)
        csv.field_size_limit(previous_limit)


def _check_cutoff(barsets, timeframe):
    duration = HOUR_MS if timeframe == "1h" else FOUR_HOURS_MS
    for symbol, bars, _funding, _excluded in barsets:
        if any(not bar.complete or bar.timestamp + duration > CUTOFF_MS for bar in bars):
            raise ValueError(f"R43 incomplete or post-cutoff {timeframe} bar: {symbol}")


def _append(result, fingerprint, code_hash, code_files, trial_id):
    ledger = common.CSV_PATH
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow or ledger.is_symlink():
        raise RuntimeError("R43 requires a non-symlink ledger and O_NOFOLLOW")
    fd = -1
    attempted = False
    try:
        from ledger_writer_lock import acquire_process_writer_lock
        acquire_process_writer_lock(nonblocking=True)
        fd = os.open(ledger, os.O_WRONLY | os.O_APPEND | nofollow)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        opened = os.fstat(fd)
        current = ledger.stat(follow_symlinks=False)
        if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("R43 ledger inode changed during append open")
        r19._assert_no_ledger_writer()
        row_count, round_seen = _ledger_summary()
        if row_count + 1 != EXPECTED_N or round_seen:
            raise RuntimeError("R43 denominator changed or duplicate round exists")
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
            "notes": "single R43 TRAIN filter diagnostic; dependent on R14; not G",
        }
        buffer = io.StringIO(newline="")
        csv.DictWriter(buffer, fieldnames=common.FIELDS).writerow(record)
        payload = buffer.getvalue().encode("utf-8")
        current = ledger.stat(follow_symlinks=False)
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("R43 ledger inode changed before append")
        attempted = True
        if os.write(fd, payload) != len(payload):
            raise RuntimeError("R43 short ledger write; reconcile without retry")
        os.fsync(fd)
    except BaseException as exc:
        label = "outcome uncertain" if attempted else "rejected before write"
        raise LedgerAppendFailure(
            f"R43 ledger append {label}; reconcile without retry",
            write_attempted=attempted,
        ) from exc
    finally:
        if fd >= 0:
            _close_append_fd(fd, attempted)


def _close_append_fd(fd, write_attempted):
    try:
        os.close(fd)
    except OSError as exc:
        label = "uncertain" if write_attempted else "rejected before write"
        raise LedgerAppendFailure(
            f"R43 ledger append {label} during close; reconcile without retry",
            write_attempted=write_attempted,
        ) from exc


def _write_reconciliation_artifact(
        trial_id, result, fingerprint, code_hash, code_files, error):
    directory = RECONCILIATION_DIR
    if (directory.is_symlink() or not directory.is_dir()
            or not directory.resolve(strict=True).is_relative_to(REPO / "trading_data")):
        raise RuntimeError("R43 reconciliation directory is absent or outside data root")
    if getattr(os, "O_NOFOLLOW", 0) == 0:
        raise RuntimeError("R43 requires O_NOFOLLOW for reconciliation artifacts")
    path = directory / f"{trial_id}-reconcile.json"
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
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                 | os.O_NOFOLLOW, 0o600)
    try:
        offset = 0
        while offset < len(payload):
            written = os.write(fd, payload[offset:])
            if written <= 0:
                raise RuntimeError("R43 reconciliation artifact short write")
            offset += written
        os.fsync(fd)
    finally:
        os.close(fd)
    return path


def _append_or_reconcile(trial_id, result, fingerprint, code_hash, code_files):
    try:
        _append(result, fingerprint, code_hash, code_files, trial_id)
    except BaseException as exc:
        error = exc if isinstance(exc, LedgerAppendFailure) else LedgerAppendFailure(
            "R43 ledger append rejected before write", write_attempted=False)
        path = _write_reconciliation_artifact(
            trial_id, result, fingerprint, code_hash, code_files, error)
        interrupt = exc.__cause__ if isinstance(exc, LedgerAppendFailure) else exc
        if isinstance(interrupt, (KeyboardInterrupt, SystemExit)):
            raise interrupt
        raise RuntimeError(
            f"R43 ledger append requires reconciliation artifact: {path.name}"
        ) from exc


def run():
    _assert_static_paths()
    data_root = REPO / "trading_data"
    reviewed = os.environ.get("R43_REVIEWED_CODE_SHA256", "")
    if not re.fullmatch(r"[0-9a-f]{64}", reviewed) or _code_hash() != reviewed:
        raise RuntimeError("R43 requires independently reviewed exact source hash")
    _assert_review_artifact(reviewed)
    sys.dont_write_bytecode = True
    _ensure_dependencies()
    if _code_hash() != reviewed:
        raise RuntimeError("R43 local dependencies changed during verified import")
    if (common.CSV_PATH.is_symlink()
            or not common.CSV_PATH.resolve(strict=True).is_relative_to(REPO)):
        raise RuntimeError("R43 ledger path escapes Coin_Trade")
    run_dir = data_root / "cache/orderblock/runs"
    if (not run_dir.is_dir()
            or not run_dir.resolve(strict=True).is_relative_to(data_root)):
        raise RuntimeError("R43 run-lock directory is absent or outside data root")
    lock_paths = (run_dir / ".cointrade_train_trials.lock",
                  run_dir / ".ob_attrition_train_trials.lock")
    opened = []
    try:
        for path in lock_paths:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY
                         | getattr(os, "O_NOFOLLOW", 0), 0o600)
            opened.append((path, fd))
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if _code_hash() != reviewed:
            raise RuntimeError("R43 source changed before writer preflight")
        r19._assert_no_ledger_writer()
        row_count, round_seen = _ledger_summary()
        if row_count != EXPECTED_ROWS or round_seen:
            raise RuntimeError("R43 ledger denominator mismatch or duplicate round")
        if shutil.disk_usage(data_root).free < MIN_FREE_BYTES:
            raise RuntimeError("R43 requires at least 40 GiB free on data volume")
        r41._assert_data_paths_contained(data_root)
        split_sha, split_mtime = r29._split_cache_state(data_root, data_access)
        if split_sha != EXPECTED_SPLIT_SHA:
            raise RuntimeError("R43 TRAIN split manifest mismatch")
        metadata_symbols = r41._metadata_usable(data_root)
        if len(metadata_symbols) < 30:
            raise RuntimeError("R43 cutoff-safe metadata cohort is below 30 symbols")
        if _code_hash() != reviewed:
            raise RuntimeError("R43 source changed before data access")

        data_started = False
        fingerprint = "UNAVAILABLE_BEFORE_TRAIN_INPUT"
        code_files = {name: _file_sha256(HERE / name) for name in CODE_FILES}
        try:
            with heavy_task("R43"):
                data_started = True
                loader = lambda *, timeframe: data_access.iter_train_bars(
                    timeframe=timeframe, data_dir=data_root)
                bars_1h = r14._load_barsets(loader, "1h")
                bars_4h = r14._load_barsets(loader, "4h")
                _check_cutoff(bars_1h, "1h")
                _check_cutoff(bars_4h, "4h")
                loaded_symbols = r27._usable_symbols(bars_1h, bars_4h)
                if len(loaded_symbols) < 30 or loaded_symbols != metadata_symbols:
                    raise ValueError("R43 loaded cohort differs from cutoff-safe metadata")
                fingerprint = common._train_input_fingerprint(
                    "R43-r14-opposing-zone-barrier",
                    [(f"{symbol}:1h", bars, funding, excluded)
                     for symbol, bars, funding, excluded in bars_1h]
                    + [(f"{symbol}:4h", bars, {}, excluded)
                       for symbol, bars, _funding, excluded in bars_4h],
                )
                result = run_trials(bars_1h, bars_4h)
                if (result["baseline"].get("status") != "completed"
                        or result["filtered"].get("status") != "completed"
                        or result["baseline"].get("symbols", 0) < 30
                        or result["filtered"].get("symbols", 0) < 30):
                    raise ValueError("R43 baseline or filtered TRAIN result is incomplete")
                result["metadata_eligible_symbols"] = len(metadata_symbols)
                result["loaded_symbols"] = len(loaded_symbols)
                if r29._split_cache_state(data_root, data_access) != (split_sha, split_mtime):
                    raise RuntimeError("R43 split manifest changed during run")
                if _code_hash() != reviewed or code_files != {
                        name: _file_sha256(HERE / name) for name in CODE_FILES}:
                    raise RuntimeError("R43 reviewed source changed during run")
                result_trial_id = f"R43-crypto-{uuid.uuid4().hex}"
                _append_or_reconcile(
                    result_trial_id, result, fingerprint, reviewed, code_files)
        except BaseException as exc:
            if data_started and "result_trial_id" not in locals():
                failure_trial_id = f"R43-crypto-{uuid.uuid4().hex}"
                failure_result = {
                    "status": "failed",
                    "failure_type": type(exc).__name__,
                    "failure_stage": "r43_train",
                    "detail": "single registered attempt failed; do not rerun",
                }
                _append_or_reconcile(
                    failure_trial_id, failure_result, fingerprint, reviewed, code_files)
            raise
        print(json.dumps({"R43": result, "code_sha256": reviewed,
                          "train_input_fingerprint": fingerprint,
                          "bonferroni_denominator": EXPECTED_N}, sort_keys=True),
              flush=True)
        return 0
    finally:
        for path, fd in reversed(opened):
            try:
                opened_stat = os.fstat(fd)
                current = path.stat(follow_symlinks=False)
            except FileNotFoundError:
                os.close(fd)
                continue
            if (opened_stat.st_dev, opened_stat.st_ino) == (current.st_dev, current.st_ino):
                path.unlink(missing_ok=True)
            os.close(fd)


if __name__ == "__main__":
    run()
