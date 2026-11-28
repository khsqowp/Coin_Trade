"""Single preregistered R14-matched OB penetration-depth diagnostic."""
from __future__ import annotations

from research_paths import require_within_trading_data

import csv
import fcntl
import hashlib
import io
import math
import json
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
import search_crypto_r39_cross_sectional_ob_breadth as r39
from metrics import curve_metrics, trade_metrics
from resource_guard import heavy_task

HERE = Path(__file__).resolve().parent
ROUND = "R40-coin"
PREREG_PATH = HERE / "PREREG_R40_OB_SHALLOW_FIRST_RETEST.md"
MASTER_PATH = HERE / "PREREG.md"
EXPECTED_ROWS = 4_216
EXPECTED_N = 4_217
EXPECTED_SPLIT_SHA = "3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45"
MIN_FREE_BYTES = 40 * 1024**3
DEPTH_MAX = 0.25
_PREREG_SHA = hashlib.sha256(PREREG_PATH.read_bytes()).hexdigest()
_MASTER_SHA = hashlib.sha256(MASTER_PATH.read_bytes()).hexdigest()
CONFIG = {
    "experiment": "R40-CRYPTO-OB-SHALLOW-FIRST-RETEST-MATCHED-DIAGNOSTIC",
    "base": "R14-4h-bos_origin-1h-first-retest-midpoint-next-open",
    "depth_bar": "first completed 1h overlap/confirmation candle only",
    "long_depth": "(zone_high-touch_low)/(zone_high-zone_low)",
    "short_depth": "(touch_high-zone_low)/(zone_high-zone_low)",
    "inclusive_depth_range": [0.0, DEPTH_MAX],
    "matched_base_trade_set_only": True,
    "replacement_entries_after_rejection": False,
    "cutoff": "2023-11-06T16:00:00Z",
    "split_manifest_sha256": EXPECTED_SPLIT_SHA,
    "entry_exit": "fixed R14; 0.50R;24x1h;12bp;adverse_only",
    "bonferroni_n": EXPECTED_N,
}
CODE_FILES = (
    "crypto.py", "search_crypto.py", "search_crypto_r14.py",
    "search_crypto_r19_match_attrition_audit.py",
    "search_crypto_r27_bos_fvg_confluence.py", "search_crypto_r29_bos_taker_flow.py",
    "data_access.py", "metrics.py",
    "search_crypto_r39_cross_sectional_ob_breadth.py",
    "resource_guard.py", "PREREG.md", PREREG_PATH.name,
    "search_crypto_r40_ob_shallow_first_retest.py",
    "tests/test_search_crypto_r40_ob_shallow_first_retest.py",
    "universe/CRYPTO_35.csv",
)


class AppendUncertainError(RuntimeError):
    """An append may have partially reached disk; reconcile before retry."""


def _depth(zone, confirmation_bar):
    width = zone.high - zone.low
    if not math.isfinite(width) or width <= 0:
        return None
    values = (confirmation_bar.open, confirmation_bar.high,
              confirmation_bar.low, confirmation_bar.close)
    if (not confirmation_bar.complete or not all(map(math.isfinite, values))
            or not (confirmation_bar.low <= min(confirmation_bar.open,
                                                 confirmation_bar.close)
                    <= max(confirmation_bar.open, confirmation_bar.close)
                    <= confirmation_bar.high)):
        return None
    if zone.direction == "long":
        touch = confirmation_bar.low
        value = (zone.high - touch) / width
    elif zone.direction == "short":
        touch = confirmation_bar.high
        value = (touch - zone.low) / width
    else:
        return None
    if not all(map(math.isfinite, (zone.low, zone.high, touch, value))):
        return None
    return value


def _trade_key(symbol, trade, bars):
    entry = bars[trade.setup.entry_index]
    return symbol, entry.timestamp, trade.setup.zone.direction


