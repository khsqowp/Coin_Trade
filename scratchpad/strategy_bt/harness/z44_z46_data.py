"""Prepare two bounded, independent hourly snapshots without scoring them."""
from io import BytesIO

import numpy as np
import pandas as pd

from ba5_common import atomic, data
from data1_panel import local_parquet
from z34_panel import LAST
from z34_inputs import _dates

NAMES = ("BTC", "ETH", "LTC", "XRP")
FIELDS = ["open_time", "open", "high", "low", "close", "volume", "taker_buy_volume"]
PERIODS = {"train": ("2020-11-01", "2023-10-31"), "early": ("2020-01-02", LAST)}


def months(kind, symbol, dates, fields):
    frames = []
    for month in dates.strftime("%Y-%m").unique():
        if not "2020-01" <= month <= "2023-10":
            raise ValueError(month)
        path = data(f"external/crypto/binance/{kind}/{symbol}USDT/{month}.parquet")
        frame = local_parquet(path, month, fields)
        if frame is None:
            raise ValueError(str(path))
        frames.append(frame)
    df = pd.concat(frames)
    df.index = pd.to_datetime(df.pop(fields[0]), unit="ms", utc=True)
    return df.astype(float)


def hourly(symbol, dates):
    m = months("um_klines_1m", symbol, dates, FIELDS)
    if (m.index != m.index.floor("min")).any() or not np.isfinite(m.values).all():
        raise ValueError(symbol)
    g = m.resample("1h")
    bar = g.agg(dict(open="first", high="max", low="min", close="last",
                     volume="sum", taker_buy_volume="sum")).reindex(dates)
    valid = g.size().reindex(dates).eq(60)
    price = m.open.reindex(dates)
    mark = price.fillna(bar.close.ffill().shift())
    f = months("um_fundingRate", symbol, dates, ["calc_time", "last_funding_rate"])
    f.index = f.index.floor("h")
    rates = f.last_funding_rate.reindex(dates)
    first = price.first_valid_index()
    if first is None:
        raise ValueError(symbol)
    mark.loc[dates < first] = 1.
    # DATA1 begins mid-month. Its initial settlement predates any position.
    active = dates > first if dates[0].day != 1 else dates >= first
    rates.loc[~active] = np.nan
    expected = (dates.hour % 8 == 0) & active
    if not np.array_equal(rates.notna(), expected) or not (mark > 0).all():
        raise ValueError((symbol, dates[expected & rates.isna()][:5], mark.isna().sum()))
    return np.column_stack([mark, bar.high, bar.low, bar.close, bar.volume,
                            bar.taker_buy_volume, rates.fillna(0), valid, price.notna()])


def prepare(root, phase):
    start, end = PERIODS[phase]
    dates = pd.date_range(start, end + " 23:00", freq="h", tz="UTC")
    if phase == "early":
        _dates(dates.strftime("%Y-%m-%d").unique().tolist(), "coin", "UTC")
    spot = months("spot_klines_1m", "BTC", dates, ["open_time", "open"]).open
    spot = spot.reindex(dates, method="ffill")
    if not (spot > 0).all():
        raise ValueError("spot")
    bars = np.stack([hourly(s, dates) for s in NAMES], axis=1)
    buf = BytesIO()
    np.savez_compressed(buf, bars=bars, spot=spot.values, years=dates.year.values)
    atomic(root / f"{phase}.npz", buf.getvalue())
