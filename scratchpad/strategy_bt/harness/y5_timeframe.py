"""Y5 Timeframe module: causal coin UM bars for 30m, 60m, 4h and 1d over TRAIN.

Base bars come from the existing 1m-derived cache written by M5_data.load_panel (30m and 60m,
UM_SYMBOLS only, 2020-11-01 to 2023-11-05 closed bars). 4h and 1d are rebucketed from the 30m
base, which is exact: each higher bar is a union of whole 30m bars, so it equals the 1m aggregate.

Causality: a bar is usable only at or after its close, close_ms = open_ms + step. CausalBars.view(t)
exposes the bars with close_ms <= t. The visibility rule is a parameter only so that a mutant can
test the failure; the production rule is "close".
"""
from dataclasses import dataclass
from types import MappingProxyType
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import M5_data  # noqa: E402  (existing 1m -> 30m/60m aggregation, read only)
from research_paths import require_trading_data_dir, require_within_trading_data  # noqa: E402

MINUTE_MS = 60_000
BASE_MINUTES = (30, 60)
DERIVED_MINUTES = (240, 1440)
FIELDS = ("open", "high", "low", "close", "volume", "quote_volume")
CACHE = "cache/hx_coin_intraday"


@dataclass(frozen=True)
class BarSet:
    step_ms: int
    open_ms: np.ndarray            # (B,) bar open times, UTC ms
    symbols: tuple
    fields: MappingProxyType       # name -> (B, N) float array

    def __post_init__(self):
        if not np.all(np.diff(self.open_ms) == self.step_ms):
            raise ValueError("bars must be contiguous at their step")
        for name in FIELDS:
            if self.fields[name].shape != (len(self.open_ms), len(self.symbols)):
                raise ValueError(f"bad shape for {name}")

    @property
    def close_ms(self):
        return self.open_ms + self.step_ms


def load_base(minutes):
    """Read the TRAIN cache after the same manifest check that M5_data.load_panel applies."""
    if minutes not in BASE_MINUTES:
        raise ValueError("base cache exists only for 30m and 60m")
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    target = require_within_trading_data(root / CACHE / f"M5_v1_{minutes}m.parquet")
    manifest = json.loads(require_within_trading_data(target.with_suffix(".json")).read_text())
    if manifest["sha256"] != M5_data.S.digest(target):
        raise ValueError("M5 cache integrity mismatch")
    frame = pd.read_parquet(target)
    symbols = tuple(dict.fromkeys(frame.columns.get_level_values(0)))
    fields = {f: frame.xs(f, axis=1, level=1).to_numpy(dtype=float)[:-1] for f in FIELDS}
    # The final row is the 2023-11-06 00:00 boundary bar used only for liquidation; drop it.
    open_ms = frame.index.to_numpy(dtype=np.int64)[:-1]
    return BarSet(minutes * MINUTE_MS, open_ms, symbols, MappingProxyType(fields))


def rebucket(base, minutes):
    """Exact higher-timeframe bars from whole base bars. Partial trailing blocks are dropped."""
    step = minutes * MINUTE_MS
    if step % base.step_ms:
        raise ValueError("target step must be a multiple of the base step")
    k = step // base.step_ms
    blocks = len(base.open_ms) // k
    starts = base.open_ms[: blocks * k].reshape(blocks, k)[:, 0]
    if not np.array_equal(starts % step, np.zeros(blocks, dtype=np.int64)):
        raise ValueError("blocks do not align to the target step")
    n = len(base.symbols)

    def cut(name):
        return base.fields[name][: blocks * k].reshape(blocks, k, n)

    fields = {
        "open": cut("open")[:, 0], "high": cut("high").max(axis=1),
        "low": cut("low").min(axis=1), "close": cut("close")[:, -1],
        "volume": cut("volume").sum(axis=1), "quote_volume": cut("quote_volume").sum(axis=1),
    }
    return BarSet(step, starts, base.symbols, MappingProxyType(fields))


def build(minutes):
    """30m and 60m from the cache; 240m and 1440m rebucketed from 30m."""
    if minutes in BASE_MINUTES:
        return load_base(minutes)
    if minutes in DERIVED_MINUTES:
        return rebucket(load_base(30), minutes)
    raise ValueError("unsupported timeframe")


@dataclass(frozen=True)
class BarView:
    """Completed bars only. history(field, n) returns (n, symbols), the K2 history contract."""

    bars: BarSet
    count: int

    def history(self, field, bars):
        if type(bars) is not int or bars < 1:
            raise ValueError("history length must be a positive bar count")
        if field not in self.bars.fields:
            raise ValueError(f"undeclared field {field}")
        if self.count < bars:
            raise ValueError("insufficient completed bars")
        return self.bars.fields[field][self.count - bars:self.count]


class CausalBars:
    VISIBILITY = ("close", "open")  # "open" exists only for the lookahead mutant test

    def __init__(self, bars, visibility="close"):
        if visibility not in self.VISIBILITY:
            raise ValueError("unknown visibility rule")
        self.bars = bars
        self._avail = bars.close_ms if visibility == "close" else bars.open_ms

    def view(self, decision_ms):
        count = int(np.searchsorted(self._avail, decision_ms, side="right"))
        return BarView(self.bars, count)


def warmup_ok(module, bars):
    """Declared warmup is in bars of the module's own timeframe. Reject a shortfall loudly."""
    if module.warmup > bars:
        raise ValueError(f"{module.name} needs {module.warmup} bars, got {bars}")
    return True


def coverage(bars):
    """Symbol, first and last open, and bar count per symbol. NaN bars are counted separately."""
    close = bars.fields["close"]
    rows = []
    for j, s in enumerate(bars.symbols):
        valid = np.isfinite(close[:, j])
        idx = np.flatnonzero(valid)
        if idx.size:
            rows.append({"symbol": s, "first_open_ms": int(bars.open_ms[idx[0]]),
                         "last_open_ms": int(bars.open_ms[idx[-1]]), "bars": int(valid.sum()),
                         "nan_bars_inside": int((~valid[idx[0]:idx[-1] + 1]).sum())})
        else:
            rows.append({"symbol": s, "bars": 0})
    return rows