def _collect_matched_trades(barsets_1h, barsets_4h):
    bars4 = {symbol: values for symbol, values, _funding, _excluded in barsets_4h}
    if set(bars4) != {symbol for symbol, *_ in barsets_1h}:
        raise ValueError("R40 1h/4h symbol sets differ")
    rows, depths, audit_total = [], {}, {}
    gap_bars = unaligned = 0
    for symbol, bars, funding, _excluded in barsets_1h:
        segments, gaps = r14._segments(bars, r14.DURATION_MS)
        segments4, gaps4 = r14._segments(bars4[symbol], r14.ZONE_DURATION_MS)
        gap_bars += gaps + gaps4
        mapped, unaligned_count = r14._zones_on_confirmation_segments(segments, segments4)
        unaligned += unaligned_count
        for segment, zones in zip(segments, mapped):
            segment_funding = common._funding_by_timestamp(
                segment, funding, r14.DURATION_MS)
            original = r14._make_setup
            local_depths = {}
            local_setup_attempts = []

            def recording_make_setup(zone, bar, next_bar, confirmation_index):
                setup, reason = original(zone, bar, next_bar, confirmation_index)
                local_setup_attempts.append((setup is not None, reason))
                if setup is not None:
                    key = (symbol, next_bar.timestamp, zone.direction)
                    if key in local_depths:
                        raise ValueError("duplicate R40 setup key")
                    local_depths[key] = _depth(zone, bar)
                return setup, reason

            r14._make_setup = recording_make_setup
            try:
                trades, audit = r14._simulate_segment(segment, segment_funding, zones)
            finally:
                r14._make_setup = original
            for key, value in audit.items():
                audit_total[key] = audit_total.get(key, 0) + value
            setup_attempts = len(local_setup_attempts)
            if setup_attempts > audit.get("first_touches", 0):
                raise ValueError("R40 setup calls exceed R14 first-touch events")
            audit_total["r40_setup_attempts"] = audit_total.get("r40_setup_attempts", 0) + setup_attempts
            audit_total["r40_setup_created"] = audit_total.get("r40_setup_created", 0) + sum(
                success for success, _reason in local_setup_attempts)
            audit_total["r40_setup_rejected"] = audit_total.get("r40_setup_rejected", 0) + sum(
                not success for success, _reason in local_setup_attempts)
            audit_total["r40_censored_before_setup"] = (
                audit_total.get("r40_censored_before_setup", 0)
                + audit.get("first_touches", 0) - setup_attempts)
            for key, value in local_depths.items():
                if key in depths:
                    raise ValueError("duplicate R40 setup across segments")
                depths[key] = value
            for trade in trades:
                key = _trade_key(symbol, trade, segment)
                if key not in depths and key not in local_depths:
                    raise ValueError("R14 trade lacks first-touch depth")
                rows.append({"symbol": symbol, "key": key, "depth": local_depths[key],
                             "trade": trade, "bars": segment,
                             "funding": segment_funding})
    return rows, depths, audit_total, gap_bars, unaligned


def _summarize(rows, fixed_symbols, first_day, last_day):
    scoreable, daily_by_symbol, events = [], {s: {} for s in fixed_symbols}, []
    funding_unscorable = pnl_path_unscorable = 0
    for row in rows:
        trade, bars = row["trade"], row["bars"]
        if trade.net_return is None:
            funding_unscorable += 1
            continue
        daily = r14.trade_daily_pnl(bars, trade, funding=row["funding"],
                                    bar_duration_ms=r14.DURATION_MS)
        if daily is None:
            pnl_path_unscorable += 1
            continue
        scoreable.append(row)
        series = daily_by_symbol[row["symbol"]]
        for day, value in daily.items():
            series[day] = series.get(day, 0.0) + value
        events.append((trade.exit_reason == "target", row["symbol"], row["key"][1]))
    returns = [row["trade"].net_return for row in scoreable]
    daily_curve = ([sum(daily_by_symbol[s].get(day, 0.0) for s in fixed_symbols)
                    / len(fixed_symbols)
                    for day in range(first_day, last_day + 1)]
                   if fixed_symbols and first_day is not None else [])
    tm, cm = trade_metrics(returns), curve_metrics(daily_curve, 365)
    hits = sum(event[0] for event in events)
    wilson = r39._wilson_interval(hits, len(events))
    profit_factor_is_infinite = (tm.profit_factor is not None
                                 and not math.isfinite(tm.profit_factor))
    by_year = {}
    by_symbol = {}
    for row in scoreable:
        year = datetime.fromtimestamp(row["key"][1] / 1000, tz=timezone.utc).year
        by_year.setdefault(year, []).append(row["trade"].net_return)
        by_symbol.setdefault(row["symbol"], []).append(row["trade"].net_return)
    return {
        "completed_trades": len(rows), "scoreable_n": len(scoreable),
        "funding_unscorable": funding_unscorable,
        "pnl_path_unscorable": pnl_path_unscorable,
        "m2_n": len(scoreable), "m2_hits": hits,
        "m2": hits / len(scoreable) if scoreable else None,
        "m2_wilson95_unadjusted_descriptive": list(wilson),
        "win_rate": tm.win_rate,
        "profit_factor": (None if profit_factor_is_infinite else tm.profit_factor),
        "profit_factor_infinite_no_losses": profit_factor_is_infinite,
        "average_win": tm.average_win, "average_loss": tm.average_loss,
        "breakeven_win_rate": tm.breakeven_win_rate,
        "expectancy_bps": tm.expectancy_bps,
        "cumulative_return": cm.cumulative_return, "max_drawdown": cm.max_drawdown,
        "annualized_sharpe": cm.annualized_sharpe, "solvent": cm.solvent,
        "annual_ev_bps": {str(year): trade_metrics(values).expectancy_bps
                           for year, values in sorted(by_year.items())},
        "symbol_counts": {symbol: len(values) for symbol, values in sorted(by_symbol.items())},
        "daily_curve_model": "R14 fixed-symbol equal-weight diagnostic; not an executable R40 portfolio",
    }


