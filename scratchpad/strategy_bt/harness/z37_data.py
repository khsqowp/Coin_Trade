"""Pinned, disjoint TRAIN and DATA1 inputs for Z37."""
from io import BytesIO
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

from ba2_adapters import ba2_coin_panel_to_ba3_arrays
from ba2_loaders import load_coin_universe
from data1_panel import local_parquet
from research_paths import require_within_trading_data
from k1_view import DataGate, Panel
from k3_pilot import coin_inputs
import z34_panel as early

FUND_SHA = "3c2bb3dddc454bd9291c83cb0aeb3419578bf6f70193dcc80ea270a7f0cf4fea"


def train():
    source = load_coin_universe("with_delisted")
    dates = pd.date_range("2020-11-01", "2023-11-01", tz="UTC")
    if source.n_symbols != 54 or not dates.equals(source.dates):
        raise ValueError("unexpected Z33 cohort or calendar")
    arrays = ba2_coin_panel_to_ba3_arrays(source)
    panel = Panel("coin_um", dates, source.symbols, **{
        key: arrays[key] for key in ("opens", "closes", "settlements", "tradable",
                                     "eligible", "retire")})
    return source, panel, 0, source.provenance


def presample():
    dates = DataGate.calendar("coin_um", pd.date_range(early.FIRST, early.LAST, tz="UTC"))
    daily = pd.read_parquet(BytesIO(early.pinned("data1_daily.parquet", early.DAILY_SHA)))
    funds = pd.read_parquet(BytesIO(early.pinned("data1_funding.parquet", FUND_SHA)))
    with np.load(BytesIO(early.pinned("data1_daily_arrays.npz", early.ARRAY_SHA)),
                 allow_pickle=False) as archive:
        if not np.array_equal(archive["index_ms"], dates.as_unit("ms").asi8):
            raise ValueError("DATA1 index differs")
        arrays = {key: archive[key] for key in ("symbols", "settlements", "delist_day")}
    symbols = tuple(arrays["symbols"].tolist())
    if (not daily.date.isin(dates).all() or set(daily.symbol) != set(symbols)
            or daily.duplicated(["date", "symbol"]).any()):
        raise ValueError("invalid DATA1 daily keys")
    stamp = dates[-1].value // 1_000_000
    for slot, hour in enumerate((0, 8, 16)):
        rows = funds.loc[funds.scheduled_ms.eq(stamp + hour * 3_600_000)]
        arrays["settlements"][-1, slot] = rows.set_index("symbol").settlement_per_unit.reindex(symbols)
    source, audit = early.source_panel(daily, arrays, dates, symbols)
    for field, column in (("volume", "volume"), ("qvol_eff", "qvol_eff")):
        values = daily.pivot(index="date", columns="symbol", values=column)
        setattr(source, field, values.reindex(index=dates, columns=source.symbols).to_numpy(float))
    panel, _ = coin_inputs(source)
    audit.update(daily_sha=early.DAILY_SHA, arrays_sha=early.ARRAY_SHA, funding_sha=FUND_SHA)
    return source, panel, early.START - 1, audit


def btc_spot(dates):
    dates = DataGate.calendar("coin_um", dates)
    real = dates[:-1]
    base = Path("external/crypto/binance/spot_klines_1m/BTCUSDT")
    frames = []
    for month in real.tz_localize(None).to_period("M").unique().astype(str):
        path = require_within_trading_data(base / f"{month}.parquet")
        frame = local_parquet(path, month, ["open_time", "open", "close"])
        if frame is None:
            raise ValueError(f"missing BTC spot month {month}")
        stamps = pd.to_datetime(frame.open_time, unit="ms", utc=True)
        keys = stamps.dt.normalize()
        first = (stamps == keys)
        last = (stamps == keys + pd.Timedelta(minutes=1439))
        opening = pd.Series(frame.loc[first, "open"].to_numpy(), index=keys[first])
        closing = pd.Series(frame.loc[last, "close"].to_numpy(), index=keys[last])
        frames.append(pd.DataFrame({"open": opening, "close": closing}))
    spot = pd.concat(frames).reindex(real).to_numpy(dtype=float)
    if not np.isfinite(spot).all() or (spot <= 0).any():
        raise ValueError("BTC spot UTC opens and closes must be observed and positive")
    opened, closed = spot.T
    active = np.ones((len(dates), 1), dtype=bool)
    panel = Panel("coin_um", dates, ("BTCUSDT",), np.r_[opened, closed[-1]][:, None],
                  np.r_[closed, closed[-1]][:, None], np.zeros((len(dates), 3, 1)),
                  active, active, ~active)
    return panel, sha256(spot.astype("<f8").tobytes()).hexdigest()
