"""Build and read a date-pinned DATA1 K3 daily snapshot."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ba2_eval import simulate_coin_static_ew
from ba2_loaders import compute_pit_liquidity_mask
from ba5_common import data
from data1_panel import local_parquet
from k3_exec import Views
from k3_pilot import coin_inputs
from rm1_benchmark import _btc_paths
from rm1_regime import DRAWDOWN, TREND, VOLATILITY, VOL_LIMIT
from z8_inputs import pack
from z12_standalone_run import read

FIRST, LAST, LIQUIDATION = "2019-12-31", "2020-10-31", "2020-11-01"
START = 2
SOURCE = "external/crypto/data1_um_early"
ARRAY_SHA = "65c4aeab66224d14b8fe05815fb9bba5065aa2fb2e5628a982b047f6b115b94b"
DAILY_SHA = "f2dcb6c1eb89c0445d4367f67861d6272633885c67f648869d1f896ae544bf14"


def pinned(name, pin):
    blob = read(data(f"{SOURCE}/{name}"), 2 * 1024**2)
    if sha256(blob).hexdigest() != pin:
        raise ValueError("DATA1 source hash differs")
    return blob


def relative_labels(spot):
    ma = spot.rolling(TREND).mean()
    dd = spot / spot.rolling(TREND).max() - 1
    vol = spot.pct_change().rolling(VOLATILITY).std() * np.sqrt(365)
    stressed = (dd <= DRAWDOWN) | (vol >= VOL_LIMIT["coin"])
    return pd.Series(np.select([ma.isna() | vol.isna(), (spot < ma) & stressed,
                               (spot > ma) & ~stressed], ["warmup", "bear", "bull"],
                              default="sideways"), index=spot.index).shift(1, fill_value="warmup")


def spot_close(dates):
    base = data("external/crypto/binance/spot_klines_1m/BTCUSDT")
    closes, pins = [], {}
    for month in dates.tz_localize(None).to_period("M").unique().astype(str):
        path = data(base / f"{month}.parquet")
        frame = local_parquet(path, month, ["open_time", "close"])
        if frame is None:
            raise ValueError(f"missing BTC spot month {month}")
        pins[month] = sha256(read(path, 12 * 1024**2)).hexdigest()
        timestamps = pd.to_datetime(frame.open_time, unit="ms", utc=True)
        last = timestamps.dt.hour.eq(23) & timestamps.dt.minute.eq(59)
        closes.append(pd.Series(frame.loc[last, "close"].to_numpy(),
                               index=pd.DatetimeIndex(timestamps[last]).normalize()))
    spot = pd.concat(closes).reindex(dates)
    if spot.isna().any() or (spot <= 0).any():
        raise ValueError("BTC spot end-of-day minute missing or invalid")
    spot.index = spot.index.tz_localize(None)
    return spot, pins


def cohorts(daily, dates, symbols):
    def wide(column):
        return daily.pivot(index="date", columns="symbol", values=column).reindex(
            index=dates, columns=symbols).to_numpy(dtype=float)

    opens, closes, qvol = (wide(name) for name in ("open", "close", "qvol_eff"))
    active = wide("tradable") == 1
    eligible = compute_pit_liquidity_mask(qvol, closes, active)
    return opens, closes, active, eligible, wide


def cashflows(values, active, retire, opens):
    cash = values.copy()
    listed = np.isfinite(opens).argmax(axis=0)
    rows = np.arange(len(active))[:, None]
    before_fill = rows <= listed
    missing = ~np.isfinite(cash)
    check = (rows >= START) & (rows > listed) & ((active.cumsum(axis=0) > 0) & ~retire)
    # An open-gap day can still debit an existing position.
    bad = (missing & check[:, None, :]).any(axis=(0, 1))
    cash = np.where(missing & (~check | before_fill)[:, None, :], 0., cash)
    cash[:START] = np.nan_to_num(cash[:START], nan=0.)
    cash = np.where(retire[:, None, :], 0., cash)
    return cash, bad


def source_panel(daily, arrays, dates, symbols):
    opens, closes, active, eligible, wide = cohorts(daily, dates, symbols)
    settlement = arrays["settlements"].copy()
    # DATA1's last row normally liquidates at its open. The pinned raw event
    # file supplies the 08:00 and 16:00 values separately at build time.
    delist = arrays["delist_day"]
    retire = (delist >= 0) & (np.arange(len(dates))[:, None] >= delist)
    cash, bad_funding = cashflows(settlement, active, retire, opens)
    open_gaps = wide("utc_open_observed") == 0
    keep = ~bad_funding
    kept = tuple(np.asarray(symbols)[keep].tolist())
    if "BTCUSDT" not in kept or len(kept) < 20:
        raise ValueError("insufficient quality-filtered DATA1 symbols")
    active, eligible, opens, closes = (x[:, keep] for x in (active, eligible, opens, closes))
    end = closes[-1].copy()
    trading = np.vstack((active, active[-1]))
    raw_closes = np.vstack((closes, end))
    return SimpleNamespace(
        dates=dates.append(pd.DatetimeIndex([pd.Timestamp(LIQUIDATION, tz="UTC")])),
        symbols=kept, n_symbols=len(kept), n_complete=len(dates), btc_idx=kept.index("BTCUSDT"),
        opens=np.vstack((opens, end)), closes=raw_closes, mark_closes=raw_closes,
        tradable=trading, eligible=eligible,
        highs=wide("high")[:, keep], lows=wide("low")[:, keep], funding=wide("funding")[:, keep],
        settlements=np.concatenate((cash[:, :, keep], np.zeros((1, 3, len(kept))))),
        delist_day=tuple(int(d - 1) if d >= 0 else None for d in delist[keep]),
    ), dict(excluded_funding=list(np.asarray(symbols)[bad_funding]),
            masked_utc_open_days=int(open_gaps.sum()),
            input_symbols=len(symbols), input_daily_rows=len(daily),
            missing_active_slots=int((~np.isfinite(settlement[:, :, keep]) & active[:, None]).sum()))


def alt_reference(source, panel):
    alt = np.array([symbol != "BTCUSDT" for symbol in panel.symbols])
    source = SimpleNamespace(
        dates=panel.dates, symbols=tuple(np.asarray(panel.symbols)[alt].tolist()),
        n_symbols=int(alt.sum()), n_complete=source.n_complete, btc_idx=-1,
        opens=panel.opens[:, alt], mark_opens=panel.opens[:, alt], mark_closes=panel.closes[:, alt],
        tradable=panel.tradable[:, alt], eligible=panel.eligible[:, alt],
        settlements=panel.settlements[:, :, alt],
        delist_day=tuple(dd for dd, included in zip(source.delist_day, alt, strict=True) if included),
    )
    result = simulate_coin_static_ew(source, START)
    if result["failed"]:
        raise ValueError("ALT_EW simulation failed")
    nav = result["nav"].copy()
    nav[-2] = nav[-1]
    return pd.Series(nav[START:-1], index=panel.dates[START:-1].tz_localize(None))


def build():
    dates = pd.date_range(FIRST, LAST, tz="UTC")
    daily = pd.read_parquet(BytesIO(pinned("data1_daily.parquet", DAILY_SHA)))
    funds = pd.read_parquet(BytesIO(pinned("data1_funding.parquet",
        "3c2bb3dddc454bd9291c83cb0aeb3419578bf6f70193dcc80ea270a7f0cf4fea")))
    with np.load(BytesIO(pinned("data1_daily_arrays.npz", ARRAY_SHA)), allow_pickle=False) as archive:
        if not np.array_equal(archive["index_ms"], dates.as_unit("ms").asi8):
            raise ValueError("DATA1 dates differ")
        arrays = {k: archive[k] for k in ("symbols", "settlements", "delist_day")}
    symbols = tuple(arrays["symbols"].tolist())
    if not daily.date.between(dates[0], dates[-1]).all():
        raise ValueError("DATA1 daily input outside pre-sample")
    stamp = dates[-1].value // 1_000_000
    for slot, hour in enumerate((0, 8, 16)):
        rows = funds.loc[funds.scheduled_ms.eq(stamp + hour * 3_600_000)]
        arrays["settlements"][-1, slot] = rows.set_index("symbol").settlement_per_unit.reindex(symbols)
    source, audit = source_panel(daily, arrays, dates, symbols)
    panel, fields = coin_inputs(source)
    fields["signal_close"] = np.where(panel.tradable, source.closes, np.nan)
    fields["signal_close"][-1] = np.nan
    panels = {"full": (panel, Views(panel, fields))}
    halves = np.array_split(np.random.default_rng(20261207).permutation(panel.opens.shape[1]), 2)
    for i, columns in enumerate(halves):
        allowed = np.isin(np.arange(panel.opens.shape[1]), columns)
        group = replace(panel, eligible=panel.eligible & allowed)
        panels[f"symbol_{i}"] = (group, Views(group, fields))
    spot, spot_pins = spot_close(dates)
    benches = _btc_paths(spot.iloc[START:])
    benches["ALT_EW"] = alt_reference(source, panel)
    audit.update(symbols=list(panel.symbols), spot_sha256=spot_pins,
                 active_days=int(panel.tradable[:-1].any(axis=1).sum()),
                 scored_days=len(spot) - START,
                 eligible=[int(p.eligible.any(axis=0).sum()) for p, _ in panels.values()])
    if audit["scored_days"] < 250 or any(count < 8 for count in audit["eligible"][1:]):
        raise ValueError("insufficient days or eligible split symbols")
    return pack("coin", panels, benches, relative_labels(spot), "BTC"), audit
