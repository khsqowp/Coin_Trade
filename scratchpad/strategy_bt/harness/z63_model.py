"""Z63 listing-aware spot hourly execution for the pinned Z41 cells.

Reused from Z41: describe() (benchmark-relative statistics, HAC p) and the
fixed-point cost rule. New: hourly spot panel, listing-aware membership,
explicit hold semantics for the daily-reset equal-weight benchmark.
"""
import numpy as np
import pandas as pd

from z41_model import describe  # noqa: F401  (reused statistics)

SYMBOLS = ("BTCUSDT", "ETHUSDT", "BCHUSDT", "LTCUSDT", "XRPUSDT")
GROUPS = {"full": (0, 1, 2, 3, 4), "a": (1, 3), "b": (2, 4)}
PINNED = (("vol", 24, 0.75, True), ("weekday", 1), ("vol", 24, 1.25, True),
          ("weekday", 5), ("weekday", 4), ("weekday", 6), ("lag", -1, 4),
          ("weekday", 2), ("hour", 20), ("lag", -1, 3), ("weekday", 0),
          ("weekday", 3), ("lag", 1, 4), ("hour", 4), ("lag", -1, 2),
          ("lag", 1, 3), ("vol", 24, 1.25, False), ("hour", 12), ("lag", 1, 2),
          ("hour", 16))
BENCHMARKS = ("btc", "btc_cash", "ew_daily")
HOUR_MS = 3_600_000


def fill_gaps(opens, closes):
    """Amendment A1: carry listed symbols across missing hours; gap[i] holds the portfolio at bar i."""
    listed = np.isfinite(opens).cumsum(axis=0) > 0
    open_missing = listed & ~np.isfinite(opens)
    close_missing = listed & ~np.isfinite(closes)
    gap = np.zeros(opens.shape[0], dtype=bool)
    gap[1:] = (open_missing[1:] | close_missing[:-1]).any(axis=1)
    gap[2:] |= close_missing[:-2].any(axis=1)
    opens_f = pd.DataFrame(opens).ffill().to_numpy()
    closes_f = pd.DataFrame(closes).ffill().to_numpy()
    return opens_f, closes_f, gap


def known_returns(closes, shift=1):
    """Return of bar i-shift is known at the decision time i (open of bar i)."""
    bar = np.full_like(closes, np.nan)
    bar[1:] = np.log(closes[1:]) - np.log(closes[:-1])
    known = np.full_like(closes, np.nan)
    known[shift:] = bar[:len(bar) - shift]
    return known


def signal_weights(panel, cell, group="full", shift=1, sign=1):
    """Target fractions per bar for one Z41 cell, using information before each open."""
    opens, closes, axis = panel["opens"], panel["closes"], panel["axis"]
    avail = np.isfinite(opens)
    members = np.zeros(opens.shape[1], dtype=bool)
    members[list(GROUPS[group])] = True
    allowed = avail & members
    known = known_returns(closes, shift)
    kind = cell[0]
    if kind == "vol":
        fast, threshold, high = cell[1:]
        sq = pd.DataFrame(known ** 2)
        ratio = np.sqrt(sq.rolling(fast).mean() / sq.rolling(168).mean()).to_numpy()
        mask = (ratio > threshold) if high else (ratio < threshold)
        active = mask & allowed
    elif kind == "lag":
        direction, hours = cell[1:]
        trigger = (sign * direction * np.expm1(known[:, 0]) >= .005).astype(float)
        on = pd.Series(trigger).rolling(hours, min_periods=1).max().to_numpy() > .5
        alts = allowed.copy()
        alts[:, 0] = False
        active = alts & on[:, None]
    elif kind == "hour":
        hour = pd.to_datetime(axis, unit="ms", utc=True).hour.to_numpy()
        active = allowed & ((hour // 4) == (cell[1] // 4))[:, None]
    elif kind == "weekday":
        day = pd.to_datetime(axis, unit="ms", utc=True).day_of_week.to_numpy()
        active = allowed & (day == cell[1])[:, None]
    else:
        raise ValueError("unknown cell")
    count = active.sum(axis=1, keepdims=True)
    return active / np.maximum(count, 1)


def benchmark_weights(panel, name):
    avail = np.isfinite(panel["opens"])
    axis = panel["axis"]
    if name == "btc":
        w = np.zeros(avail.shape)
        w[:, 0] = avail[:, 0]
        return w, np.zeros(avail.shape[0], dtype=bool)
    if name == "btc_cash":
        w = np.zeros(avail.shape)
        w[:, 0] = .5 * avail[:, 0]
        return w, np.zeros(avail.shape[0], dtype=bool)
    if name == "ew_daily":
        any_now = avail.any(axis=1)
        any_before = np.r_[False, any_now[:-1]]
        reset = any_now & ((pd.to_datetime(axis, unit="ms", utc=True).hour == 0) | ~any_before)
        w = np.zeros(avail.shape)
        w[reset] = avail[reset] / avail[reset].sum(axis=1, keepdims=True)
        return w, ~reset
    raise ValueError("unknown benchmark")


def shifted(weights, hold, delay_bars):
    if not delay_bars:
        return weights, hold
    w = np.vstack((np.zeros((1, weights.shape[1])), weights[:-1]))
    h = np.r_[True, hold[:-1]]
    return w, h


def simulate(opens, weights, hold, fee):
    """Return per-interval log returns (open i to open i+1, costs at open i) and turnover.

    Cost rule as in Z41: post-trade fractions d satisfy a = 1 - fee * sum|d*a - b|,
    with b the drifted fractions. Hold bars keep b (zero turnover). Final liquidation is charged.
    """
    n, k = opens.shape
    price = np.where(np.isfinite(opens), opens, 1.)
    b = np.zeros(k)
    logret = np.zeros(n)
    turnover = 0.
    for i in range(n):
        last = i == n - 1
        d = np.zeros(k) if last else (b if hold[i] else weights[i])
        a = 1.
        for _ in range(8):
            a = 1 - fee * np.abs(d * a - b).sum()
        turnover += np.abs(d * a - b).sum()
        if last:
            logret[n - 2] += np.log(a)
            break
        growth = price[i + 1] / price[i]
        move = 1 + (d * (growth - 1)).sum()
        logret[i] = np.log(a) + np.log(move)
        b = d * growth / move
    return logret[:-1], float(turnover)


def run(panel, name, group, cost_bp, delay, eval_from, kind="cell", shift=1, sign=1):
    if kind == "cell":
        w = signal_weights(panel, name, group, shift, sign)
        hold = np.zeros(w.shape[0], dtype=bool)
    else:
        w, hold = benchmark_weights(panel, name)
    w, hold = shifted(w, hold, delay)
    hold = hold | panel.get("gap", np.zeros(hold.shape, dtype=bool))
    early = panel["axis"] < eval_from
    w = w.copy()
    w[early] = 0
    hold = hold & ~early
    logret, turnover = simulate(panel["opens"], w, hold, cost_bp / 10_000)
    return panel["axis"][1:], logret, turnover


def window_refs(panel, cost_bp, eval_from):
    out = {}
    for name in BENCHMARKS:
        axis, r, _ = run(panel, name, "full", cost_bp, 0, eval_from, kind="bench")
        out[name] = (axis, r)
    return out
