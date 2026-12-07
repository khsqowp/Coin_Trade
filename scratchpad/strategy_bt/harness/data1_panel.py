"""Convert DATA1 ZIPs to a daily panel and audit strictly pre-November overlaps."""
import hashlib
import io
import json

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from ba2_loaders import compute_pit_liquidity_mask

from data1_archive import MONTHS, START, STOP, FUND, archive_key, daily_key, minute_key, parse, paths
from data1_archive import require_within_trading_data, write

MS_DAY = 86_400_000
OHLC = ["open", "high", "low", "close"]
VALUES = OHLC + ["volume", "quote_volume"]
# Binance's 2020-10-03 LEND/AAVE migration announcement specifies UTC settlement.
EVENTS = {"LENDUSDT": {"delist": "2020-10-10", "source":
          "https://www.binance.com/en/support/announcement/detail/17595222999545348c8acdd5dc41c00a"}}


def local_parquet(path, period, columns):
    path = require_within_trading_data(path)
    if not path.is_file():
        return None
    start = pd.Timestamp(period, tz="UTC")
    low = start.value // 1_000_000
    high = (start + pd.offsets.MonthBegin()).value // 1_000_000
    with path.open("rb") as file:
        table = pq.ParquetFile(file)
        col = table.schema.names.index(columns[0])
        for group in range(table.metadata.num_row_groups):
            stats = table.metadata.row_group(group).column(col).statistics
            if not stats or not stats.has_min_max or not low <= stats.min <= stats.max < high:
                raise ValueError(f"local parquet date boundary unproved: {path.name}")
        frame = table.read(columns=columns).to_pandas()
    times = frame[columns[0]]
    if not ((times >= low) & (times < high)).all() or not times.is_monotonic_increasing or times.duplicated().any():
        raise ValueError("invalid local date order or boundary")
    return frame


def load_minutes(base, out, sym, month):
    key = minute_key(sym, month)
    local = base / "binance/um_klines_1m" / sym / f"{month}.parquet"
    columns = ["open_time", *VALUES]
    existing = local_parquet(local, month, columns)
    if existing is not None:
        return existing, "local_parquet"
    legacy = require_within_trading_data(base / "binance_delisted/data/futures/um/monthly" / key)
    if legacy.is_file():
        return parse(legacy.read_bytes(), "klines", sym, month, interval="1m")[columns], "local_delisted_zip"
    path = require_within_trading_data(out / "raw" / key)
    if path.is_file():
        return parse(verified_zip(path), "klines", sym, month, interval="1m")[columns], "downloaded"
    return None, "missing"


def load_month(base, out, sym, month, days):
    key = archive_key("klines", sym, month)
    monthly = require_within_trading_data(out / "raw" / key)
    if monthly.is_file():
        daily = parse(verified_zip(monthly), "klines", sym, month)
    else:
        daily = pd.concat([
            parse(verified_zip(out / "raw_daily" / daily_key(sym, day)),
                  "klines", sym, month, day=day)
            for day in days
        ], ignore_index=True)
    fund_key = archive_key("fundingRate", sym, month)
    target = require_within_trading_data(out / "raw" / fund_key)
    funding = parse(verified_zip(target), "fundingRate", sym, month) if target.is_file() else pd.DataFrame(columns=FUND)
    existing = require_within_trading_data(base / "binance")
    minutes, minute_source = load_minutes(base, out, sym, month)
    old_fund = local_parquet(existing / "um_fundingRate" / sym / f"{month}.parquet", month, FUND)
    alt_fund = require_within_trading_data(base / "binance_delisted/data/futures/um/monthly" / fund_key)
    if old_fund is None and alt_fund.is_file():
        old_fund = parse(alt_fund.read_bytes(), "fundingRate", sym, month)
    return daily, funding, minutes, old_fund, minute_source


def verified_zip(path):
    path = require_within_trading_data(path)
    sidecar = require_within_trading_data(path.with_suffix(".zip.CHECKSUM"))
    body = path.read_bytes()
    if sidecar.read_text().split() != [hashlib.sha256(body).hexdigest(), path.name]:
        raise ValueError(f"checksum mismatch for {path.name}")
    return body


