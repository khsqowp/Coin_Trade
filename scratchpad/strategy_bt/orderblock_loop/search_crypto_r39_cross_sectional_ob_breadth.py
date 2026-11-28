"""One preregistered, adaptive TRAIN diagnostic for cross-sectional OB breadth."""
from __future__ import annotations

from research_paths import require_within_trading_data

import csv
import fcntl
import hashlib
import io
import json
import os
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
from metrics import curve_metrics, trade_metrics
from resource_guard import heavy_task

HERE = Path(__file__).resolve().parent
ROUND = "R39-coin"
PREREG_PATH = HERE / "PREREG_R39_CROSS_SECTIONAL_OB_BREADTH.md"
MASTER_PATH = HERE / "PREREG.md"
EXPECTED_ROWS = 4_215
EXPECTED_N = 4_216
EXPECTED_SPLIT_SHA = "3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45"
CUTOFF_MS = 1_699_286_400_000
MIN_FREE_BYTES = 40 * 1024**3
MIN_ELIGIBLE_PEERS = 20
WINDOW_CLOSES = 4
_PREREG_SHA = hashlib.sha256(PREREG_PATH.read_bytes()).hexdigest()
_MASTER_SHA = hashlib.sha256(MASTER_PATH.read_bytes()).hexdigest()
CONFIG = {
    "experiment": "R39-CRYPTO-OB-CROSS-SECTIONAL-BREADTH",
    "base": "R14-4h-bos_origin-1h-first-retest-midpoint-next-open",
    "window": "four contiguous completed UTC 1h closes ending at target entry timestamp",
    "peer_signal": "valid R14 first-retest midpoint confirmation; peer next-open equals t",
    "peer_count": "unique same-direction peers; max one vote per peer",
    "target_excluded": True,
    "eligibility": "all four completed hourly closes available; minimum 20",
    "threshold_integer": "3*same_direction_peer_count >= eligible_peer_count",
    "cutoff": "2023-11-06T16:00:00Z",
    "split_manifest_sha256": EXPECTED_SPLIT_SHA,
    "entry_exit": "fixed R14; 0.50R;24x1h;12bp;adverse_only",
    "bonferroni_n": EXPECTED_N,
}
CODE_FILES = (
    "crypto.py", "search_crypto.py", "search_crypto_r14.py",
    "search_crypto_r19_match_attrition_audit.py",
    "search_crypto_r27_bos_fvg_confluence.py",
    "search_crypto_r29_bos_taker_flow.py", "data_access.py", "metrics.py",
    "resource_guard.py", "PREREG.md", PREREG_PATH.name,
    "search_crypto_r39_cross_sectional_ob_breadth.py",
    "tests/test_search_crypto_r39_cross_sectional_ob_breadth.py",
    "universe/CRYPTO_35.csv",
)
HOUR_MS = r14.DURATION_MS
_IMPORT_CODE_SHA = None
WILSON_Z_95 = 1.959963984540054


class AppendUncertainError(RuntimeError):
    """Append may be partial or durable; reconcile before any retry."""


def _breadth_at(target_symbol, direction, t, close_times_by_symbol,
                confirmations_by_symbol_time, minimum=MIN_ELIGIBLE_PEERS):
    """Return eligibility and unique same-direction peer counts at time t."""
    window = {t - offset * HOUR_MS for offset in range(WINDOW_CLOSES)}
    eligible = 0
    aligned = 0
    for peer, closes in close_times_by_symbol.items():
        if peer == target_symbol or not window.issubset(closes):
            continue
        eligible += 1
        if any((peer, close_time, direction) in confirmations_by_symbol_time
               for close_time in window):
            aligned += 1
    if eligible < minimum:
        return {"status": "unscorable", "eligible": eligible, "aligned": aligned,
                "passed": False}
    return {"status": "scorable", "eligible": eligible, "aligned": aligned,
            "passed": 3 * aligned >= eligible}


