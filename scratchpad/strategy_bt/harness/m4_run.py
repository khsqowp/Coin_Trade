"""TRAIN-only M4 discovery, frozen hx_coin accounting and H5 circular shifts."""
from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import replace
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

import hx_coin as H
from h5_coin_core import run_circular_shift_null_weights
from m4_plugins import ALT, BTC, DAY, FAMILIES, build_plugin, funding_feature, minute_features
from report_coin import is_flag

GUARD = H.require_within_trading_data
NAV_IDS = ("i37_05", "i06_05", "c12_08", "c28_06")
R2_AXES = {
    "01": ((14, 28, 42), (0.25, 0.60, 1.0)),
    "03": ((14, 28, 42), (0.25, 0.60, 1.0)),
    "07": ((1, 2, 3), (0.30, 0.65, 1.10)),
    "10": ((2, 3, 5), (0.30, 0.65, 1.10)),
    "13": ((1, 2, 3), (0.25, 0.60, 1.0)),
}
R3_GRIDS = {
    "06": (((10, 14, 21), (0.8, 1.0, 1.2)), 0.55),
    "10": (((14, 21, 28), (0.8, 1.0, 1.2)), 0.85),
    "12": (((10, 14, 21), (0.45, 0.60, 0.75)), 0.55),
}


def read_month(path: Path, month: pd.Period, timestamp: str, field: str) -> pd.Series:
    start, month_end = H.lane_s.month_range(month)
    stop = min(month_end, H.LAST_OPEN)
    if stop <= start:
        raise ValueError("month exceeds M4 decision cutoff")
    frame = pq.read_table(GUARD(path), columns=[timestamp, field],
                          filters=[(timestamp, ">=", start), (timestamp, "<", stop)],
                          partitioning=None).to_pandas()
    ts = frame[timestamp]
    if not (pd.api.types.is_integer_dtype(ts) and ts.is_monotonic_increasing
            and ts.is_unique and (ts >= start).all() and (ts < stop).all()):
        raise ValueError(f"invalid timestamps: {path}")
    values = frame[field].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (timestamp == "open_time" and (ts % 60000 != 0).any()):
        raise ValueError(f"invalid data: {path}")
    if "premium" not in str(path) and field == "close" and (values <= 0).any():
        raise ValueError(f"non-positive price: {path}")
    return pd.Series(values, index=ts.to_numpy())


def kraken_prefix(stream, start: int, stop: int) -> pd.Series:
    """Parse prices only in the declared seconds range, stopping at its first boundary."""
    index, close = [], []
    previous = -1
    for row in stream:
        ts_field, _, fields = row.partition(b",")
        ts = int(ts_field)
        if ts <= previous or ts % 60:
            raise ValueError("Kraken timestamps out of order or off minute grid")
        if ts >= stop:
            break
        previous = ts
        if ts >= start:
            value = float(fields.split(b",", 4)[3])
            if not np.isfinite(value) or value <= 0:
                raise ValueError("invalid Kraken close")
            index.append(ts * 1000)
            close.append(value)
    else:
        raise ValueError("Kraken prefix did not reach the interior TRAIN boundary")
    return pd.Series(close, index=pd.Index(index, dtype="int64"), dtype=float)


def kraken_usdt_prices() -> tuple[pd.Series, dict]:
    root = Path("external/crypto/kraken/ohlcvt_full_2026-09-30")
    archive = GUARD(root / "Kraken_OHLCVT_Full.zip")
    start = int(pd.Timestamp("2020-11-01", tz="UTC").timestamp())
    # Stop inside TRAIN with a six-day buffer. November trading prices are unnecessary.
    stop = int(pd.Timestamp("2023-11-01", tz="UTC").timestamp())
    with ZipFile(archive) as zip_file:
        with zip_file.open("XBTUSD_1.csv") as stream:
            btc_usd = kraken_prefix(stream, start, stop)
        with zip_file.open("USDTUSD_1.csv") as stream:
            usdt_usd = kraken_prefix(stream, start, stop)
    # Match same-minute BTC; use only current or previous FX closes, with a 5-minute TTL.
    fx = usdt_usd.reindex(btc_usd.index, method="ffill", tolerance=300_000)
    result = (btc_usd / fx).dropna()
    return result, {"xbtusd_rows": len(btc_usd), "usdtusd_rows": len(usdt_usd),
                    "converted_rows": len(result), "stop_exclusive_utc": "2023-11-01"}