def validate_daily(frame):
    o, h, l, c, v, q = frame[VALUES].to_numpy().T
    if not np.isfinite(frame[VALUES].to_numpy()).all() or not (
        (l > 0) & (l <= np.minimum(o, c)) & (h >= np.maximum(o, c)) & (v >= 0) & (q >= 0)
        & (frame.open_time % MS_DAY == 0)
        & (frame.close_time == frame.open_time + MS_DAY - 1)
    ).all():
        raise ValueError("invalid OHLCV or UTC daily boundaries")


def align_funding(funding, minutes, previous=None):
    out = funding.copy()
    rates = out.last_funding_rate.to_numpy(dtype=float)
    hours = out.funding_interval_hours.to_numpy(dtype=float)
    raw = out.calc_time.to_numpy(dtype=np.int64)
    scheduled = raw // 60_000 * 60_000
    if not (np.isfinite(rates) & (np.abs(rates) < 1) & np.isin(hours, [1, 2, 4, 8])
            & (raw - scheduled <= 1000)).all() or (np.diff(scheduled) <= 0).any():
        raise ValueError("invalid funding event")
    out["scheduled_ms"] = scheduled
    out["trade_close_before"] = np.nan
    parts = [frame for frame in (previous, minutes) if frame is not None]
    if parts:
        closes = pd.concat(parts).set_index("open_time").close
        out["trade_close_before"] = closes.reindex(scheduled - 60_000).to_numpy()
    out["settlement_per_unit"] = out.trade_close_before * out.last_funding_rate
    return out


def overlap_summary(daily, minutes, funding, old_fund):
    result = {"ohlc_overlap": 0, "ohlc_mismatch": 0, "volume_mismatch": 0,
              "partial_minute_days": 0, "fund_overlap": 0, "fund_mismatch": 0,
              "fund_only_new": 0, "fund_only_local": 0, "ohlc_mismatch_dates": [],
              "volume_mismatch_dates": []}
    if minutes is not None:
        grouped = minutes.groupby(minutes.open_time // MS_DAY * MS_DAY)
        old = grouped.agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                          close=("close", "last"), volume=("volume", "sum"),
                          quote_volume=("quote_volume", "sum"))
        counts = grouped.size()
        result["partial_minute_days"] = int((counts != 1440).sum())
        joined = daily.set_index("open_time").join(old.loc[counts == 1440].add_suffix("_old"), how="inner")
        result["ohlc_overlap"] = len(joined)
        for fields, name, tolerance in [(OHLC, "ohlc_mismatch", 1e-10),
                                        (VALUES[4:], "volume_mismatch", 1e-6)]:
            bad = (~np.isclose(joined[fields], joined[[f"{x}_old" for x in fields]],
                               rtol=tolerance, atol=1e-8)).any(axis=1)
            result[name] = int(bad.sum())
            result[name + "_dates"] = pd.to_datetime(joined.index[bad], unit="ms", utc=True).strftime(
                "%Y-%m-%d").tolist()
    if old_fund is not None:
        joined = funding.merge(old_fund, on="calc_time", suffixes=("", "_old"))
        result["fund_overlap"] = len(joined)
        result["fund_only_new"] = len(funding) - len(joined)
        result["fund_only_local"] = len(old_fund) - len(joined)
        result["fund_mismatch"] = int(((joined.funding_interval_hours != joined.funding_interval_hours_old)
                                     | ~np.isclose(joined.last_funding_rate.astype(float),
                                                   joined.last_funding_rate_old.astype(float),
                                                   rtol=0, atol=1e-12)).sum())
    return result