def _wilson_interval(successes, trials):
    """Unadjusted descriptive binomial interval; it ignores time clustering."""
    if trials <= 0:
        return None, None
    p = successes / trials
    z2 = WILSON_Z_95 ** 2
    denom = 1 + z2 / trials
    center = (p + z2 / (2 * trials)) / denom
    half = (WILSON_Z_95 * ((p * (1 - p) / trials + z2 / (4 * trials**2)) ** 0.5)
            / denom)
    return max(0.0, center - half), min(1.0, center + half)


def _cluster_stats(keys):
    by_time, by_day, by_symbol = {}, {}, set()
    for symbol, timestamp, _direction in keys:
        by_time[timestamp] = by_time.get(timestamp, 0) + 1
        day = timestamp // 86_400_000
        by_day[day] = by_day.get(day, 0) + 1
        by_symbol.add(symbol)
    return {"signals": len(keys), "unique_utc_timestamps": len(by_time),
            "unique_utc_days": len(by_day), "unique_symbols": len(by_symbol),
            "max_signals_same_timestamp": max(by_time.values(), default=0),
            "max_signals_same_utc_day": max(by_day.values(), default=0)}


def _assert_cutoff_bars(barsets, timeframe):
    duration = r14.ZONE_DURATION_MS if timeframe == "4h" else HOUR_MS
    for symbol, bars, _funding, _excluded in barsets:
        if any(not bar.complete or bar.timestamp + duration > CUTOFF_MS
               for bar in bars):
            raise ValueError(f"{timeframe} input has incomplete/post-cutoff bar: {symbol}")


def _metadata_usable_symbols(data_root):
    """Project only timestamp/completeness fields before any OHLCV load."""
    import pyarrow.parquet as pq
    expected = r14._expected_symbols()
    base = Path(data_root) / "cache/orderblock/bars"
    eligible = []
    for timeframe, duration in (("1h", HOUR_MS), ("4h", r14.ZONE_DURATION_MS)):
        present = set()
        for symbol in expected:
            path = base / timeframe / f"{symbol}.parquet"
            if not path.is_file():
                continue
            table = pq.read_table(
                path, columns=["open_time", "complete"],
                filters=[("open_time", "<=", CUTOFF_MS - duration)],
            )
            times = table.column("open_time").to_pylist()
            complete = table.column("complete").to_pylist()
            if any(isinstance(ts, int) and not isinstance(ts, bool)
                   and ts + duration <= CUTOFF_MS and flag is True
                   for ts, flag in zip(times, complete)):
                present.add(symbol)
        eligible.append(present)
    return eligible[0] & eligible[1]


