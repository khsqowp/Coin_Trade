"""D1 fixed-candidate diagnostic on actual Binance delisting histories."""
import csv
import json
from dataclasses import replace
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

import h10_delisted_panel as H10
import h_d1_paired as paired
import hx_coin as H
from coin_roster_runner import lane_a9
from h_d1_download import LAST_MONTH, SPOT_REUSE, UM, month, verify
from research_paths import require_within_trading_data

DAY = 86_400_000
MINUTE = 60_000
STOP = int(pd.Timestamp("2023-11-01", tz="UTC").timestamp() * 1000)
LUNA_REUSE = int(pd.Timestamp("2022-05-31 06:00", tz="UTC").timestamp() * 1000)
PRICE_COLUMNS = {0: "time", 1: "open", 2: "high", 3: "low", 4: "close", 5: "volume", 7: "quote"}
GROUP = {"klines": "price", "fundingRate": "funding", "markPriceKlines": "mark"}
CANDIDATES = ("I37-05", "I06-05", "I06-05-A9ATR", "C12-08", "C28-06")


def manifest_paths(root):
    path = require_within_trading_data(root / "MANIFEST.csv")
    grouped = {"um": {}, "spot": {}}
    seen = set()
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["key"]
            parts = Path(key).parts
            if key in seen or not month(key) or month(key) > LAST_MONTH or parts[:1] != ("data",):
                raise ValueError(f"Invalid D1 manifest key: {key}")
            market, kind, symbol = ("spot", parts[3], parts[4]) if parts[1] == "spot" else ("um", parts[4], parts[5])
            if market == "um" and symbol[:-4] not in UM:
                raise ValueError(f"Unexpected UM symbol: {symbol}")
            archive = require_within_trading_data(root / key)
            if row["crc_verified"] != "True" or verify(archive, int(row["size_bytes"])) != row["sha256"]:
                raise ValueError(f"Failed archive validation: {key}")
            grouped[market].setdefault(symbol, {}).setdefault(GROUP[kind], []).append(archive)
            seen.add(key)
    if set(grouped["um"]) != {s + "USDT" for s in UM} or not SPOT_REUSE.keys() <= grouped["spot"].keys():
        raise ValueError("D1 mandatory cohort is incomplete")
    return grouped, len(seen)


def load_baselines():
    # Load the existing daily TRAIN aggregate directly, with no raw-loader fallback.
    cache_dir = H._cache_dir()
    path = require_within_trading_data(cache_dir / "daily_panels_v1.npz")
    meta = json.loads(require_within_trading_data(cache_dir / "daily_panels_v1.meta.json").read_text())
    raw_manifest = require_within_trading_data(H._default_raw_root() / "MANIFEST.csv")
    if meta["manifest_sha256"] != H.lane_s.digest(raw_manifest) or meta["last_open_ms"] != H.LAST_OPEN:
        raise ValueError("Unexpected frozen daily cache provenance")
    panels = {}
    with np.load(path, allow_pickle=False) as source:
        for market, symbols in (("um", H.UM_SYMBOLS), ("spot", H.SPOT_SYMBOLS)):
            index = source[f"{market}_index_ms"]
            if index[-1] > H.LAST_OPEN or not np.all(np.diff(index) == DAY):
                raise ValueError("Frozen cache contains an invalid TRAIN index")
            n = np.searchsorted(index, STOP)
            if n == 0 or n == len(index) or index[n] != STOP:
                raise ValueError("Baseline lacks last October session")
            # Terminal row uses 31 October close and carries no November funding.
            arrays = {name: source[f"{market}_{name}"][:n].copy()
                      for name in ("opens", "closes", "highs", "lows", "volume", "qvol_eff", "settlements", "funding")}
            for name in ("opens", "closes"):
                arrays[name] = np.vstack((arrays[name], arrays["closes"][n - 1]))
            arrays["settlements"] = np.concatenate((arrays["settlements"], np.zeros((1, 3, len(symbols)))))
            metrics = meta["panels"][market]
            index = index[:n + 1]
            panels[market] = H.CryptoPanel(
                universe=market, symbols=symbols, index_ms=index, dates=pd.to_datetime(index, unit="ms", utc=True),
                btc_2022=metrics["btc_2022"], btc_2018=metrics["btc_2018"], **arrays,
            )
    return panels


def read_bars(path, columns):
    with ZipFile(path) as archive, archive.open(archive.namelist()[0]) as stream:
        frame = pd.read_csv(stream, header=None, usecols=list(columns))
    frame = frame.rename(columns=columns)
    if not frame.empty and str(frame.iloc[0, 0]) == "open_time":
        frame = frame.iloc[1:]
    frame = frame.apply(pd.to_numeric, errors="raise")
    timestamp = frame.pop("time").to_numpy(dtype=np.int64)
    start = int(pd.Timestamp(month(path.name), tz="UTC").timestamp() * 1000)
    end = int((pd.Timestamp(start, unit="ms", tz="UTC") + pd.offsets.MonthBegin()).timestamp() * 1000)
    if end > STOP or (timestamp < start).any() or (timestamp >= end).any() or (np.diff(timestamp) <= 0).any():
        raise ValueError(f"Invalid bar time: {path.name}")
    if not np.isfinite(frame.to_numpy(dtype=float)).all():
        raise ValueError(f"Invalid numeric values: {path.name}")
    frame.index = timestamp
    return frame


