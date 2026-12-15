import os
import sys
import io
import json
import hashlib
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))
from research_paths import require_trading_data_dir, require_within_trading_data

ROOT = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
if Path.cwd() != ROOT.parent or HERE != ROOT.parent / "scratchpad/strategy_bt/harness":
    raise RuntimeError("checkout")
PIN = "4818221f1f34493f6ac9bfc42df54b919bf31688c8093e9ab866e538130e7518"
if hashlib.sha256((HERE / "z59_prereg.md").read_bytes()).hexdigest() != PIN:
    raise RuntimeError("prereg")

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.parquet as pq

pa.set_cpu_count(1)
pa.set_io_thread_count(1)
DATES = [pd.date_range(a, b) for a, b in [
    ("2017-08-17", "2019-12-31"), ("2020-01-02", "2020-10-31"),
    ("2020-11-02", "2023-10-31")]]
SKIP = set("AUD BKRW DAI PAX SUSD USDSB USDS UST USDC TUSD BUSD".split())


def path(s):
    return require_within_trading_data(Path(s))


OUT = path("z59_20261215")
SPOT = path("external/crypto/binance/spot_klines_1m")
DEAD = path("external/crypto/binance_delisted/data/spot/monthly/klines")


def month_frame(file, month):
    raw = path(file).read_bytes()
    if file.suffix == ".zip":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            data = z.read(file.stem + ".csv")
        tab = csv.read_csv(pa.BufferReader(data),
            read_options=csv.ReadOptions(autogenerate_column_names=True, use_threads=False),
            convert_options=csv.ConvertOptions(include_columns=["f0", "f1", "f4", "f7"]))
    else:
        tab = pq.ParquetFile(pa.BufferReader(raw)).read(
            columns=["open_time", "open", "close", "quote_volume"], use_threads=False)
    f = tab.to_pandas(use_threads=False)
    f.columns = ["t", "o", "c", "q"]
    t = pd.DatetimeIndex(pd.to_datetime(f.pop("t"), unit="ms"))
    if t.hasnans or t.min() < month.start_time or t.max() > month.end_time:
        raise ValueError(file)
    f.index = t
    f = f[~t.duplicated(keep=False)].sort_index()
    return f.resample("1D").agg({"o": "first", "c": "last", "q": "sum"})


def build(i):
    d = DATES[i]
    frames = {}
    if i == 0:
        raw = path("external/binance_vision_2017_2019/panel/coin_pre2020_daily.npz").read_bytes()
        if hashlib.sha256(raw).hexdigest() != "6efc8b4532595864f724c5352e5896c43b21521aa9a3f7c19fcb84c75bb23b20":
            raise ValueError("panel")
        z = np.load(io.BytesIO(raw), allow_pickle=False)
        meta = json.loads(z["meta"].tobytes())
        assert d.equals(pd.DatetimeIndex(meta["dates"]))
        for j, s in enumerate(meta["symbols"]):
            if s.endswith("USDT") and s[:-4] not in SKIP:
                frames[s] = np.column_stack([z[k][:, j] for k in ("opens","closes","view_quote_volume")])
    for base in ([SPOT, DEAD] if i else [DEAD]):
        for s in sorted(p.name for p in base.iterdir() if p.name.endswith("USDT")):
            if s in frames or s[:-4] in SKIP:
                continue
            parts = []
            for m in pd.period_range(d[0], d[-1], freq="M"):
                file = path(base / s / (f"{m}.parquet" if base == SPOT else f"1m/{s}-1m-{m}.zip"))
                if file.is_file():
                    parts.append(month_frame(file, m))
            if parts:
                frames[s] = pd.concat(parts).reindex(d).to_numpy(float)
    names = ["BTCUSDT"] + sorted(set(frames) - {"BTCUSDT"})
    arr = np.stack([frames[s] for s in names], axis=1)
    assert np.isfinite(arr[:, 0]).all() and (arr[:, 0] > 0).all()
    with path(OUT / f"{i}.npz").open("xb") as f:
        np.savez_compressed(f, bars=arr, names=names, pin=PIN)
    print(i, arr.shape, flush=True)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for i in range(3):
        if not path(OUT / f"{i}.npz").exists():
            build(i)
