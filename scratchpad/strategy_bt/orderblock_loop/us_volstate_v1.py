"""Frozen VOLSTATE signal and TRAIN-only null placement."""

from math import log
from statistics import stdev


def percentiles(days, bars, width):
    returns = []
    volatility = []
    previous = None
    for day in days:
        bar = bars[day]
        current = bar.total_close
        if current is None or previous is None or previous.segment != bar.segment:
            returns.clear()
            volatility.clear()
        else:
            returns.append(log(current / previous.total_close))
        previous = bar if current is not None else None
        if len(returns) >= width:
            volatility.append(stdev(returns[-width:]))
        window = volatility[-252:]
        yield sum(x <= window[-1] for x in window) / 252 if len(window) == 252 else None


def desired(values, threshold):
    state = False
    for value in values:
        if value is None:
            yield None
            continue
        if value <= round(threshold - .1, 10):
            state = True
        elif value > threshold:
            state = False
        yield state


def shift(rng, streams):
    moved = []
    for stream in streams:
        first = next((i for i, value in enumerate(stream[:-1]) if value is not None), len(stream)-1)
        active = stream[first:-1]
        if len(active) < 40 or None in active:
            return None
        offset = rng.randint(20, len(active) - 20)
        moved.append(stream[:first] + active[offset:] + active[:offset] + stream[-1:])
    return moved


def exit_dates(values, valid, threshold):
    """For every entry close, resolve the next executable D-driven exit."""
    terminal = len(values) - 1
    exits = [terminal] * len(values)
    holding = pending = terminal
    for close in range(terminal - 1, -1, -1):
        p = values[close]
        if p is None:
            exits[close] = holding
            continue
        next_open = close + 1
        execute = next_open if valid[next_open] else pending
        if p > threshold:
            holding = pending = execute
        elif p <= round(threshold - .1, 10):
            pending = holding
        else:
            pending = execute
        exits[close] = holding
    return exits


def place_slot(rng, values, valid, exits, durations=None, count=0):
    terminal = len(values) - 1
    start = next((i for i, p in enumerate(values[:-1]) if p is not None), terminal)
    if start >= terminal:
        return {} if not count and not durations else None
    occupied = set()
    plans = {}
    next_open = [terminal] * (terminal + 1)
    for i in range(terminal - 1, start - 1, -1):
        next_open[i] = i if valid[i] and i > 0 and values[i] is not None else next_open[i+1]
    for duration in sorted(durations, reverse=True) if durations is not None else [None] * count:
        for _ in range(100):
            drawn = rng.randrange(start, terminal)
            if drawn in occupied:
                continue
            entry = next_open[drawn]
            if entry == terminal:
                continue
            exit_at = exits[entry] if duration is None else entry + duration
            if duration is not None and (entry != drawn or exit_at > terminal or not valid[exit_at]):
                continue
            reservation = range(drawn, exit_at + 1)
            if not occupied.intersection(reservation):
                occupied.update(reservation)
                plans[entry] = exit_at
                break
        else:
            return None
    return plans
