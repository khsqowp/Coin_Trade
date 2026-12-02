"""In-memory TRAIN engine for pre-open signals and regular-session fills.

Callers supply the approved TRAIN bars and the timestamp when each signal was
available. This module performs no file I/O. An observed opening-auction print
cannot generate a signal and also serve as that signal's fill.
"""

from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from typing import Literal, Mapping, Sequence

from kr_slot_train import Bar, BUY_RATE, SELL_RATE, _cutoff_day, _price
from metrics import trade_metrics


@dataclass(frozen=True)
class Session:
    day: date
    opens: datetime
    closes: datetime


@dataclass(frozen=True)
class EntrySignal:
    symbol: str
    session: date
    known_at: datetime


@dataclass(frozen=True)
class Trade:
    signal: EntrySignal
    status: Literal["completed", "missing_entry", "missing_exit", "end_censored",
                    "overlapping_position"]
    entry_price: float | None = None
    exit_session: date | None = None
    exit_price: float | None = None
    gross_return: float | None = None
    entry_cost: float | None = None
    exit_cost: float | None = None
    net_return: float | None = None

    def ledger_row(self) -> dict:
        """Serialize one signal result for caller-owned per-batch output."""
        return {
            "symbol": self.signal.symbol,
            "signal_known_at": self.signal.known_at.isoformat(),
            "entry_session": self.signal.session.isoformat(),
            "exit_session": self.exit_session.isoformat() if self.exit_session else None,
            "status": self.status,
            "entry_price": self.entry_price,
            "exit_price": self.exit_price,
            "gross_return": self.gross_return,
            "entry_cost": self.entry_cost,
            "exit_cost": self.exit_cost,
            "net_return": self.net_return,
        }


@dataclass(frozen=True)
class Result:
    outcomes: tuple[Trade, ...]
    trade_count: int
    profit_factor: float | None
    profit_factor_status: Literal["finite", "no_losses", "undefined"]
    expectancy_bps: float | None

    def ledger_rows(self) -> list[dict]:
        return [outcome.ledger_row() for outcome in self.outcomes]


def _aware(value):
    return isinstance(value, datetime) and value.utcoffset() is not None


def _validate(sessions, panel, signals, cutoff):
    if not sessions:
        raise ValueError("TRAIN calendar is empty")
    session_index = {}
    previous = None
    for index, session in enumerate(sessions):
        if (type(session.day) is not date or session.day > cutoff
                or not _aware(session.opens) or not _aware(session.closes)
                or session.opens.date() != session.day or session.closes.date() != session.day
                or session.opens >= session.closes
                or (previous is not None and
                    (previous.day >= session.day or previous.closes >= session.opens))):
            raise ValueError("calendar must contain ordered regular sessions within TRAIN")
        session_index[session.day] = index
        previous = session
    if not set(panel) <= session_index.keys():
        raise ValueError("bar dates must be in the TRAIN calendar")
    seen = set()
    for signal in signals:
        if not signal.symbol or signal.session not in session_index or not _aware(signal.known_at):
            raise ValueError("invalid entry signal")
        session = sessions[session_index[signal.session]]
        if signal.known_at >= session.opens:
            raise ValueError("signal must be known strictly before its entry open")
        key = (signal.session, signal.symbol)
        if key in seen:
            raise ValueError("duplicate signal for symbol and session")
        seen.add(key)
    return session_index


def _execute(panel, session, following, signal, exit_at, buy_rate, sell_rate):
    bar = panel.get(session.day, {}).get(signal.symbol)
    entry = _price(bar.open) if bar is not None else None
    if entry is None:
        return Trade(signal, "missing_entry")
    if exit_at == "next_open" and following is None:
        return Trade(signal, "end_censored", entry_price=entry, entry_cost=buy_rate)

    if exit_at == "same_close":
        exit_day, raw_exit = session.day, bar.close
    else:
        exit_day = following.day
        next_bar = panel.get(exit_day, {}).get(signal.symbol)
        raw_exit = next_bar.open if next_bar is not None else None
    price = _price(raw_exit)
    if price is None:
        return Trade(signal, "missing_exit", entry_price=entry, exit_session=exit_day,
                     entry_cost=buy_rate)
    ratio = price / entry
    gross = ratio - 1
    exit_cost = ratio * sell_rate
    return Trade(signal, "completed", entry, exit_day, price, gross, buy_rate, exit_cost,
                 gross - buy_rate - exit_cost)


def run_kr_gap_train(
    sessions: Sequence[Session],
    panel: Mapping[date, Mapping[str, Bar]],
    signals: Sequence[EntrySignal],
    *,
    end_ms: int,
    exit_at: Literal["same_close", "next_open"],
    buy_rate: float = BUY_RATE,
    sell_rate: float = SELL_RATE,
) -> Result:
    """Evaluate independent unit-notional trades at TRAIN execution prices.

    A scheduled exit without a price is unresolved, blocks reuse of that symbol
    and is excluded from the completed-trade metrics. A caller must report it.
    Costs are assessed on each side's executed notional and normalized to entry.
    """
    cutoff = _cutoff_day(end_ms)
    if exit_at not in ("same_close", "next_open"):
        raise ValueError("unsupported exit rule")
    if any(not isfinite(rate) or not 0 <= rate < 1 for rate in (buy_rate, sell_rate)):
        raise ValueError("invalid execution cost")
    calendar, entries = tuple(sessions), tuple(signals)
    index = _validate(calendar, panel, entries, cutoff)
    outcomes, unresolved = [], set()
    for signal in sorted(entries, key=lambda row: (row.session, row.symbol)):
        if signal.symbol in unresolved:
            outcomes.append(Trade(signal, "overlapping_position"))
            continue
        position = index[signal.session]
        following = calendar[position + 1] if position + 1 < len(calendar) else None
        trade = _execute(panel, calendar[position], following, signal, exit_at, buy_rate, sell_rate)
        outcomes.append(trade)
        if trade.status in ("missing_exit", "end_censored"):
            unresolved.add(signal.symbol)

    metrics = trade_metrics([row.net_return for row in outcomes if row.net_return is not None])
    pf = metrics.profit_factor
    if pf is None:
        status = "undefined"
    elif not isfinite(pf):
        pf, status = None, "no_losses"
    else:
        status = "finite"
    return Result(tuple(outcomes), metrics.count, pf, status, metrics.expectancy_bps)
