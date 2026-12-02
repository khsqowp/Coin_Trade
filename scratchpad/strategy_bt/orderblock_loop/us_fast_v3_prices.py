"""Pure forward total-return prices for FAST V3's draft contract."""

from dataclasses import dataclass
from math import isfinite

from kr_slot_train import _cutoff_day, _price


@dataclass(frozen=True)
class RawBar:
    open: float | None
    close: float | None
    dividends: float | None = None
    stock_splits: float | None = None
    capital_gains: float | None = None


@dataclass(frozen=True)
class ReturnBar:
    total_open: float | None
    total_close: float | None
    overnight: float | None
    intraday: float | None
    status: str
    segment: int


def total_return_prices(sessions, bars, *, end_ms, split_basis="unverified"):
    """Build TO/TC forward and mark discontinuities without compressing days."""
    cutoff = _cutoff_day(end_ms)
    if split_basis not in ("unverified", "raw", "already_adjusted"):
        raise ValueError("unknown split price basis")
    days = tuple(sessions)
    if (not days or tuple(sorted(set(days))) != days or days[-1] > cutoff
            or not set(bars) <= set(days)):
        raise ValueError("invalid TRAIN calendar")
    level = 1.0
    previous = None
    started = False
    segment = 0
    result = {}
    for day in days:
        row = bars.get(day)
        close = _price(row.close) if row else None
        opening = _price(row.open) if row else None
        if opening is None or close is None:
            result[day] = ReturnBar(None, None, None, None, "SIG_SKIP", segment)
            previous = None
            continue
        dividend = 0 if row.dividends is None else row.dividends
        split = 1 if row.stock_splits in (None, 0) else row.stock_splits
        if not isfinite(dividend) or dividend < 0 or not isfinite(split) or split <= 0:
            raise ValueError("invalid corporate action")
        if row.capital_gains not in (None, 0):
            status = "CA_UNHANDLED"
        elif dividend and split != 1:
            status = "CA_CONFLICT"
        elif split != 1 and split_basis == "unverified":
            status = "SPLIT_BASIS_UNVERIFIED"
        else:
            status = "OK"
        if status != "OK":
            result[day] = ReturnBar(None, None, None, None, status, segment)
            previous = None
            continue
        if previous is None:
            if started:
                segment += 1
                level = 1.0
            result[day] = ReturnBar(None, level, None, None, "SIG_SKIP" if started else "SEED", segment)
        else:
            factor = split if split_basis == "raw" else 1
            overnight = (opening * factor + dividend) / previous
            intraday = close / opening
            total_open = level * overnight
            level = total_open * intraday
            result[day] = ReturnBar(total_open, level, overnight, intraday, "OK", segment)
        previous, started = close, True
    return result


def plateau(setting, grid, returns, *, numeric_axes):
    """Compare immediate one-axis neighbors while preserving other settings."""
    adjacent = []
    for axis in numeric_axes:
        choices = sorted({row[axis] for row in grid})
        index = choices.index(setting[axis])
        for offset in (-1, 1):
            if not 0 <= index + offset < len(choices):
                continue
            candidate = (*setting[:axis], choices[index + offset], *setting[axis + 1:])
            if candidate in grid:
                adjacent.append(candidate)
    if not adjacent or any(returns.get(row) is None for row in [setting, *adjacent]):
        return None
    return sum(returns[row] >= .5 * returns[setting] for row in adjacent) / len(adjacent)


def null_distribution(random_entry, circular_shift, evaluate, *, seed=20261122):
    """Run both preregistered nulls through the same supplied fill callback."""
    from random import Random

    output = {}
    for name, generate, count in (("random_entry", random_entry, 200),
                                  ("circular_shift", circular_shift, 1000)):
        rng = Random(seed)
        values = sorted(evaluate(generate(rng)) for _ in range(count))
        if any(not isfinite(value) for value in values):
            raise ValueError("nonfinite null outcome")
        output[name] = values[(95 * count + 99) // 100 - 1]
    return output
