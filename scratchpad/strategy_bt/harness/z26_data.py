"""Admit only pinned M5 TRAIN bars and the frozen K3 reference paths."""
from dataclasses import replace
from io import BytesIO

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from ba5_common import data, digest
from k1_view import Panel, immutable
from k3_exec import Views
from z8_inputs import unpack
from z12_standalone_run import read
from z21_design import SNAPSHOT, SNAPSHOT_SHA

MIB = 1024**2
START = pd.Timestamp("2020-11-01", tz="UTC")
STOP = pd.Timestamp("2023-11-06", tz="UTC")
SYMBOLS = tuple(s + "USDT" for s in
                "AAVE ADA ATOM AVAX BCH BNB BTC CRV DOGE DOT ETC ETH LINK RUNE UNI".split())
BAR_PINS = {
    30: "f7abf7e51e728404fd32d3d455156d1561f488aa4d362ca59a268941b83e9494",
    60: "2b50d4881de4dc36be81bec8951cc03765ac55bad8101d133be3dd28878be032",
}
PINS = {SNAPSHOT: (SNAPSHOT_SHA, 16 * MIB),
        **{f"z26_m5_{m}m.parquet": (sha, 32 * MIB) for m, sha in BAR_PINS.items()}}


def root():
    return data("cache/z26_20261214")


def validate_pins(files):
    if set(files) != set(PINS):
        raise ValueError("input list differs from pinned TRAIN sources")
    for name, pin in files.items():
        sha, cap = PINS[name]
        if (set(pin) != {"bytes", "sha256"} or pin["sha256"] != sha
                or type(pin["bytes"]) is not int or not 0 < pin["bytes"] <= cap):
            raise ValueError(f"invalid TRAIN pin: {name}")


def inputs(folder, files):
    validate_pins(files)
    out = {}
    for name, pin in files.items():
        raw = read(folder / name, pin["bytes"])
        if len(raw) != pin["bytes"] or digest(raw) != pin["sha256"]:
            raise ValueError(f"TRAIN input hash or length differs: {name}")
        out[name] = raw
    return out


def load_bars(raw, minutes):
    if minutes not in BAR_PINS or len(raw) > 32 * MIB or digest(raw) != BAR_PINS[minutes]:
        raise ValueError("M5 snapshot does not match pinned TRAIN input")
    source = pq.ParquetFile(BytesIO(raw))
    dates = pd.date_range(START, STOP, freq=f"{minutes}min")
    if source.metadata.num_rows != len(dates):
        raise ValueError("M5 TRAIN calendar length differs")
    index_name = "__index_level_0__"
    clock = source.read([index_name], use_threads=False)[index_name].to_numpy()
    if not np.array_equal(clock, dates.as_unit("ms").asi8):
        raise ValueError("M5 source clock differs from exact TRAIN clock")
    columns = [str((symbol, field)) for symbol in SYMBOLS
               for field in ("open", "close", "high", "low", "settlement")]
    table = source.read(columns, use_threads=False)
    if table.column_names != columns:
        # Arrow returns projected fields in source order on some versions.
        table = table.select(columns)

    def values(field):
        return np.column_stack([table[str((s, field))].to_numpy() for s in SYMBOLS])

    opens, closes = values("open"), values("close")
    high, low = values("high"), values("low")
    cashflow = values("settlement")
    if (not np.array_equal(opens[-1], closes[-1])
            or not np.isfinite(high[:-1]).all() or not np.isfinite(low[:-1]).all()
            or (low[:-1] <= 0).any()
            or (high[:-1] < np.maximum(opens[:-1], closes[:-1])).any()
            or (low[:-1] > np.minimum(opens[:-1], closes[:-1])).any()
            or cashflow[(clock % (8 * 3_600_000)) != 0].any()):
        raise ValueError("inconsistent M5 prices or settlement clock")
    settlements = np.zeros((len(dates), 3, len(SYMBOLS)))
    settlements[:, 0] = cashflow
    tradable = np.ones_like(opens, dtype=bool)
    eligible = tradable.copy()
    eligible[-1] = False
    panel = Panel("coin_um", dates, SYMBOLS, opens, closes, settlements,
                  tradable, eligible, np.zeros_like(tradable))
    return panel, high, low


class Completed:
    def __init__(self, symbols, values, day):
        self.symbols, self.values, self.day = symbols, values, day

    def history(self, field, bars):
        if type(bars) is not int or not 1 <= bars <= self.day + 1:
            raise ValueError("insufficient completed history")
        return self.values[field][self.day + 1 - bars:self.day + 1]


class IntradayViews(Views):
    def __init__(self, panel, fields, keep, max_bars):
        super().__init__(panel, fields, max_bars=max_bars)
        if not keep.all():
            self.values = {key: immutable(np.where(keep, value, np.nan))
                           for key, value in self.values.items()}

    def at(self, day, fields):
        # Fixed eligibility and immutable arrays permit direct bounded slices.
        return Completed(self.panel.symbols, self.values, day)


def panels_for(panel, high, low, minutes):
    halves = np.array_split(np.random.default_rng(20261207).permutation(len(SYMBOLS)), 2)
    groups = {"full": np.ones(len(SYMBOLS), dtype=bool)}
    groups.update({f"symbol_{i}": np.isin(np.arange(len(SYMBOLS)), half)
                   for i, half in enumerate(halves)})
    result = {}
    for name, keep in groups.items():
        part = panel if name == "full" else replace(panel, eligible=panel.eligible & keep)
        view = IntradayViews(part, {"high": high, "low": low}, keep, 60 * (1440 // minutes) + 2)
        result[name] = part, view
    return result


def load_inputs(raw):
    _, benches, labels, primary = unpack(raw[SNAPSHOT], "coin")
    return ({m: panels_for(*load_bars(raw[f"z26_m5_{m}m.parquet"], m), m) for m in BAR_PINS},
            benches, labels, primary)
