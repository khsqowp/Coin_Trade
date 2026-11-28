"""R46 fixed TRAIN diagnostic built on the unchanged R14 setup lifecycle."""
from __future__ import annotations

import csv
import fcntl
import hashlib
import importlib.abc
import importlib.util
import io
import json
from math import isfinite
import os
from pathlib import Path
import re
import shutil
import sys
from threading import Lock
import uuid
from datetime import datetime, timezone
from types import ModuleType

r14 = None
Setup = None
trade_metrics = None
wilson_lower = None
open_locked_append = None
_CODE_FILE_HASHES = {}

ATR_BUFFER = 0.10
REWARD_R = 0.50
_RUN_LOCK = Lock()
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DATA_ROOT = REPO / "trading_data"
PREREG_PATH = HERE / "PREREG_R46_RETEST_WICK_ANCHORED_STOP.md"
MASTER_PATH = HERE / "PREREG.md"
UNIVERSE_PATH = HERE / "universe/CRYPTO_35.csv"
ROUND = "R46-coin"
EXPECTED_ROWS = 4_272
EXPECTED_N = 4_273
EXPECTED_SPLIT_SHA = "3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45"
MIN_FREE_BYTES = 40 * 1024**3
CONFIG = {
    "experiment": "R46-OB-RETEST-WICK-ANCHORED-STOP",
    "base": "R14-4h-bos_origin-1h-first-retest-midpoint-confirm-next-open",
    "stop": "confirmation-wick +/- 0.10x-BOS-4h-ATR14",
    "target": "0.50R-recomputed-from-R46-stop",
    "max_holding_bars": 24,
    "cost_roundtrip_bps": 12,
    "funding_order_policy": "adverse_only",
    "cutoff": "2023-11-06T16:00:00Z",
    "split_manifest_sha256": EXPECTED_SPLIT_SHA,
    "bonferroni_n": EXPECTED_N,
}
CODE_FILES = (
    "crypto.py", "search_crypto.py", "search_crypto_r14.py",
    "search_crypto_r15.py", "search_crypto_r18_ob_matched_candle.py",
    "search_crypto_r19_match_attrition_audit.py",
    "search_crypto_r27_bos_fvg_confluence.py",
    "search_crypto_r29_bos_taker_flow.py",
    "search_crypto_r41_bos_departure_distance.py",
    "search_crypto_r46_retest_wick_anchored_stop.py",
    "trial_ledger_compaction.py", "ledger_writer_lock.py", "research_paths.py",
    "data_access.py", "metrics.py",
    "resource_guard.py", "PREREG.md",
    "PREREG_R14_FIRST_RETEST_MIDPOINT_CONFIRM.md",
    "PREREG_R15_LOCAL_4H_TREND_ALIGNMENT.md",
    "PREREG_R18_OB_MATCHED_CANDLE_DIAGNOSTIC.md",
    "PREREG_R19_R18_MATCHING_ATTRITION.md",
    "PREREG_R27_BOS_FVG_CONFLUENCE.md",
    "PREREG_R29_BOS_TAKER_FLOW.md",
    "PREREG_R41_BOS_DEPARTURE_DISTANCE.md",
    "PREREG_R46_RETEST_WICK_ANCHORED_STOP.md",
    "tests/test_search_crypto_r46_retest_wick_anchored_stop.py",
    "universe/CRYPTO_35.csv",
)
REVIEW_PATHS = (
    HERE / "REVIEW_R46_CODE_REVIEW_1.md",
    HERE / "REVIEW_R46_CODE_REVIEW_2.md",
)


def _file_sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_runtime_dependencies(*, require_pinned=True):
    """Import hash-pinned project sources only after review approval."""
    global r14, Setup, trade_metrics, wilson_lower, open_locked_append
    if r14 is None:
        if require_pinned and (not sys.path or Path(sys.path[0]).resolve() != HERE
                               or any(name in sys.modules for name in _PROJECT_MODULES)):
            raise RuntimeError("R46 project import path is not fresh and canonical")
        if require_pinned:
            sys.meta_path.insert(0, _HashPinnedSourceFinder())
        import search_crypto_r14 as _r14
        from crypto import Setup as _Setup
        from metrics import trade_metrics as _trade_metrics, wilson_lower as _wilson_lower
        from ledger_writer_lock import open_locked_append as _open_locked_append

        r14 = _r14
        Setup = _Setup
        trade_metrics = _trade_metrics
        wilson_lower = _wilson_lower
        open_locked_append = _open_locked_append
        if require_pinned:
            _assert_project_module_origins()


_PROJECT_MODULES = frozenset({
    "crypto", "search_crypto", "search_crypto_r14", "search_crypto_r15",
    "search_crypto_r18_ob_matched_candle", "search_crypto_r19_match_attrition_audit",
    "search_crypto_r27_bos_fvg_confluence", "search_crypto_r29_bos_taker_flow",
    "search_crypto_r41_bos_departure_distance", "trial_ledger_compaction",
    "ledger_writer_lock", "research_paths", "data_access", "metrics", "resource_guard",
})