def _collect_r14_trades(barsets_1h, barsets_4h):
    """Replay unchanged R14 simulator while recording causal confirmation events."""
    bars_4h_by_symbol = {symbol: bars for symbol, bars, _funding, _excluded in barsets_4h}
    if set(bars_4h_by_symbol) != {symbol for symbol, *_ in barsets_1h}:
        raise ValueError("1h/4h symbol sets differ")
    close_times_by_symbol = {}
    event_ids = set()
    trade_rows = []
    audit_totals = {}
    for symbol, bars, funding, excluded in barsets_1h:
        segments, gaps = r14._segments(bars, HOUR_MS)
        close_times = set()
        for segment in segments:
            close_times.update(bar.timestamp + HOUR_MS for bar in segment)
        close_times_by_symbol[symbol] = close_times
        segments_4h, _gaps4 = r14._segments(bars_4h_by_symbol[symbol], r14.ZONE_DURATION_MS)
        zones_by_segment, unaligned = r14._zones_on_confirmation_segments(segments, segments_4h)
        audit_totals["hourly_gap_bars"] = audit_totals.get("hourly_gap_bars", 0) + gaps
        audit_totals["unaligned_4h_zones"] = audit_totals.get("unaligned_4h_zones", 0) + unaligned
        for segment, zones_by_index in zip(segments, zones_by_segment):
            segment_funding = common._funding_by_timestamp(segment, funding, HOUR_MS)
            confirmation_by_key = {}
            original_make_setup = r14._make_setup

            def recording_make_setup(zone, confirmation_bar, next_bar, confirmation_index):
                setup, reason = original_make_setup(
                    zone, confirmation_bar, next_bar, confirmation_index)
                if setup is not None:
                    t = next_bar.timestamp
                    key = (symbol, t, zone.direction)
                    confirmation_by_key[key] = True
                return setup, reason

            r14._make_setup = recording_make_setup
            try:
                trades, audit = r14._simulate_segment(segment, segment_funding, zones_by_index)
            finally:
                r14._make_setup = original_make_setup
            for key in confirmation_by_key:
                if key in event_ids:
                    raise ValueError("duplicate R14 confirmation key")
                event_ids.add(key)
            for key, value in audit.items():
                audit_totals[key] = audit_totals.get(key, 0) + value
            for trade in trades:
                entry_bar = segment[trade.setup.entry_index]
                t = entry_bar.timestamp
                key = (symbol, t, trade.setup.zone.direction)
                if key not in confirmation_by_key:
                    raise ValueError("R14 trade has no recorded confirmation")
                trade_rows.append({"symbol": symbol, "t": t,
                                   "direction": trade.setup.zone.direction,
                                   "trade": trade, "bars": segment,
                                   "funding": segment_funding, "key": key})
    return close_times_by_symbol, event_ids, trade_rows, audit_totals


def _summarize(rows, fixed_symbols, first_day, last_day):
    returns, events, daily_by_symbol = [], [], {symbol: {} for symbol in fixed_symbols}
    unscorable = 0
    for row in rows:
        trade = row["trade"]
        entry = row["t"]
        exit_end = row["bars"][trade.exit_index].timestamp + HOUR_MS
        events.append((row["symbol"], entry, exit_end,
                       trade.exit_reason == "target"))
        if trade.net_return is None:
            unscorable += 1
            continue
        daily = r14.trade_daily_pnl(row["bars"], trade, funding=row["funding"],
                                    bar_duration_ms=HOUR_MS)
        if daily is None:
            unscorable += 1
            continue
        returns.append(trade.net_return)
        series = daily_by_symbol[row["symbol"]]
        for day, value in daily.items():
            series[day] = series.get(day, 0.0) + value
    daily = ([sum(daily_by_symbol[symbol].get(day, 0.0) for symbol in fixed_symbols)
              / len(fixed_symbols) for day in range(first_day, last_day + 1)]
             if fixed_symbols and first_day is not None else [])
    tm, cm = trade_metrics(returns), curve_metrics(daily, 365)
    hits = sum(item[3] for item in events)
    wilson_low, wilson_high = _wilson_interval(hits, len(events))
    nonoverlap, last_exit = [], {}
    for symbol, entry, exit_end, hit in sorted(events):
        if entry < last_exit.get(symbol, -1):
            continue
        nonoverlap.append(hit)
        last_exit[symbol] = exit_end
    return {
        "total_trades": len(events), "scoreable_trades": len(returns),
        "funding_unscorable_trades": unscorable,
        "m2_signal_count": len(events), "m2_target_hits": hits,
        "m2_target_first_rate": hits / len(events) if events else None,
        "m2_wilson95_unadjusted_descriptive": [wilson_low, wilson_high],
        "m2_nonoverlap_signal_count": len(nonoverlap),
        "m2_nonoverlap_target_hits": sum(nonoverlap),
        "m2_nonoverlap_target_first_rate": sum(nonoverlap) / len(nonoverlap) if nonoverlap else None,
        "win_rate": tm.win_rate, "profit_factor": tm.profit_factor,
        "expectancy_bps": tm.expectancy_bps,
        "cumulative_return": cm.cumulative_return,
        "max_drawdown": cm.max_drawdown,
        "annualized_sharpe": cm.annualized_sharpe,
        "solvent": cm.solvent,
        "daily_curve_model": "fixed-symbol equal-weight daily diagnostic; not executable portfolio",
    }


