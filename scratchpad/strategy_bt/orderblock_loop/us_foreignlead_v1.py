"""Frozen US-FOREIGNLEAD-V1 TRAIN-only runner."""

import argparse
from collections import Counter
import csv
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
import hashlib
from itertools import groupby
import json
from math import isfinite, sqrt
import os
from pathlib import Path
from random import Random
from statistics import correlation, mean, stdev

from etf_train_evaluation import TRAIN_END, TRAIN_END_MS
from ledger_writer_lock import open_locked_append_fd
from metrics import trade_metrics
from research_paths import (
    create_exclusive_data_file, require_trading_data_dir, require_within_repository,
    require_within_trading_data,
)
from us_fast_v3_prices import RawBar, plateau, total_return_prices


FAMILY = "US-FOREIGNLEAD-V1"
HERE = Path(__file__).resolve().parent
DOC = "PREREG_US_FOREIGNLEAD_V1_20261204.md"
FIXED = "PREREG_US_FOREIGNLEAD_V1_FIXED_20261204.md"
DOC_SHA = "0f3fc14f1ed8e61ecad4d86d51731ece3ba76a78b1ce9e5c551b36eba59fd44f"
PANEL = Path("cache/orderblock/train_split/2018-10-26/us_design_etf.parquet")
PANEL_SHA = "3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2"
OUTPUT = Path("cache/orderblock")
START = date(2002, 7, 30)
EFA_SPLIT = date(2005, 6, 9)
SYMBOLS = ("SPY", "EFA", "IEF")
TRADED = ("SPY", "IEF")
GRID = tuple((n, q) for n in (9, 15, 25) for q in (0., .1, .2))
FIRST = 28
FEE = .001
SEED = 20261204


class InvalidRun(ValueError):
    """Input or path cannot be evaluated under the fixed contract."""


def check_metadata(rows, calendar):
    if any(type(row["date"]) is not date or row["date"] > TRAIN_END for row in rows):
        raise InvalidRun("invalid or out-of-TRAIN date")
    if any(not isinstance(row["ticker"], str) or not row["ticker"] for row in rows):
        raise InvalidRun("invalid ticker")
    days = tuple(day for day in calendar if day >= START)
    for symbol in SYMBOLS:
        observed = sorted(row["date"] for row in rows if row["ticker"] == symbol
                          and (symbol == "SPY" or row["date"] >= START))
        if tuple(observed) != (calendar if symbol == "SPY" else days):
            raise InvalidRun(f"{symbol} calendar mismatch")
    return days


def check_bars(days, raw):
    for symbol, bars in raw.items():
        if set(bars) != set(days):
            raise InvalidRun(f"{symbol} coverage mismatch")
        for i, day in enumerate(days):
            bar = bars[day]
            if any(x is None or not isfinite(x) or x <= 0 for x in (bar.open, bar.close)):
                raise InvalidRun(f"{symbol} invalid price at {day}")
            if bar.dividends is not None and (not isfinite(bar.dividends) or bar.dividends < 0):
                raise InvalidRun(f"{symbol} invalid dividend at {day}")
            if bar.capital_gains not in (None, 0):
                raise InvalidRun(f"{symbol} unsupported capital gain at {day}")
            if symbol == "EFA" and day == EFA_SPLIT:
                prior = bars[days[i - 1]].close if i else None
                if (bar.stock_splits != 3 or prior is None
                        or not all(.95 <= x / prior <= 1.05 for x in (bar.open, bar.close))):
                    raise InvalidRun("EFA split evidence mismatch")
            elif bar.stock_splits not in (None, 0, 1):
                raise InvalidRun(f"{symbol} unsupported split at {day}")


def load_inputs(path, *, end_ms):
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if path != root / PANEL or end_ms != TRAIN_END_MS:
        raise ValueError("fixed input and TRAIN cutoff required")
    path = require_within_trading_data(path)
    import exchange_calendars as calendars
    import pyarrow.parquet as parquet

    if calendars.__version__ != "4.13.4":
        raise InvalidRun("XNYS version mismatch")
    calendar = tuple(day.date() for day in calendars.get_calendar(
        "XNYS", start="1993-01-29", end=TRAIN_END.isoformat()).sessions)
    if len(calendar) != 6485:
        raise InvalidRun("XNYS session count mismatch")

    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != PANEL_SHA:
            raise InvalidRun("input digest mismatch")
        stream.seek(0)
        reader = parquet.ParquetFile(stream)
        if reader.metadata.num_rows != 51226:
            raise InvalidRun("input row count mismatch")
        rows = reader.read(columns=["date", "ticker"]).to_pylist()
        for row in rows:
            if isinstance(row["date"], datetime):
                row["date"] = row["date"].date()
        days = check_metadata(rows, calendar)
        columns = ["open", "close", "dividends", "stock_splits", "capital_gains"]
        prices = reader.read(columns=columns).to_pylist()
    raw = {symbol: {} for symbol in SYMBOLS}
    for row, price in zip(rows, prices, strict=True):
        symbol, day = row["ticker"], row["date"]
        if symbol in raw and day >= START:
            raw[symbol][day] = RawBar(**price)
    check_bars(days, raw)
    return days, raw