def _trial(barsets_1h, barsets_4h):
    symbols = sorted({s for s, bars, *_ in barsets_1h if bars}
                     & {s for s, bars, *_ in barsets_4h if bars})
    barsets_1h = [row for row in barsets_1h if row[0] in symbols]
    barsets_4h = [row for row in barsets_4h if row[0] in symbols]
    if len(symbols) < 30:
        raise ValueError("fewer than 30 cutoff-safe usable symbols")
    rows, depths, audit, gaps, unaligned = _collect_matched_trades(barsets_1h, barsets_4h)
    first_day = min((bars[0].timestamp // 86_400_000
                     for _s, bars, *_ in barsets_1h if bars), default=None)
    last_day = max((bars[-1].timestamp // 86_400_000
                    for _s, bars, *_ in barsets_1h if bars), default=None)
    setup_groups = {"accepted": set(), "rejected": set(), "unscorable": set(),
                    }
    for key, depth in depths.items():
        name = "unscorable" if depth is None else (
            "accepted" if 0 <= depth <= DEPTH_MAX else "rejected")
        setup_groups[name].add(key)
    completed_keys = {row["key"] for row in rows}
    censored_before_setup = audit.get("r40_censored_before_setup", 0)
    setup_created = audit.get("r40_setup_created", 0)
    censored_after_setup = setup_created - len(rows)
    right_censored = audit.get("right_censored_setups", 0)
    if censored_before_setup < 0 or censored_after_setup < 0:
        raise ValueError("R40 independent censor count is negative")
    trade_groups = {name: [] for name in setup_groups if name != "censored"}
    for row in rows:
        name = "unscorable" if row["depth"] is None else (
            "accepted" if 0 <= row["depth"] <= DEPTH_MAX else "rejected")
        trade_groups[name].append(row)
    baseline = _summarize(rows, symbols, first_day, last_day)
    grouped = {name: _summarize(group, symbols, first_day, last_day)
               for name, group in trade_groups.items()}
    hashes = {name: hashlib.sha256("\n".join(sorted(
        hashlib.sha256(f"{s}|{t}|{d}".encode()).hexdigest()
        for s, t, d in group)).encode()).hexdigest()
        for name, group in setup_groups.items()}
    setup_counts = {name: len(group) for name, group in setup_groups.items()}
    setup_counts["censored_before_setup"] = censored_before_setup
    first_touch_components = (audit.get("midpoint_failures", 0)
                              + audit.get("invalid_setups", 0)
                              + censored_before_setup + censored_after_setup
                              + len(rows))
    accepted_ids = setup_groups["accepted"]
    baseline_trade_ids = {row["key"] for row in rows}
    paired = baseline_trade_ids & accepted_ids
    baseline_by_id = {row["key"]: row["trade"] for row in rows}
    paired_scoreable_n = sum(
        row["trade"].net_return is not None
        and baseline_by_id[row["key"]].net_return is not None
        for row in trade_groups["accepted"])
    result = {
        "status": "completed" if rows else "unscorable", "symbols": len(symbols),
        "r14_completed_trade_count": len(rows),
        "r14_valid_setup_count": len(depths),
        "r14_setup_population_count": len(depths) + censored_before_setup,
        "setup_group_counts": setup_counts,
        "setup_groups_reconcile": (len(depths) + censored_before_setup
                                   == sum(setup_counts.values())),
        "execution_state_counts": {
            "completed_trade_ids": len(rows),
            "censored_after_valid_setup": censored_after_setup,
            "censored_before_valid_setup": censored_before_setup,
            "invalid_or_entry_canceled": audit.get("invalid_setups", 0),
            "midpoint_failed": audit.get("midpoint_failures", 0),
        },
        "first_touch_outcomes": {
            "first_touches": audit.get("first_touches", 0),
            "midpoint_failed": audit.get("midpoint_failures", 0),
            "invalid_or_entry_canceled": audit.get("invalid_setups", 0),
            "right_censored": audit.get("right_censored_setups", 0),
            "completed": len(rows),
            "reconciles": audit.get("first_touches", 0) == first_touch_components,
        },
        "trade_group_counts": {name: len(group) for name, group in trade_groups.items()},
        "trade_groups_reconcile": len(rows) == sum(map(len, trade_groups.values())),
        "right_censored_setups": audit.get("right_censored_setups", 0),
        "r14_audit": audit,
        "invalidated_zones": audit.get("invalidated_zones", 0),
        "expired_zones": audit.get("expired_zones", 0),
        "midpoint_failures": audit.get("midpoint_failures", 0),
        "superseding_zones_dropped": audit.get("superseding_zones_dropped", 0),
        "hourly_gap_bars": gaps, "unaligned_4h_zones": unaligned,
        "setup_id_sha256": hashes,
        "baseline_r14": baseline, "depth_groups": grouped,
        "paired_accepted_trade_count": len(paired),
        "paired_accepted_id_coverage": (len(paired) / len(trade_groups["accepted"])
                                        if trade_groups["accepted"] else None),
        "paired_scoreable_n": paired_scoreable_n,
        "matched_id_return_delta_bps": 0.0,
        "bonferroni_denominator": EXPECTED_N,
        "detail": ("post-hoc matched R14 signal subset; same trade outcomes by ID, "
                   "so matched return delta is an accounting identity, not an effect estimate; "
                   "not executable strategy or OOS evidence"),
    }
    if (not result["setup_groups_reconcile"] or not result["trade_groups_reconcile"]
            or not result["first_touch_outcomes"]["reconciles"]):
        raise ValueError("R40 setup/trade groups do not reconcile")
    if (len(depths) != len(rows) + censored_after_setup
            or setup_created != len(depths)
            or audit.get("r40_setup_attempts", 0)
            != audit.get("r40_setup_created", 0) + audit.get("r40_setup_rejected", 0)
            or audit.get("r40_setup_attempts", 0)
            != audit.get("midpoint_failures", 0) + audit.get("invalid_setups", 0)
               + setup_created
            or audit.get("first_touches", 0)
            != audit.get("r40_censored_before_setup", 0)
               + audit.get("r40_setup_attempts", 0)
            or right_censored != censored_before_setup + censored_after_setup):
        raise ValueError("R40 independent setup/censor audit does not reconcile")
    if len(paired) != len(trade_groups["accepted"]):
        raise ValueError("R40 accepted completed trades do not pair to R14 IDs")
    return result


