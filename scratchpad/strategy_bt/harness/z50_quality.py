"""Z50: data-quality report for the Binance 2017-08..2019-12 archive pull (writes quality.json)."""
import hashlib, io, json, zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path("/home/noroot/CODE/Coin_Trade/trading_data/external/binance_vision_2017_2019")
LOCAL_1M = Path("/home/noroot/CODE/Coin_Trade/trading_data/external/crypto/binance/spot_klines_1m")
GUARD = pd.Timestamp("2020-01-01", tz="UTC")
COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "count",
        "taker_buy_volume", "taker_buy_quote_volume", "ignore"]


def raw(path):
    with zipfile.ZipFile(path) as zf:
        text = zf.read(zf.namelist()[0]).decode()
    df = pd.read_csv(io.StringIO(text), header=None, names=COLS)
    df = df[pd.to_numeric(df.open_time, errors="coerce").notna()].copy()
    ms = df.open_time.astype("int64")
    unit = "us" if ms.max() > 1e14 else "ms"
    ms = ms // 1000 if unit == "us" else ms
    df["ts"] = pd.to_datetime(ms, unit="ms", utc=True)
    if df.ts.max() >= GUARD:
        raise ValueError(f"post-2019 bar: {path}")
    return df, unit


def bars(man, sym, iv):
    frames, units, bad_hash = [], set(), 0
    for key in sorted(k for k in man["files"] if k.startswith(f"spot/klines/{sym}/{iv}/")):
        e = man["files"][key]
        if e["status"] != "ok":
            continue
        p = ROOT / e["file"]
        blob = p.read_bytes()
        if hashlib.sha256(blob).hexdigest() != e["sha256"]:
            bad_hash += 1
            continue
        df, unit = raw(p)
        units.add(unit)
        frames.append(df)
    if not frames:
        return None, units, bad_hash
    return pd.concat(frames).sort_values("ts"), units, bad_hash


def gaps(df, step, first, last):
    expected = pd.date_range(first, last, freq=step)
    have = pd.DatetimeIndex(df.ts.dt.floor(step).unique())
    return int(len(expected) - len(expected.intersection(have))), int(df.ts.duplicated().sum())


def cross_1m(sym, daily):
    """Compare 1d close with the 23:59 close of local 1m klines (2017-08..2019-12 only)."""
    checked = mism = 0
    for ym in sorted({d.strftime("%Y-%m") for d in daily.index}):
        p = LOCAL_1M / sym / f"{ym}.parquet"
        if not p.exists():
            continue
        m = pd.read_parquet(p, columns=["open_time", "close"])
        ts = pd.to_datetime(m.open_time, unit="ms", utc=True)
        last = m[(ts.dt.hour == 23) & (ts.dt.minute == 59)].copy()
        last.index = ts[last.index].dt.normalize()
        for d, c in last.close.items():
            if d in daily.index:
                checked += 1
                mism += not np.isclose(daily.loc[d, "close"], c, rtol=1e-9)
    return checked, int(mism)


def main():
    man = json.loads((ROOT / "manifest.json").read_text())
    out = {"universe_size": len(man["universe"]), "symbols": {}, "issues": []}
    counts = {"files_ok": 0, "files_absent": 0, "checksum_mismatch": 0}
    for e in man["files"].values():
        counts["files_ok" if e["status"] == "ok" else "files_absent" if e["status"] == "absent" else "checksum_mismatch"] += 1
    out["archive_counts"] = counts
    for sym in man["universe"]:
        d1, u1, h1 = bars(man, sym, "1d")
        h1h, uh, hh = bars(man, sym, "1h")
        if d1 is None:
            out["symbols"][sym] = {"spot_1d": None, "note": "no pre-2020 spot monthly archive"}
            continue
        d1 = d1.set_index(d1.ts.dt.normalize())
        first, last = d1.index.min(), d1.index.max()
        miss_d, dup_d = gaps(d1.reset_index(drop=True).assign(ts=d1.index), "D", first, last)
        rec = {"spot_1d": dict(first=str(first.date()), last=str(last.date()), rows=len(d1),
                               missing_days=miss_d, duplicate_ts=dup_d,
                               zero_volume_bars=int((d1.volume == 0).sum()), units=sorted(u1)),
               "bad_hash_files": h1 + hh}
        if h1h is not None:
            hr = h1h.set_index("ts")
            miss_h, dup_h = gaps(h1h.assign(ts=h1h.ts), "h", hr.index.min(), hr.index.max())
            rec["spot_1h"] = dict(first=str(hr.index.min()), last=str(hr.index.max()), rows=len(hr),
                                  missing_hours=miss_h, duplicate_ts=dup_h,
                                  zero_volume_bars=int((hr.volume == 0).sum()), units=sorted(uh))
            agg = hr.groupby(hr.index.normalize()).agg(o=("open", "first"), c=("close", "last"), v=("volume", "sum"))
            both = d1.join(agg, how="inner")
            rec["1d_vs_1h"] = dict(days=len(both),
                                   open_mismatch=int((~np.isclose(both.open, both.o, rtol=1e-9)).sum()),
                                   close_mismatch=int((~np.isclose(both.close, both.c, rtol=1e-9)).sum()),
                                   volume_mismatch=int((~np.isclose(both.volume, both.v, rtol=1e-6)).sum()))
        checked, mism = cross_1m(sym, d1)
        rec["1d_vs_local_1m_close"] = dict(checked=checked, mismatch=mism)
        out["symbols"][sym] = rec
    json.dump(out, open(ROOT / "quality.json", "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in out.items() if k != "symbols"}, indent=1, default=str))


if __name__ == "__main__":
    main()