def load_features(include_kraken: bool) -> tuple[pd.DataFrame, dict]:
    root = GUARD(Path("external/crypto/binance"))
    sources = {f"spot_{s}": ("spot_klines_1m", s) for s in (BTC, *ALT)}
    sources.update(um_btc=("um_klines_1m", BTC), premium_btc=("um_premiumIndexKlines_1m", BTC),
                   premium_eth=("um_premiumIndexKlines_1m", ALT[0]))
    kraken, kraken_qa = kraken_usdt_prices() if include_kraken else (None, None)
    daily, funding = [], []
    rows = dict.fromkeys((*sources, "funding"), 0)
    for month in pd.period_range("2020-11", "2023-11", freq="M"):
        frames = {}
        for key, (kind, sym) in sources.items():
            path = root / kind / sym / f"{month}.parquet"
            frames[key] = read_month(path, month, "open_time", "close")
            rows[key] += len(frames[key])
        if kraken is not None:
            first, last = H.lane_s.month_range(month)
            frames["kraken_btc_usdt"] = kraken.loc[(kraken.index >= first) & (kraken.index < last)]
        daily.append(minute_features(frames))
        path = root / "um_fundingRate" / BTC / f"{month}.parquet"
        values = read_month(path, month, "calc_time", "last_funding_rate")
        funding.append(values)
        rows["funding"] += len(values)
    table = pd.concat(daily).asfreq("D")
    table["funding"] = funding_feature(pd.concat(funding)).reindex(table.index)
    return table, {"rows": rows, "available_days": table.notna().sum().to_dict(),
                   "first_day": str(table.index.min()), "last_day": str(table.index.max()), "kraken": kraken_qa}


def existing_nav() -> dict[str, pd.Series]:
    nav = {}
    for key in NAV_IDS:
        p = GUARD(Path("hx_nav") / f"coin_{key}.csv")
        dates, values = [], []
        # H5 exports sorted date,nav,daily_ret. Inspect date before parsing the NAV fields.
        with p.open(encoding="utf-8") as stream:
            if stream.readline().strip() != "date,nav,daily_ret":
                raise ValueError(f"unexpected H5 header: {p}")
            for line in stream:
                date, value, _ = line.split(",")
                if date > "2023-11-06":
                    raise ValueError(f"non-TRAIN NAV file: {p}")
                dates.append(date)
                values.append(float(value))
        series = pd.Series(values, index=pd.to_datetime(dates, utc=True))
        if not series.index.is_unique or not series.index.is_monotonic_increasing or not (
                np.isfinite(series).all() and (series > 0).all()):
            raise ValueError(f"invalid H5 NAV: {p}")
        nav[key] = series
    return nav


def diagnose(cell, plugin, panel, refs, denominator):
    a, b = cell["axis_a"], cell["axis_b"]
    days = np.arange(plugin.warmup, panel.n_complete, plugin.step(a, b), dtype=int)
    targets = plugin.fn(panel.signal_frame(), days, a, b)
    path, _, _ = H.simulate_weights(panel, days, targets, *H.SCENARIOS["base"], long_only=plugin.long_only)
    nav = H.nav_series(path, panel.dates)
    active = nav.iloc[plugin.warmup:]
    returns = H.daily_returns(active).dropna()
    base = cell["base"]
    null, _, _ = run_circular_shift_null_weights(
        panel, plugin.warmup, days, targets, base["net_return"], base["sharpe"],
        H.daily_returns(nav).to_numpy(),
        {"m4_cumulative": denominator, "historical_provisional": 6863 + denominator},
        n_draws=1000, seed=202612064)
    correlations = {}
    for key, ref in refs.items():
        pair = pd.concat([returns, H.daily_returns(ref)], axis=1, join="inner").dropna()
        rho = float(pair.iloc[:, 0].corr(pair.iloc[:, 1])) if len(pair) >= 100 else np.nan
        correlations[key] = {"rho": rho if np.isfinite(rho) else None, "n": len(pair)}
    return {"circular_shift": null, "correlations": correlations,
            "all_abs_corr_lt_0_5": all(v["rho"] is not None and abs(v["rho"]) < 0.5
                                      for v in correlations.values())}