def _trial(barsets_1h, barsets_4h):
    bars4_symbols = {symbol for symbol, bars, *_ in barsets_4h if bars}
    fixed_symbols = sorted(symbol for symbol, bars, *_ in barsets_1h
                           if bars and symbol in bars4_symbols)
    barsets_1h = [row for row in barsets_1h if row[0] in fixed_symbols]
    barsets_4h = [row for row in barsets_4h if row[0] in fixed_symbols]
    close_times, confirmations, rows, audit = _collect_r14_trades(barsets_1h, barsets_4h)
    first_day = min((min(times) - HOUR_MS) // 86_400_000
                    for times in close_times.values() if times)
    last_day = max((max(times) - HOUR_MS) // 86_400_000
                   for times in close_times.values() if times)
    trade_groups = {"accepted": [], "rejected": [], "peer_unscorable": []}
    signal_groups = {"accepted": set(), "rejected": set(), "peer_unscorable": set()}
    breadth_by_key, event_breadth = {}, []
    for key in confirmations:
        symbol, t, direction = key
        breadth = _breadth_at(symbol, direction, t, close_times, confirmations)
        breadth_by_key[key] = breadth
        name = ("peer_unscorable" if breadth["status"] == "unscorable"
                else "accepted" if breadth["passed"] else "rejected")
        signal_groups[name].add(key)
        event_breadth.append((key, breadth))
    for row in rows:
        breadth = breadth_by_key[row["key"]]
        name = ("peer_unscorable" if breadth["status"] == "unscorable"
                else "accepted" if breadth["passed"] else "rejected")
        trade_groups[name].append(row)
    baseline = _summarize(rows, fixed_symbols, first_day, last_day)
    accepted = _summarize(trade_groups["accepted"], fixed_symbols, first_day, last_day)
    rejected = _summarize(trade_groups["rejected"], fixed_symbols, first_day, last_day)
    unscorable_summary = _summarize(trade_groups["peer_unscorable"], fixed_symbols,
                                    first_day, last_day)
    accepted_timestamps = [key[1] for key in signal_groups["accepted"]]
    result = {
        "status": "completed" if len(fixed_symbols) >= 30 and rows else "unscorable",
        "symbols": len(fixed_symbols), "valid_r14_setup_signals": len(confirmations),
        "completed_r14_trades": len(rows),
        "accepted_setup_signal_count": len(signal_groups["accepted"]),
        "rejected_setup_signal_count": len(signal_groups["rejected"]),
        "peer_unscorable_setup_signal_count": len(signal_groups["peer_unscorable"]),
        "accepted_trade_count": len(trade_groups["accepted"]),
        "rejected_trade_count": len(trade_groups["rejected"]),
        "peer_unscorable_trade_count": len(trade_groups["peer_unscorable"]),
        "r14_confirmations": len(confirmations),
        "accepted_count": len(trade_groups["accepted"]),
        "rejected_count": len(trade_groups["rejected"]),
        "peer_unscorable_count": len(trade_groups["peer_unscorable"]),
        "signal_clusters": {name: _cluster_stats(group)
                            for name, group in signal_groups.items()},
        "breadth_counts": {
            name: {"eligible_min": min((breadth_by_key[key]["eligible"] for key in group), default=0),
                   "eligible_max": max((breadth_by_key[key]["eligible"] for key in group), default=0),
                   "aligned_min": min((breadth_by_key[key]["aligned"] for key in group), default=0),
                   "aligned_max": max((breadth_by_key[key]["aligned"] for key in group), default=0)}
            for name, group in signal_groups.items()},
        "signal_id_sha256": {
            name: hashlib.sha256("\n".join(sorted(
                hashlib.sha256(f"{symbol}|{t}|{direction}".encode()).hexdigest()
                for symbol, t, direction in group)).encode()).hexdigest()
            for name, group in (("baseline", confirmations), *signal_groups.items())
        },
        "completed_trade_id_sha256": {
            name: hashlib.sha256("\n".join(sorted(
                hashlib.sha256(f"{row['symbol']}|{row['t']}|{row['direction']}".encode()).hexdigest()
                for row in group)).encode()).hexdigest()
            for name, group in (("baseline", rows), ("accepted", trade_groups["accepted"]),
                                ("rejected", trade_groups["rejected"]),
                                ("peer_unscorable", trade_groups["peer_unscorable"]))
        },
        "accepted_peer_counts_min": min((breadth["aligned"] for _, breadth in event_breadth
                                          if breadth["passed"]), default=0),
        "eligible_peer_counts_min": min((breadth["eligible"] for _, breadth in event_breadth
                                          if breadth["status"] == "scorable"), default=0),
        "baseline_r14": baseline, "breadth_accepted": accepted,
        "breadth_rejected": rejected, "peer_unscorable": unscorable_summary,
        "audit": audit,
        "detail": "adaptive R14-dependent TRAIN breadth diagnostic; descriptive only, not G",
    }
    _validate_result_contract(result)
    return result


