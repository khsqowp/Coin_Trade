"""Pure, data-free signal definition for the R51 preregistration draft."""

from __future__ import annotations

from math import isfinite
from statistics import median
from typing import Sequence


def funding_history_window(
    rates: Sequence[float],
    timestamps: Sequence[int | None],
    event_index: int,
    known_through_index: int | None = None,
) -> list[float]:
    """Return the latest contiguous clean rates through event_index.

    Missing/non-finite values, missing timestamps, duplicate timestamps, and
    timestamp reversals reset the history. Invalid rows are never bridged.
    """
    known_index = event_index if known_through_index is None else known_through_index
    if (
        len(rates) != len(timestamps)
        or event_index < 0
        or event_index >= len(rates)
        or known_index < event_index
        or known_index >= len(rates)
    ):
        return []
    counts: dict[int, int] = {}
    for timestamp in timestamps[: known_index + 1]:
        try:
            timestamp_float = float(timestamp)
            valid_timestamp = timestamp is not None and isfinite(timestamp_float) and timestamp_float.is_integer()
        except (TypeError, ValueError, OverflowError):
            valid_timestamp = False
        if valid_timestamp:
            timestamp_key = int(timestamp_float)
            counts[timestamp_key] = counts.get(timestamp_key, 0) + 1
    window: list[float] = []
    last_timestamp: int | None = None
    for rate, timestamp in zip(rates[: event_index + 1], timestamps[: event_index + 1]):
        try:
            timestamp_float = float(timestamp)
            timestamp_value = (
                int(timestamp_float)
                if timestamp is not None and timestamp_float.is_integer()
                else None
            )
            rate_value = float(rate)
            valid_value = (
                timestamp_value is not None
                and isfinite(timestamp_float)
                and isfinite(rate_value)
                and counts.get(timestamp_value) == 1
            )
        except (TypeError, ValueError, OverflowError):
            valid_value = False
            timestamp_value = None
            rate_value = 0.0
        if not valid_value:
            window = []
            last_timestamp = None
            continue
        if last_timestamp is not None and timestamp_value <= last_timestamp:
            window = []
            last_timestamp = None
            continue
        window.append(rate_value)
        last_timestamp = timestamp_value
        if len(window) > 32:
            window.pop(0)
    return window


def funding_shock_direction(
    rates: Sequence[float], event_index: int | None = None, threshold: float = 3.0
) -> int:
    """Return contrarian direction from a rate shock; 1 long, -1 short, 0 none.

    ``event_index`` identifies the current event in a larger sequence. Only
    rates through that event are used. The preceding 31 rates provide 30
    historical changes. Caller handles timestamps and the two-hour delay.
    """
    index = len(rates) - 1 if event_index is None else event_index
    if threshold != 3.0 or index < 31 or index >= len(rates):
        return 0
    values = [float(value) for value in rates[index - 31 : index + 1]]
    if not all(isfinite(value) for value in values):
        return 0
    changes = [values[index] - values[index - 1] for index in range(1, 31)]
    center = median(changes)
    mad = median([abs(change - center) for change in changes])
    if mad <= 0:
        return 0
    z_score = (values[-1] - values[-2] - center) / (1.4826 * mad)
    if z_score >= threshold:
        return -1
    if z_score <= -threshold:
        return 1
    return 0


def funding_change_direction(rates: Sequence[float], event_index: int) -> int:
    """Return the direction-following control for the same shock event."""
    if event_index < 1 or event_index >= len(rates):
        return 0
    change = float(rates[event_index]) - float(rates[event_index - 1])
    if not isfinite(change):
        return 0
    return (change > 0) - (change < 0)