class _HashPinnedSourceLoader(importlib.abc.Loader):
    def __init__(self, name, path):
        self.name = name
        self.path = path

    def create_module(self, spec):
        return None

    def exec_module(self, module: ModuleType):
        relative = self.path.relative_to(HERE).as_posix()
        source = self.path.read_bytes()
        if hashlib.sha256(source).hexdigest() != _CODE_FILE_HASHES.get(relative):
            raise RuntimeError(f"R46 hash-pinned source changed before import: {relative}")
        module.__file__ = str(self.path)
        exec(compile(source, str(self.path), "exec"), module.__dict__)


class _HashPinnedSourceFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if "." in fullname:
            return None
        relative = f"{fullname}.py"
        if relative not in _CODE_FILE_HASHES:
            return None
        source_path = HERE / relative
        loader = _HashPinnedSourceLoader(fullname, source_path)
        return importlib.util.spec_from_file_location(fullname, source_path, loader=loader)


def _assert_project_module_origins():
    for name in _PROJECT_MODULES.intersection(sys.modules):
        module = sys.modules[name]
        origin = Path(getattr(module, "__file__", "")).resolve(strict=True)
        expected = HERE / f"{name}.py"
        if origin != expected or not isinstance(module.__loader__, _HashPinnedSourceLoader):
            raise RuntimeError(f"R46 imported an unpinned project module: {name}")


def _code_hash():
    global _CODE_FILE_HASHES
    digest = hashlib.sha256()
    file_hashes = {}
    for name in CODE_FILES:
        source = (HERE / name).read_bytes()
        file_hashes[name] = hashlib.sha256(source).hexdigest()
        digest.update(name.encode("utf-8"))
        digest.update(source)
    _CODE_FILE_HASHES = file_hashes
    return digest.hexdigest()


def _assert_static_paths():
    if os.environ.get("TRADING_DATA_DIR") != str(DATA_ROOT):
        raise RuntimeError("R46 requires the exact Coin_Trade data root")
    if REPO.is_symlink() or REPO.resolve(strict=True) != REPO:
        raise RuntimeError("R46 repository root is symlinked or non-canonical")
    if DATA_ROOT.is_symlink() or DATA_ROOT.resolve(strict=True) != DATA_ROOT:
        raise RuntimeError("R46 data root is symlinked or non-canonical")
    for name in CODE_FILES:
        path = HERE / name
        if path.is_symlink() or not path.resolve(strict=True).is_relative_to(REPO):
            raise RuntimeError(f"R46 source path escapes repository: {name}")
    for path in REVIEW_PATHS:
        if (path.is_symlink() or not path.is_file()
                or not path.resolve(strict=True).is_relative_to(REPO)):
            raise RuntimeError("R46 independent review artifact is missing or unsafe")


def _assert_review_artifacts(code_sha):
    for path in REVIEW_PATHS:
        text = path.read_text(encoding="utf-8")
        fields = {}
        for line in text.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                if key in ("decision", "reviewer_type", "reviewed_source_sha256"):
                    fields.setdefault(key, []).append(value.strip())
        if (fields.get("decision") != ["APPROVE"]
                or fields.get("reviewer_type") != ["independent"]
                or fields.get("reviewed_source_sha256") != [code_sha]):
            raise RuntimeError("R46 requires two independent approvals for exact code hash")


def _assert_data_paths_contained():
    import os as _os

    binance = DATA_ROOT / "external/crypto/binance"
    paths = [DATA_ROOT / "cache/orderblock/bars/1h",
             DATA_ROOT / "cache/orderblock/bars/4h",
             DATA_ROOT / "cache/orderblock/runs",
             DATA_ROOT / "cache/orderblock/crypto_splits_close_boundary.json"]
    with UNIVERSE_PATH.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != ("symbol",):
            raise RuntimeError("R46 universe schema is invalid")
        symbols = [row["symbol"] for row in reader]
    if len(symbols) != len(set(symbols)) or any(not symbol for symbol in symbols):
        raise RuntimeError("R46 universe contains empty or duplicate symbols")
    for symbol in symbols:
        paths.extend(binance / dataset / symbol for dataset in (
            "um_fundingRate", "um_markPriceKlines_1m", "um_klines_1m"))
        for timeframe in ("1h", "4h"):
            base = DATA_ROOT / "cache/orderblock/bars" / timeframe
            paths.extend((base / symbol, base / f"{symbol}.parquet"))

    def walk_error(error):
        raise RuntimeError("R46 cannot verify every input subtree") from error

    for path in paths:
        current = path
        while current != DATA_ROOT:
            if current.is_symlink():
                raise RuntimeError("R46 data path contains a symlink")
            current = current.parent
        if not path.exists():
            continue
        try:
            path.resolve(strict=True).relative_to(DATA_ROOT)
        except (OSError, ValueError) as exc:
            raise RuntimeError("R46 data path escapes the canonical data root") from exc
        if path.is_dir():
            for directory, child_dirs, child_files in _os.walk(
                    path, followlinks=False, onerror=walk_error):
                for name in (*child_dirs, *child_files):
                    child = Path(directory) / name
                    if child.is_symlink():
                        raise RuntimeError("R46 input subtree contains a symlink")
                    try:
                        child.resolve(strict=True).relative_to(DATA_ROOT)
                    except (OSError, ValueError) as exc:
                        raise RuntimeError("R46 input subtree escapes data root") from exc


