"""Frozen Z60 spot replication. No shared ledger or network orders."""
import io
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
from ba5_common import data, digest, encode
from rm0_contract import TrialLedger, TrialRecord, TrialState
import z44_z46_worker as w

PIN = "fcfca1baecd7e01945e69ca0f3660d93afce422ea0ad220bd9afc2c12c20a571"
BASE = "external/binance_vision_2017_2019/"
OUT = BASE + "hourly/"
DATES = {"A": ("2017-08-17", "2019-12-31"), "B": ("2020-01-01", "2020-10-31")}


def select(rows):
    full = [r for r in rows if r["part"] == 0]
    if len(full) != w.K or {tuple(r["cell"]) for r in full} != set(w.GRID):
        raise ValueError("incomplete TRAIN")
    return sorted(full, key=lambda r: (r["p"], r["cell"]))[:40]


def adjust(rows):
    high = 0.
    for i, r in enumerate(sorted(rows, key=lambda x: x["p"])):
        high = min(1., max(high, r["p"]*(len(rows)-i)))
        r["holm"] = high
        r["cumulative"] = [min(1., r["p"]*n) for n in (4327751, 5205418)]
        r["confirmed"] = (r["direction"] and r["positive"] and high <= .05
                          and (r["phase"] == "B" or r["max_share"] <= .7))


def score(bars, cell):
    width, kind, mode, n = cell[:4]
    # Z46 computes independent column scores in blocks of four.
    size = bars.shape[1] if kind == 2 else 2
    blocks = []
    for i in range(0, size, 4):
        ids = np.arange(i, i+4) % bars.shape[1]
        blocks.append(w.scores(bars[:, ids], width, mode, n))
    return np.hstack(blocks)[:, :size]


def references(bars):
    first = bars[:, :, 8].argmax(0)
    if not bars[:, :, 8].any(0).all() or not bars[-1, :, 8].all():
        raise ValueError("boundary")
    price, rates = w.marks(bars)
    btc = np.ones(len(price))
    ratio = price[first[0]:, 0]/price[first[0], 0]
    btc[first[0]:] = ratio-w.COST
    btc[-1] -= ratio[-1]*w.COST
    ew = w.equal_weight(price, rates, first)
    if not (np.isfinite(ew) & (ew > 0)).all():
        raise ValueError("EW")
    return np.array([w.daily(np.diff(np.log(v), prepend=0.)) for v in (btc, ew)])


def checked(blob, sha):
    if digest(blob) != sha:
        raise ValueError("checksum")
    return blob


def archive(sym, month, manifest):
    name = f"{sym}-1h-{month}.zip"
    key = f"spot/klines/{sym}/1h/{name}"
    dst = data(OUT+name)
    if month < "2020-01":
        entry = manifest[key]
        if entry["status"] == "absent":
            return None
        sha = entry["sha256"]
        blob = checked(data(BASE+"raw/"+key).read_bytes(), sha)
    else:
        from z50_download import fetch
        url = f"https://data.binance.vision/data/spot/monthly/klines/{sym}/1h/{name}"
        proof = data(OUT+name+".CHECKSUM")
        checksum = proof.read_bytes() if proof.exists() else fetch(url+".CHECKSUM")
        if not checksum:
            raise ValueError(name)
        sha = checksum.decode().split()[0]
        blob = checked(dst.read_bytes() if dst.exists() else fetch(url), sha)
        if not proof.exists():
            proof.write_bytes(checksum)
    if not dst.exists():
        dst.write_bytes(blob)
    checked(dst.read_bytes(), sha)
    df = pd.read_csv(io.BytesIO(blob), compression="zip", header=None,
                     usecols=[0, 1, 2, 3, 4, 5, 9])
    df.index = pd.to_datetime(df.pop(0), unit="ms", utc=True)
    df[7] = df[8] = 1.
    return df


def minute(sym, month):
    from data1_panel import local_parquet
    cols = ["open_time", "open", "high", "low", "close", "volume", "taker_buy_volume"]
    path = data(f"external/crypto/binance/spot_klines_1m/{sym}/{month}.parquet")
    df = local_parquet(path, month, cols)
    if df is None:
        return None
    df.index = pd.to_datetime(df.pop("open_time"), unit="ms", utc=True)
    df.columns = [1, 2, 3, 4, 5, 9]
    g = df.resample("1h")
    a = g.agg({1:"first", 2:"max", 3:"min", 4:"last", 5:"sum", 9:"sum"})
    a[1] = df[1].reindex(a.index)
    a[7] = g.size().eq(60).astype(float)
    a[8] = a[1].notna().astype(float)
    return a.dropna(subset=[1])