def _validate_result_contract(result):
    signals = result["valid_r14_setup_signals"]
    if signals != result["r14_confirmations"]:
        raise ValueError("R39 confirmation total does not reconcile")
    if signals != (result["accepted_setup_signal_count"]
                   + result["rejected_setup_signal_count"]
                   + result["peer_unscorable_setup_signal_count"]):
        raise ValueError("R39 setup signal groups do not reconcile")
    total = result["completed_r14_trades"]
    accepted = result["accepted_trade_count"]
    rejected = result["rejected_trade_count"]
    unscorable = result["peer_unscorable_trade_count"]
    if total != accepted + rejected + unscorable:
        raise ValueError("R39 groups do not reconcile to R14 trades")
    if result["baseline_r14"]["total_trades"] != total:
        raise ValueError("R39 baseline trades do not reconcile to completed trades")
    if result["r14_confirmations"] < total:
        raise ValueError("R39 confirmation count below completed R14 trade count")
    for name, expected_trades in (("baseline_r14", total),
                                  ("breadth_accepted", accepted),
                                  ("breadth_rejected", rejected),
                                  ("peer_unscorable", unscorable)):
        metrics = result[name]
        if metrics["total_trades"] != expected_trades:
            raise ValueError(f"R39 {name} summary does not match group count")
        if metrics["total_trades"] != metrics["scoreable_trades"] + metrics["funding_unscorable_trades"]:
            raise ValueError(f"R39 {name} trade counts do not reconcile")
        if metrics["m2_signal_count"] != expected_trades:
            raise ValueError(f"R39 {name} M2 denominator does not match group count")
        if metrics["m2_target_hits"] > metrics["m2_signal_count"]:
            raise ValueError(f"R39 {name} M2 counts do not reconcile")
    grouped_hits = sum(result[name]["m2_target_hits"]
                       for name in ("breadth_accepted", "breadth_rejected", "peer_unscorable"))
    if grouped_hits != result["baseline_r14"]["m2_target_hits"]:
        raise ValueError("R39 group M2 hits do not reconstruct baseline")


def _configured_data_root():
    expected = "/Users/user/CODE/Coin_Trade/trading_data"
    if os.environ.get("TRADING_DATA_DIR") != expected:
        raise RuntimeError("TRADING_DATA_DIR must be the repository trading_data path")
    return Path(expected)


def _ledger_state():
    old_limit = csv.field_size_limit()
    csv.field_size_limit(sys.maxsize)
    try:
        with common.CSV_PATH.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != common.FIELDS:
                raise ValueError("TRAIN_TRIALS.csv schema mismatch")
            count = 0
            for row in reader:
                if row.get("round") == ROUND:
                    raise RuntimeError("R39 already exists; single attempt cannot repeat")
                count += 1
            return count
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