def round_plugins(features: pd.DataFrame, round_number: int):
    if round_number == 1:
        return [build_plugin(features, f"{i:02d}") for i in range(1, 13)], 0
    if round_number == 2:
        selected = [build_plugin(features, key, axes, step=1) for key, axes in R2_AXES.items()]
    else:
        selected = [build_plugin(features, key, axes, exposure=exposure)
                    for key, (axes, exposure) in R3_GRIDS.items()]
    previous = json.loads(GUARD(Path(f"M4_R{round_number - 1}_20261206.json")).read_text())[
        "m4_cumulative_cells"]
    return [replace(p, prefix=f"M4R{round_number}{p.prefix[-2:]}") for p in selected], previous


def run(round_number: int) -> None:
    out = GUARD(Path(f"M4_R{round_number}_20261206.json"))
    if out.exists():
        raise FileExistsError(out)
    if shutil.disk_usage(H._trading_data_root()).free < 40_000_000_000:
        raise OSError("less than 40 GB free")
    # Cache must already exist and match staged manifest. Never write to H2's cache.
    for name in ("daily_panels_v1.meta.json", "daily_panels_v1.npz"):
        if not GUARD(H._cache_dir() / name).is_file():
            raise FileNotFoundError(name)
    meta = json.loads(GUARD(H._cache_dir() / "daily_panels_v1.meta.json").read_text())
    manifest = GUARD(H._default_raw_root() / "MANIFEST.csv")
    if (meta["manifest_sha256"], meta["train_cutoff_ms"], meta["last_open_ms"]) != (
            H.lane_s.digest(manifest), H.TRAIN_CUTOFF, H.LAST_OPEN):
        raise ValueError("frozen cache provenance mismatch")
    panels, _ = H.load_panels()
    panel = panels["um"]
    if panel.index_ms[-1] != H.LAST_OPEN or not np.all(np.diff(panel.index_ms) == DAY):
        raise ValueError("invalid frozen UM panel dates")
    features, qa = load_features(include_kraken=round_number == 2)
    refs = existing_nav()
    engine_refs = refs | {"btc": pd.Series(panel.closes[:, panel.symbols.index(BTC)] /
                                            panel.opens[0, panel.symbols.index(BTC)], index=panel.dates)}
    plugins, previous = round_plugins(features, round_number)
    count = sum(len(p.axes[0]) * len(p.axes[1]) for p in plugins)
    families = {}
    diagnostics = {}
    for plug in plugins:
        family = H.evaluate_plugin(plug, panels, engine_refs)
        family["rebalance_step_days"] = plug.step(None, None)
        family["target_exposure"] = R3_GRIDS[plug.prefix[-2:]][1] if round_number == 3 else 1.0
        families[plug.name] = family
        for cell in family["cells"]:
            cell["flag"] = is_flag(cell)
        flags = [c for c in family["cells"] if c["flag"]]
        viable = [c for c in family["cells"] if c["base"].get("sharpe") is not None]
        # Best Sharpe gets the same diagnostic even when no cell flags.
        representative = max(viable, key=lambda c: c["base"]["sharpe"], default=None)
        selected = {c["id"]: c for c in flags}
        if representative is not None:
            selected[representative["id"]] = representative
        for cell in selected.values():
            diagnostics[cell["id"]] = diagnose(cell, plug, panel, refs, previous + count)
        print(plug.name, f"flags={len(flags)}", f"diagnosed={len(selected)}", flush=True)
    payload = {"lane": "M4", "round": round_number, "scope": "TRAIN_ONLY_NOT_G",
               "train_last_open": str(panel.dates[-1]), "first_day": str(panel.dates[0]),
               "cells_counted_in_denominator": count, "m4_cumulative_cells": previous + count,
               "scenarios": H.SCENARIOS, "data_quality": qa, "families": families,
               "diagnostics": diagnostics, "kraken_evaluated": round_number == 2}
    H.lane_s.write_output(out, json.dumps(payload, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--round", type=int, choices=(1, 2, 3), required=True)
    run(parser.parse_args().round)