def preload(syms, manifest):
    from concurrent.futures import ThreadPoolExecutor
    jobs = [(s, f"2020-{m:02d}") for s in syms for m in range(1, 11)]
    def load(job):
        s, m = job
        if not data(f"external/crypto/binance/spot_klines_1m/{s}/{m}.parquet").exists():
            archive(s, m, manifest)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(load, jobs))


def panel(phase, syms, manifest):
    if phase == "B":
        preload(syms, manifest)
    start, end = DATES[phase]
    axis = pd.date_range(start, end+" 23:00", freq="h", tz="UTC")
    bars = np.zeros((len(axis), len(syms), 9))
    bars[:, :, :6] = np.nan
    sources = {}
    for j, sym in enumerate(syms):
        for month in pd.period_range(start, end, freq="M").astype(str):
            frame = minute(sym, month) if phase == "B" else None
            source = "minute"
            if frame is None:
                frame = archive(sym, month, manifest)
                source = "zip"
            if frame is None:
                continue
            aligned = frame.index == frame.index.floor("h")
            skipped = int((~aligned).sum())
            frame = frame.loc[aligned]
            ix = axis.get_indexer(frame.index)
            a = frame.to_numpy(float)
            if ((ix < 0).any() or not frame.index.is_unique or not np.isfinite(a).all()
                    or (a[:, :4] <= 0).any() or not (frame.index.strftime("%Y-%m") == month).all()):
                raise ValueError((sym, month))
            bars[ix, j, :6] = a[:, :6]
            bars[ix, j, 7:] = a[:, 6:]
            sources[sym+month] = [source, len(a), digest(a.tobytes()+ix.tobytes()), skipped]
    return bars, axis[::24].year.to_numpy(), sources


def evaluate(phase, candidates, bars, years):
    refs = references(bars)
    valuation = w.marks(bars)
    rows = []
    for train in candidates:
        cell = train["cell"]
        signals = score(bars, cell)
        trades = w.orders(signals, cell, range(len(bars[0])), len(bars))
        daily, count, _ = w.path(bars, trades, valuation)
        m = w.metrics(daily, refs, years)
        old = [train["excess"][i] for i in (0, 2)]
        rows.append(dict(phase=phase, cell=cell, train=old, train_p=train["p"],
                         direction=min(old+m["excess"]) > 0, trades=count, **m))
    adjust(rows)
    return dict(benchmarks=np.expm1(refs.sum(1)).tolist(), rows=rows)


def main():
    root = data(OUT)
    if shutil.disk_usage(root.parent).free < 40*10**9:
        raise RuntimeError("disk")
    checked(Path(__file__).with_name("z60_prereg.md").read_bytes(), PIN)
    raw = data("cache/z44_20261214/aws_r46/results/train_frozen.json").read_bytes()
    checked(raw, "c940f59501f98682f9b79664ad988086cc67518934e477f22dab7ba1d3e65536")
    candidates = select(json.loads(raw)["rows"])
    with np.load(data(BASE+"panel/coin_pre2020_daily.npz")) as z:
        names = json.loads(z["meta"].tobytes())["symbols"]
    syms = sorted(names, key=lambda s: (s not in ("BTCUSDT", "ETHUSDT"), s))
    if len(set(syms)) != 37 or syms[:2] != ["BTCUSDT", "ETHUSDT"]:
        raise ValueError(syms)
    root.mkdir(exist_ok=True)
    manifest = json.loads(data(BASE+"manifest.json").read_bytes())["files"]
    ledger = TrialLedger()
    keys = [r["cell"] for r in candidates]+["BTC", "EW"]
    ids = {p: [ledger.admit(digest(encode([PIN, p, k]))).cell_id for k in keys] for p in DATES}
    result = dict(ids=ids, symbols=syms, pin=PIN, ledger=ledger.summary())
    data(OUT+"z60_admitted.json").write_bytes(encode(result))
    for phase in DATES:
        bars, years, sources = panel(phase, syms, manifest)
        result[phase] = evaluate(phase, candidates, bars, years)
        result[phase]["sources"] = sources
        for cid in ids[phase]:
            ledger.update(TrialRecord(cid, TrialState.SCREENED))
        result["ledger"] = ledger.summary()
        data(OUT+"z60_results.json").write_bytes(encode(result))
        print(phase, result[phase]["benchmarks"], flush=True)


if __name__ == "__main__":
    main()