def read_price_history(files, reuse_stop=None):
    bars = pd.concat([read_bars(path, PRICE_COLUMNS) for path in sorted(files)])
    if reuse_stop is not None:
        bars = bars.loc[bars.index < reuse_stop]
    if (bars[["open", "high", "low", "close"]] <= 0).any().any() or (bars[["volume", "quote"]] < 0).any().any():
        raise ValueError("Invalid price or volume")
    active = bars.loc[bars.volume > 0]
    if active.empty:
        raise ValueError("No traded minutes")
    first, last = int(active.index[0]), int(active.index[-1])
    bounded = bars.loc[first:last]
    daily = bounded.groupby(bounded.index // DAY * DAY).agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"),
        close=("close", "last"), volume=("volume", "sum"), quote=("quote", "sum"),
    )
    return daily.loc[daily.volume > 0], bounded.open, first, last


def cashflows(files, marks, trade, first, last):
    events = []
    for path in sorted(files):
        with ZipFile(path) as archive, archive.open(archive.namelist()[0]) as stream:
            frame = pd.read_csv(stream)
        start = pd.Timestamp(month(path.name), tz="UTC")
        end = start + pd.offsets.MonthBegin()
        times = frame["calc_time"].to_numpy(dtype=np.int64)
        rates = frame["last_funding_rate"].to_numpy(dtype=float)
        if ((times < start.timestamp() * 1000).any() or (times >= end.timestamp() * 1000).any()
                or not np.isfinite(rates).all() or (np.abs(rates) >= 1).any()):
            raise ValueError(f"Invalid funding: {path.name}")
        events.extend((int(t) // MINUTE * MINUTE, float(r))
                      for t, r in zip(times, rates) if first <= int(t) // MINUTE * MINUTE <= last)
    if len({t for t, _ in events}) != len(events):
        raise ValueError("Duplicate funding settlement minute")
    by_day = {}
    sources = {"mark": 0, "trade": 0, "missing": 0}
    for t, rate in events:
        price = marks.get(t, np.nan)
        source = "mark"
        if not np.isfinite(price) or price <= 0:
            price = trade.get(t, np.nan)
            source = "trade"
        if not np.isfinite(price) or price <= 0:
            sources["missing"] += 1
            continue
        sources[source] += 1
        slots, daily_rate = by_day.setdefault(t // DAY * DAY, (np.zeros(3), []))
        slots[0 if t % DAY == 0 else 1] += price * rate
        daily_rate.append(rate)
    return by_day, sources


def pad(array, n, value=0.0):
    widths = [(0, 0)] * (array.ndim - 1) + [(0, n)]
    return np.pad(array, widths, constant_values=value)


def extend_panel(base, histories):
    names = tuple(sorted(histories))
    n = len(names)
    blank = {name: pad(getattr(base, name), n, np.nan)
             for name in ("opens", "closes", "highs", "lows", "volume", "qvol_eff")}
    blank.update(settlements=pad(base.settlements, n), funding=pad(base.funding, n))
    panel = replace(base, symbols=base.symbols + names, **blank)
    tradable = pad(np.ones_like(base.opens, dtype=bool), n, False)
    mark_opens, mark_closes = panel.opens.copy(), panel.closes.copy()
    end_days = [None] * len(base.symbols)
    metadata = {}
    for col, symbol in enumerate(names, len(base.symbols)):
        files = histories[symbol]
        reuse = LUNA_REUSE if base.universe == "spot" and symbol == "LUNAUSDT" else None
        daily, trade, first, last = read_price_history(files["price"], reuse)
        marks = pd.concat([read_bars(p, {0: "time", 1: "open"})["open"] for p in sorted(files["mark"])]) if files.get("mark") else pd.Series(dtype=float)
        by_day, sources = cashflows(files.get("funding", []), marks, trade, first, last)
        paired = daily.reindex(panel.index_ms[:-1])
        valid = paired.volume.notna().to_numpy()
        end = None
        if valid.any():
            end = add_history(panel, col, paired, by_day, tradable, mark_opens, mark_closes)
        end_days.append(end)
        metadata[symbol] = {
            "first_active_utc": pd.Timestamp(first, unit="ms", tz="UTC").isoformat(),
            "last_active_utc": pd.Timestamp(last, unit="ms", tz="UTC").isoformat(),
            "active_days_in_panel": int(valid.sum()), "delist_day_idx": end,
            "files": {kind: len(paths) for kind, paths in files.items()},
            "funding_events": sources,
        }
    return H10.DynamicPanel(panel, tradable, mark_opens, mark_closes, tuple(end_days), names, metadata)


def add_history(panel, col, paired, by_day, tradable, mark_opens, mark_closes):
    valid = paired.volume.notna().to_numpy()
    tradable[:-1, col] = valid
    tradable[-1, col] = False
    for attr, field in (("opens", "open"), ("closes", "close"), ("highs", "high"),
                        ("lows", "low"), ("volume", "volume"), ("qvol_eff", "quote")):
        getattr(panel, attr)[:len(paired), col] = paired[field].to_numpy()
    first, last = np.flatnonzero(valid)[[0, -1]]
    carried = paired.close.ffill().to_numpy()
    active = slice(first, last + 1)
    mark_opens[active, col] = np.where(valid, paired.open, carried)[active]
    mark_closes[active, col] = carried[active]
    for i in range(first, last + 1):
        if int(panel.index_ms[i]) in by_day:
            slots, rates = by_day[int(panel.index_ms[i])]
            panel.settlements[i, :, col] = slots
            panel.funding[i, col] = sum(rates)
    return int(last)


def evaluate(candidate, dynamic, forced=None):
    if candidate == "I37-05" and forced is not None:
        return paired.evaluate(dynamic, forced)
    if candidate != "I06-05-A9ATR":
        return H10.evaluate_candidate(candidate, dynamic)
    panel = dynamic.panel
    sf = panel.signal_frame()
    exits, entries = H10.signals_newi06_dynamic(sf, 1.25, 0.85)
    exits, entries = lane_a9.overlays(exits, entries, sf.highs, sf.lows, sf.closes)["A9-ATR"]
    result = {"candidate_id": candidate, "n_symbols": len(panel.symbols), "n_injected": len(dynamic.injected)}
    for name, (fee, lag) in H.SCENARIOS.items():
        path, events = H10.simulate_newi06_dynamic(dynamic, exits, entries, fee, lag)
        score = H.lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
        score["sharpe"] = H.daily_sharpe(H.nav_series(path, panel.dates))
        result[name] = score
        if name == "base":
            result["base_delist_liquidations"] = events
            result["base_injected_breakdown"] = H10._injected_trade_breakdown(path, panel.symbols, set(dynamic.injected))
    return result


def save_panels(path, panels):
    arrays = {}
    for market, dynamic in panels.items():
        panel = dynamic.panel
        for name in ("symbols", "index_ms", "opens", "highs", "lows", "closes", "volume",
                     "qvol_eff", "settlements", "funding"):
            arrays[f"{market}_{name}"] = getattr(panel, name)
        for name in ("tradable", "mark_opens", "mark_closes"):
            arrays[f"{market}_{name}"] = getattr(dynamic, name)
        arrays[f"{market}_delist_day"] = np.array([-1 if d is None else d for d in dynamic.delist_day])
    with path.open("xb") as stream:
        np.savez_compressed(stream, **arrays)


def main():
    td = H._trading_data_root()
    root = require_within_trading_data(td / "external/crypto/binance_delisted")
    cohorts, files = manifest_paths(root)
    bases = load_baselines()
    extended = {market: extend_panel(bases[market], histories) for market, histories in cohorts.items()}
    forced = paired.hedge_exits(extended["um"])
    results = {}
    for candidate in CANDIDATES:
        market = "spot" if candidate == "C28-06" else "um"
        baseline = evaluate(candidate, H10.wrap_base_panel(bases[market]))
        panel = extended[market]
        actual = evaluate(candidate, panel, forced)
        entry = {"baseline": baseline, "augmented": actual}
        if market == "um":
            no_funding = panel.panel.settlements.copy()
            no_funding[:, :, len(bases[market].symbols):] = 0
            control = replace(panel, panel=replace(panel.panel, settlements=no_funding))
            entry["augmented_without_added_symbol_funding"] = evaluate(candidate, control, forced)["base"]
        results[candidate] = entry
    panel_path = require_within_trading_data(td / "d1_daily_panels_20261206.npz")
    payload = {
        "panel_npz": str(panel_path),
        "status": "TRAIN_ONLY_NOT_G", "cells_counted_in_denominator": 0, "grid_cells": 0,
        "fixed_diagnostics": len(CANDIDATES), "archive_month_max": LAST_MONTH,
        "last_price_date": "2023-10-31", "verified_archives": files,
        "manifest_sha256": H.lane_s.digest(require_within_trading_data(root / "MANIFEST.csv")),
        "cohorts": {market: panel.coin_meta for market, panel in extended.items()},
        "results": results,
    }
    out = require_within_trading_data(td / "d1_panel_20261206.json")
    save_panels(panel_path, extended)
    with out.open("x") as stream:
        json.dump(payload, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(f"{out}: {len(CANDIDATES)} fixed diagnostics, 0 new cells, {files} validated archives")


if __name__ == "__main__":
    main()
