"""In-memory TRAIN trade engines for three equity research families."""

from dataclasses import dataclass
from math import isfinite, log
from statistics import mean, pstdev

from kr_gap_train import _validate, run_kr_gap_train
from kr_slot_train import BUY_RATE, SELL_RATE, _cutoff_day, _price
from metrics import trade_metrics


def _result(rows):
    stats = trade_metrics([row["net_return"] for row in rows if row["status"] == "completed"])
    return {"ledger": tuple(rows), "metrics": stats}


def _row(symbol, entry_day, exit_day, entry, exit_price, *, weight=1.0,
         buy_rate=BUY_RATE, sell_rate=SELL_RATE):
    row = {"symbol": symbol, "entry": entry_day.isoformat(),
           "exit": exit_day.isoformat() if exit_day else None, "direction": weight,
           "entry_price": entry, "exit_price": exit_price, "net_return": None}
    if entry is None or exit_price is None:
        row["status"] = "missing_entry" if entry is None else "missing_exit"
        return row
    ratio = exit_price / entry
    row["status"] = "completed"
    row["gross_return"] = weight * (ratio - 1)
    row["cost"] = abs(weight) * ((buy_rate + ratio * sell_rate) if weight > 0
                                 else (sell_rate + ratio * buy_rate))
    row["net_return"] = row["gross_return"] - row["cost"]
    return row


def _value(panel, day, symbol, field):
    bar = panel.get(day, {}).get(symbol)
    return _price(getattr(bar, field)) if bar else None


def run_overnight_intraday(sessions, panel, symbol, *, end_ms):
    """Separate close-to-next-open and open-to-close, with fees on both legs."""
    days = tuple(sessions)
    _validate(days, panel, (), _cutoff_day(end_ms))
    intraday, overnight = [], []
    for i, session in enumerate(days):
        day = session.day
        intraday.append(_row(symbol, day, day, _value(panel, day, symbol, "open"),
                             _value(panel, day, symbol, "close")))
        if i + 1 < len(days):
            following = days[i + 1].day
            overnight.append(_row(symbol, day, following, _value(panel, day, symbol, "close"),
                                  _value(panel, following, symbol, "open")))
    return {"overnight": _result(overnight), "intraday": _result(intraday)}


def run_calendar_events(sessions, panel, events, *, end_ms, exit_at,
                        buy_rate=BUY_RATE, sell_rate=SELL_RATE):
    """Event dates and their pre-open release timestamps come from a preregistration."""
    return run_kr_gap_train(sessions, panel, events, end_ms=end_ms, exit_at=exit_at,
                            buy_rate=buy_rate, sell_rate=sell_rate)


@dataclass(frozen=True)
class PairRules:
    window: int
    entry_z: float
    exit_z: float

    def __post_init__(self):
        if (type(self.window) is not int or self.window < 2
                or not all(isfinite(value) for value in (self.entry_z, self.exit_z))
                or not 0 <= self.exit_z < self.entry_z):
            raise ValueError("invalid pair thresholds")


def _pair_exit(panel, pair, position, day):
    entry_day, entry_price, side = position
    symbol = pair[0] if side > 0 else pair[1]
    return _row(symbol, entry_day, day, entry_price, _value(panel, day, symbol, "open"))


def run_pair_mean_reversion(sessions, panel, pair, *, end_ms, rules):
    """A fixed one-to-one log spread, entered and exited one session after signal.

    Only the relatively weak member is held long.
    A missing exit freezes that position and ends the run unresolved.
    """
    days = tuple(sessions)
    _validate(days, panel, (), _cutoff_day(end_ms))
    if len(pair) != 2 or pair[0] == pair[1]:
        raise ValueError("two distinct symbols are required")
    spreads, ledger = [], []
    position = pending = None
    for index, session in enumerate(days):
        day = session.day
        terminal = index == len(days) - 1
        if position is not None and (terminal or pending == 0):
            row = _pair_exit(panel, pair, position, day)
            ledger.append(row)
            if row["status"] != "completed":
                break
            position = None
        elif pending and position is None and not terminal:
            symbol = pair[0] if pending > 0 else pair[1]
            opening = _value(panel, day, symbol, "open")
            if opening is None:
                ledger.append({"entry": day.isoformat(), "status": "missing_entry",
                               "net_return": None})
            else:
                position = day, opening, pending
        pending = None
        if terminal:
            break
        prices = [_value(panel, day, s, "close") for s in pair]
        if None in prices:
            spreads.clear()
            continue
        spread = log(prices[0]) - log(prices[1])
        window = spreads[-rules.window:]
        spreads.append(spread)
        if len(window) != rules.window or not (sigma := pstdev(window)):
            continue
        z = (spread - mean(window)) / sigma
        if position is None and abs(z) >= rules.entry_z:
            pending = -1 if z > 0 else 1
        elif position is not None and abs(z) <= rules.exit_z:
            pending = 0
    return _result(ledger)
