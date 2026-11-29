"""Shared TRAIN-only simulator for Korean multi-slot ETF preregistrations."""

from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from math import floor, isfinite
import os
from pathlib import Path
from typing import Callable, Literal, Mapping, Sequence

from etf_train_evaluation import TRAIN_END, TRAIN_END_MS, load_train_panel
from research_paths import require_trading_data_dir, require_within_trading_data

KR_PANEL = Path("cache/orderblock/train_split/2018-10-26/kr_design_etf.parquet")
BUY_RATE = 6.5 / 10_000
SELL_RATE = 24.5 / 10_000


def _cutoff_day(end_ms: int) -> date:
    if type(end_ms) is not int or not 0 <= end_ms <= TRAIN_END_MS:
        raise ValueError("end_ms must be at or before the TRAIN cutoff")
    return datetime.fromtimestamp(end_ms / 1000, tz=timezone.utc).date()


def load_kr_train(*, end_ms: int, approved_symbols: frozenset[str]):
    """Load only the fixed codex1-approved derived ETF panel."""
    cutoff = _cutoff_day(end_ms)
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if not approved_symbols:
        raise ValueError("QA-approved symbols are required")
    path = require_within_trading_data(root / KR_PANEL)
    table = load_train_panel(path, end_ms=end_ms)
    rows = table.select(["date", "code", "open", "close"]).to_pylist()
    panel = {}
    for row in rows:
        day, symbol = row["date"], row["code"]
        day = day.date() if isinstance(day, datetime) else day
        if type(day) is not date or day > cutoff:
            raise ValueError("invalid date in the TRAIN panel")
        if symbol not in approved_symbols:
            continue
        bars = panel.setdefault(day, {})
        if symbol in bars:
            raise ValueError("duplicate symbol and session")
        bars[symbol] = Bar(row["open"], row["close"])
    observed = {symbol for bars in panel.values() for symbol in bars}
    if observed != approved_symbols:
        raise ValueError("approved symbol is absent from the TRAIN panel")
    return panel


@dataclass(frozen=True)
class Bar:
    open: float | None
    close: float | None


@dataclass(frozen=True)
class Rules:
    slots: int
    frequency: Literal["weekly", "monthly"]
    failure: Literal["drop", "retry"]
    cash: Literal["scale", "skip"]
    tie_order: tuple[str, ...]
    supersede_pending: bool
    max_open_gap: float | None = None

    def __post_init__(self):
        if type(self.slots) is not int or self.slots < 1:
            raise ValueError("slots must be a positive integer")
        if self.frequency not in ("weekly", "monthly") or self.failure not in ("drop", "retry"):
            raise ValueError("unknown schedule or failure policy")
        if self.cash not in ("scale", "skip") or type(self.supersede_pending) is not bool:
            raise ValueError("unknown cash or pending-signal policy")
        if self.max_open_gap is not None and (
                not isfinite(self.max_open_gap) or not 0 <= self.max_open_gap < 1):
            raise ValueError("max_open_gap must be a fraction in [0, 1)")
        if not self.tie_order or len(set(self.tie_order)) != len(self.tie_order):
            raise ValueError("tie_order must list distinct eligible symbols")


@dataclass(frozen=True)
class Fill:
    day: date
    signal_day: date
    slot: int
    symbol: str
    side: Literal["buy", "sell"]
    shares: int
    price: float
    fee: float
    net_return: float | None = None


@dataclass(frozen=True)
class Failure:
    day: date
    signal_day: date
    slot: int
    symbol: str
    reason: Literal["open", "cash", "gap", "occupied"]


@dataclass(frozen=True)
class Result:
    fills: tuple[Fill, ...]
    failures: tuple[Failure, ...]
    equity: tuple[tuple[date, float], ...]
    cash: float
    holdings: tuple[str | None, ...]
    pending: tuple[tuple[int, date, str | None], ...]

    @property
    def closed_trades(self) -> int:
        return sum(fill.side == "sell" for fill in self.fills)


@dataclass(frozen=True)
class _Position:
    symbol: str
    shares: int
    entry_price: float
    mark: float


@dataclass(frozen=True)
class _Target:
    day: date
    symbol: str | None
    notional: float


def _period(day: date, frequency: str):
    return tuple(day.isocalendar()[:2]) if frequency == "weekly" else (day.year, day.month)


def _price(value):
    return value if value is not None and isfinite(value) and value > 0 else None


def _assign(scores, positions, rules):
    preference = {symbol: index for index, symbol in enumerate(rules.tie_order)}
    if any(symbol not in preference or not isfinite(score) for symbol, score in scores.items()):
        raise ValueError("signal includes a noneligible symbol or nonfinite score")
    selected = sorted(scores, key=lambda symbol: (-scores[symbol], preference[symbol]))[:rules.slots]
    retained = {p.symbol for p in positions if p is not None and p.symbol in selected}
    remaining = iter(symbol for symbol in selected if symbol not in retained)
    return [p.symbol if p is not None and p.symbol in retained else next(remaining, None)
            for p in positions]


