"""Train-only crypto order-block grid search.

The data access contract is intentionally narrow: data_access.iter_train_bars
must yield (symbol, bars, funding_events) for one timeframe and shard.  It must
enforce the registered train cutoff and must never expose test rows.
The recorded net returns come from crypto.simulate_trade, which applies the
PREREG arithmetic rule: price return + funding cash flow - two one-way costs.
"""

from __future__ import annotations

import argparse
from bisect import bisect_left
import csv
import hashlib
import json
import math
import os
import resource
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ledger_writer_lock import acquire_process_writer_lock, open_locked_append  # noqa: E402
from crypto import (_funding_order, active_zones, first_retest,
                    funding_price_available, simulate_trade,
                    trade_daily_pnl)  # noqa: E402
from metrics import trade_metrics  # noqa: E402
from trial_ledger_compaction import compact_id_list  # noqa: E402

DEFINITIONS = ("displacement", "bos_origin", "volume_displacement")
TIMEFRAMES = ("15m", "1h", "4h")
DIRECTIONS = ("long", "short")
DEADLINES = (24, 48)
REWARD_R = (1.5, 2.0)
MEMORY_LIMIT_BYTES = 3 * 1024**3
CSV_PATH = HERE / "TRAIN_TRIALS.csv"
FIELDS = ("trial_id", "round", "market_group", "utc_timestamp", "definition",
          "parameter_grid_hash", "code_sha256", "train_period", "metric", "rank", "notes")
METRIC_FIELDS = (
    "symbols", "kept_symbols", "excluded_funding_symbols",
    "excluded_no_train_bar_symbols", "trades", "total_trades",
    "trade_id_summary", "censored_funding_trades", "censored_fraction",
    "censored_funding_trade_id_summary", "sensitivity_excluded_symbols",
    "sensitivity_trades", "sensitivity_expectancy_bps",
    "sensitivity_profit_factor", "sensitivity_win_rate",
    "sensitivity_max_drawdown", "sensitivity_kept_symbols",
    "win_rate", "wilson_95_lower", "payoff_ratio",
    "profit_factor", "expectancy_bps", "max_drawdown",
    "incomplete_bars_excluded", "unscorable_funding_trades",
    "unscorable_funding_trade_id_summary", "time_exit_censored_setups",
    "time_exit_censored_setup_id_summary", "funding_close_fallbacks",
    "symbols_with_unresolved_funding_prices", "symbols_unresolved_funding_prices",
    "symbols_with_funding_coverage_gaps", "symbols_funding_gap",
    "funding_sentinels", "symbols_without_bars", "train_input_fingerprint",
    "status", "detail",
)


def _check_memory() -> None:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports ru_maxrss in bytes; Linux reports it in KiB.
    peak_bytes = peak if sys.platform == "darwin" else peak * 1024
    if peak_bytes > MEMORY_LIMIT_BYTES:
        raise MemoryError(f"peak RSS exceeded 3 GiB: {peak_bytes} bytes")


def _drawdown(returns: list[float]) -> float | None:
    equity = peak = 1.0
    worst = 0.0
    for result in returns:
        equity += result
        if equity <= 0:
            return 1.0
        peak = max(peak, equity)
        worst = max(worst, (peak - equity) / peak)
    return worst if returns else None