def forward_inputs(days, raw):
    opens, closes = {}, {}
    for symbol in TRADED:
        bars = total_return_prices(days, raw[symbol], end_ms=TRAIN_END_MS,
                                   split_basis="already_adjusted")
        opens[symbol] = tuple(bars[day].total_open for day in days)
        closes[symbol] = tuple(bars[day].total_close for day in days)
    returns = {}
    for symbol in ("SPY", "EFA"):
        bars = raw[symbol]
        returns[symbol] = (None,) + tuple(
            (bars[day].close + (bars[day].dividends or 0)) / bars[prior].close - 1
            for prior, day in zip(days, days[1:])
        )
    return opens, closes, returns


def lag_pairs(returns, w, length):
    spy, efa = returns["SPY"], returns["EFA"]
    output = {}
    for i in range(FIRST - 2, length - 2):
        end = i + 1
        start = end - w
        try:
            a = correlation(efa[start - 1:end - 1], spy[start:end])
            b = correlation(spy[start - 1:end - 1], efa[start:end])
        except ValueError as error:
            raise InvalidRun(f"SIG_SKIP at window {w}, index {i}") from error
        if not isfinite(a) or not isfinite(b):
            raise InvalidRun(f"SIG_SKIP at window {w}, index {i}")
        output[i] = a, b
    return output


def target_plan(pairs, threshold, length, delay=0):
    targets = []
    for i in range(FIRST, length - 1):
        a, b = pairs[i - 1 - delay]
        targets.append("IEF" if a - b > threshold else "SPY")
    return tuple(targets)


@dataclass
class Run:
    nav: list
    trades: list
    held: Counter

    @property
    def net(self):
        return self.nav[-1] - 1

    def exposure_signature(self):
        completed = Counter(symbol for symbol, _ in self.trades)
        # Every completed trade has exactly one charged buy and sell.
        peak = int(bool(self.held))
        return self.held, completed, completed, completed, peak


def execution_price(level, symbol, index):
    price = level[symbol][index]
    if price is None or not isfinite(price) or price <= 0:
        raise InvalidRun(f"invalid total-return execution or mark price for {symbol} at {index}")
    return price


def simulate(targets, opens, closes, *, fee=FEE, first=FIRST):
    if not targets:
        raise InvalidRun("empty evaluation")
    nav, trades = [1.0], []
    capital = 1.0
    symbol = targets[0]
    entry = execution_price(opens, symbol, first)
    for index, next_symbol in enumerate((*targets, None), first):
        if next_symbol != symbol:
            net_trade = execution_price(opens, symbol, index) / entry - 1 - 2 * fee
            capital *= 1 + net_trade
            if not isfinite(capital) or capital <= 0:
                raise InvalidRun("nonpositive or nonfinite closing NAV")
            trades.append((symbol, net_trade))
            if next_symbol is None:
                nav.append(capital)
                break
            symbol = next_symbol
            entry = execution_price(opens, symbol, index)
        mark = capital * (execution_price(closes, symbol, index) / entry - fee)
        if not isfinite(mark) or mark <= 0:
            raise InvalidRun("nonpositive or nonfinite marked NAV")
        nav.append(mark)
    return Run(nav, trades, Counter(targets))


def random_plans(targets, rng, cap):
    lengths = {asset: [] for asset in TRADED}
    order = []
    for asset, run in groupby(targets):
        order.append(asset)
        lengths[asset].append(sum(1 for _ in run))
    for _ in range(cap):
        shuffled = {}
        for asset in TRADED:
            shuffled[asset] = lengths[asset].copy()
            rng.shuffle(shuffled[asset])
        positions = {asset: iter(shuffled[asset]) for asset in TRADED}
        yield tuple(asset for asset in order for _ in range(next(positions[asset])))


def circular_plans(targets, rng, cap):
    offsets = list(range(20, len(targets) - 19))
    rng.shuffle(offsets)
    for k in offsets[:cap]:
        yield targets[-k:] + targets[:-k]