class _Book:
    def __init__(self, cash, rules):
        self.cash = cash
        self.rules = rules
        self.positions = [None] * rules.slots
        self.pending = {}
        self.fills = []
        self.failures = []

    def _failure(self, day, slot, symbol, reason):
        self.failures.append(Failure(day, self.pending[slot].day, slot, symbol, reason))
        if self.rules.failure == "drop":
            del self.pending[slot]

    def _sell(self, day, slot, price):
        position = self.positions[slot]
        fee = position.shares * price * SELL_RATE
        self.cash += position.shares * price - fee
        gross = price / position.entry_price - 1
        net = gross - BUY_RATE - fee / (position.shares * position.entry_price)
        self.fills.append(Fill(day, self.pending[slot].day, slot, position.symbol, "sell",
                               position.shares, price, fee, net))
        self.positions[slot] = None

    def _buy(self, day, slot, target, price):
        all_in = price * (1 + BUY_RATE)
        desired = floor(target.notional / all_in)
        shares = min(desired, floor(self.cash / all_in)) if self.rules.cash == "scale" else desired
        total = shares * all_in
        if shares < 1 or total > self.cash:
            self._failure(day, slot, target.symbol, "cash")
            return
        self.cash -= total
        self.positions[slot] = _Position(target.symbol, shares, price, price)
        self.fills.append(Fill(day, target.day, slot, target.symbol, "buy",
                               shares, price, shares * price * BUY_RATE))
        del self.pending[slot]

    def _open_price(self, symbol, bars, previous):
        bar = bars.get(symbol)
        price = _price(bar.open) if bar is not None else None
        if price is None:
            return None, "open"
        limit = self.rules.max_open_gap
        if limit is not None:
            base = previous.get(symbol)
            if base is None or not base * (1 - limit) <= price <= base * (1 + limit):
                return None, "gap"
        return price, None

    def execute_open(self, day, bars, previous):
        blocked = set()
        for slot, target in sorted(self.pending.items()):
            position = self.positions[slot]
            if position is None or position.symbol == target.symbol:
                continue
            price, failure = self._open_price(position.symbol, bars, previous)
            if failure:
                self._failure(day, slot, position.symbol, failure)
                blocked.add(slot)
            else:
                self._sell(day, slot, price)
        held = {p.symbol for p in self.positions if p is not None}
        for slot, target in sorted(self.pending.items()):
            if slot in blocked:
                continue
            position = self.positions[slot]
            if target.symbol is None or (position and position.symbol == target.symbol):
                del self.pending[slot]
                continue
            if target.symbol in held:
                self._failure(day, slot, target.symbol, "occupied")
                continue
            price, failure = self._open_price(target.symbol, bars, previous)
            if failure:
                self._failure(day, slot, target.symbol, failure)
            else:
                self._buy(day, slot, target, price)
                if self.positions[slot] is not None:
                    held.add(target.symbol)

    def mark_close(self, bars):
        for slot, position in enumerate(self.positions):
            if position is None:
                continue
            bar = bars.get(position.symbol)
            close = _price(bar.close) if bar is not None else None
            if close is not None:
                self.positions[slot] = replace(position, mark=close)
        return self.cash + sum(p.shares * p.mark for p in self.positions if p is not None)

    def signal(self, day, scores, equity):
        if self.pending and not self.rules.supersede_pending:
            return
        targets = _assign(scores, self.positions, self.rules)
        self.pending = {slot: _Target(day, symbol, equity / self.rules.slots)
                        for slot, symbol in enumerate(targets)}


Signal = Callable[[Sequence[tuple[date, Mapping[str, float]]]], Mapping[str, float]]


def simulate_kr_train(sessions, panel, signal: Signal, *, end_ms: int, rules: Rules,
                      initial_cash: float) -> Result:
    """Run a fixed calendar, close-only signals and next-session open fills.

    A final partial period emits no signal. Open holdings remain marked, with
    completed trades counted only on actual exits. Input bars may be missing.
    """
    cutoff = _cutoff_day(end_ms)
    sessions = tuple(sessions)
    if (not sessions or any(type(day) is not date or day > min(cutoff, TRAIN_END) for day in sessions)
            or any(a >= b for a, b in zip(sessions, sessions[1:]))):
        raise ValueError("sessions must be ordered, unique and within TRAIN")
    if not set(panel) <= set(sessions):
        raise ValueError("panel includes a session outside the supplied calendar")
    if not isfinite(initial_cash) or initial_cash <= 0:
        raise ValueError("initial_cash must be positive")
    book = _Book(initial_cash, rules)
    history, equity = [], []
    for day, next_day in zip(sessions, (*sessions[1:], None)):
        bars = panel.get(day, {})
        book.execute_open(day, bars, history[-1][1] if history else {})
        mark = book.mark_close(bars)
        equity.append((day, mark))
        closes = {symbol: value for symbol, bar in bars.items()
                  if symbol in rules.tie_order and (value := _price(bar.close)) is not None}
        history.append((day, closes))
        if next_day is not None and _period(day, rules.frequency) != _period(next_day, rules.frequency):
            # Copy each historical mapping before giving caller code access.
            book.signal(day, signal(tuple((d, dict(prices)) for d, prices in history)), mark)
    return Result(tuple(book.fills), tuple(book.failures), tuple(equity), book.cash,
                  tuple(p.symbol if p else None for p in book.positions),
                  tuple((i, t.day, t.symbol) for i, t in sorted(book.pending.items())))