def _configured_data_root():
    expected = "/Users/user/CODE/Coin_Trade/trading_data"
    if os.environ.get("TRADING_DATA_DIR") != expected:
        raise RuntimeError("TRADING_DATA_DIR must be the repository trading_data path")
    return Path(expected)


def _ledger_rows():
    old_limit = csv.field_size_limit()
    csv.field_size_limit(sys.maxsize)
    try:
        with common.CSV_PATH.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != common.FIELDS:
                raise ValueError("TRAIN_TRIALS.csv schema mismatch")
            rows = list(reader)
        return rows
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
    reviewed_code_hash = os.environ.get("R40_REVIEWED_CODE_SHA256", "")
    if (not re.fullmatch(r"[0-9a-f]{64}", reviewed_code_hash)
            or _code_hash() != reviewed_code_hash):
        raise RuntimeError("R40 code differs from externally pinned red-team-reviewed hash")


def _append(record, denominator, grid_hash, code_hash, code_files, fingerprint):
    try:
        r19._assert_no_ledger_writer()
    except Exception as exc:
        raise AppendUncertainError("writer pre-append check failed; reconcile, never retry") from exc
    row = {
        "trial_id": f"R40-crypto-{uuid.uuid4().hex}", "round": ROUND,
        "market_group": "crypto", "utc_timestamp": datetime.now(timezone.utc).isoformat(),
        "definition": json.dumps(CONFIG, sort_keys=True, separators=(",", ":")),
        "parameter_grid_hash": grid_hash, "code_sha256": code_hash,
        "train_period": "4h/1h bar close <=2023-11-06T16:00:00Z",
        "metric": json.dumps({"result": record, "train_input_fingerprint": fingerprint,
                              "bonferroni_denominator": denominator,
                              "prereg_sha256": _PREREG_SHA,
                              "master_prereg_sha256": _MASTER_SHA,
                              "code_file_sha256": code_files},
                             sort_keys=True, separators=(",", ":")),
        "rank": "", "notes": "single matched R40 TRAIN signal diagnostic; not G or executable strategy",
    }
    buffer = io.StringIO(newline="")
    csv.DictWriter(buffer, fieldnames=common.FIELDS).writerow(row)
    _durable_append(common.CSV_PATH, buffer.getvalue().encode(),
                    expected_rows=denominator - 1, expected_round=ROUND)


