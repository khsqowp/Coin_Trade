"""Frozen selection and close-time equity target tapes."""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from z21_cashweight import exposure
from z21_design import BASES
from z22_breadth import Breadth
from z38_data import evidence


@dataclass(frozen=True)
class Candidate:
    name: str
    window: int
    threshold: float
    top: int
    source: str
    positive_coin: bool
    overlay: tuple = ()
    coordinate: tuple = ()


def candidates():
    root = Path("cache/z24_20261214")
    records, hashes = {}, {}
    for name in ("r6", "r7a", "r7b", "r8"):
        records[name], hashes[name] = evidence(root, name)
    result = []
    for name, selector in (("momentum", lambda combo: not combo),
                           ("atr", lambda combo: "atr" in combo)):
        coord = next(row for row, state, margins in records["r6"]
                     if state == "KEEP" and margins[0] > 0 and selector(row[3]))
        window, tick, top, _ = coord
        result.append(Candidate(name, window, tick / 160, top, "r6", True, coordinate=tuple(coord)))
    window, tick, top, _ = BASES[0]
    for name, run, family in (("market_ma", "r7a", "ma"), ("vol_target", "r7b", "vol"),
                              ("breadth_ma", "r8", "ma")):
        raw = next(row for row, state, margins in records[run]
                   if state == "KEEP" and margins[0] > 0 and row[1] == 0 and row[2][0] == family)
        result.append(Candidate(name, window, tick / 80, top, run, True, tuple(raw[2]), tuple(raw)))
    result.extend((Candidate("low_vol", 22, 0, 0, "Z33/Z37", False),
                   Candidate("reversal", 7, 0, 0, "Z33/Z37", False)))
    return result, hashes


def scores(closes, eligible, candidate):
    prices = closes.where(eligible)
    n = candidate.window
    log = np.log(prices)
    if candidate.name in ("low_vol", "reversal"):
        raw = (-log.diff().rolling(n).std(ddof=0) if candidate.name == "low_vol"
               else -log.diff(n))
        return raw.ewm(span=3, adjust=False, ignore_na=True).mean().where(raw.notna())
    raw = prices.pct_change(n, fill_method=None)
    scale = raw.std(axis=1, ddof=0).replace(0, np.nan)
    return raw.sub(raw.mean(axis=1), axis=0).div(scale, axis=0).where(lambda v: v >= candidate.threshold)


def weights(closes, eligible, benchmark, candidate, start, lag):
    score = scores(closes, eligible, candidate).to_numpy()
    multiplier = np.ones(len(closes))
    if candidate.overlay:
        family, window, tick, smooth, steps = candidate.overlay
        point = family, window, tick, smooth, steps
        if candidate.name == "breadth_ma":
            multiplier = Breadth(closes, eligible, closes.columns).exposure(point)
        else:
            if family == "vol":
                point = family, window, tick * np.sqrt(365 / 252), smooth, steps
            multiplier = exposure(benchmark, point)
    targets = np.full(closes.shape, np.nan)
    step = 1 if candidate.top else 3
    for day in range(start - 1, len(closes) - lag - 1, step):
        target = np.zeros(closes.shape[1])
        valid = np.flatnonzero(np.isfinite(score[day]))
        count = candidate.top or int(len(valid) * .30)
        chosen = valid[np.argsort(-score[day, valid], kind="stable")[:count]]
        if len(chosen):
            # Overlay index day+1 consumes information through signal close day.
            target[chosen] = multiplier[day + 1] / len(chosen)
        targets[day] = target
    return targets


def apply_atr(tape, scores_at_close, opens, closes, atr, top, lag):
    """Update the stop reference on executed entries using the same lag as BA3."""
    reference = np.full(tape.shape[1], np.nan)
    scheduled = np.isfinite(tape).all(axis=1)
    for day in range(len(tape) - 1):
        if day >= lag and np.isfinite(tape[day - lag]).all():
            held = tape[day - lag] > 0
            reference = np.where(held, np.where(np.isfinite(reference), reference, opens[day]), np.nan)
        if not scheduled[day]:
            continue
        stop = closes[day] <= reference * (1 - 2 * atr[day])
        row = scores_at_close[day]
        valid = np.flatnonzero(np.isfinite(row) & ~stop & np.isfinite(atr[day]))
        selected = valid[np.argsort(-row[valid], kind="stable")[:top]]
        tape[day] = 0.
        if len(selected):
            tape[day, selected] = 1. / len(selected)
    return tape
