"""V6 Korea-premium phase 1: data collection only (descriptive coverage). No strategy returns, no premium-vs-price analysis.
Usage: V6_upbit.py fetch   (Upbit candles + FX, network)
       V6_upbit.py build   (Binance 1m -> 1h/1d from server archive, coverage, MANIFEST)
"""
import csv, hashlib, json, os, sys, time, urllib.request, urllib.error, glob
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path("/home/noroot/CODE/Coin_Trade/trading_data/external/crypto")
OUT = ROOT / "upbit_premium"
RAW = OUT / "raw"
UA = "research-client/1.0"
CUTOFF = datetime(2026, 12, 1, tzinfo=timezone.utc)   # drop everything at or after this instant
FLOOR = datetime(2017, 8, 1, tzinfo=timezone.utc)
MARKETS = ["KRW-BTC", "KRW-ETH", "KRW-XRP", "KRW-USDT"]
BINANCE = ["BTCUSDT", "ETHUSDT", "XRPUSDT"]
SLEEP = 0.25  # ~4 req/s, well under Upbit's public candle limit

def get_json(url):
    back = 2.0
    for attempt in range(7):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                time.sleep(back); back *= 2; continue
            raise
        except urllib.error.URLError:
            time.sleep(back); back *= 2
    raise RuntimeError(f"gave up on {url}")

def fetch_upbit(market, kind):
    """kind: 'days' or 'minutes/60'. Pages backwards with `to`; never requests past CUTOFF."""
    fname = f"upbit_{'days' if kind == 'days' else '60m'}_{market}.csv"
    rows, to = {}, CUTOFF.strftime("%Y-%m-%dT%H:%M:%SZ")
    while True:
        url = f"https://api.upbit.com/v1/candles/{kind}?market={market}&count=200&to={to}"
        page = get_json(url)
        time.sleep(SLEEP)
        if not page:
            break
        for c in page:
            rows[c["candle_date_time_utc"]] = c
        oldest = min(c["candle_date_time_utc"] for c in page)
        if oldest <= FLOOR.strftime("%Y-%m-%dT%H:%M:%S") or oldest == to[:19]:
            break
        to = oldest + "Z"
    keep = [rows[k] for k in sorted(rows) if datetime.fromisoformat(k).replace(tzinfo=timezone.utc) < CUTOFF]
    cols = ["market", "candle_date_time_utc", "candle_date_time_kst", "opening_price", "high_price",
            "low_price", "trade_price", "candle_acc_trade_price", "candle_acc_trade_volume"]
    with open(RAW / fname, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader(); w.writerows(keep)
    return fname, len(keep), keep[0]["candle_date_time_utc"] if keep else None, keep[-1]["candle_date_time_utc"] if keep else None

def fetch_fx():
    # ECB reference rates via Frankfurter (no key). KRW is in the ECB list; business days only.
    url = "https://api.frankfurter.app/2017-08-01..2026-11-30?from=USD&to=KRW"
    d = get_json(url)
    rates = d["rates"]
    fname = "fx_usdkrw_daily_ecb.csv"
    with open(RAW / fname, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["date", "usdkrw_ecb_ref"])
        for day in sorted(rates):
            if datetime.fromisoformat(day).replace(tzinfo=timezone.utc) < CUTOFF:
                w.writerow([day, rates[day]["KRW"]])
    return fname, sum(1 for k in rates if k < "2026-12-01"), min(rates), max(k for k in rates if k < "2026-12-01")

def fetch():
    RAW.mkdir(parents=True, exist_ok=True)
    log = []
    log.append(fetch_fx())
    for m in MARKETS:
        for kind in ["days", "minutes/60"]:
            r = fetch_upbit(m, kind)
            print(json.dumps({"file": r[0], "rows": r[1], "first": r[2], "last": r[3]}), flush=True)
            log.append(r)
    return log

def build():
    import pandas as pd
    OUT.mkdir(parents=True, exist_ok=True)
    cov = {"cutoff_utc": CUTOFF.isoformat(), "binance": {}, "upbit": {}, "fx": {}}
    proc = OUT / "processed"; proc.mkdir(exist_ok=True)
    for s in BINANCE:
        files = sorted(glob.glob(str(ROOT / "binance/spot_klines_1m" / s / "*.parquet")))
        parts = []
        for fp in files:
            df = pd.read_parquet(fp, columns=["open_time", "open", "high", "low", "close", "quote_volume", "count"])
            parts.append(df)
        m = pd.concat(parts, ignore_index=True)
        ot = m["open_time"].astype("int64")
        ot = ot.where(ot < 1e14, ot // 1000)  # archive mixes microseconds and milliseconds
        m["ts"] = pd.to_datetime(ot, unit="ms", utc=True)
        m = m[m["ts"] < CUTOFF].drop_duplicates("ts").sort_values("ts").set_index("ts")
        cov["binance"][s] = {"minute_rows": len(m), "first": str(m.index[0]), "last": str(m.index[-1])}
        for label, rule in [("1h", "1h"), ("1d", "1D")]:
            g = m.resample(rule).agg({"open": "first", "high": "max", "low": "min", "close": "last",
                                      "quote_volume": "sum", "count": "sum"}).dropna(subset=["open"])
            g["minute_rows"] = m["open"].resample(rule).count().reindex(g.index)
            g.reset_index().rename(columns={"ts": "bar_open_utc"}).to_csv(
                proc / f"binance_{s}_{label}.csv", index=False)
            full = 60 if label == "1h" else 1440
            cov["binance"][s][label] = {"bars": len(g), "bars_with_full_minutes": int((g["minute_rows"] == full).sum())}
        del m, parts
    # Upbit coverage (raw files only; no premium computed)
    for f in sorted(RAW.glob("upbit_*.csv")):
        df = pd.read_csv(f)
        t = pd.to_datetime(df["candle_date_time_utc"])
        step = "1D" if "days" in f.name else "1h"
        full_idx = pd.date_range(t.min(), t.max(), freq=step)
        cov["upbit"][f.name] = {"rows": len(df), "first": str(t.min()), "last": str(t.max()),
                                "duplicate_ts": int(t.duplicated().sum()),
                                "missing_bars_in_span": int(len(full_idx) - t.nunique())}
    fx = pd.read_csv(RAW / "fx_usdkrw_daily_ecb.csv")
    fxd = pd.to_datetime(fx["date"])
    cov["fx"] = {"rows": len(fx), "first": str(fxd.min().date()), "last": str(fxd.max().date()),
                 "weekend_rows": int((fxd.dt.weekday >= 5).sum())}
    (OUT / "coverage.json").write_text(json.dumps(cov, indent=2, ensure_ascii=False), encoding="utf-8")
    # MANIFEST: sha256 of every file under upbit_premium except the manifest itself
    lines = []
    for p in sorted(x for x in OUT.rglob("*") if x.is_file() and x.name != "MANIFEST.sha256"):
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        lines.append(f"{h}  {p.relative_to(OUT)}  bytes={p.stat().st_size}")
    (OUT / "MANIFEST.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(cov, indent=1, ensure_ascii=False))
    print(f"manifest_files={len(lines)}")

if __name__ == "__main__":
    {"fetch": fetch, "build": build}[sys.argv[1]]()
