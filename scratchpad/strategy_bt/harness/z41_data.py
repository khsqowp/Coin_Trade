"""Read only month-bounded Binance Parquet, then build causal UTC hourly inputs."""
from dataclasses import dataclass
from hashlib import file_digest
from io import BytesIO
from os import SEEK_END
from struct import unpack

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from ba5_common import data

SYMBOLS = ("BTCUSDT", "ETHUSDT", "BCHUSDT", "LTCUSDT", "XRPUSDT")
WINDOWS = {"train": ("2020-11-01", "2023-11-01"), "early": ("2020-01-02", "2020-11-01")}
MINUTE = 60_000
HOUR = 60 * MINUTE


def ms(value):
    return int(pd.Timestamp(value).as_unit("ms").asm8.astype("int64"))


def metadata(source):
    size = source.seek(0, SEEK_END)
    source.seek(0)
    if size < 12 or source.read(4) != b"PAR1":
        raise ValueError("invalid Parquet header")
    source.seek(-8, SEEK_END)
    trailer = source.read(8)
    length, magic = unpack("<I4s", trailer)
    if magic != b"PAR1" or not 0 < length <= min(size - 12, 16 * 1024**2):
        raise ValueError("invalid Parquet footer")
    source.seek(-8 - length, SEEK_END)
    return pq.read_metadata(BytesIO(b"PAR1" + source.read(length) + trailer))


def assert_bounds(meta, time_columns, lower, upper):
    names = meta.schema.names
    if len(names) != len(set(names)) or not meta.num_rows:
        raise ValueError("invalid monthly schema or empty month")
    for group in range(meta.num_row_groups):
        for key in time_columns:
            col = meta.row_group(group).column(names.index(key))
            stats = col.statistics
            if (col.physical_type != "INT64" or not stats or not stats.has_min_max
                    or stats.null_count != 0 or not lower <= stats.min <= stats.max < upper):
                raise ValueError(f"unbounded monthly timestamp: {key}")


def month_file(path, dates, columns, lower, upper, audit):
    with path.open("rb") as source:
        meta = metadata(source)
        assert_bounds(meta, dates, lower, upper)
        source.seek(0)
        result = pq.ParquetFile(source, metadata=meta).read(columns=columns, use_threads=False).to_pandas()
        for name in dates:
            if not result[name].between(lower, upper - 1).all():
                raise ValueError("timestamp contradicts footer")
        source.seek(0)
        audit[str(path.relative_to(data(".")))] = [len(result), file_digest(source, "sha256").hexdigest()]
    return result


def monthly(kind, symbol, start, stop, times, columns, audit):
    frames = []
    for day in pd.date_range(pd.Timestamp(start).replace(day=1), stop, freq="MS", inclusive="left"):
        end = day + pd.offsets.MonthBegin()
        if end > pd.Timestamp("2023-11-01"):
            raise ValueError("month exceeds Z41 TRAIN cutoff")
        path = data(f"external/crypto/binance/{kind}/{symbol}/{day:%Y-%m}.parquet")
        frames.append(month_file(path, times, columns, ms(day), ms(end), audit))
    frame = pd.concat(frames, ignore_index=True).set_index(times[0]).sort_index()
    if not frame.index.is_unique:
        raise ValueError("duplicate timestamp")
    return frame


def candles(kind, symbol, start, stop, audit):
    frame = monthly(kind, symbol, start, stop, ("open_time", "close_time"),
                    ("open_time", "close_time", "open", "close"), audit)
    valid = (frame.index % MINUTE == 0) & (frame.close_time == frame.index + MINUTE - 1)
    if not valid.all():
        print(kind, symbol, "invalid timestamps excluded", int((~valid).sum()), flush=True)
        frame = frame.loc[valid]
    if (frame.empty
            or not np.isfinite(frame[["open", "close"]]).all().all()
            or not (frame[["open", "close"]] > 0).all().all()):
        raise ValueError("invalid one-minute candles")
    return frame


def funding(symbol, start, stop, audit, traded):
    rates = monthly("um_fundingRate", symbol, start, stop, ("calc_time",),
                    ("calc_time", "funding_interval_hours", "last_funding_rate"), audit)
    mark = candles("um_markPriceKlines_1m", symbol, start, stop, audit).open
    minutes = rates.index // MINUTE * MINUTE
    aligned = mark.reindex(minutes)
    print(symbol, "mark proxies", int(aligned.isna().sum()), flush=True)
    prices = aligned.fillna(traded.reindex(minutes)).to_numpy()
    intervals = rates.funding_interval_hours.to_numpy() * HOUR
    gaps = np.diff(rates.index)
    valid_gap = np.minimum(abs(gaps - intervals[1:]), abs(gaps - intervals[:-1])) < MINUTE
    if not valid_gap.all() or not np.isfinite(prices * rates.last_funding_rate).all():
        raise ValueError(f"incomplete funding or mark series for {symbol}")
    return rates.index.to_numpy(), prices * rates.last_funding_rate.to_numpy()


@dataclass
class Market:
    axis: np.ndarray
    opens: np.ndarray
    closes: np.ndarray
    spot: np.ndarray
    funding: tuple
    audit: dict


def load(sample):
    start, stop = WINDOWS[sample]
    axis = np.arange(ms(start), ms(stop), HOUR)
    audit = {}
    common = [symbol for symbol in SYMBOLS if all(
        data(f"external/crypto/binance/{kind}/{symbol}/{month:%Y-%m}.parquet").is_file()
        for month in pd.date_range(pd.Timestamp(start).replace(day=1), stop, freq="MS", inclusive="left")
        for kind in ("um_klines_1m", "um_markPriceKlines_1m", "um_fundingRate"))]
    if common != list(SYMBOLS) and not (sample == "early" and "BTCUSDT" in common):
        raise ValueError("TRAIN source files incomplete")
    symbols = SYMBOLS if len(common) == len(SYMBOLS) else SYMBOLS[:1]
    spot = candles("spot_klines_1m", SYMBOLS[0], start, stop, audit)
    opens, closes, events = [], [], []
    for symbol in symbols:
        print(f"{sample} {symbol}", flush=True)
        bars = candles("um_klines_1m", symbol, start, stop, audit)
        opens.append(bars.open.reindex(axis + MINUTE).to_numpy())
        closes.append(bars.close.reindex(axis - MINUTE).to_numpy())
        events.append(funding(symbol, start, stop, audit, bars.open))
    valid = np.isfinite(np.array(opens)).all(axis=0) & np.isfinite(spot.open.reindex(axis + MINUTE))
    fills = axis[valid] + MINUTE
    if len(fills) < 2:
        raise ValueError("insufficient common timestamps")
    for times, _ in events:
        if times[0] > (fills[0] // (8 * HOUR) + 1) * 8 * HOUR + MINUTE or times[-1] + 8 * HOUR <= fills[-1]:
            raise ValueError("funding coverage incomplete at sample boundary")
    return Market(axis, np.array(opens).T, np.array(closes).T,
                  spot.open.reindex(axis + MINUTE).to_numpy(), tuple(events), audit)
