"""Frozen FAST V3 PAIRMR/ONID TRAIN-only execution."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
import csv
import hashlib
import io
import json
from math import isfinite, log
import os
from pathlib import Path
from random import Random
from statistics import correlation, mean, median, stdev

from etf_train_evaluation import TRAIN_END, TRAIN_END_MS, evaluate
from kr_slot_train import _cutoff_day, _price
from metrics import trade_metrics, wilson_lower
from research_paths import require_trading_data_dir, require_within_trading_data
from us_fast_v3_prices import RawBar, plateau, total_return_prices
import us_volstate_v1 as volstate

PANEL = Path("cache/orderblock/train_split/2018-10-26/us_design_etf.parquet")
DIGEST = "3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2"
COMMON = "6d38b2e7a0ccb0c2acbc650b625cb750d8f79c3b3586b18f91ce2ae146b419e6"
PAIR = "US-PAIRMR-V3"
ONID = "US-ONID-V3"
VOL = "US-VOLSTATE-V1"
PAIRS = (("SPY", "QQQ"), ("SPY", "IWM"), ("EFA", "EEM"), ("TLT", "IEF"),
         ("IEF", "LQD"), ("SPY", "EFA"))
SLOTS = {PAIR: PAIRS, ONID: (("SPY",), ("QQQ",), ("IWM",)),
         VOL: tuple((s,) for s in ("SPY", "QQQ", "IWM", "EFA", "EEM", "TLT", "IEF", "LQD", "GLD"))}
GRIDS = {PAIR: tuple((w, z) for w in (20, 40, 60, 120) for z in (1.5, 2., 2.5)),
         ONID: tuple((w, f) for w in (5, 10, 20, 60) for f in (1, 2, 3)),
         VOL: tuple((w, q) for w in (10, 20, 40, 60) for q in (.6, .7, .8))}
DOCS = {VOL: ("VOLSTATE", "7d7cdb9f96450b2d0619b542ca7ad8fb9344f0fd42e057a4d427e30750dc3758"),
        PAIR: ("PAIRMR", "7ab321fa9bea7758e76cbeab4eedf5f9f33bfc623c6ff8b6d821c75b29193638"),
        ONID: ("ONID", "0864a351305fd882aa998ff0de02d3fa413ebcc3a2be0346a84196465dec60c8")}
FEE = .001
SEED = 20261122


class RunInvalid(ValueError):
    pass


def required_symbols(family):
    return {symbol for slot in SLOTS[family] for symbol in slot}


def _documents(family):
    here = Path(__file__).resolve().parent
    revision = 1 if family == VOL else 3
    files = (here / "PREREG_US_FAST_COMMON_V3_20261202.md",
             here / f"PREREG_US_{DOCS[family][0]}_V{revision}_20261202.md")
    if tuple(hashlib.sha256(p.read_bytes()).hexdigest() for p in files) != (COMMON, DOCS[family][1]):
        raise ValueError("frozen preregistration digest mismatch")
    return files


def load_inputs(family, *, end_ms, qa_symbols):
    if end_ms != TRAIN_END_MS or set(qa_symbols) != required_symbols(family):
        raise ValueError("fixed TRAIN cutoff and complete approved QA symbols required")
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    _documents(family)
    path = require_within_trading_data(root / PANEL)
    import exchange_calendars as calendars
    import pyarrow.parquet as parquet

    if calendars.__version__ != "4.13.4":
        raise ValueError("XNYS version mismatch")
    days = tuple(d.date() for d in calendars.get_calendar(
        "XNYS", start="1993-01-29", end=TRAIN_END.isoformat()).sessions)
    if len(days) != 6485:
        raise ValueError("XNYS session count mismatch")
    panel = {symbol: {} for symbol in qa_symbols}
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
            raise ValueError("TRAIN input checksum mismatch")
        stream.seek(0)
        reader = parquet.ParquetFile(stream)
        if reader.metadata.num_rows != 51226:
            raise ValueError("TRAIN row count mismatch")
        table = reader.read(columns=["ticker", "date", "open", "close", "dividends",
                                     "stock_splits", "capital_gains"])
    latest = None
    for row in table.to_pylist():
        d = row["date"]
        day = d.date() if isinstance(d, datetime) else d
        if type(day) is not date or day > TRAIN_END:
            raise ValueError("out-of-TRAIN input")
        latest = day if latest is None else max(latest, day)
        symbol = row["ticker"]
        if symbol not in panel:
            continue
        if day in panel[symbol] or row["capital_gains"] not in (None, 0):
            raise ValueError("duplicate session or unhandled capital gain")
        panel[symbol][day] = RawBar(row["open"], row["close"], row["dividends"],
                                    row["stock_splits"])
    if latest != TRAIN_END or tuple(sorted(panel["SPY"])) != days:
        raise ValueError("Q8 date mismatch")
    for bars in panel.values():
        if not bars or tuple(sorted(bars)) != tuple(day for day in days if day >= min(bars)):
            raise ValueError("Q6 date mismatch")
    return days, panel


def _window(values, i, size):
    if i + 1 < size:
        return None
    chunk = values[i-size+1:i+1]
    return None if None in chunk else chunk


def _pair_signal(series, days, slot, length):
    a, b = (series[s] for s in slot)
    spread = [log(a[d].total_close / b[d].total_close)
              if a[d].status == b[d].status == "OK" else None for d in days]
    output = []
    for i, value in enumerate(spread):
        window = _window(spread, i, length)
        sd = stdev(window) if window else 0
        output.append((value - mean(window)) / sd if sd else None)
    return output


def _onid_signal(series, days, symbol, setting):
    length, filter_id = setting
    bar = series[symbol]
    tc = [bar[d].total_close if bar[d].status == "OK" else None for d in days]
    on = [log(bar[d].overnight) if bar[d].overnight else None for d in days]
    cc = [None] + [log(b / a) if a and b else None for a, b in zip(tc, tc[1:])]
    vol = [stdev(w) if (w := _window(cc, i, 20)) else None for i in range(len(days))]
    start = next((i for i, day in enumerate(days) if bar[day].status == "SEED"), len(days))
    output = []
    for i, value in enumerate(tc):
        overnight = _window(on, i, length)
        sma = _window(tc, i, 200)
        history = _window(vol, i, 252)
        if (i < start + 251 + length or not overnight or
                (filter_id in (1, 3) and not sma) or (filter_id in (2, 3) and not history)):
            output.append(None)
            continue
        trend = filter_id == 2 or value > mean(sma)
        quiet = filter_id == 1 or vol[i] <= median(history)
        output.append(sum(overnight) > 0 and trend and quiet)
    return output


def signals(family, days, series, setting):
    if family == VOL:
        return [list(volstate.percentiles(days, series[symbol], setting[0]))
                for (symbol,) in SLOTS[VOL]]
    if family == PAIR:
        return [_pair_signal(series, days, pair, setting[0]) for pair in PAIRS]
    return [_onid_signal(series, days, symbol, setting) for (symbol,) in SLOTS[ONID]]


@dataclass(frozen=True)
class Trade:
    slot: int
    symbol: str
    entry: int
    exit: int
    net: float
    status: str


def _trade_open(raw, series, symbol, days, i):
    if i < 1:
        return None
    today, prev = raw[symbol].get(days[i]), raw[symbol].get(days[i-1])
    if not today or not prev or not (today.open and prev.close):
        return None
    if not .70 <= today.open / prev.close <= 1.30:
        return None
    opened = series[symbol][days[i]].total_open
    if opened is None:
        raise RunInvalid("RUN_INVALID")
    return opened


def _desired(family, slot, value, pending, threshold):
    if value is None:
        return pending
    if family in {ONID, VOL}:
        return slot[0] if value else None
    a, b = slot
    if pending:
        return None if (pending == a and value >= 0) or (pending == b and value <= 0) else pending
    return a if value <= -threshold else b if value >= threshold else None


def _slot_run(family, slot_id, days, raw, series, signal, *, threshold, cost, delay,
              planned=None, capture=True, exit_delay=0):
    slot = SLOTS[family][slot_id]
    held = pending = None
    entry, anchor, previous_mark, ready = 0, 0., 0., 0
    sell_pending = False
    sell_ready = planned_exit = None
    if family == VOL:
        signal = list(volstate.desired(signal, threshold))
    trades, gross, fees = [], [0.] * len(days), [0.] * len(days)
    exposures = defaultdict(int) if capture else None
    skip = 0
    overnight = intraday = 0.
    for i in range(1, len(days)):
        final = i == len(days) - 1
        trade_closed = False
        opened = None
        exit_signal = signal[i-1]
        if held is not None:
            if family == PAIR:
                a, b = slot
                sell_pending |= (i - entry >= 10 or exit_signal is not None and (
                    held == a and exit_signal >= 0 or held == b and exit_signal <= 0))
            elif family != VOL and exit_signal is False:
                sell_pending = True
            if family == VOL:
                if planned is not None:
                    sell_pending = i == planned_exit
                elif exit_signal is True:
                    sell_ready = None
                elif exit_signal is False and sell_ready is None:
                    sell_ready = i + exit_delay
                if planned is None:
                    sell_pending = exit_signal is not None and sell_ready is not None and i >= sell_ready
            if capture:
                opened = series[held][days[i]].total_open
            if final or sell_pending:
                price = _trade_open(raw, series, held, days, i)
                if price is not None or final:
                    cash_out = price if price is not None else previous_mark
                    gross[i] += (cash_out - previous_mark) / anchor
                    overnight += (cash_out - previous_mark) / anchor
                    fees[i] += cost
                    trades.append(Trade(slot_id, held, entry, i, cash_out / anchor - 1 - 2 * cost,
                                        "FILLED" if price is not None else "END_FAIL"))
                    held = pending = None
                    sell_pending = False
                    sell_ready = planned_exit = None
                    trade_closed = True
        if final:
            break
        if held is None and not trade_closed:
            if planned is not None:
                pending, ready = planned.get(i), i
                if family == VOL and pending is not None:
                    planned_exit, pending = pending, slot[0]
            else:
                want = _desired(family, slot, exit_signal, pending, threshold)
                if want != pending:
                    pending, ready = want, i + delay
            if pending is not None and i >= ready and (planned is not None or exit_signal is not None):
                # No observation for an unlisted member means the moved signal is skipped.
                if days[i] not in raw[pending]:
                    skip += 1
                    pending = None
                elif (price := _trade_open(raw, series, pending, days, i)) is not None:
                    held, pending = pending, None
                    entry, anchor, previous_mark, opened = i, price, price, price
                    fees[i] += cost
        if held is not None:
            mark = series[held][days[i]].total_close
            if mark is None or series[held][days[i]].status != "OK":
                raise RunInvalid("RUN_INVALID")
            gross[i] += (mark - previous_mark) / anchor
            previous_close, previous_mark = previous_mark, mark
            if capture:
                exposures[(held, i)] += 1
                overnight += (opened - previous_close) / anchor
                intraday += (mark - opened) / anchor
    return trades, gross, fees, exposures, skip, overnight, intraday


def _simulate(family, days, raw, series, streams, setting, *, cost=FEE, delay=0,
              plans=None, capture=True, exit_delay=0):
    trades, gross, fees = [], [0.] * len(days), [0.] * len(days)
    exposures = defaultdict(int)
    skips = 0
    overnight = intraday = 0.
    for j, signal in enumerate(streams):
        rows, gains, charges, held, skip, night, day = _slot_run(
            family, j, days, raw, series, signal, threshold=setting[1], cost=cost, delay=delay,
            planned=plans[j] if plans is not None else None, capture=capture, exit_delay=exit_delay)
        trades.extend(rows)
        gross = [a + b for a, b in zip(gross, gains)]
        fees = [a + b for a, b in zip(fees, charges)]
        skips += skip
        overnight += night
        intraday += day
        if capture:
            for key, count in held.items():
                exposures[key] += count
    n = len(streams)
    return trades, [g / n for g in gross], [f / n for f in fees], exposures, skips, overnight / n, intraday / n


def _totals(run):
    return sum(run[1]) - sum(run[2])


def _completion(run):
    return [row for row in run[0] if row.status == "FILLED"]


def _concurrency(trades):
    changes = defaultdict(int)
    for t in trades:
        changes[t.entry] += 1
        changes[t.exit] -= 1
    maximum = current = 0
    for i in sorted(changes):
        current += changes[i]
        maximum = max(maximum, current)
    return maximum


def _exit_grid(family, days, raw, series, streams):
    exits = {}
    terminal = len(days) - 1
    for j, slot in enumerate(SLOTS[family]):
        for symbol in slot:
            sell_at = terminal
            reported = terminal
            next_valid = [terminal] * (terminal + 1)
            for i in range(terminal - 1, 0, -1):
                expiry = next_valid[min(terminal, i + 10)]
                exits[j, symbol, i] = min(reported, expiry) if family == PAIR else reported
                value = streams[j][i-1]
                valid_open = _trade_open(raw, series, symbol, days, i) is not None
                if valid_open:
                    sell_at = i
                next_valid[i] = sell_at
                if value is not None and (
                    (not value) if family == ONID else (value >= 0 if symbol == slot[0] else value <= 0)
                ):
                    reported = sell_at
    return exits


def _random_plan(rng, family, days, raw, series, trades, exits):
    groups = defaultdict(list)
    for trade in trades:
        groups[trade.entry].append(trade)
    if family == ONID:
        groups = {i: [trade] for i, trade in enumerate(trades)}
    plans = [{} for _ in SLOTS[family]]
    occupied = [set() for _ in plans]
    # Reserve each slot through the exit found by the strategy's own rule.
    for group in groups.values():
        for _ in range(100):
            i = rng.randrange(1, len(days) - 1)
            if all(_trade_open(raw, series, t.symbol, days, i) is not None
                   and not occupied[t.slot].intersection(range(i, exits[t.slot, t.symbol, i] + 1))
                   for t in group):
                for t in group:
                    plans[t.slot][i] = t.symbol
                    occupied[t.slot].update(range(i, exits[t.slot, t.symbol, i] + 1))
                break
        else:
            return None
    return plans


def _circular_signals(rng, family, days, raw, streams):
    offset = rng.randint(20, len(days) - 20) if family == PAIR else None
    moved = []
    eligible = missing = 0
    for slot, stream in zip(SLOTS[family], streams):
        k = offset if family == PAIR else rng.randint(20, len(days) - 20)
        adjusted = stream[-k:] + stream[:-k]
        for i, (day, value) in enumerate(zip(days, adjusted)):
            if value is not None:
                eligible += 1
                if any(day not in raw[symbol] for symbol in slot):
                    adjusted[i] = None
                    missing += 1
        moved.append(adjusted)
    return None if missing > .05 * eligible else moved


def _nulls(family, days, raw, series, streams, setting, observed, *, limits=(200, 1000)):
    actual = _completion(observed)
    distribution = Counter((t.slot, t.symbol) for t in actual)
    exposure = _concurrency(actual)
    exits = _exit_grid(family, days, raw, series, streams)
    rng = Random(SEED)
    output = {}
    for mode, count in zip(("random", "circular"), limits):
        accepted = []
        cluster_counts = []
        attempts = 0
        if not actual or len(days) <= 40:
            output[mode] = {"valid": 0, "attempts": 0, "p95": None}
            continue
        while len(accepted) < count and attempts < count * 2:
            attempts += 1
            if mode == "random":
                plans = _random_plan(rng, family, days, raw, series, actual, exits)
                if plans is None:
                    continue
                run = _simulate(family, days, raw, series, streams, setting, plans=plans, capture=False)
                fills = _completion(run)
                if Counter((t.slot, t.symbol) for t in fills) != distribution or _concurrency(fills) != exposure:
                    continue
            else:
                moved = _circular_signals(rng, family, days, raw, streams)
                if moved is None:
                    continue
                run = _simulate(family, days, raw, series, moved, setting, capture=False)
            if family == PAIR:
                cluster_counts.append(_cluster(_completion(run), len(streams))["count"])
            accepted.append(_totals(run))
        accepted.sort()
        output[mode] = {"valid": len(accepted), "attempts": attempts,
                        "p95": accepted[(95 * count + 99)//100-1] if len(accepted) == count else None}
        if cluster_counts:
            output[mode]["cluster_count_range"] = (min(cluster_counts), max(cluster_counts))
    return output


def _vol_nulls(family, days, raw, series, streams, setting, observed):
    rng = Random(SEED)
    concurrency = _concurrency(observed[0])
    completed = _completion(observed)
    counts = Counter(t.slot for t in observed[0])
    durations = defaultdict(list)
    for t in completed:
        durations[t.slot].append(t.exit - t.entry)
    valid = [[_trade_open(raw, series, symbol, days, i) is not None for i in range(len(days))]
             for (symbol,) in SLOTS[VOL]]
    exits = [volstate.exit_dates(stream, opens, setting[1])
             for stream, opens in zip(streams, valid)]
    output = {}
    for mode, target in (("random", 200), ("circular", 1000), ("fixed_period", 200)):
        samples = []
        attempts = 0
        while len(samples) < target and attempts < target * 2:
            attempts += 1
            if mode == "circular":
                shifted = volstate.shift(rng, streams)
                if shifted is None:
                    continue
                run = _simulate(family, days, raw, series, shifted, setting, capture=False)
            else:
                plans = [volstate.place_slot(
                    rng, stream, opens, exit_at,
                    durations=durations[j] if mode == "fixed_period" else None,
                    count=counts[j])
                    for j, (stream, opens, exit_at) in enumerate(zip(streams, valid, exits))]
                if any(plan is None for plan in plans):
                    continue
                run = _simulate(family, days, raw, series, streams, setting,
                                plans=plans, capture=False)
                maximum = _concurrency(run[0])
                if mode == "random":
                    if maximum != concurrency or Counter(t.slot for t in run[0]) != counts:
                        continue
                elif maximum > concurrency or Counter(
                    (t.slot, t.exit - t.entry) for t in _completion(run)
                ) != Counter((t.slot, t.exit - t.entry) for t in completed):
                    continue
            samples.append(_totals(run))
        samples.sort()
        output[mode] = {"valid": len(samples), "attempts": attempts,
                        "invalid": attempts - len(samples),
                        "p95": samples[(95 * target + 99)//100-1] if len(samples) == target else None}
    return output


def _cluster(trades, slots):
    groups = {}
    for t in sorted(trades, key=lambda row: (row.symbol, row.entry)):
        intervals = groups.setdefault(t.symbol, [])
        if intervals and t.entry < intervals[-1][0]:
            end, pnl = intervals[-1]
            intervals[-1] = max(end, t.exit), pnl + t.net / slots
        else:
            intervals.append((t.exit, t.net / slots))
    pnls = [pnl for intervals in groups.values() for _, pnl in intervals]
    wins, losses = [p for p in pnls if p > 0], [-p for p in pnls if p <= 0]
    positive_loss = any(losses)
    return {"count": len(pnls), "wilson": wilson_lower(len(wins), len(pnls)),
            "breakeven": mean(losses) / (mean(wins) + mean(losses))
            if wins and positive_loss else None}


def _worse(a, b):
    return min(a, b) if a is not None and b is not None else None


def _edge(family, setting):
    w, f = setting
    if family == VOL:
        return w in (10, 60) or f != .7
    return w in (20, 120) or f != 2 if family == PAIR else w in (5, 60)


def _benchmark(series, days, gross, costs):
    close = [series["SPY"][d].total_close for d in days]
    bench = [0.] + [b / a - 1 for a, b in zip(close, close[1:])]
    nav, relative_gross, turnover, daily_net = 1., [], [], []
    for gain, fee in zip(gross, costs):
        if nav <= 0:
            raise RunInvalid("RUN_INVALID")
        relative_gross.append(gain / nav)
        turnover.append(fee / (.002 * nav))
        daily_net.append((gain - fee) / nav)
        nav += gain - fee
    return evaluate(days, relative_gross, bench, turnover, market="US"), daily_net


def _exposure_report(exposures, days, slots):
    grouped = defaultdict(list)
    for (symbol, _), count in exposures.items():
        grouped[symbol].append(count)
    return {symbol: {"mean": sum(values) / (days * slots), "max": max(values) / slots}
            for symbol, values in sorted(grouped.items())}


def _setting(family, days, raw, series, setting):
    streams = signals(family, days, series, setting)
    base = _simulate(family, days, raw, series, streams, setting)
    filled = _completion(base)
    all_stats = trade_metrics([t.net for t in base[0]])
    done_stats = trade_metrics([t.net for t in filled])
    edge = _edge(family, setting)
    pf = _worse(all_stats.profit_factor, done_stats.profit_factor)
    ev = _worse(all_stats.expectancy_bps, done_stats.expectancy_bps)
    net = _totals(base)
    benchmark, daily_net = _benchmark(series, days, base[1], base[2])
    result = {"setting": setting, "edge": edge, "trades": len(filled),
              "end_fail": len(base[0]) - len(filled), "pf": pf, "expectancy_bps": ev,
              "metrics_all": asdict(all_stats), "metrics_filled": asdict(done_stats),
              "net": net, "benchmark": benchmark, "daily_net": daily_net,
              "ledger": [{**asdict(t), "entry_date": days[t.entry].isoformat(),
                          "exit_date": days[t.exit].isoformat()} for t in base[0]],
              "exposure": _exposure_report(base[3], len(days), len(streams))}
    if family == ONID:
        result["held_return"] = {"overnight": base[5], "intraday": base[6]}
    if family == PAIR:
        result["cluster"] = _cluster(filled, len(streams))
    result["stress"] = {"double": _totals(_simulate(family, days, raw, series, streams,
                                                   setting, cost=FEE*2, capture=False)),
                        "delay": _totals(_simulate(family, days, raw, series, streams,
                                                  setting, delay=1, capture=False))}
    if family == VOL:
        result["stress"]["entry_exit_delay"] = _totals(
            _simulate(family, days, raw, series, streams, setting, delay=1, exit_delay=1, capture=False))
        result["symbol_expectancy_bps"] = {
            symbol: trade_metrics([t.net for t in filled if t.symbol == symbol]).expectancy_bps
            for (symbol,) in SLOTS[VOL]
        }
    return result, streams, base


def _discard(rows):
    if any(row.get("invalid") or row["end_fail"] / max(1, len(row["ledger"])) > .05 for row in rows):
        return "X5"
    if all(row["trades"] < 200 for row in rows):
        return "X1"
    if not any(not row["edge"] and (row["pf"] or 0) >= 1.3 and
               (row["expectancy_bps"] or 0) >= 30 for row in rows):
        return "X2"
    eligible = [row for row in rows if not row["edge"] and (row["pf"] or 0) >= 1.3
                and (row["expectancy_bps"] or 0) >= 30]
    sturdy = [row for row in eligible if min(row["stress"].values()) > 0]
    if not sturdy:
        return "X3"
    def contradicted(row):
        if row.get("plateau") is not None and row["plateau"] < .7:
            return True
        return any(check["p95"] is not None and row["net"] <= check["p95"]
                   for name, check in row.get("nulls", {}).items() if name != "fixed_period")
    return "X4" if all(contradicted(row) for row in sturdy) else None


def _qualifies(row):
    if row["trades"] < 200 or (row["plateau"] or 0) < .7:
        return False
    stats = row["metrics_filled"]
    lower, breakeven = stats["wilson_lower_95"], stats["breakeven_win_rate"]
    if lower is None or breakeven is None or lower <= breakeven:
        return False
    cluster = row.get("cluster")
    if cluster and (cluster["wilson"] is None or cluster["breakeven"] is None
                    or cluster["wilson"] <= cluster["breakeven"]):
        return False
    if any(check["p95"] is None or row["net"] <= check["p95"]
           for name, check in row["nulls"].items() if name != "fixed_period"):
        return False
    annual = row["benchmark"]["annual"]
    contribution = row["benchmark"]["profit_concentration"]["largest_year_share"]
    return (contribution is not None and contribution < .5
            and all(year in annual and annual[year]["excess"] >= 0 for year in (2008, 2018)))


def _missing_price(bar):
    return bar is None or _price(bar.open) is None or _price(bar.close) is None


def _missing_coverage(family, days, raw, setting):
    first = {symbol: next((i for i, day in enumerate(days) if day in bars), len(days))
             for symbol, bars in raw.items()}
    start = {}
    for slot in SLOTS[family]:
        warmup = setting[0] + (252 if family in {ONID, VOL} else 0)
        after = max(first[symbol] for symbol in slot) + warmup
        for symbol in slot:
            start[symbol] = min(start.get(symbol, len(days)), after)
    denominator = sum(len(days) - offset for offset in start.values())
    missing = sum(_missing_price(raw[symbol].get(day)) for symbol, offset in start.items()
                  for day in days[offset:])
    return {"numerator": missing, "denominator": denominator}


def select_candidates(results):
    """Select at most one setting per family after comparing aligned TRAIN returns."""
    if not results or not set(results) <= set(SLOTS):
        raise ValueError("known families required")
    sessions = next(iter(results.values()))["sessions"]
    if any(result["sessions"] != sessions for result in results.values()):
        raise ValueError("same TRAIN grid required")
    selected = {}
    comparisons = []
    candidates = sorted(
        (row for result in results.values() for row in result["candidates"]),
        key=lambda row: (-row["net"], row["family"], row["setting"]),
    )
    for row in candidates:
        if row["family"] in selected:
            continue
        for prior in selected.values():
            try:
                coefficient = correlation(row["daily_net"], prior["daily_net"])
            except (ValueError, ZeroDivisionError):
                coefficient = None
            comparisons.append({"left": (row["family"], row["setting"]),
                                "right": (prior["family"], prior["setting"]),
                                "correlation": coefficient})
            if coefficient is None or not isfinite(coefficient) or coefficient >= .5:
                break
        else:
            selected[row["family"]] = row
    return {"selected": {family: row["setting"] for family, row in selected.items()},
            "comparisons": comparisons}


def run_family(family, days, raw, *, end_ms):
    end = _cutoff_day(end_ms)
    days = tuple(days)
    if (set(raw) != required_symbols(family) or len(days) < 2 or
            tuple(sorted(set(days))) != days or days[-1] > end or
            any(not set(bars) <= set(days) for bars in raw.values())):
        raise ValueError("invalid TRAIN panel or calendar")
    series = {symbol: total_return_prices(days, bars, end_ms=end_ms,
                                         split_basis="already_adjusted")
              for symbol, bars in raw.items()}
    rows, contexts = [], []
    for setting in GRIDS[family]:
        coverage = _missing_coverage(family, days, raw, setting)
        try:
            if coverage["numerator"]:
                raise RunInvalid("RUN_INVALID")
            row, streams, base = _setting(family, days, raw, series, setting)
            contexts.append((streams, base))
        except RunInvalid:
            row = {"setting": setting, "invalid": "RUN_INVALID"}
            contexts.append(None)
        row["missing_symbol_days"] = coverage
        rows.append(row)
    # Shortest warmup gives the union of assessed symbol-days across the grid.
    family_coverage = rows[0]["missing_symbol_days"]
    if any(row.get("invalid") for row in rows):
        return {"family": family, "discard": "X5", "rows": rows,
                "sessions": days, "candidates": [], "freeze_candidate": None,
                "missing_symbol_days": family_coverage}

    returns = {row["setting"]: row["net"] for row in rows}
    for row, (streams, base) in zip(rows, contexts):
        row["plateau"] = plateau(row["setting"], GRIDS[family], returns,
                                 numeric_axes=(0,) if family == ONID else (0, 1))
        # X2–X3 elimination is fixed before the nulls are run.
        if (not row["edge"] and (row["pf"] or 0) >= 1.3 and
                (row["expectancy_bps"] or 0) >= 30 and min(row["stress"].values()) > 0):
            null_runner = _vol_nulls if family == VOL else _nulls
            row["nulls"] = null_runner(family, days, raw, series, streams, row["setting"], base)
    discard = _discard(rows)
    candidates = [row for row in rows if "nulls" in row and _qualifies(row)] if discard is None else []
    return {"family": family, "discard": discard, "rows": rows, "sessions": days,
            "candidates": [{**row, "family": family} for row in candidates],
            "freeze_candidate": None, "missing_symbol_days": family_coverage,
            "bear_period_2018_end": TRAIN_END.isoformat()}


def _json_value(value):
    if isinstance(value, dict):
        return {str(k): _json_value(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if isinstance(value, float) and not isfinite(value):
        return None
    if isinstance(value, date):
        return value.isoformat()
    return value


def encode_ledger(result, code_sha):
    family = result["family"]
    rows = result["rows"]
    if len(rows) != 12 or tuple(row["setting"] for row in rows) != GRIDS[family]:
        raise ValueError("invalid fixed 12-row batch")
    payload = io.StringIO(newline="")
    writer = csv.writer(payload, lineterminator="\n")
    stamp = datetime.now(timezone.utc).isoformat()
    for i, row in enumerate(rows, 1):
        params = json.dumps(row["setting"])
        metrics = {k: v for k, v in row.items() if k not in {"ledger", "daily_net"}}
        metrics.update(input_sha256=DIGEST, family_discard=result["discard"])
        writer.writerow((f"{family}-{i:02d}", family, "us", stamp, params,
                         hashlib.sha256(params.encode()).hexdigest(), code_sha,
                         "1993-01-29..2018-10-26", json.dumps(_json_value(metrics), allow_nan=False),
                         "", "TRAIN_ONLY"))
    return payload.getvalue().encode()


def code_sha256():
    here = Path(__file__).resolve().parent
    sources = [here / name for name in (
        "us_fast_train.py", "us_fast_v3_prices.py", "us_volstate_v1.py",
        "etf_train_evaluation.py",
        "kr_slot_train.py", "metrics.py", "research_paths.py", "ledger_writer_lock.py",
        "PREREG_US_FAST_V3_ERRATUM_20261202.md",
    )]
    return hashlib.sha256(b"".join(hashlib.sha256(path.read_bytes()).digest()
                                 for path in sources)).hexdigest()


def execute_approved(family, *, code_sha, static_approved, code_approved, qa_symbols):
    """Run one independently approved family under the existing ledger lock."""
    if static_approved is not True or code_approved is not True or code_sha != code_sha256():
        raise ValueError("review approval and exact code digest required")
    if set(qa_symbols) != required_symbols(family):
        raise ValueError("complete independent QA required")
    _documents(family)
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    marker = require_within_trading_data(root / PANEL.parent / f".{family}.attempted")
    from ledger_writer_lock import open_locked_append_fd

    fd = open_locked_append_fd(nonblocking=True)
    try:
        guard = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(guard, "w") as stream:
            stream.write(code_sha + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        days, raw = load_inputs(family, end_ms=TRAIN_END_MS, qa_symbols=qa_symbols)
        result = run_family(family, days, raw, end_ms=TRAIN_END_MS)
        if code_sha != code_sha256():
            raise ValueError("code drift")
        data = encode_ledger(result, code_sha)
        if os.write(fd, data) != len(data):
            raise OSError("UNCERTAIN_LEDGER_APPEND")
        os.fsync(fd)
        return result
    finally:
        os.close(fd)