def null_result(plans, actual_targets, observed, opens, closes, *, required):
    visited = {actual_targets}
    signature = observed.exposure_signature()
    values = []
    attempts = 0
    reasons = Counter()
    for targets in plans:
        attempts += 1
        if targets in visited:
            reasons["identity" if targets == actual_targets else "duplicate"] += 1
            continue
        visited.add(targets)
        try:
            synthetic = simulate(targets, opens, closes)
        except InvalidRun:
            reasons["invalid"] += 1
            continue
        if synthetic.exposure_signature() != signature:
            reasons["exposure_or_cost"] += 1
            continue
        values.append(synthetic.net)
        if len(values) == required:
            break
    threshold = rank = None
    if len(values) == required:
        values.sort()
        position = (len(values) - 1) * .95
        i = int(position)
        threshold = values[i] + (position - i) * (values[min(i + 1, len(values) - 1)] - values[i])
        rank = (1 + sum(value >= observed.net for value in values)) / (1 + len(values))
    return dict(valid=len(values), attempts=attempts, reasons=dict(reasons), p95=threshold,
                tail_rank=rank, passes=threshold is not None and observed.net > threshold)


def finite_or_none(value):
    return value if value is not None and isfinite(value) else None


def performance(run, days):
    nav = run.nav
    returns = [b / a - 1 for a, b in zip(nav, nav[1:])]
    try:
        annualized = nav[-1] ** (252 / len(days)) - 1
    except OverflowError:
        annualized = None
    result = dict(net=run.net, cagr=finite_or_none(annualized))
    peak = 1.0
    max_loss = 0.0
    for value in nav:
        peak = max(peak, value)
        max_loss = max(max_loss, 1 - value / peak)
    sigma = stdev(returns) if len(returns) > 1 and all(map(isfinite, returns)) else 0
    sharpe = mean(returns) / sigma * sqrt(252) if sigma and isfinite(sigma) else None
    result.update(mdd=max_loss, sharpe=finite_or_none(sharpe))
    for name, key in (("annual", lambda d: str(d.year)),
                      ("half", lambda d: f"{d.year}-H{1 + (d.month > 6)}")):
        periods = {}
        for period, indexed_days in groupby(enumerate(days), lambda item: key(item[1])):
            indices = [i for i, _ in indexed_days]
            initial, final = nav[indices[0]], nav[indices[-1] + 1]
            periods[period] = dict(net=finite_or_none(final / initial - 1), change=final - initial)
        result[name] = periods
        result[f"{name}_peak_share"] = (
            finite_or_none(max(p["change"] for p in periods.values()) / run.net)
            if run.net > 0 else None
        )
    return result


def safe_net(targets, opens, closes, *, fee):
    try:
        return simulate(targets, opens, closes, fee=fee).net
    except InvalidRun:
        return None


def make_row(setting, days, pairs, opens, closes):
    length, q = len(days), setting[1]
    targets = target_plan(pairs, q, length)
    row = dict(setting=setting, base=None)
    try:
        run = simulate(targets, opens, closes)
    except InvalidRun as error:
        return row | {"reason": str(error)}
    sample = {name: finite_or_none(value) for name, value in
              asdict(trade_metrics([net for _, net in run.trades])).items()}
    if sample["average_win"] is None or sample["average_loss"] is None:
        sample.update(profit_factor=None, breakeven_win_rate=None)
    indices = range(FIRST - 1, length - 2)
    row.update(base=performance(run, days[FIRST:]), trades=sample,
               asset_sessions=dict(run.held), exposure=sum(run.held.values()) / len(targets),
               signal_means=[mean(pairs[i][0] for i in indices),
                             mean(pairs[i][1] for i in indices),
                             mean(pairs[i][0] - pairs[i][1] for i in indices)],
               cost_2x=safe_net(targets, opens, closes, fee=2 * FEE),
               delay_1=safe_net(target_plan(pairs, q, length, delay=1), opens, closes, fee=FEE))
    row["random"] = null_result(random_plans(targets, Random(SEED), 400), targets, run,
                                opens, closes, required=200)
    row["circular"] = null_result(circular_plans(targets, Random(SEED), 2000), targets, run,
                                  opens, closes, required=1000)
    return row


def positive(value):
    return value is not None and value > 0


def compare_to_spy(row, spy):
    if spy is None:
        return dict(spy_return=None, spy_mdd=None, spy_2008=None, spy_2018=None)
    base = row["base"]
    return {
        "spy_return": base["net"] >= spy["net"],
        "spy_mdd": base["mdd"] < spy["mdd"],
        **{f"spy_{year}": year in base["annual"] and year in spy["annual"]
           and base["annual"][year]["net"] is not None and spy["annual"][year]["net"] is not None
           and base["annual"][year]["net"] >= spy["annual"][year]["net"]
           for year in ("2008", "2018")},
    }