def _assert_ledger_path():
    path = HERE / "TRAIN_TRIALS.csv"
    if (not path.is_file() or path.is_symlink()
            or path.resolve(strict=True) != HERE / "TRAIN_TRIALS.csv"):
        raise RuntimeError("R46 research ledger path is not canonical")


def _assert_preflight_paths():
    """Prove all data input paths stay contained before even inspecting the ledger path."""
    _assert_static_paths()
    _assert_data_paths_contained()
    _assert_ledger_path()


def _ledger_summary(locked_stream=None):
    """Count/validate ledger rows without displaying any row values."""
    path = r14.common.CSV_PATH
    limit = csv.field_size_limit()
    csv.field_size_limit(sys.maxsize)
    fd = -1
    try:
        if locked_stream is not None:
            locked_stream.flush()
            locked_stream.seek(0)
            stream = locked_stream
        else:
            nofollow = getattr(os, "O_NOFOLLOW", 0)
            if not nofollow or path.is_symlink():
                raise RuntimeError("R46 requires a non-symlink ledger and O_NOFOLLOW")
            fd = os.open(path, os.O_RDONLY | nofollow)
            opened = os.fstat(fd)
            current = path.stat(follow_symlinks=False)
            if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
                raise RuntimeError("R46 ledger inode changed while opening")
            stream = os.fdopen(fd, "r", newline="", encoding="utf-8")
            fd = -1
        try:
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != r14.common.FIELDS:
                raise ValueError("R46 ledger schema mismatch")
            count = round_seen = 0
            seen_trial_ids = set()
            for row in reader:
                if None in row or any(row.get(key) is None for key in r14.common.FIELDS):
                    raise ValueError("R46 ledger row has missing or extra fields")
                trial_id = row.get("trial_id")
                if not trial_id or trial_id in seen_trial_ids:
                    raise ValueError("R46 ledger has missing or duplicate trial_id")
                seen_trial_ids.add(trial_id)
                count += 1
                round_seen += row.get("round") == ROUND
            return count, round_seen
        finally:
            if locked_stream is not None:
                locked_stream.seek(0, os.SEEK_END)
            else:
                stream.close()
    finally:
        if fd >= 0:
            os.close(fd)
        csv.field_size_limit(limit)


def _assert_no_ledger_writer():
    import search_crypto_r19_match_attrition_audit as r19

    r19._assert_no_ledger_writer()


def _acquire_locks(run_dir):
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory = getattr(os, "O_DIRECTORY", 0)
    if not nofollow or not directory:
        raise RuntimeError("R46 requires O_NOFOLLOW and O_DIRECTORY for run locking")
    opened = []
    directory_fd = os.open(run_dir, os.O_RDONLY | directory | nofollow)
    try:
        fcntl.flock(directory_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        opened.append((run_dir, directory_fd, True))
        opened_stat = os.fstat(directory_fd)
        current = run_dir.stat(follow_symlinks=False)
        if (opened_stat.st_dev, opened_stat.st_ino) != (current.st_dev, current.st_ino):
            raise RuntimeError("R46 run directory changed while locking")
        for name in (".cointrade_train_trials.lock", ".ob_attrition_train_trials.lock"):
            path = run_dir / name
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | nofollow, 0o600)
            opened.append((path, fd, False))
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            payload = json.dumps({"round": ROUND, "pid": os.getpid(),
                                  "started_utc": datetime.now(timezone.utc).isoformat()},
                                 sort_keys=True).encode("utf-8")
            if os.write(fd, payload) != len(payload):
                raise RuntimeError("R46 shared writer lock write was incomplete")
            os.fsync(fd)
        return opened
    except BaseException:
        _release_locks(opened)
        if not opened:
            os.close(directory_fd)
        raise


