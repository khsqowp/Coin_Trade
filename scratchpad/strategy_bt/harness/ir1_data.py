"""Build a UTC daily panel directly from bounded local UM monthly archives."""
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orderblock_loop"))
from research_paths import (create_exclusive_data_file, require_trading_data_dir,
                            require_within_trading_data)

START = pd.Timestamp("2020-11-01")
END = pd.Timestamp("2023-10-31")
DAYS = pd.date_range(START, END)
MONTHS = [str(m) for m in pd.period_range(START, END, freq="M")]
MINUTE = 60_000
DAY = 1440 * MINUTE
KLINE = ["open_time", "open", "high", "low", "close", "volume", "close_time",
         "quote_volume", "count", "tb", "tq", "ignore"]
FUND = ["calc_time", "funding_interval_hours", "last_funding_rate"]
FIELDS = ["open", "high", "close", "volume", "mid_rate", "mid_cash",
          "day_rate", "day_cash", "rate", "events", "missing_price", "premium",
          "delist", "minutes", "first_minute", "interval8_rate", "off8"]


def data_path(path):
    return require_within_trading_data(Path(path))


def write_new(path, writer):
    with os.fdopen(create_exclusive_data_file(data_path(path)), "wb") as fh:
        writer(fh)


def read_month(base, symbol, month, kind, zipped):
    if month not in MONTHS:
        raise ValueError("month outside IR1 window")
    directory = data_path(base / kind / symbol)
    if zipped and kind in ("klines", "markPriceKlines"):
        directory = data_path(directory / "1m")
    suffix = f"-{month}.zip"
    fields = FUND if kind.endswith("fundingRate") else KLINE
    if zipped:
        if not directory.is_dir():
            return None
        paths = sorted(p for p in directory.iterdir() if p.name.endswith(suffix))
        if not paths:
            return None
        if len(paths) != 1:
            raise ValueError(paths)
        with ZipFile(data_path(paths[0])) as archive:
            members = archive.namelist()
            if len(members) != 1 or not members[0].endswith(f"-{month}.csv"):
                raise ValueError(members)
            with archive.open(members[0]) as member:
                first = member.readline()
                member.seek(0)
                header = 0 if not first.split(b",")[0].strip().isdigit() else None
                frame = pd.read_csv(member, header=header, names=fields,
                                    usecols=fields if fields is FUND else
                                    [fields[i] for i in (0, 1, 2, 4, 7)])
    else:
        path = data_path(directory / f"{month}.parquet")
        if not path.is_file():
            return None
        columns = FUND if fields is FUND else [fields[i] for i in (0, 1, 2, 4, 7)]
        frame = pd.read_parquet(path, columns=columns, memory_map=False)
    time = fields[0]
    if pd.api.types.is_datetime64_any_dtype(frame[time]):
        frame[time] = pd.to_datetime(frame[time]).astype("datetime64[ms]").astype("int64")
    frame[time] = pd.to_numeric(frame[time])
    lower = pd.Period(month).start_time.value // 10**6
    upper = (pd.Period(month) + 1).start_time.value // 10**6
    if not frame[time].between(lower, upper - 1).all():
        raise ValueError(f"timestamp outside file month: {symbol}/{month}/{kind}")
    if frame[time].duplicated().any():
        raise ValueError(f"duplicate timestamp: {symbol}/{month}/{kind}")
    return frame.set_index(time).sort_index()


def aggregate(trade, funding, premium):
    groups = trade.groupby(trade.index // DAY)
    daily = groups.agg(open=("open", "first"), high=("high", "max"),
                       close=("close", "last"), volume=("quote_volume", "sum"),
                       minutes=("close", "size"))
    minute = trade.index.to_series() % DAY // MINUTE
    daily["first_minute"] = minute.groupby(trade.index // DAY).first()
    if premium is not None:
        exact = premium.loc[premium.index % DAY == 1430 * MINUTE, "close"]
        daily["premium"] = exact.set_axis(exact.index // DAY)
    if funding is None:
        return daily
    rate = funding["last_funding_rate"]
    event_minute = (funding.index // MINUTE) * MINUTE
    exact = trade["open"].reindex(event_minute).to_numpy()
    # Missing settlement minute uses the most recent trade within the day.
    prior = trade["close"].reindex(event_minute - MINUTE, method="ffill").to_numpy(dtype=float, copy=True)
    location = trade.index.get_indexer(event_minute - MINUTE, method="pad")
    prior[(location < 0) | (event_minute - trade.index.to_numpy()[location] > DAY)] = np.nan
    px = np.where(np.isfinite(exact), exact, prior)
    midnight = funding.index % DAY < MINUTE
    off8 = (funding.index % DAY // MINUTE) % 480 != 0
    entries = pd.DataFrame(dict(mid_rate=rate.where(midnight, 0),
                                day_rate=rate.where(~midnight, 0),
                                mid_cash=(rate * px).where(midnight, 0),
                                day_cash=(rate * px).where(~midnight, 0),
                                rate=rate, events=1,
                                missing_price=~np.isfinite(exact),
                                interval8_rate=rate.where(~off8, 0), off8=off8))
    return daily.join(entries.groupby(funding.index // DAY).sum(min_count=1), how="outer")


def load_symbol(item):
    base, symbol, zipped = item
    trade_kind = "klines" if zipped else "um_klines_1m"
    fund_kind = "fundingRate" if zipped else "um_fundingRate"
    parts = []
    for month in MONTHS:
        trade = read_month(base, symbol, month, trade_kind, zipped)
        if trade is None or trade.empty:
            continue
        funding = read_month(base, symbol, month, fund_kind, zipped)
        premium = (None if zipped else
                   read_month(base, symbol, month, "um_premiumIndexKlines_1m", False))
        parts.append(aggregate(trade, funding, premium))
    if not parts:
        return symbol, None
    daily = pd.concat(parts).reindex(columns=FIELDS)
    daily.index = pd.to_datetime(daily.index, unit="D")
    daily = daily.reindex(DAYS)
    daily["delist"] = 0
    last = daily["close"].last_valid_index()
    # Archive terminal print is a forced-exit proxy. Truncated survivors are flagged.
    if zipped and last < END - pd.Timedelta(days=2):
        daily.loc[last, "delist"] = 1
    return symbol, daily.to_numpy(dtype=float)


def build():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    root = Path("external/crypto")
    regular = root / "binance"
    delisted = root / "binance_delisted/data/futures/um/monthly"
    tasks = []
    for base, kind, zipped in ((regular, "um_klines_1m", False), (delisted, "klines", True)):
        for path in sorted(data_path(base / kind).iterdir()):
            if data_path(path).is_dir():
                tasks.append((base, path.name, zipped))
    with ProcessPoolExecutor(max_workers=min(len(tasks), len(os.sched_getaffinity(0)))) as pool:
        results = dict((s, a) for s, a in pool.map(load_symbol, tasks) if a is not None)
    if "BTCUSDT" not in results:
        raise ValueError("missing BTC")
    symbols = sorted(results)
    panel = np.stack([results[s] for s in symbols], axis=-1)
    write_new("ir1_panel_full_20261206.npz", lambda f: np.savez_compressed(
        f, values=panel, symbols=symbols, fields=FIELDS, days=DAYS.strftime("%Y-%m-%d").to_numpy(dtype=str)))
    print(f"IR1 panel: {len(symbols)} symbols, {len(DAYS)} days, "
          f"{int(np.nansum(panel[:, FIELDS.index('delist')]))} terminal exits", flush=True)


if __name__ == "__main__":
    build()
