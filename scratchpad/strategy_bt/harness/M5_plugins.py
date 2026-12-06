"""Intraday event plug-ins. Signals are computed at completed-bar close."""
from functools import partial

import numpy as np
import pandas as pd

from hx_coin import CoinPlugin

WARMUP = 100


def features(sf, oi, bars_per_hour):
    close, high, low, volume = map(pd.DataFrame, (sf.closes, sf.highs, sf.lows, sf.qvol_eff))
    returns = close.pct_change(fill_method=None)
    h = bars_per_hour
    rng = (high - low) / close
    sigma = returns.rolling(24*h).std().shift()
    clock = sf.dates + pd.Timedelta(hours=1/h)
    shock = returns / sigma
    volume_z = volume / volume.rolling(24*h).median().shift()
    compression = rng.rolling(4*h).mean().shift() / rng.rolling(24*h).mean().shift()
    breakout = (close > high.rolling(8*h).max().shift()).astype(int)
    breakout -= (close < low.rolling(8*h).min().shift()).astype(int)
    delta_oi = pd.DataFrame(oi).pct_change(h, fill_method=None)
    return dict(
        shock=shock.to_numpy(), volume=volume_z.to_numpy(), compression=compression.to_numpy(),
        breakout=breakout.to_numpy(), oi=delta_oi.to_numpy(),
        wick=((2*close - high - low) / (high - low)).to_numpy(),
        funding=sf.funding, minute=(clock.hour * 60 + clock.minute).to_numpy()[:, None],
        weekday=clock.day_of_week.to_numpy()[:, None],
    )


def events(family, f, a, *, bars_per_hour):
    z, v, clock = f["shock"], f["volume"], f["minute"]
    direction = np.nan_to_num(np.sign(z), nan=0.0)
    shock = np.abs(z)
    if family == "compression_break":
        return f["breakout"] * (f["compression"] < a)
    if family == "volume_fade":
        return -direction * (v > a) * (shock > 1)
    if family == "volume_follow":
        return direction * (v > a) * (shock > 1)
    if family == "funding_pre":
        return -direction * (shock > a) * (clock % 480 == 480 - 120)
    if family == "funding_post":
        return direction * (shock > a) * (clock % 480 == 60)
    if family == "europe_reversal":
        return -direction * (clock == 480) * (shock > a)
    if family == "us_continuation":
        return direction * (clock == 900) * (shock > a)
    if family == "oi_flush_rebound":
        return (f["oi"] < -a) * (z < -1.5)
    if family == "oi_build_follow":
        return direction * (f["oi"] > a) * (shock > 1)
    if family == "funding_release_fade":
        funding = f["funding"]
        first_decision = clock % 480 == 60 // bars_per_hour
        return -np.nan_to_num(np.sign(funding)) * (np.abs(funding) > a) * (z * funding > 0) * first_decision
    if family == "wick_absorption":
        return -direction * (shock > a) * (f["wick"] * direction < -0.3) * (v > 1.25)
    if family == "weekend_reopen":
        return direction * (shock > a) * (clock == 0) * np.isin(f["weekday"], [0, 6])
    raise ValueError(f"unknown family {family}")


SPECS = {
    "compression_break": (0.65, 0.8, 0.95),
    "volume_fade": (1.75, 2.25, 3.0),
    "volume_follow": (1.75, 2.25, 3.0),
    "funding_pre": (0.4, 0.65, 0.9),
    "funding_post": (0.4, 0.65, 0.9),
    "europe_reversal": (0.4, 0.65, 0.9),
    "us_continuation": (0.4, 0.65, 0.9),
    "oi_flush_rebound": (0.004, 0.008, 0.015),
    "oi_build_follow": (0.006, 0.012, 0.02),
    "funding_release_fade": (0.0002, 0.00035, 0.0006),
    "wick_absorption": (0.7, 1.0, 1.3),
    "weekend_reopen": (0.3, 0.5, 0.7),
}


def plugins(minutes, selected=None, hold_hours=(2, 4, 6)):
    h = 60 // minutes
    return [
        CoinPlugin(name, f"M5{minutes}F{i:02d}", (axis, hold_hours),
                   ("threshold", "hold_hours"), WARMUP, lambda a, b: 1,
                   partial(events, name, bars_per_hour=h))
        for i, (name, axis) in enumerate(SPECS.items(), 1)
        if selected is None or name in selected
    ]


def episodes(directions, hold, warmup=WARMUP):
    """Nonoverlapping baskets with one flat bar between opportunities."""
    starts, weights = [], []
    stop = warmup
    for t in np.flatnonzero(np.any(directions, axis=1)):
        if t < stop or t + hold >= len(directions) - 1:
            continue
        starts.append(t)
        weights.append(directions[t] / directions.shape[1])
        stop = t + hold + 1
    starts = np.array(starts, dtype=int)
    return starts, starts + hold, np.array(weights, dtype=float).reshape(-1, directions.shape[1])


def schedule(starts, ends, weights):
    days = np.column_stack((starts, ends)).ravel()
    targets = np.zeros((len(days), weights.shape[1]))
    targets[::2] = weights
    return days, targets