def _append(result, denominator, grid_hash, code_hash, code_files, fingerprint):
    try:
        r19._assert_no_ledger_writer()
    except Exception as exc:
        raise AppendUncertainError("writer conflict; reconcile; do not retry") from exc
    row = {
        "trial_id": f"R39-crypto-{uuid.uuid4().hex}", "round": ROUND,
        "market_group": "crypto", "utc_timestamp": datetime.now(timezone.utc).isoformat(),
        "definition": json.dumps(CONFIG, sort_keys=True, separators=(",", ":")),
        "parameter_grid_hash": grid_hash, "code_sha256": code_hash,
        "train_period": "4h/1h bar close <=2023-11-06T16:00:00Z",
        "metric": json.dumps({"result": result, "train_input_fingerprint": fingerprint,
                              "bonferroni_denominator": denominator,
                              "prereg_sha256": _PREREG_SHA,
                              "master_prereg_sha256": _MASTER_SHA,
                              "code_file_sha256": code_files},
                             sort_keys=True, separators=(",", ":")),
        "rank": "", "notes": "single adaptive R39 TRAIN diagnostic; not independent/G approval",
    }
    buffer = io.StringIO(newline="")
    csv.DictWriter(buffer, fieldnames=common.FIELDS).writerow(row)
    try:
        _durable_append(common.CSV_PATH, buffer.getvalue().encode(),
                        expected_rows=denominator - 1, expected_round=ROUND)
    except AppendUncertainError:
        raise
    except Exception as exc:
        raise AppendUncertainError("ledger append unavailable; do not retry") from exc


def _durable_append(path, payload, *, expected_rows=None, expected_round=None):
    attempted = False
    try:
        from ledger_writer_lock import locked_append
        with locked_append(path, nonblocking=True) as stream:
            if expected_rows is not None:
                stream.seek(0)
                reader = csv.DictReader(stream)
                if tuple(reader.fieldnames or ()) != common.FIELDS:
                    raise AppendUncertainError("ledger schema changed; reconcile; do not retry")
                count = 0
                for row in reader:
                    if expected_round is not None and row.get("round") == expected_round:
                        raise AppendUncertainError("round already exists; reconcile; do not retry")
                    count += 1
                if count != expected_rows:
                    raise AppendUncertainError("ledger row count changed; reconcile; do not retry")
            stream.seek(0, os.SEEK_END)
            attempted = True
            if os.write(stream.fileno(), payload) != len(payload):
                raise AppendUncertainError("short append; reconcile ledger; do not retry")
            os.fsync(stream.fileno())
    except AppendUncertainError:
        raise
    except BlockingIOError as exc:
        raise AppendUncertainError("ledger is locked by another writer; reconcile") from exc
    except OSError as exc:
        if attempted:
            raise AppendUncertainError("append uncertain; reconcile ledger; do not retry") from exc
        raise
    except Exception as exc:
        if attempted:
            raise AppendUncertainError("append uncertain; reconcile ledger; do not retry") from exc
        raise


def _preflight(data_root):
    r19._assert_no_ledger_writer()
    rows = _ledger_state()
    if rows != EXPECTED_ROWS or rows + 1 != EXPECTED_N:
        raise RuntimeError(f"R39 ledger denominator mismatch: rows={rows}")
    if (hashlib.sha256(PREREG_PATH.read_bytes()).hexdigest() != _PREREG_SHA
            or hashlib.sha256(MASTER_PATH.read_bytes()).hexdigest() != _MASTER_SHA):
        raise RuntimeError("R39 prereg changed after import")
    if _code_hash() != _IMPORT_CODE_SHA:
        raise RuntimeError("R39 source changed after import")
    if shutil.disk_usage(data_root).free < MIN_FREE_BYTES:
        raise RuntimeError("R39 requires at least 40 GiB free before TRAIN access")
    import data_access
    split_sha, split_mtime = r29._split_cache_state(data_root, data_access)
    if split_sha != EXPECTED_SPLIT_SHA:
        raise RuntimeError("fixed TRAIN split manifest differs from preregistration")
    metadata_usable = _metadata_usable_symbols(data_root)
    if len(metadata_usable) < 30:
        raise RuntimeError("fewer than 30 cutoff-safe symbols before price access")
    return rows, split_sha, split_mtime, metadata_usable


