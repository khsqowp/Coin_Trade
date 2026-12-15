"""Bounded UM fields for Z45. No remote reads."""
from itertools import product

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from ba5_common import data

RATIO = "sum_taker_long_short_vol_ratio"
SOURCES = {"flow": "um_metrics", "premium": "um_premiumIndexKlines_1m"}


def family():
    return tuple(product(SOURCES, (1, 3, 7), ("xs", "btc")))


def daily(frame, kind):
    flow = kind == "flow"
    stamp = (pd.to_datetime(frame.create_time, utc=True, format="mixed") if flow else
             pd.to_datetime(frame.open_time, utc=True, unit="ms"))
    if flow:
        ratio = frame[RATIO].astype(float)
        values = np.log(ratio.where(ratio > 0))
    else:
        high, low = frame.high.astype(float), frame.low.astype(float)
        values = (-(high + low) / 2).where(high >= low)
    series = pd.Series(values.to_numpy(), index=stamp).replace([np.inf, -np.inf], np.nan)
    if series.index.has_duplicates:
        grouped = series.groupby(level=0)
        series = grouped.first().where(grouped.nunique() == 1)
    days = series.groupby(series.index.normalize())
    return days.mean().where(days.count() >= (260 if flow else 1296))


def month_data(path, kind, month):
    flow = kind == "flow"
    cols = ["create_time", RATIO] if flow else ["open_time", "high", "low"]
    start = pd.Timestamp(month, tz="UTC")
    stop = start + pd.offsets.MonthBegin()
    if not pd.Timestamp("2020-01", tz="UTC") <= start < pd.Timestamp("2023-11", tz="UTC"):
        raise ValueError("month outside research interval")
    bounds = [str(d.date()) if flow else d.value // 1000000 for d in (start, stop)]
    with pq.ParquetFile(data(path)) as table:
        col = table.schema.names.index(cols[0])
        for i in range(table.num_row_groups):
            stats = table.metadata.row_group(i).column(col).statistics
            if not stats or not stats.has_min_max or not bounds[0] <= stats.min <= stats.max < bounds[1]:
                raise ValueError(f"unverified dates {path}")
        return daily(table.read(columns=cols, use_threads=False).to_pandas(), kind)


def features(market):
    panel = market.panel
    dates = panel.dates
    months = sorted(set(dates[market.start:].strftime("%Y-%m")))
    output = {}
    for kind, folder in SOURCES.items():
        frame = pd.DataFrame(index=dates, columns=panel.symbols[:-1], dtype=float)
        for symbol in frame:
            parts = []
            for month in months:
                path = data(f"external/crypto/binance/{folder}/{symbol}/{month}.parquet")
                if path.is_file():
                    parts.append(month_data(path, kind, month))
            if parts:
                frame[symbol] = pd.concat(parts).reindex(dates)
        market.audit[kind] = {s: [str(x.first_valid_index().date()), str(x.last_valid_index().date()),
                                  int(x.count())] for s, x in frame.items() if x.count()}
        for n in (1, 3, 7):
            output[kind, n] = frame.rolling(n).mean().to_numpy()
    return output


def orders_for(market, allowed, cell, scores, delay=False):
    panel = market.panel
    symbols = np.asarray(panel.symbols[:-1])
    btc = panel.symbols.index("BTCUSDT")
    orders, first, observations = {}, None, 0
    for day in range(market.start, len(panel.dates) - 1):
        if panel.dates[day].weekday() != 6:
            continue
        target = np.zeros(len(symbols) + 1)
        row = scores[day]
        if cell[-1] == "btc":
            valid = np.isfinite(row[btc])
            target[-1] = float(valid and row[btc] > 0)
        else:
            idx = np.flatnonzero(allowed & panel.eligible[day, :-1] &
                                 panel.tradable[day, :-1] & np.isfinite(row))
            valid = len(idx) >= 3
            if valid:
                chosen = idx[np.lexsort((symbols[idx], -row[idx]))[:(len(idx)+2)//3]]
                target[chosen] = 1 / len(chosen)
        if valid:
            observations += 1
            if first is None:
                first = day - market.start
        if day + 1 + delay < len(panel.dates):
            orders[day + 1 + delay] = target
    return orders, first, observations