def convert_symbol(base, out, sym, months, early_days=()):
    bars, funding, qa = [], [], {}
    previous, previous_month = None, None
    for month in months:
        daily, fund, minutes, old_fund, minute_source = load_month(
            base, out, sym, month, sorted(day for day in early_days if day[:7] == month))
        validate_daily(daily)
        qa[month] = {"minute_source": minute_source, **overlap_summary(daily, minutes, fund, old_fund)}
        daily["utc_open_observed"] = (
            daily.open_time.isin(minutes.open_time).astype(float) if minutes is not None else np.nan
        )
        prior_month = str(pd.Period(month) - 1)
        if len(fund) and previous_month != prior_month and prior_month in MONTHS:
            prior_frame, _ = load_minutes(base, out, sym, prior_month)
            previous = prior_frame.tail(1) if prior_frame is not None else None
        bars.append(daily)
        funding.append(align_funding(fund, minutes, previous))
        previous = minutes.tail(1) if minutes is not None else None
        previous_month = month
    daily = pd.concat(bars, ignore_index=True)
    events = pd.concat([f for f in funding if len(f)], ignore_index=True) if any(map(len, funding)) else funding[0]
    settlement_steps = np.diff(events.scheduled_ms)
    expected_steps = events.funding_interval_hours.to_numpy()[1:] * 3_600_000
    if not daily.open_time.is_monotonic_increasing or daily.open_time.duplicated().any():
        raise ValueError("daily symbol crossing is out of order")
    if not events.scheduled_ms.is_monotonic_increasing or events.scheduled_ms.duplicated().any():
        raise ValueError("funding symbol crossing is out of order")
    daily["symbol"] = sym
    events["symbol"] = sym
    daily["date"] = pd.to_datetime(daily.open_time, unit="ms", utc=True)
    day = events.scheduled_ms // MS_DAY * MS_DAY
    daily["funding"] = daily.open_time.map(events.groupby(day).last_funding_rate.sum(min_count=1))
    daily["funding_events"] = daily.open_time.map(day.value_counts()).fillna(0).astype(int)
    volume_ok = (daily.volume > 0) & (daily.quote_volume > 0)
    last_active = daily.loc[volume_ok, "date"].max()
    event = EVENTS.get(sym)
    daily["contract_live"] = True if event is None else daily.date < pd.Timestamp(event["delist"], tz="UTC")
    daily["tradable"] = volume_ok & daily.contract_live & (daily.utc_open_observed != 0)
    daily["qvol_eff"] = daily.quote_volume.where(daily.tradable)
    consecutive = daily.open_time.diff() == MS_DAY
    moves = daily.close.pct_change()
    summary = {
        "first": daily.date.iloc[0].date().isoformat(), "last": daily.date.iloc[-1].date().isoformat(),
        "last_positive_volume_day": None if pd.isna(last_active) else last_active.date().isoformat(),
        "days": len(daily), "internal_missing_days": int((daily.open_time.max() - daily.open_time.min())
                                                        // MS_DAY + 1 - len(daily)),
        "zero_volume_days": int((~volume_ok).sum()),
        "utc_open_not_in_minute_tape": int((daily.utc_open_observed == 0).sum()),
        "utc_open_unverified": int(daily.utc_open_observed.isna().sum()),
        "confirmed_delisting": event,
        "bars_on_or_after_confirmed_delisting": int((~daily.contract_live).sum()),
        "absolute_close_move_ge_30pct_dates": daily.loc[consecutive & (moves.abs() >= .30), "date"]
        .dt.strftime("%Y-%m-%d").tolist(),
        "funding_events": len(events), "funding_step_mismatches": int((settlement_steps != expected_steps).sum()),
        "funding_events_outside_8h_slots": int((events.scheduled_ms % (8 * 3_600_000) != 0).sum()),
        "funding_days_without_events": int((daily.funding_events == 0).sum()),
        "funding_events_without_prior_close": int(events.settlement_per_unit.isna().sum()),
        "overlap": qa,
    }
    return daily, events, summary


def parquet(out, name, frame):
    buf = io.BytesIO()
    frame.to_parquet(buf, index=False, compression="zstd")
    body = buf.getvalue()
    write(out / name, body)
    return {"rows": len(frame), "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}


def panel_arrays(daily, funding, first, last):
    """BA2 price/mask array layout, with explicit historical limits and unknowns."""
    dates = pd.date_range(first, last, tz="UTC", freq="D")
    if dates.empty or dates[0] < START or dates[-1] >= STOP:
        raise ValueError("panel dates outside DATA1")
    daily = daily.loc[daily.date.between(dates[0], dates[-1])]
    symbols = sorted(daily.symbol.unique())
    index_ms = dates.as_unit("ms").asi8

    def wide(field):
        return daily.pivot(index="date", columns="symbol", values=field).reindex(
            index=dates, columns=symbols).to_numpy(dtype=float)

    opens, closes = wide("open"), wide("close").copy()
    tradable = wide("tradable") == 1
    open_available = np.isfinite(opens)
    for field in ("contract_live", "utc_open_observed"):
        if field in daily:
            open_available &= wide(field) != 0
    qvol = wide("qvol_eff")[:-1]
    eligible = compute_pit_liquidity_mask(qvol, closes[:-1], tradable[:-1])
    closes[-1] = opens[-1]
    tradable[-1] = open_available[-1]
    delist_days = [pd.Timestamp(EVENTS[s]["delist"], tz="UTC") if s in EVENTS else None for s in symbols]
    delist_rows = np.array([dates.searchsorted(day) if day is not None and day <= dates[-1] else -1
                            for day in delist_days])
    settlements = np.full((len(dates), 3, len(symbols)), np.nan)
    for slot, hour in enumerate((0, 8, 16)):
        source = funding.loc[funding.scheduled_ms % MS_DAY == hour * 3_600_000]
        wide_fund = source.pivot(index="scheduled_ms", columns="symbol", values="settlement_per_unit")
        settlements[:, slot] = wide_fund.reindex(index=index_ms + hour * 3_600_000,
                                                columns=symbols).to_numpy()
    settlements[-1, 1:] = np.nan
    return {
        "symbols": np.asarray(symbols, dtype=str), "index_ms": index_ms,
        "opens": opens, "highs": wide("high")[:-1], "lows": wide("low")[:-1],
        "closes": closes, "volume": wide("volume")[:-1], "qvol_eff": qvol,
        "funding": wide("funding")[:-1], "settlements": settlements,
        "tradable": tradable, "eligible": eligible,
        "open_available": open_available,
        "delist_day": delist_rows, "is_delisted_symbol": delist_rows >= 0,
    }


def save_arrays(out, daily, funding):
    arrays = panel_arrays(daily, funding, daily.date.min().date(), daily.date.max().date())
    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays)
    body = buf.getvalue()
    write(out / "data1_daily_arrays.npz", body)
    return {"shape": list(arrays["opens"].shape), "sha256": hashlib.sha256(body).hexdigest(),
            "bytes": len(body), "last_row_open_only": True, "funding_slots_utc": [0, 8, 16]}


def main():
    base, out = paths()
    acquisition = json.loads(require_within_trading_data(out / "data1_acquisition.json").read_text())
    early_path = require_within_trading_data(out / "data1_2019_daily.json")
    early = json.loads(early_path.read_text()) if early_path.is_file() else {"found": []}
    minutes_path = require_within_trading_data(out / "data1_minutes.json")
    minute_acquisition = json.loads(minutes_path.read_text()) if minutes_path.is_file() else None
    source = acquisition["candidates"]
    bars, events, qa = [], [], {}
    for sym in sorted(set(source) | {sym for sym, _ in early["found"]}):
        days = [day for symbol, day in early["found"] if symbol == sym]
        availability = set(source.get(sym, {})) | {day[:7] for day in days}
        months = [month for month in MONTHS if month in availability]
        if not months:
            continue
        daily, funding, summary = convert_symbol(base, out, sym, months, days)
        bars.append(daily)
        if len(funding):
            events.append(funding)
        qa[sym] = summary
    daily = pd.concat(bars, ignore_index=True).sort_values(["date", "symbol"]).reset_index(drop=True)
    funding = pd.concat(events, ignore_index=True).sort_values(["scheduled_ms", "symbol"]).reset_index(drop=True)
    btc = daily[daily.symbol == "BTCUSDT"].set_index("date")
    march = btc.loc["2020-03-11":"2020-03-13"]
    x = march.close.pct_change()
    btc_march = btc.loc["2020-03"].close.iloc[-1] / btc.loc["2020-02"].close.iloc[-1] - 1
    result = {
        "acquisition": acquisition,
        "acquisition_2019_daily": early,
        "acquisition_settlement_minutes": minute_acquisition,
        "cells_counted_in_denominator": 0,
        "earliest": daily.date.min().date().isoformat(), "last": daily.date.max().date().isoformat(),
        "requested_start": START.date().isoformat(), "stop_exclusive": STOP.date().isoformat(),
        "symbols": qa,
        "regime": {"btc_close_return_2020_03_12": float(x.iloc[1]),
                   "btc_close_return_2020_03": float(btc_march),
                   "symbols_2020_03_12": int((daily.date == pd.Timestamp("2020-03-12", tz="UTC")).sum())},
        "files": {
            "data1_daily.parquet": parquet(out, "data1_daily.parquet", daily),
            "data1_funding.parquet": parquet(out, "data1_funding.parquet", funding),
            "data1_daily_arrays.npz": save_arrays(out, daily, funding),
        },
    }
    write(out / "data1_quality.json", (json.dumps(result, indent=2, allow_nan=False) + "\n").encode())
    print(f"{len(qa)} symbols, {len(daily)} daily bars, {len(funding)} funding events")


if __name__ == "__main__":
    main()