def _trial_id(config: dict[str, object]) -> str:
    raw = json.dumps(config, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _funding_by_timestamp(bars, funding, bar_duration_ms: int = 0):
    """Keep exact settlements through the close of the last supplied candle."""
    if not bars:
        return {}
    first, last = bars[0].timestamp, bars[-1].timestamp + bar_duration_ms + 1_000
    relevant = {timestamp: event for timestamp, event in funding.items()
                if first <= timestamp <= last}
    if any(timestamp != event.timestamp for timestamp, event in relevant.items()):
        raise ValueError("funding key must equal its exact settlement timestamp")
    return relevant


def _train_input_fingerprint(timeframe: str, barsets) -> str:
    """Hash canonical in-memory train bars and funding rows, including exclusions."""
    digest = hashlib.sha256()

    def update(record) -> None:
        encoded = json.dumps(record, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode("utf-8")
        digest.update(encoded)
        digest.update(b"\n")

    update(["orderblock-train-input-v1", timeframe])
    for symbol, bars, funding, excluded_count in sorted(barsets, key=lambda x: x[0]):
        update(["symbol", symbol, excluded_count])
        for bar in sorted(bars, key=lambda x: x.timestamp):
            update(["bar", bar.timestamp, bar.open, bar.high, bar.low, bar.close,
                    bar.volume, bar.complete])
        for timestamp, event in sorted(funding.items()):
            if timestamp != event.timestamp:
                raise ValueError("funding key must equal its exact settlement timestamp")
            update(["funding", timestamp, event.timestamp, event.rate,
                    event.mark_price, event.coverage_gap,
                    event.used_candle_close_fallback])
    return digest.hexdigest()


def _audit_trade_id(symbol: str, config: dict[str, object], setup,
                    exit_index: int | None) -> str:
    return _trial_id({
        "symbol": symbol, "config": config,
        "signal_index": setup.zone.signal_index,
        "origin_index": setup.zone.origin_index,
        "direction": setup.zone.direction,
        "entry_index": setup.entry_index, "exit_index": exit_index,
    })


def _sentinel_reason(event) -> str | None:
    if event.coverage_gap:
        return "missing_settlement"
    if not funding_price_available(event):
        return "missing_mark"
    return None


def _overlapping_sentinel_timestamps(entry_ts: int, exit_ts: int,
                                     exit_reason: str, funding,
                                     bar_duration_ms: int) -> list[int]:
    overlaps = []
    for timestamp, event in sorted(funding.items()):
        if _sentinel_reason(event) is None:
            continue
        charge, unknown = _funding_order(
            entry_ts, exit_ts, timestamp, exit_reason, bar_duration_ms)
        if charge or unknown:
            overlaps.append(timestamp)
    return overlaps


def _append(row: dict[str, object]) -> None:
    config = {key: row[key] for key in
              ("definition", "timeframe", "direction", "deadline", "reward_r")}
    config_json = json.dumps(config, sort_keys=True, separators=(",", ":"))
    config_hash = _trial_id(config)
    grid = [{"definition": definition, "timeframe": timeframe,
             "direction": direction, "deadline": deadline, "reward_r": reward}
            for timeframe in TIMEFRAMES for definition in DEFINITIONS
            for direction in DIRECTIONS for deadline in DEADLINES for reward in REWARD_R]
    grid_hash = hashlib.sha256(json.dumps(grid, sort_keys=True,
                                           separators=(",", ":")).encode()).hexdigest()
    code_hash = hashlib.sha256()
    for filename in ("crypto.py", "search_crypto.py", "search_crypto_r3.py", "data_access.py", "metrics.py",
                     "resource_guard.py", "trial_ledger_compaction.py", "ledger_writer_lock.py"):
        code_hash.update((HERE / filename).read_bytes())
    metric = {key: row.get(key) for key in METRIC_FIELDS}
    now = str(row["timestamp_utc"])
    record = {
        "trial_id": f"R2-crypto-{config_hash[:16]}", "round": "R2",
        "market_group": "crypto", "utc_timestamp": now,
        "definition": config_json, "parameter_grid_hash": grid_hash,
        "code_sha256": code_hash.hexdigest(),
        "train_period": "bar close <=2023-11-06T16:00:00Z; 4h 12:00 anchor",
        "metric": json.dumps(metric, sort_keys=True, separators=(",", ":")),
        "rank": "", "notes": (
            f"attempted_config_sha256={config_hash}; status={row['status']}; "
            f"train_input_fingerprint={row['train_input_fingerprint']}"
        ),
    }
    with open_locked_append(CSV_PATH, nonblocking=True) as stream:
        stream.seek(0)
        existing_fields = next(csv.reader(stream), None)
        if existing_fields is not None and tuple(existing_fields) != FIELDS:
            raise ValueError(f"trial ledger schema mismatch: {existing_fields!r}")
        stream.seek(0, os.SEEK_END)
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        if existing_fields is None:
            writer.writeheader()
        writer.writerow(record)


def _run_trial(config: dict[str, object], barsets, zone_cache,
               exclude_symbols=()) -> dict[str, object]:
    trade_returns: list[float] = []
    symbols_seen: list[str] = []
    incomplete_bars_excluded = 0
    unscorable_funding_trades = 0
    time_exit_censored_setups = 0
    funding_close_fallbacks = 0
    unscorable_trade_ids: set[str] = set()
    all_trade_ids: set[str] = set()
    censored_trade_ids: set[str] = set()
    funding_overlap_symbols: set[str] = set()
    censored_setup_ids: set[str] = set()
    unscorable_censored_setup_ids: set[str] = set()
    mark_missing_symbols: set[str] = set()
    funding_gap_symbols: set[str] = set()
    sentinel_audit: dict[tuple[str, int], dict[str, object]] = {}
    valid_symbols: set[str] = set()
    empty_symbols: set[str] = set()
    symbol_day_pnl: dict[str, dict[int, float]] = {}
    first_day: int | None = None
    last_day: int | None = None
    for symbol, bars, funding, excluded_count in barsets:
        if symbol in exclude_symbols:
            continue
        _check_memory()
        funding_close_fallbacks += sum(event.used_candle_close_fallback
                                       for event in funding.values())
        for timestamp, event in sorted(funding.items()):
            reason = _sentinel_reason(event)
            if reason is None:
                continue
            sentinel_audit[(symbol, timestamp)] = {
                "symbol": symbol, "timestamp_ms": timestamp, "reason": reason,
                "used_candle_close_fallback": event.used_candle_close_fallback,
                "overlap_trade_ids": set(), "censored_setup_ids": set(),
            }
        if not bars:
            empty_symbols.add(symbol)
            continue
        if any(event.coverage_gap for event in funding.values()):
            funding_gap_symbols.add(symbol)
        if any(not funding_price_available(event) for event in funding.values()):
            mark_missing_symbols.add(symbol)
        symbols_seen.append(symbol)
        valid_symbols.add(symbol)
        incomplete_bars_excluded += excluded_count
        if bars:
            symbol_day_pnl[symbol] = {}
            first_day = min(first_day, bars[0].timestamp // 86_400_000) if first_day is not None else bars[0].timestamp // 86_400_000
            last_day = max(last_day, bars[-1].timestamp // 86_400_000) if last_day is not None else bars[-1].timestamp // 86_400_000
        cache_key = (symbol, config["definition"], config["deadline"])
        zones = zone_cache.get(cache_key)
        if zones is None:
            zones = active_zones(
                bars, config["definition"], deadline=config["deadline"],
                displacement_atr=1.5, volume_multiple=1.5,
            )
            zone_cache[cache_key] = zones
        zones = _filter_r3_zones(bars, zones, config)
        bar_duration_ms = {"15m": 900_000, "1h": 3_600_000,
                           "4h": 14_400_000}[config["timeframe"]]
        funding_by_timestamp = _funding_by_timestamp(bars, funding, bar_duration_ms)
        next_free = -1
        for zone in zones:
            if zone.direction != config["direction"] or zone.signal_index < next_free:
                continue
            setup = first_retest(bars, zone, deadline=config["deadline"],
                                 reward_r=config["reward_r"], validated=True)
            if setup is None:
                continue
            trade = simulate_trade(
                bars, setup, funding=funding_by_timestamp,
                bar_duration_ms=bar_duration_ms,
                validated=True,
                funding_order_policy=config.get("funding_order_policy", "fail_closed"),
            )
            if trade is None:
                time_exit_censored_setups += 1
                setup_id = _audit_trade_id(symbol, config, setup, None)
                censored_setup_ids.add(setup_id)
                censored_end = bars[-1].timestamp + bar_duration_ms
                for timestamp in _overlapping_sentinel_timestamps(
                        bars[setup.entry_index].timestamp, censored_end,
                        "time", funding_by_timestamp, bar_duration_ms):
                    sentinel_audit[(symbol, timestamp)]["censored_setup_ids"].add(setup_id)
                    unscorable_censored_setup_ids.add(setup_id)
            else:
                trade_id = _audit_trade_id(symbol, config, setup, trade.exit_index)
                all_trade_ids.add(trade_id)
                overlaps = _overlapping_sentinel_timestamps(
                    bars[setup.entry_index].timestamp,
                    bars[trade.exit_index].timestamp, trade.exit_reason,
                    funding_by_timestamp, bar_duration_ms)
                if trade.net_return is None:
                    if overlaps:
                        censored_trade_ids.add(trade_id)
                        funding_overlap_symbols.add(symbol)
                    else:
                        unscorable_funding_trades += 1
                        unscorable_trade_ids.add(trade_id)
                    for timestamp in overlaps:
                        sentinel_audit[(symbol, timestamp)]["overlap_trade_ids"].add(trade_id)
                elif overlaps:
                    censored_trade_ids.add(trade_id)
                    funding_overlap_symbols.add(symbol)
                    for timestamp in overlaps:
                        sentinel_audit[(symbol, timestamp)]["overlap_trade_ids"].add(trade_id)
                else:
                    trade_returns.append(trade.net_return)
                    daily_pnl = trade_daily_pnl(
                        bars, trade, funding=funding_by_timestamp,
                        bar_duration_ms=bar_duration_ms,
                    )
                    if daily_pnl is None:
                        unscorable_funding_trades += 1
                        unscorable_trade_ids.add(trade_id)
                        trade_returns.pop()
                        overlaps = _overlapping_sentinel_timestamps(
                                bars[setup.entry_index].timestamp,
                                bars[trade.exit_index].timestamp, trade.exit_reason,
                                funding_by_timestamp, bar_duration_ms)
                        if overlaps:
                            funding_overlap_symbols.add(symbol)
                        for timestamp in overlaps:
                            sentinel_audit[(symbol, timestamp)]["overlap_trade_ids"].add(trade_id)
                    else:
                        for utc_day, value in daily_pnl.items():
                            symbol_day_pnl[symbol][utc_day] = symbol_day_pnl[symbol].get(utc_day, 0.0) + value
                next_free = trade.exit_index + 1
    metrics = trade_metrics(trade_returns)
    total_trade_count = len(all_trade_ids)
    censored_fraction = (len(censored_trade_ids) / total_trade_count
                         if total_trade_count else 0.0)
    payoff = (metrics.average_win / metrics.average_loss
              if metrics.average_win is not None and metrics.average_loss else None)
    portfolio_daily = []
    if symbols_seen and first_day is not None and last_day is not None:
        portfolio_daily = [
            sum(symbol_day_pnl.get(symbol, {}).get(day, 0.0) for symbol in symbols_seen)
            / len(symbols_seen)
            for day in range(first_day, last_day + 1)
        ]
    sentinels = []
    for (_, _), sentinel in sorted(sentinel_audit.items()):
        trade_ids = sorted(sentinel["overlap_trade_ids"])
        setup_ids = sorted(sentinel["censored_setup_ids"])
        sentinels.append({
            "symbol": sentinel["symbol"], "timestamp_ms": sentinel["timestamp_ms"],
            "reason": sentinel["reason"],
            "used_candle_close_fallback": sentinel["used_candle_close_fallback"],
            "overlap_trade_id_summary": compact_id_list(trade_ids),
            "overlap_trade_count": len(trade_ids),
            "censored_setup_id_summary": compact_id_list(setup_ids),
            "censored_setup_count": len(setup_ids),
        })
    if not unscorable_trade_ids.issubset(all_trade_ids):
        raise AssertionError("unscorable funding IDs must belong to generated trades")
    if len(all_trade_ids) != metrics.count + unscorable_funding_trades + len(censored_trade_ids):
        raise AssertionError("generated trades must be scored, unscorable, or censored")
    return {
        "symbols": len(set(symbols_seen)), "kept_symbols": len(set(symbols_seen)),
        "excluded_funding_symbols": sorted(funding_overlap_symbols),
        "excluded_no_train_bar_symbols": [],
        "trades": metrics.count,
        "total_trades": total_trade_count,
        "trade_id_summary": compact_id_list(all_trade_ids),
        "censored_funding_trades": len(censored_trade_ids),
        "censored_fraction": censored_fraction,
        "censored_funding_trade_id_summary": compact_id_list(censored_trade_ids),
        "symbols_with_unresolved_funding_prices": len(mark_missing_symbols),
        "symbols_unresolved_funding_prices": sorted(mark_missing_symbols),
        "symbols_with_funding_coverage_gaps": len(funding_gap_symbols),
        "symbols_funding_gap": sorted(funding_gap_symbols),
        "funding_sentinels": sentinels,
        "symbols_without_bars": len(empty_symbols),
        "win_rate": metrics.win_rate, "wilson_95_lower": metrics.wilson_lower_95,
        "payoff_ratio": payoff, "profit_factor": metrics.profit_factor,
        "expectancy_bps": metrics.expectancy_bps,
        "max_drawdown": _drawdown(portfolio_daily),
        "incomplete_bars_excluded": incomplete_bars_excluded,
        "unscorable_funding_trades": unscorable_funding_trades,
        "unscorable_funding_trade_id_summary": compact_id_list(unscorable_trade_ids),
        "funding_close_fallbacks": funding_close_fallbacks,
        "time_exit_censored_setups": time_exit_censored_setups,
        "time_exit_censored_setup_id_summary": compact_id_list(censored_setup_ids),
        "unscorable_censored_setup_count": len(unscorable_censored_setup_ids),
        "status": ("unscorable" if unscorable_funding_trades
                   or unscorable_censored_setup_ids
                   or censored_fraction > float(config.get("maximum_censored_fraction", 0.0))
                   or metrics.count < int(config.get("minimum_remaining_trades", 0))
                   or len(valid_symbols) < int(config.get("minimum_symbols", 30))
                   else "completed"),
        "detail": "; ".join(filter(None, (
            f"{unscorable_funding_trades} funding trades are unscorable; trial cannot pass G"
            if unscorable_funding_trades else "",
            f"censored_fraction {censored_fraction:.6f} exceeds maximum {float(config.get('maximum_censored_fraction', 0.0)):.6f}"
            if censored_fraction > float(config.get("maximum_censored_fraction", 0.0)) else "",
            f"remaining trades {metrics.count} below minimum {int(config.get('minimum_remaining_trades', 0))}"
            if metrics.count < int(config.get("minimum_remaining_trades", 0)) else "",
            f"{len(unscorable_censored_setup_ids)} censored setups overlap missing-funding sentinels"
            if unscorable_censored_setup_ids else "",
            f"{len(mark_missing_symbols)} symbols retain missing funding prices after close fallback"
            if mark_missing_symbols else "",
            f"{len(funding_gap_symbols)} symbols retain missing settlement sentinels"
            if funding_gap_symbols else "",
            f"{len(empty_symbols)} symbols have no train bars"
            if empty_symbols else "",
            f"only {len(valid_symbols)} valid symbols; need {int(config.get('minimum_symbols', 30))}"
            if len(valid_symbols) < int(config.get("minimum_symbols", 30)) else "",
        ))),
    }


def _filter_r3_zones(bars, candidates, config):
    """Apply R3's pre-registered prior-complete-day trend and UTC session filters."""
    trend = config.get("trend_filter", "none")
    session = config.get("session_filter", "none")
    if trend not in ("none", "close_gt_sma20", "close_gt_sma50", "sma20_gt_sma50"):
        raise ValueError(f"unsupported R3 trend filter: {trend}")
    if session not in ("none", "asia", "europe", "us"):
        raise ValueError(f"unsupported R3 session filter: {session}")
    if trend == "none" and session == "none":
        return candidates
    day_closes = {}
    for bar in bars:
        day_closes[bar.timestamp // 86_400_000] = bar.close
    days = sorted(day_closes)
    closes = [day_closes[day] for day in days]
    prefix = [0.0]
    for close in closes:
        prefix.append(prefix[-1] + close)
    kept = []
    for zone in candidates:
        signal = bars[zone.signal_index]
        signal_day = signal.timestamp // 86_400_000
        hour = datetime.fromtimestamp(signal.timestamp / 1000, timezone.utc).hour
        signal_session = "asia" if hour < 8 else "europe" if hour < 16 else "us"
        if session != "none" and signal_session != session:
            continue
        prior_count = bisect_left(days, signal_day)
        if trend == "close_gt_sma20":
            if prior_count < 20 or closes[prior_count - 1] <= (
                    prefix[prior_count] - prefix[prior_count - 20]) / 20:
                continue
        if trend == "close_gt_sma50":
            if prior_count < 50 or closes[prior_count - 1] <= (
                    prefix[prior_count] - prefix[prior_count - 50]) / 50:
                continue
        if trend == "sma20_gt_sma50":
            sma20 = ((prefix[prior_count] - prefix[prior_count - 20]) / 20
                     if prior_count >= 20 else None)
            sma50 = ((prefix[prior_count] - prefix[prior_count - 50]) / 50
                     if prior_count >= 50 else None)
            if sma20 is None or sma50 is None or sma20 <= sma50:
                continue
        kept.append(zone)
    return kept


def _run() -> int:
    acquire_process_writer_lock(nonblocking=True)
    try:
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))
    except (OSError, ValueError):
        # macOS may report an unusable RLIMIT_AS infinity sentinel; _check_memory
        # remains the hard stop at every symbol/trial boundary.
        pass
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shard", default="0/1", help="stable shard index/count, e.g. 0/4")
    args = parser.parse_args()
    try:
        shard_index, shard_count = (int(part) for part in args.shard.split("/", 1))
    except (ValueError, TypeError):
        parser.error("--shard must be INDEX/COUNT")
    if shard_count < 1 or not 0 <= shard_index < shard_count:
        parser.error("shard must satisfy 0 <= INDEX < COUNT")
    try:
        import data_access
    except ImportError as exc:
        print(f"data_access unavailable: {exc}", file=sys.stderr)
        return 2
    loader = getattr(data_access, "iter_train_bars", None)
    if loader is None:
        print("data_access.iter_train_bars contract missing", file=sys.stderr)
        return 2

    for timeframe in TIMEFRAMES:
        # Load one bounded timeframe once; reuse it across its 24 preregistered trials.
        barsets = []
        for symbol, bars, funding in loader(timeframe=timeframe,
                                            shard_index=shard_index,
                                            shard_count=shard_count):
            excluded_count = sum(not bar.complete for bar in bars)
            closed_bars = [bar for bar in bars if bar.complete]
            barsets.append((symbol, closed_bars, funding, excluded_count))
            _check_memory()
        input_fingerprint = _train_input_fingerprint(timeframe, barsets)
        zone_cache = {}
        for definition in DEFINITIONS:
            for direction in DIRECTIONS:
                for deadline in DEADLINES:
                    for reward_r in REWARD_R:
                        config = {"definition": definition, "timeframe": timeframe,
                                  "direction": direction, "deadline": deadline,
                                  "reward_r": reward_r}
                        trial_id = _trial_id(config)
                        timestamp = datetime.now(timezone.utc).isoformat()
                        try:
                            result = _run_trial(config, barsets, zone_cache)
                            status, detail = "completed", ""
                        except Exception as exc:  # preserve trial-level failure evidence
                            result = dict.fromkeys(METRIC_FIELDS)
                            status, detail = "failed", f"{type(exc).__name__}: {exc}"
                        else:
                            status, detail = result.pop("status"), result.pop("detail")
                        _append({"timestamp_utc": timestamp, "trial_id": trial_id,
                                 **config, **result, "train_input_fingerprint": input_fingerprint,
                                 "status": status, "detail": detail})
    return 0


def main() -> int:
    from resource_guard import heavy_task
    with heavy_task("B"):
        return _run()


if __name__ == "__main__":
    raise SystemExit(main())