def _release_locks(opened):
    for path, fd, is_directory_lock in reversed(opened):
        try:
            if is_directory_lock:
                fcntl.flock(fd, fcntl.LOCK_UN)
            else:
                opened_stat = os.fstat(fd)
                try:
                    current = path.stat(follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    if (opened_stat.st_dev, opened_stat.st_ino) == (current.st_dev, current.st_ino):
                        path.unlink()
        finally:
            os.close(fd)


def _append_record(result, fingerprint, code_sha, code_files, trial_id,
                   ledger_stream):
    rows, round_seen = _ledger_summary(ledger_stream)
    if rows != EXPECTED_ROWS or round_seen:
        raise RuntimeError("R46 ledger count changed or round already exists")
    record = {
            "trial_id": trial_id, "round": ROUND, "market_group": "crypto",
            "utc_timestamp": datetime.now(timezone.utc).isoformat(),
            "definition": json.dumps(CONFIG, sort_keys=True, separators=(",", ":")),
            "parameter_grid_hash": hashlib.sha256(json.dumps(
                [CONFIG], sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "code_sha256": code_sha,
            "train_period": "4h/1h bar close <=2023-11-06T16:00:00Z",
            "metric": json.dumps({
                **result, "train_input_fingerprint": fingerprint,
                "bonferroni_denominator": EXPECTED_N,
                "prereg_sha256": _file_sha256(PREREG_PATH),
                "master_prereg_sha256": _file_sha256(MASTER_PATH),
                "code_file_sha256": code_files,
            }, sort_keys=True, separators=(",", ":")),
            "rank": "", "notes": "single preregistered R46 TRAIN diagnostic; not a G approval",
    }
    output = io.StringIO(newline="")
    csv.DictWriter(output, fieldnames=r14.common.FIELDS).writerow(record)
    payload = output.getvalue()
    if ledger_stream.write(payload) != len(payload):
        raise OSError("short R46 ledger append; outcome uncertain, do not retry")
    ledger_stream.flush()
    os.fsync(ledger_stream.fileno())


def run():
    """Fail-closed single TRAIN attempt; no retries after data access starts."""
    _assert_preflight_paths()
    code_sha = _code_hash()
    _assert_review_artifacts(code_sha)
    _load_runtime_dependencies()
    prereg_sha = _file_sha256(PREREG_PATH)
    master_sha = _file_sha256(MASTER_PATH)
    run_dir = DATA_ROOT / "cache/orderblock/runs"
    if not run_dir.is_dir() or run_dir.resolve(strict=True) != run_dir:
        raise RuntimeError("R46 run-lock directory is missing or non-canonical")

    opened = _acquire_locks(run_dir)
    ledger_stream = None
    trial_id = f"R46-crypto-{uuid.uuid4().hex}"
    data_started = False
    append_started = False
    fingerprint = ""
    code_files = {}
    try:
        ledger_stream = open_locked_append(r14.common.CSV_PATH, nonblocking=True)
        # Acquire the shared, process-stable writer lease before the advisory
        # process scan. Cooperative writers cannot start between the scan and
        # the ledger read/append while this stream remains open.
        _assert_no_ledger_writer()
        rows, round_seen = _ledger_summary(ledger_stream)
        if rows != EXPECTED_ROWS or rows + 1 != EXPECTED_N or round_seen:
            raise RuntimeError("R46 preregistered ledger count/round gate mismatch")
        if shutil.disk_usage(DATA_ROOT).free < MIN_FREE_BYTES:
            raise RuntimeError("R46 requires at least 40 GiB free on data volume")

        import data_access
        import search_crypto_r29_bos_taker_flow as r29
        import search_crypto_r41_bos_departure_distance as r41
        _assert_project_module_origins()

        split_sha, split_mtime = r29._split_cache_state(DATA_ROOT, data_access)
        if split_sha != EXPECTED_SPLIT_SHA:
            raise RuntimeError("R46 TRAIN split manifest differs from preregistration")
        metadata_symbols = r41._metadata_usable(DATA_ROOT)
        if len(metadata_symbols) < 30:
            raise RuntimeError("R46 cutoff-safe metadata cohort is below 30 symbols")
        if _code_hash() != code_sha:
            raise RuntimeError("R46 reviewed source changed before market data access")

        data_started = True
        loader = lambda *, timeframe: data_access.iter_train_bars(
            timeframe=timeframe, data_dir=DATA_ROOT)
        bars_1h = r14._load_barsets(loader, "1h")
        bars_4h = r14._load_barsets(loader, "4h")
        _check_cutoff(bars_1h, "1h")
        _check_cutoff(bars_4h, "4h")
        loaded_symbols = {symbol for symbol, *_ in bars_1h} & {
            symbol for symbol, *_ in bars_4h}
        if len(loaded_symbols) < 30 or loaded_symbols != metadata_symbols:
            raise ValueError("R46 loaded cohort differs from cutoff-safe metadata")
        fingerprint = r14.common._train_input_fingerprint(
            "R46-confirmation-wick-stop",
            [(f"{symbol}:1h", bars, funding, excluded)
             for symbol, bars, funding, excluded in bars_1h]
            + [(f"{symbol}:4h", bars, {}, excluded)
               for symbol, bars, _funding, excluded in bars_4h],
        )
        result = run_trials(bars_1h, bars_4h)
        if any(part.get("status") != "completed" for part in result.values()):
            raise ValueError("R46 baseline or candidate TRAIN result is incomplete")
        if (r29._split_cache_state(DATA_ROOT, data_access) != (split_sha, split_mtime)
                or _code_hash() != code_sha
                or _file_sha256(PREREG_PATH) != prereg_sha
                or _file_sha256(MASTER_PATH) != master_sha):
            raise RuntimeError("R46 source or split changed during single attempt")
        code_files = {name: _file_sha256(HERE / name) for name in CODE_FILES}
        append_started = True
        _append_record(result, fingerprint, code_sha, code_files, trial_id,
                       ledger_stream)
        print(json.dumps({"R46": result, "code_sha256": code_sha,
                          "train_input_fingerprint": fingerprint,
                          "bonferroni_denominator": EXPECTED_N},
                         sort_keys=True), flush=True)
        return 0
    except BaseException as exc:
        if data_started:
            failure = {"status": "failed", "failure_type": type(exc).__name__,
                       "failure_detail": str(exc)[:500]}
            recorded = False
            if not append_started:
                append_started = True
                try:
                    _append_record(failure, fingerprint, code_sha, code_files,
                                   trial_id, ledger_stream)
                    recorded = True
                except BaseException:
                    recorded = False
            print(json.dumps({"R46": "single attempt failed; do not rerun",
                              "trial_id": trial_id,
                              "failure_type": type(exc).__name__,
                              "failure_detail": str(exc)[:500],
                              "failure_ledger_recorded": recorded,
                              "append_outcome_uncertain": append_started and not recorded},
                             sort_keys=True), file=sys.stderr, flush=True)
        raise
    finally:
        if ledger_stream is not None:
            ledger_stream.close()
        _release_locks(opened)


def _check_cutoff(barsets, timeframe):
    duration = r14.DURATION_MS if timeframe == "1h" else r14.ZONE_DURATION_MS
    cutoff_ms = 1_699_286_400_000
    for symbol, bars, _funding, _excluded in barsets:
        if any(not bar.complete or bar.timestamp + duration > cutoff_ms for bar in bars):
            raise ValueError(f"R46 incomplete or post-cutoff {timeframe} bar: {symbol}")


def make_setup(zone, confirmation_bar, next_bar, confirmation_index):
    """Preserve R14 price-confirmation rules; change only the initial barrier."""
    numeric = (zone.low, zone.high, zone.atr_at_signal,
               confirmation_bar.open, confirmation_bar.high,
               confirmation_bar.low, confirmation_bar.close,
               next_bar.open)
    if (not all(isfinite(value) for value in numeric)
            or zone.low >= zone.high or zone.atr_at_signal <= 0
            or zone.low <= 0 or zone.high <= 0
            or not confirmation_bar.complete or not next_bar.complete
            or min(confirmation_bar.open, confirmation_bar.high,
                   confirmation_bar.low, confirmation_bar.close, next_bar.open) <= 0
            or confirmation_bar.low > min(confirmation_bar.open, confirmation_bar.close)
            or confirmation_bar.high < max(confirmation_bar.open, confirmation_bar.close)
            or confirmation_bar.low > confirmation_bar.high
            or next_bar.open <= 0):
        raise ValueError("invalid R46 confirmation, entry, zone, or ATR")
    midpoint = (zone.low + zone.high) / 2
    if zone.direction == "long":
        if confirmation_bar.low <= zone.low:
            return None, "invalidated"
        if confirmation_bar.close <= midpoint:
            return None, "midpoint_failed"
        stop = confirmation_bar.low - ATR_BUFFER * zone.atr_at_signal
    elif zone.direction == "short":
        if confirmation_bar.high >= zone.high:
            return None, "invalidated"
        if confirmation_bar.close >= midpoint:
            return None, "midpoint_failed"
        stop = confirmation_bar.high + ATR_BUFFER * zone.atr_at_signal
    else:
        raise ValueError("unknown zone direction")

    entry = next_bar.open
    if (zone.direction == "long" and entry <= zone.low) or (
            zone.direction == "short" and entry >= zone.high):
        return None, "entry_gapped_past_zone"
    risk = entry - stop if zone.direction == "long" else stop - entry
    entry_at_or_beyond_stop = (entry <= stop if zone.direction == "long"
                               else entry >= stop)
    if not isfinite(entry) or not isfinite(stop) or not isfinite(risk) or stop <= 0:
        raise ValueError("non-finite R46 entry geometry")
    if risk <= 0 or entry_at_or_beyond_stop:
        return None, "entry_stop_or_nonpositive_risk"
    target = entry + REWARD_R * risk if zone.direction == "long" else entry - REWARD_R * risk
    if not isfinite(target) or target <= 0:
        raise ValueError("invalid R46 target price")
    return Setup(zone, confirmation_index + 1, entry, stop, target), "setup"


def run_trials(barsets_1h, barsets_4h):
    """Run full R14 and event-matched R46 with fixed-horizon non-overlap scoring."""
    if not _RUN_LOCK.acquire(blocking=False):
        raise RuntimeError("R46 trial execution is single-threaded")
    try:
        return _run_trials_locked(barsets_1h, barsets_4h)
    finally:
        _RUN_LOCK.release()


def _run_trials_locked(barsets_1h, barsets_4h):
    isolated_r14 = _load_isolated_r14()
    original_segment = isolated_r14._simulate_segment
    signal_records = []
    baseline_records = []
    symbol_by_bar = {id(bar): symbol for symbol, bars, _funding, _excluded
                     in barsets_1h for bar in bars}

    def symbol_for(bars):
        symbol = symbol_by_bar.get(id(bars[0]))
        if symbol is None:
            raise ValueError("R46 cannot attribute a segment to its frozen symbol")
        return symbol

    def r14_segment(bars, funding, zones_by_index):
        return _simulate_r14_capture_segment(
            bars, funding, zones_by_index, baseline_records, symbol_for(bars), isolated_r14)

    def r46_segment(bars, funding, zones_by_index):
        return _simulate_r46_segment(bars, funding, zones_by_index,
                                     signal_records, symbol_for(bars))
    try:
        isolated_r14._simulate_segment = r14_segment
        baseline = isolated_r14._trial(barsets_1h, barsets_4h)
        isolated_r14._simulate_segment = r46_segment
        candidate = isolated_r14._trial(barsets_1h, barsets_4h)
    finally:
        isolated_r14._simulate_segment = original_segment

    baseline_events = _unique_records(baseline_records)
    candidate_signals = _unique_records(signal_records)
    baseline_by_id = {record["event_id"]: record for record in baseline_events}
    candidate_by_id = {record["event_id"]: record for record in candidate_signals}
    paired_ids = baseline_by_id.keys() & candidate_by_id.keys()
    paired_baseline = [baseline_by_id[event_id] for event_id in sorted(paired_ids)]
    paired_candidate = [candidate_by_id[event_id] for event_id in sorted(paired_ids)]
    hits = sum(record["r46_target_first"] for record in candidate_signals)
    denominator = len(candidate_signals)
    nonoverlap = _nonoverlap_records(candidate_signals)
    nonoverlap_hits = sum(record["r46_target_first"] for record in nonoverlap)
    baseline_nonoverlap = _nonoverlap_records(baseline_events)
    baseline_nonoverlap_hits = sum(
        record["r14_target_first"] for record in baseline_nonoverlap)
    paired_r46_hits = sum(record["r46_target_first"] for record in paired_candidate)
    paired_r14_hits = sum(record["r14_target_first"] for record in paired_baseline)
    paired_returns = [record["r14_net_return"] for record in paired_baseline
                      if record["r14_net_return"] is not None]
    candidate.update({
        "m2_signal_count": denominator,
        "m2_target_hits": hits,
        "m2_target_first_rate": hits / denominator if denominator else None,
        "m2_wilson_lower_95": wilson_lower(hits, denominator),
        "m2_nonoverlap_signal_count": len(nonoverlap),
        "m2_nonoverlap_target_hits": nonoverlap_hits,
        "m2_nonoverlap_target_first_rate": (
            nonoverlap_hits / len(nonoverlap) if nonoverlap else None),
        "m2_nonoverlap_wilson_lower_95": wilson_lower(nonoverlap_hits, len(nonoverlap)),
        "nonoverlap_definition": "fixed 24-bar window from next-open index; earliest signal retained per symbol",
        "entry_gapped_past_zone": sum(
            record["status"] == "entry_gapped_past_zone"
            for record in candidate_signals),
        "entry_stop_or_nonpositive_risk": sum(
            record["status"] == "entry_cancelled" for record in candidate_signals),
        "pre_entry_censored_signals": sum(
            record["status"] == "pre_entry_censored" for record in candidate_signals),
        "signal_event_count": denominator,
        "signal_event_ids_unique": True,
        "r14_baseline_confirmation_events": len(baseline_events),
        "r46_confirmation_events_without_actual_r14_match": denominator - len(paired_ids),
        "r14_confirmation_events_without_r46_match": len(baseline_events) - len(paired_ids),
        "r14_m2_nonoverlap_signal_count": len(baseline_nonoverlap),
        "r14_m2_nonoverlap_target_hits": baseline_nonoverlap_hits,
        "r14_m2_nonoverlap_target_first_rate": (
            baseline_nonoverlap_hits / len(baseline_nonoverlap)
            if baseline_nonoverlap else None),
        "r14_m2_nonoverlap_wilson_lower_95": (
            wilson_lower(baseline_nonoverlap_hits, len(baseline_nonoverlap))
            if baseline_nonoverlap else None),
        "paired_r14_same_confirmation": {
            "m2_signal_count": len(paired_ids),
            "r46_target_hits": paired_r46_hits,
            "r14_target_hits": paired_r14_hits,
            "r46_target_first_rate": (
                paired_r46_hits / len(paired_ids) if paired_ids else None),
            "r14_target_first_rate": (
                paired_r14_hits / len(paired_ids) if paired_ids else None),
            "scoreable_trades": len(paired_returns),
            "non_executable_signals": sum(
                record["r14_status"] == "no_setup" for record in paired_baseline),
            "right_censored_signals": sum(
                record["r14_status"] == "right_censored" for record in paired_baseline),
            "funding_unscorable_trades": sum(
                record["r14_status"] == "funding_unscorable" for record in paired_baseline),
            **trade_metrics(paired_returns).__dict__,
        },
    })
    target_widths_bps = [record["gross_target_width_bps"] for record in candidate_signals
                         if record["gross_target_width_bps"] is not None]
    candidate.update({
        "gross_target_width_bps": {
            "count": len(target_widths_bps),
            "min": min(target_widths_bps) if target_widths_bps else None,
            "median": (sorted(target_widths_bps)[len(target_widths_bps) // 2]
                       if target_widths_bps else None),
            "mean": (sum(target_widths_bps) / len(target_widths_bps)
                     if target_widths_bps else None),
            "max": max(target_widths_bps) if target_widths_bps else None,
            "cost_ratio_12bp_mean": (
                sum(12 / width for width in target_widths_bps) / len(target_widths_bps)
                if target_widths_bps else None),
            "count_at_or_below_24bp": sum(width <= 24 for width in target_widths_bps),
        },
        "detail": "R46 stop geometry and exact-ID R14 lifecycle replay; TRAIN only; not a G decision",
    })
    return {"baseline": baseline, "candidate": candidate}


def _load_isolated_r14():
    """Load R14 into a private module namespace so its simulator is never patched globally."""
    isolated_name = "search_crypto_r14_r46_isolated"
    source_path = HERE / "search_crypto_r14.py"
    loader = _HashPinnedSourceLoader(isolated_name, source_path)
    spec = importlib.util.spec_from_file_location(isolated_name, source_path, loader=loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def _simulate_r14_capture_segment(bars, funding, zones_by_index, records,
                                  symbol, module):
    """Run the frozen R14 lifecycle and retain exact confirmation identities."""
    trades = []
    audit = {key: 0 for key in (
        "zones", "first_touches", "midpoint_failures", "invalidated_zones",
        "expired_zones", "invalid_setups", "right_censored_setups",
        "right_censored_trades", "superseding_zones_dropped",
        "funding_unscorable_trades",
    )}
    audit["zones"] = len(zones_by_index)
    active = None
    i = 0
    while i < len(bars):
        zone = zones_by_index.get(i)
        if active is None:
            if zone is not None:
                active = zone
            i += 1
            continue
        if zone is not None and zone.signal_index != active.signal_index:
            audit["superseding_zones_dropped"] += 1
        age = i - active.signal_index
        if age > module.DEADLINE:
            audit["expired_zones"] += 1
            active = None
            continue
        if age == 0:
            i += 1
            continue
        bar = bars[i]
        invalid = (bar.low <= active.low if active.direction == "long"
                   else bar.high >= active.high)
        overlaps = bar.low <= active.high and bar.high >= active.low
        if invalid:
            audit["invalidated_zones"] += 1
            active = None
            i += 1
            continue
        if not overlaps:
            i += 1
            continue
        audit["first_touches"] += 1
        if i + 1 >= len(bars) or not bars[i + 1].complete:
            audit["right_censored_setups"] += 1
            midpoint = (active.low + active.high) / 2
            confirmed = (bar.close > midpoint if active.direction == "long"
                         else bar.close < midpoint)
            if confirmed:
                records.append(_r14_event_record(
                    bars, active, i, None, None, "pre_entry_censored", symbol))
            break
        midpoint = (active.low + active.high) / 2
        confirmed = (bar.close > midpoint if active.direction == "long"
                     else bar.close < midpoint)
        if not confirmed:
            audit["midpoint_failures"] += 1
            active = None
            i += 1
            continue
        setup, reason = module._make_setup(active, bar, bars[i + 1], i)
        if setup is None:
            audit["midpoint_failures"] += reason == "midpoint_failed"
            audit["invalid_setups"] += reason != "midpoint_failed"
            if reason != "midpoint_failed":
                records.append(_r14_event_record(
                    bars, active, i, None, None, "no_setup", symbol))
            active = None
            i += 1
            continue
        trade = module.simulate_trade(
            bars, setup, funding=funding,
            max_holding_bars=module.MAX_HOLDING_BARS,
            bar_duration_ms=module.DURATION_MS,
            funding_order_policy=module.FUNDING_ORDER_POLICY,
        )
        if trade is None:
            audit["right_censored_setups"] += 1
            audit["right_censored_trades"] += 1
            records.append(_r14_event_record(
                bars, active, i, setup, None, "right_censored", symbol))
            break
        if trade.net_return is None:
            audit["funding_unscorable_trades"] += 1
        records.append(_r14_event_record(
            bars, active, i, setup, trade, "completed", symbol))
        trades.append(trade)
        active = None
        i = max(i + 1, trade.exit_index)
    return trades, audit


def _simulate_r46_segment(bars, funding, zones_by_index, signal_records, symbol):
    """R14 lifecycle copy with event identity and matched R14/R46 outcomes."""
    trades = []
    audit = {key: 0 for key in (
        "zones", "first_touches", "midpoint_failures", "invalidated_zones",
        "expired_zones", "invalid_setups", "right_censored_setups",
        "right_censored_trades", "superseding_zones_dropped",
        "funding_unscorable_trades",
    )}
    audit["zones"] = len(zones_by_index)
    active = None
    i = 0
    while i < len(bars):
        zone = zones_by_index.get(i)
        if active is None:
            if zone is not None:
                active = zone
            i += 1
            continue
        if zone is not None and zone.signal_index != active.signal_index:
            audit["superseding_zones_dropped"] += 1
        age = i - active.signal_index
        if age > r14.DEADLINE:
            audit["expired_zones"] += 1
            active = None
            continue
        if age == 0:
            i += 1
            continue
        bar = bars[i]
        invalid = (bar.low <= active.low if active.direction == "long"
                   else bar.high >= active.high)
        overlaps = bar.low <= active.high and bar.high >= active.low
        if invalid:
            audit["invalidated_zones"] += 1
            active = None
            i += 1
            continue
        if not overlaps:
            i += 1
            continue
        audit["first_touches"] += 1
        if i + 1 >= len(bars) or not bars[i + 1].complete:
            audit["right_censored_setups"] += 1
            midpoint = (active.low + active.high) / 2
            confirmed = (bar.close > midpoint if active.direction == "long"
                         else bar.close < midpoint)
            if confirmed:
                signal_records.append(_signal_record(
                    bars, active, i, None, None, None,
                    "pre_entry_censored", symbol))
            break
        midpoint = (active.low + active.high) / 2
        confirmed = (bar.close > midpoint if active.direction == "long"
                     else bar.close < midpoint)
        if not confirmed:
            audit["midpoint_failures"] += 1
            active = None
            i += 1
            continue
        r46_setup, reason = make_setup(active, bar, bars[i + 1], i)
        if r46_setup is None:
            if reason == "entry_stop_or_nonpositive_risk":
                signal_records.append(_signal_record(
                    bars, active, i, i + 1, None, None,
                    "entry_cancelled", symbol))
            elif reason == "entry_gapped_past_zone":
                signal_records.append(_signal_record(
                    bars, active, i, i + 1, None, None,
                    "entry_gapped_past_zone", symbol))
            else:
                audit["invalid_setups"] += 1
            active = None
            i += 1
            continue

        trade = r14.simulate_trade(
            bars, r46_setup, funding=funding,
            max_holding_bars=r14.MAX_HOLDING_BARS,
            bar_duration_ms=r14.DURATION_MS,
            funding_order_policy=r14.FUNDING_ORDER_POLICY,
        )
        if trade is None:
            audit["right_censored_setups"] += 1
            audit["right_censored_trades"] += 1
            signal_records.append(_signal_record(
                bars, active, i, i + 1, r46_setup, None,
                "trade_right_censored", symbol))
            break
        if trade.net_return is None:
            audit["funding_unscorable_trades"] += 1
        signal_records.append(_signal_record(
            bars, active, i, i + 1, r46_setup, trade,
            "completed", symbol))
        trades.append(trade)
        active = None
        i = max(i + 1, trade.exit_index)
    return trades, audit


def _signal_record(bars, zone, confirmation_index, entry_index, r46_setup,
                   r46_trade, status, symbol):
    r46_hit = r46_trade is not None and r46_trade.exit_reason == "target"
    width = (abs(r46_setup.target - r46_setup.entry_price)
             / r46_setup.entry_price * 10_000 if r46_setup is not None else None)
    start_time = bars[confirmation_index].timestamp + r14.DURATION_MS
    end_time = start_time + r14.MAX_HOLDING_BARS * r14.DURATION_MS
    return {
        "event_id": _event_id(symbol, bars, zone, confirmation_index),
        "symbol": symbol,
        "event_start_time": start_time,
        "event_end_time": end_time,
        "status": status,
        "r46_target_first": r46_hit,
        "gross_target_width_bps": width,
    }


def _r14_event_record(bars, zone, confirmation_index, setup, trade, status, symbol):
    start_time = bars[confirmation_index].timestamp + r14.DURATION_MS
    target_width = (abs(setup.target - setup.entry_price) / setup.entry_price * 10_000
                    if setup is not None else None)
    return {
        "event_id": _event_id(symbol, bars, zone, confirmation_index),
        "symbol": symbol,
        "event_start_time": start_time,
        "event_end_time": start_time + r14.MAX_HOLDING_BARS * r14.DURATION_MS,
        "status": status,
        "r14_target_first": trade is not None and trade.exit_reason == "target",
        "r14_status": ("funding_unscorable" if trade is not None and trade.net_return is None
                       else "scoreable" if trade is not None else status),
        "r14_net_return": trade.net_return if trade is not None else None,
        "gross_target_width_bps": target_width,
    }


def _event_id(symbol, bars, zone, confirmation_index):
    return (symbol, bars[0].timestamp, zone.signal_index, zone.origin_index,
            zone.direction, bars[confirmation_index].timestamp)


def _unique_records(records):
    seen = set()
    for record in records:
        event_id = record["event_id"]
        if event_id in seen:
            raise ValueError("duplicate R46 confirmation event identity")
        seen.add(event_id)
    return records


def _nonoverlap_records(records):
    selected = []
    last_end_by_symbol = {}
    for record in sorted(records, key=lambda item: (
            item["symbol"], item["event_start_time"], item["event_id"])):
        prior_end = last_end_by_symbol.get(record["symbol"], -1)
        if record["event_start_time"] >= prior_end:
            selected.append(record)
            last_end_by_symbol[record["symbol"]] = record["event_end_time"]
    return selected