def run():
    data_root = _configured_data_root()
    lock_dir = require_within_trading_data(data_root / "cache/orderblock/runs")
    if not lock_dir.is_dir():
        raise FileNotFoundError("research lock directory is absent")
    lock_paths = (lock_dir / ".cointrade_train_trials.lock",
                  lock_dir / ".ob_attrition_train_trials.lock")
    opened = []
    try:
        for path in lock_paths:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            opened.append((path, fd))
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows, split_sha, split_mtime, metadata_usable = _preflight(data_root)
        denominator = rows + 1
        code_files = _code_manifest()
        code_hash = _code_hash()
        grid_hash = hashlib.sha256(json.dumps([CONFIG], sort_keys=True,
                                              separators=(",", ":")).encode()).hexdigest()
        import data_access
        fingerprint, wrote = "UNAVAILABLE_BEFORE_TRAIN_INPUT", False
        try:
            with heavy_task("R39"):
                bars1 = r14._load_barsets(data_access.iter_train_bars, "1h")
                bars4 = r14._load_barsets(data_access.iter_train_bars, "4h")
                _assert_cutoff_bars(bars1, "1h")
                _assert_cutoff_bars(bars4, "4h")
                usable = r27._usable_symbols(bars1, bars4)
                if len(usable) < 30:
                    raise ValueError("loaded cutoff-safe usable symbols below 30")
                fingerprint = common._train_input_fingerprint(
                    "R39-crypto-ob-cross-sectional-breadth",
                    [(f"{s}:1h", b, f, x) for s, b, f, x in bars1]
                    + [(f"{s}:4h", b, {}, x) for s, b, _f, x in bars4],
                )
                result = _trial(bars1, bars4)
                result.update({"split_manifest_sha256": split_sha,
                               "cutoff_safe_symbols": len(usable),
                               "metadata_eligible_symbols": len(metadata_usable),
                               "bonferroni_denominator": denominator})
                if (r29._split_cache_state(data_root, data_access)
                        != (split_sha, split_mtime)):
                    raise RuntimeError("TRAIN split manifest changed during R39")
                if (_code_manifest() != code_files or _code_hash() != code_hash
                        or hashlib.sha256(PREREG_PATH.read_bytes()).hexdigest() != _PREREG_SHA
                        or hashlib.sha256(MASTER_PATH.read_bytes()).hexdigest() != _MASTER_SHA):
                    raise RuntimeError("R39 code or prereg changed during run")
                _append(result, denominator, grid_hash, code_hash, code_files, fingerprint)
                wrote = True
        except Exception as exc:
            if not wrote and not isinstance(exc, AppendUncertainError):
                failure = {"status": "failed", "failure_stage": "r39_train",
                           "failure_type": type(exc).__name__,
                           "detail": "single preregistered attempt failed; not G evidence"}
                _append(failure, denominator, grid_hash, code_hash, code_files, fingerprint)
            raise
        print(json.dumps({"R39": result, "code_sha": code_hash,
                          "train_fingerprint": fingerprint,
                          "bonferroni_denominator": denominator}, sort_keys=True), flush=True)
        return 0
    finally:
        for path, fd in reversed(opened):
            os.close(fd)
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    _IMPORT_CODE_SHA = _code_hash()
    raise SystemExit(run())