def _durable_append(path, payload, *, expected_rows, expected_round):
    attempted = False
    try:
        from ledger_writer_lock import locked_append
        with locked_append(path, nonblocking=True) as stream:
            stream.seek(0)
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != common.FIELDS:
                raise AppendUncertainError("ledger schema changed; reconcile, never retry")
            count = 0
            for row in reader:
                if row.get("round") == expected_round:
                    raise AppendUncertainError("R40 already exists; reconcile, never retry")
                count += 1
            if count != expected_rows:
                raise AppendUncertainError("ledger row count changed; reconcile, never retry")
            stream.seek(0, os.SEEK_END)
            attempted = True
            if os.write(stream.fileno(), payload) != len(payload):
                raise AppendUncertainError("short ledger append; reconcile before any retry")
            os.fsync(stream.fileno())
    except AppendUncertainError:
        raise
    except BlockingIOError as exc:
        raise AppendUncertainError("ledger lock conflict; reconcile; never retry") from exc
    except OSError as exc:
        if attempted:
            raise AppendUncertainError("ledger append uncertain; reconcile; never retry") from exc
        raise AppendUncertainError("ledger open/lock failed; reconcile; never retry") from exc
    except Exception as exc:
        if attempted:
            raise AppendUncertainError("ledger append uncertain; reconcile; never retry") from exc
        raise


def _preflight(data_root):
    _assert_reviewed_code_hash()
    r19._assert_no_ledger_writer()
    rows = _ledger_rows()
    if len(rows) != EXPECTED_ROWS or len(rows) + 1 != EXPECTED_N:
        raise RuntimeError(f"R40 preregistered ledger denominator mismatch: {len(rows)}")
    if any(row.get("round") == ROUND for row in rows):
        raise RuntimeError("R40 already recorded; the single attempt cannot repeat")
    if (hashlib.sha256(PREREG_PATH.read_bytes()).hexdigest() != _PREREG_SHA
            or hashlib.sha256(MASTER_PATH.read_bytes()).hexdigest() != _MASTER_SHA):
        raise RuntimeError("R40 prereg changed after import")
    if shutil.disk_usage(data_root).free < MIN_FREE_BYTES:
        raise RuntimeError("R40 requires at least 40 GiB free")
    import data_access
    split_sha, split_mtime = r29._split_cache_state(data_root, data_access)
    if split_sha != EXPECTED_SPLIT_SHA:
        raise RuntimeError("R40 TRAIN split manifest differs from preregistration")
    metadata_usable = _metadata_usable(data_root)
    if len(metadata_usable) < 30:
        raise RuntimeError("fewer than 30 cutoff-safe symbols before OHLCV access")
    return len(rows), split_sha, split_mtime, metadata_usable


