"""Z50: pre-2020 daily panel (2017-08-17..2019-12-31) in the z34 field layout.

Source: Binance public spot 1d monthly archives verified by z50_download.py. No bar on or after
2020-01-01 is read. Field order follows z34_inputs.FIELDS minus `settlements` (spot has no funding
settlements); views follow z34 `close, high, low, funding` (funding is all-missing for spot).
"""
import io, json, zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from ba2_loaders import compute_pit_liquidity_mask

ROOT = Path("/home/noroot/CODE/Coin_Trade/trading_data/external/binance_vision_2017_2019")
FIRST, LAST = pd.Timestamp("2017-08-17", tz="UTC"), pd.Timestamp("2019-12-31", tz="UTC")
FIELDS = ("opens", "closes", "tradable", "eligible", "retire")
VIEWS = ("signal_close", "high", "low", "funding", "quote_volume")
MIN_BARS = 30


def read_daily(zip_path):
    """Parse one monthly 1d zip into a frame indexed by UTC date; enforces the 2020 guard."""
    with zipfile.ZipFile(zip_path) as zf:
        raw = zf.read(zf.namelist()[0]).decode()
    cols = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume"]
    df = pd.read_csv(io.StringIO(raw), header=None, usecols=range(8), names=cols)
    df = df[pd.to_numeric(df.open_time, errors="coerce").notna()].astype(float)
    ms = df.open_time.astype("int64")
    ms = ms // 1000 if ms.max() > 1e14 else ms
    df.index = pd.to_datetime(ms, unit="ms", utc=True).dt.normalize()
    if df.index.max() > pd.Timestamp("2019-12-31", tz="UTC"):
        raise ValueError(f"post-2019 bar in {zip_path}")
    return df.drop(columns=["open_time", "close_time"]).loc[~df.index.duplicated(keep="first")]


def build_arrays(bars, symbols, dates=None):
    """bars: {symbol: daily frame}. Returns dict of (dates, symbols) float/bool arrays in z34 layout."""
    dates = pd.date_range(FIRST, LAST, freq="D") if dates is None else dates
    if dates.max() > LAST:
        raise ValueError("date guard: axis beyond 2019-12-31")
    cols = {}
    for name in ("open", "high", "low", "close", "quote_volume", "volume"):
        cols[name] = np.column_stack([bars[s][name].reindex(dates).to_numpy(float) if s in bars
                                     else np.full(len(dates), np.nan) for s in symbols])
    close = np.where(np.isfinite(cols["close"]) & (cols["close"] > 0), cols["close"], np.nan)
    tradable = np.isfinite(close)
    qvol = np.nan_to_num(cols["quote_volume"], nan=0.0)
    eligible = compute_pit_liquidity_mask(qvol, close, tradable)
    z = np.zeros_like(tradable)
    return {
        "opens": np.where(tradable, cols["open"], np.nan), "closes": close,
        "tradable": tradable, "eligible": eligible, "retire": z,
        "view.signal_close": close, "view.high": np.where(tradable, cols["high"], np.nan),
        "view.low": np.where(tradable, cols["low"], np.nan),
        "view.funding": np.full(close.shape, np.nan),
        "view.quote_volume": np.where(tradable, cols["quote_volume"], np.nan),
    }, dates


def usable(bars, symbols):
    """Usable-symbol rule: at least MIN_BARS daily bars with positive close inside the window."""
    keep = [s for s in symbols if s in bars and (bars[s].close > 0).sum() >= MIN_BARS]
    return keep


def write_npz(path, bars, symbols, meta_extra):
    arrays, dates = build_arrays(bars, symbols)
    keep = usable(bars, symbols)
    idx = [symbols.index(s) for s in keep]
    out = {k: v[:, idx] for k, v in arrays.items()}
    meta = dict(panel="pre2020", market="coin", timezone="UTC", kind="coin_spot_1d",
                dates=dates.strftime("%Y-%m-%d").tolist(), symbols=keep,
                fields=list(FIELDS), views=["signal_close", "high", "low", "funding", "quote_volume"],
                missing="NaN for prices; tradable/eligible False", **meta_extra)
    np.savez_compressed(path, dates_ms=dates.as_unit("ms").asi8,
                        meta=np.frombuffer(json.dumps(meta).encode(), dtype=np.uint8),
                        **{k.replace("view.", "view_"): v for k, v in out.items() if k not in FIELDS},
                        **{k: out[k] for k in FIELDS})
    return meta


def load_symbol(man, sym, iv="1d"):
    """Concatenate verified monthly zips for one symbol; re-hash each file before parsing."""
    import hashlib
    frames = []
    for key in sorted(k for k in man["files"] if k.startswith(f"spot/klines/{sym}/{iv}/")):
        entry = man["files"][key]
        if entry["status"] != "ok":
            continue
        blob = (ROOT / entry["file"]).read_bytes()
        if hashlib.sha256(blob).hexdigest() != entry["sha256"]:
            raise ValueError(f"hash mismatch {key}")
        frames.append(read_daily(ROOT / entry["file"]))
    return pd.concat(frames).sort_index() if frames else None


def main():
    man = json.loads((ROOT / "manifest.json").read_text())
    bars = {}
    for sym in man["universe"]:
        frame = load_symbol(man, sym)
        if frame is not None:
            bars[sym] = frame
    out = ROOT / "panel" / "coin_pre2020_daily.npz"
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = write_npz(out, bars, man["universe"],
                     dict(source="binance spot 1d monthly zips, sha256 verified",
                          no_pre2020_history=[s for s in man["universe"] if s not in bars]))
    print("panel symbols", len(meta["symbols"]), "dates", len(meta["dates"]), "->", out)


if __name__ == "__main__":
    main()