def pick_winner(rows, spy):
    if any(row["base"] is None for row in rows):
        return None, {}
    winner = max(rows, key=lambda row: row["base"]["net"])
    benchmark = compare_to_spy(winner, spy)
    returns = {row["setting"]: row["base"]["net"] for row in rows}
    flat = plateau(winner["setting"], GRID, returns, numeric_axes=(0, 1))
    sample = winner["trades"]
    peak_share = winner["base"]["annual_peak_share"]
    tests = dict(interior=winner["setting"] == GRID[4], flatness=flat is not None and flat >= .7,
                 count=sample["count"] >= 200,
                 pf=sample["profit_factor"] is not None and sample["profit_factor"] >= 1.30,
                 ev=sample["expectancy_bps"] is not None and sample["expectancy_bps"] >= 30,
                 wilson=sample["breakeven_win_rate"] is not None
                 and sample["wilson_lower_95"] > sample["breakeven_win_rate"],
                 exposure=winner["exposure"] >= .8, concentration=peak_share is not None and peak_share < .5,
                 cost=positive(winner["cost_2x"]), delay=positive(winner["delay_1"]),
                 random=winner["random"]["passes"], circular=winner["circular"]["passes"], **benchmark)
    return winner["id"], tests


def run_family(days, raw):
    opens, closes, returns = forward_inputs(days, raw)
    pairs = {w: lag_pairs(returns, w, len(days)) for w in (9, 15, 25)}
    baseline = None
    benchmark_reason = None
    try:
        benchmark_run = simulate(("SPY",) * (len(days) - FIRST - 1), opens, closes)
    except InvalidRun as error:
        benchmark_reason = str(error)
    else:
        baseline = performance(benchmark_run, days[FIRST:])
    rows = [make_row(setting, days, pairs[setting[0]], opens, closes) for setting in GRID]
    for i, row in enumerate(rows, 1):
        row["id"] = f"{FAMILY}-{i:02d}"
        if row["base"] is not None:
            row["spy_comparison"] = compare_to_spy(row, baseline)
    winner, gates = pick_winner(rows, baseline)
    return dict(rows=rows, benchmark=baseline, benchmark_reason=benchmark_reason,
                winner=winner, winner_gates=gates,
                train_comparison_pass=bool(gates) and all(gates.values()))


def bundle_sha():
    names = ("us_foreignlead_v1.py", "us_fast_v3_prices.py", "kr_slot_train.py",
             "etf_train_evaluation.py", "metrics.py", "research_paths.py",
             "ledger_writer_lock.py", DOC, FIXED)
    hashes = [hashlib.sha256(require_within_repository(HERE / name).read_bytes()).digest()
              for name in names]
    if hashes[-2].hex() != DOC_SHA:
        raise ValueError("frozen preregistration hash mismatch")
    return hashlib.sha256(b"".join(hashes)).hexdigest()


def write_artifact(path, payload):
    fd = create_exclusive_data_file(path)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())


def execute(approved_sha):
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if approved_sha != bundle_sha():
        raise ValueError("reviewed bundle hash required")
    source = require_within_trading_data(root / PANEL)
    marker = require_within_trading_data(root / OUTPUT / f".{FAMILY}.attempted")
    result_path = require_within_trading_data(root / OUTPUT / f"{FAMILY}.json")
    if not source.is_file() or result_path.exists():
        raise ValueError("fixed input unavailable or result already exists")
    fd = open_locked_append_fd(nonblocking=True)
    try:
        write_artifact(marker, approved_sha + "\n")
        try:
            days, raw = load_inputs(source, end_ms=TRAIN_END_MS)
            result = run_family(days, raw)
        except (InvalidRun, OSError, ValueError) as error:
            result = dict(rows=[dict(id=f"{FAMILY}-{i:02d}", setting=setting, base=None,
                                     reason=str(error)) for i, setting in enumerate(GRID, 1)],
                          benchmark=None, winner=None, winner_gates={}, train_comparison_pass=False)
        result.update(family=FAMILY, input_sha256=PANEL_SHA, code_sha256=approved_sha,
                      label="TRAIN_ONLY_NOT_G", regime_2022=None, candidate_correlation=None)
        if approved_sha != bundle_sha():
            raise ValueError("reviewed bundle changed during execution")
        encode = json.dumps(result, allow_nan=False, indent=2) + "\n"
        with os.fdopen(os.dup(fd), "a", encoding="utf-8", newline="") as ledger:
            writer = csv.writer(ledger, lineterminator="\n")
            stamp = datetime.now(timezone.utc).isoformat()
            for row in result["rows"]:
                params = json.dumps(row["setting"])
                writer.writerow((row["id"], FAMILY, "us", stamp, params,
                                 hashlib.sha256(params.encode()).hexdigest(), approved_sha,
                                 f"{START}..{TRAIN_END}", json.dumps(row, allow_nan=False),
                                 "", "TRAIN_ONLY_NOT_G"))
            ledger.flush()
            os.fsync(ledger.fileno())
        write_artifact(result_path, encode)
        return result_path
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--code-sha", action="store_true")
    actions.add_argument("--run-approved", metavar="SHA")
    args = parser.parse_args()
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    print(bundle_sha() if args.code_sha else execute(args.run_approved))


if __name__ == "__main__":
    main()
