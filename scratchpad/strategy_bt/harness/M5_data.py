"""TRAIN-clipped Binance UM aggregation and publication-time alignment for M5."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import shutil
import tempfile

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

import hx_coin as H
from research_paths import require_trading_data_dir, require_within_trading_data

S = H.lane_s
START, STOP = S.START_06, H.LAST_OPEN
OI_DELAY = 15 * S.MINUTE
FUND_DELAY = 5 * S.MINUTE
FIELDS = ["open", "high", "low", "close", "volume", "quote_volume",
          "settlement", "funding", "oi"]


def data_path(relative):
    return require_within_trading_data(relative)


def aggregate(minutes, step):
    groups = minutes.groupby(minutes.index // step * step, sort=True)
    bars = groups.agg(open=("open", "first"), high=("high", "max"),
                      low=("low", "min"), close=("close", "last"),
                      volume=("volume", "sum"), quote_volume=("quote_volume", "sum"))
    return bars.loc[groups.size() == step // S.MINUTE]


def exact_available(series, anchors, delay, sampling):
    """Only the expected observation at/before the anchor may contribute."""
    expected = (anchors - delay) // sampling * sampling
    return series.reindex(expected).to_numpy(dtype=float)


def funding_signal(funding, anchors):
    """Respect the archived calculation timestamp plus a publication buffer."""
    return funding.reindex(anchors - FUND_DELAY, method="ffill").to_numpy(dtype=float)


def read_oi(path, month):
    start, end = S.month_range(month)
    lower = pd.Timestamp(start, unit="ms", tz="UTC").strftime("%Y-%m-%d %H:%M:%S")
    upper = pd.Timestamp(min(end, STOP), unit="ms", tz="UTC").strftime("%Y-%m-%d %H:%M:%S")
    frame = pq.read_table(path, columns=["create_time", "sum_open_interest"],
                          filters=[("create_time", ">=", lower), ("create_time", "<", upper)],
                          partitioning=None).to_pandas()
    idx = pd.to_datetime(frame["create_time"], utc=True).astype("datetime64[ms, UTC]").astype("int64")
    values = frame["sum_open_interest"].to_numpy(dtype=float)
    if ((idx < start) | (idx >= min(end, STOP)) | (idx % (5 * S.MINUTE) != 0)).any():
        raise ValueError("OI timestamps outside expected TRAIN grid")
    if not idx.is_monotonic_increasing or not idx.is_unique:
        raise ValueError("unordered OI observations")
    return pd.Series(np.where(np.isfinite(values) & (values > 0), values, np.nan), index=idx)


def build_symbol(symbol, paths, step):
    bars, marks, funding, oi = [], [], [], []
    for month in S.MONTHS_06:
        minutes, _ = S.read_um_price(paths[S.UM_PRICE, symbol, month], month)
        bars.append(aggregate(minutes, step))
        marks.append(minutes.loc[(minutes.index + S.MINUTE) % S.FUNDING_STEP == 0, "close"])
        funding.append(S.read_um_funding(paths[S.UM_FUNDING, symbol, month], month))
        key = ("um_metrics", symbol, month)
        if key in paths:
            oi.append(read_oi(paths[key], month))
    frame = pd.concat(bars)
    idx = np.arange(START, STOP + 1, step)
    if not np.array_equal(frame.index, idx[:-1]):
        raise ValueError(f"incomplete aggregated bars: {symbol}")
    frame.loc[STOP, ["open", "close"]] = minutes.loc[STOP, "open"]
    mark = pd.concat(marks)
    mark.index += S.MINUTE
    funding = pd.concat(funding)
    cashflow = S.funding_cashflow(funding, mark)
    frame["settlement"] = cashflow.reindex(idx, fill_value=0.0)
    frame["funding"] = funding_signal(funding["last_funding_rate"], idx + step)
    frame["oi"] = exact_available(pd.concat(oi), idx + step, OI_DELAY, 5*S.MINUTE)
    frame.loc[STOP, ["oi", "funding"]] = np.nan
    return frame[FIELDS]


def input_paths():
    root = data_path("aws_sprint/s/raw")
    specs = [spec for spec in S.input_specs(root) if spec[0] != S.SPOT_PRICE]
    S.verify_inputs(root, [spec for spec in specs if str(spec[2]) != "2023-11"])
    oi_root = data_path("aws_sprint/p/raw")
    oi_specs = [("um_metrics", sym, month, key, data_path(oi_root / key))
                for sym in H.UM_SYMBOLS
                for month in pd.period_range("2021-12", "2023-11", freq="M")
                for key in [f"crypto/binance/um_metrics/{sym}/{month}.parquet"]]
    S.verify_inputs(oi_root, [spec for spec in oi_specs if str(spec[2]) != "2023-11"])
    return {(kind, sym, month): path for kind, sym, month, _, path in specs + oi_specs}


def load_panel(minutes):
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if minutes not in (30, 60):
        raise ValueError("unsupported bar duration")
    step = minutes * S.MINUTE
    cache = data_path("cache/hx_coin_intraday")
    target = data_path(cache / f"M5_v1_{minutes}m.parquet")
    manifest = data_path(target.with_suffix(".json"))
    if shutil.disk_usage(cache.parent).free < 40 * 1024**3:
        raise RuntimeError("insufficient disk space")
    idx = np.arange(START, STOP + 1, step)
    if not target.exists():
        paths = input_paths()
        with ThreadPoolExecutor() as pool:
            frames = pool.map(lambda sym: build_symbol(sym, paths, step), H.UM_SYMBOLS)
            frame = pd.concat(dict(zip(H.UM_SYMBOLS, frames)), axis=1)
        cache.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cache, prefix="M5_") as stream:
            frame.to_parquet(stream, compression="zstd")
            os.link(stream.name, target)
        S.write_output(manifest, json.dumps({"rows": len(frame), "sha256": S.digest(target)}))
    metadata = json.loads(manifest.read_text())
    if metadata != {"rows": len(idx), "sha256": S.digest(target)}:
        raise ValueError("M5 cache integrity mismatch")
    frame = pd.read_parquet(target, filters=[("__index_level_0__", "<=", STOP)])
    if not np.array_equal(frame.index, idx):
        raise ValueError("M5 cache grid mismatch")
    return make_panel(frame, idx), frame.xs("oi", axis=1, level=1).to_numpy()[:-1]


def make_panel(frame, idx):
    def values(name):
        return frame.xs(name, axis=1, level=1).to_numpy(dtype=float)

    dates = pd.to_datetime(idx, unit="ms", utc=True)
    opens, closes = values("open"), values("close")
    btc = closes[dates.year == 2022, H.UM_IDX[H.BTC_SYMBOL]]
    settlements = np.zeros((len(idx), 3, len(H.UM_SYMBOLS)))
    settlements[:, 0, :] = values("settlement")
    return H.CryptoPanel(
        "um", H.UM_SYMBOLS, idx, dates, opens, values("high")[:-1], values("low")[:-1],
        closes, values("volume")[:-1], values("quote_volume")[:-1], settlements,
        values("funding")[:-1], float(btc[-1] / opens[dates.year == 2022, H.UM_IDX[H.BTC_SYMBOL]][0] - 1),
        None,
    )