def _metadata_usable(data_root):
    """Read only open-time/completeness metadata for cutoff-safe symbol count."""
    import pyarrow.parquet as pq
    expected = r14._expected_symbols()
    base = Path(data_root) / "cache/orderblock/bars"
    present = []
    for timeframe, duration in (("1h", r14.DURATION_MS),
                                ("4h", r14.ZONE_DURATION_MS)):
        eligible = set()
        for symbol in expected:
            path = base / timeframe / f"{symbol}.parquet"
            if not path.is_file():
                continue
            table = pq.read_table(path, columns=["open_time", "complete"],
                                  filters=[("open_time", "<=", 1_699_286_400_000-duration)])
            if any(isinstance(ts, int) and not isinstance(ts, bool)
                   and ts + duration <= 1_699_286_400_000 and complete is True
                   for ts, complete in zip(table.column("open_time").to_pylist(),
                                           table.column("complete").to_pylist())):
                eligible.add(symbol)
        present.append(eligible)
    return present[0] & present[1]


def _check_cutoff(barsets, timeframe):
    duration = r14.ZONE_DURATION_MS if timeframe == "4h" else r14.DURATION_MS
    cutoff = 1_699_286_400_000
    for symbol, bars, _funding, _excluded in barsets:
        if any(not bar.complete or bar.timestamp + duration > cutoff for bar in bars):
            raise ValueError(f"incomplete/post-cutoff {timeframe} input: {symbol}")


def run():
    data_root = _configured_data_root()
    lock_dir = require_within_trading_data(data_root / "cache/orderblock/runs")
    if not lock_dir.is_dir():
        raise FileNotFoundError("in-repository research lock directory is absent")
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
        code_files, code_hash = _code_manifest(), _code_hash()
        grid_hash = hashlib.sha256(json.dumps([CONFIG], sort_keys=True,
                                              separators=(",", ":")).encode()).hexdigest()
        import data_access
        fingerprint, result_append_started = "UNAVAILABLE_BEFORE_TRAIN_INPUT", False
        try:
            with heavy_task("R40"):
                bars1 = r14._load_barsets(data_access.iter_train_bars, "1h")
                bars4 = r14._load_barsets(data_access.iter_train_bars, "4h")
                _check_cutoff(bars1, "1h")
                _check_cutoff(bars4, "4h")
                usable = r27._usable_symbols(bars1, bars4)
                if len(usable) < 30:
                    raise ValueError("loaded cutoff-safe usable symbols below 30")
                fingerprint = common._train_input_fingerprint(
                    "R40-r14-matched-ob-shallow-depth",
                    [(f"{s}:1h", bars, funding, excluded)
                     for s, bars, funding, excluded in bars1]
                    + [(f"{s}:4h", bars, {}, excluded)
                       for s, bars, _funding, excluded in bars4])
                result = _trial(bars1, bars4)
                result.update({"split_manifest_sha256": split_sha,
                               "cutoff_safe_symbols": len(usable),
                               "metadata_eligible_symbols": len(metadata_usable),
                               "bonferroni_denominator": denominator})
                if r29._split_cache_state(data_root, data_access) != (split_sha, split_mtime):
                    raise RuntimeError("R40 TRAIN split changed during run")
                if (_code_manifest() != code_files or _code_hash() != code_hash
                        or hashlib.sha256(PREREG_PATH.read_bytes()).hexdigest() != _PREREG_SHA
                        or hashlib.sha256(MASTER_PATH.read_bytes()).hexdigest() != _MASTER_SHA):
                    raise RuntimeError("R40 source or prereg changed during run")
                result_append_started = True
                _append(result, denominator, grid_hash, code_hash, code_files, fingerprint)
        except Exception as exc:
            if not result_append_started and not isinstance(exc, AppendUncertainError):
                _append({"status": "failed", "failure_type": type(exc).__name__,
                         "failure_stage": "r40_train",
                         "detail": "single preregistered attempt failed; not G evidence"},
                        denominator, grid_hash, code_hash, code_files, fingerprint)
            raise
        print(json.dumps({"R40": result, "code_sha256": code_hash,
                          "train_fingerprint": fingerprint,
                          "bonferroni_denominator": denominator}, sort_keys=True), flush=True)
        return 0
    finally:
        for path, fd in reversed(opened):
            os.close(fd)
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(run())
