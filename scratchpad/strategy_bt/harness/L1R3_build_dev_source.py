#!/usr/bin/env python3
"""L1R3 A4: DEV-only source builder. Reads ONLY archive hour files whose paths are generated for
2026-10-28..2026-11-30 UTC (asserted: no '/2026/12/' path, every date inside the range). It never lists or opens 12-xx.
Outputs in $L1R3_SRC_OUT:
  bars/1m/crypto_perp.parquet            symbol, bar_open_ms, open, close (first/last trade by (trade_ts, trade_id))
  funding/funding_minute_grid.parquet    symbol, minute_open_ms, last_funding_rate, last_next_funding_ts_ms
  spot_parity.parquet (days in $SPOT_DAYS only)   symbol, bar_open_ms, open, close
Grid semantics as t1_bars.funding_grid: row for minute m = last funding event received before minute m's close."""
import os, json, datetime as dt
from multiprocessing import Pool
import numpy as np, pandas as pd

ARCH = "/mnt/hdd2tb/tick_archive"
OUT = os.environ.get("L1R3_SRC_OUT", "./dev_src")
DEV_A, DEV_B = dt.date(2026, 10, 28), dt.date(2026, 11, 30)
UTC = dt.timezone.utc
EPOCH = dt.datetime(1970, 1, 1, tzinfo=UTC)
S0 = int(dt.datetime(2026, 10, 28, tzinfo=UTC).timestamp()) * 1000
MIN = 60000
M = 34 * 1440
SYMS = ["BNB", "BTC", "DOGE", "ETH", "SOL", "XRP"]

MISSING = []  # genuinely absent hour files (path check), disclosed in build summary

def hour_paths(cat, a=DEV_A, b=DEV_B):
    out = []; d = a
    while d <= b:
        for h in range(24):
            p = f"{ARCH}/{d:%Y/%m/%d}/{h:02d}/{cat}.jsonl"
            assert "/2026/12/" not in p and DEV_A <= d <= DEV_B, p
            if os.path.exists(p):
                out.append((d.isoformat(), h, p))
            else:
                MISSING.append(f"{cat}:{d.isoformat()}T{h:02d}")
        d += dt.timedelta(days=1)
    return out

def iso_us(s):
    td = dt.datetime.fromisoformat(s) - EPOCH
    return (td.days * 86400 + td.seconds) * 1_000_000 + td.microseconds

def trade_hour(args):
    """Per (symbol, minute): first and last trade by (trade_ts, trade_id). Duplicated rows carry the same price,
    so duplicates cannot change the first or last price."""
    _, _, p = args
    rows = []
    with open(p) as fh:
        for line in fh:
            o = json.loads(line)
            rows.append((o["symbol"], o["trade_ts"], o["trade_id"], o["price"]))
    if not rows:
        return None
    df = pd.DataFrame(rows, columns=["symbol", "trade_ts", "trade_id", "price"])
    df["minute"] = df.trade_ts // MIN
    df = df.sort_values(["symbol", "minute", "trade_ts", "trade_id"], kind="mergesort")
    g = df.groupby(["symbol", "minute"], sort=False)
    f = g.head(1).reset_index(drop=True); l = g.tail(1).reset_index(drop=True)
    return pd.DataFrame(dict(symbol=f.symbol, minute=f.minute, open_key=f.trade_ts, open_id=f.trade_id, open=f.price,
                             close_key=l.trade_ts, close_id=l.trade_id, close=l.price))

def reduce_minutes(parts):
    d = pd.concat([p for p in parts if p is not None and len(p)], ignore_index=True)
    o = d.sort_values(["symbol", "minute", "open_key", "open_id"]).groupby(["symbol", "minute"], sort=False).head(1)
    c = d.sort_values(["symbol", "minute", "close_key", "close_id"]).groupby(["symbol", "minute"], sort=False).tail(1)
    res = o[["symbol", "minute", "open"]].merge(c[["symbol", "minute", "close"]], on=["symbol", "minute"])
    res["bar_open_ms"] = res.minute * MIN
    return res[["symbol", "bar_open_ms", "open", "close"]].sort_values(["symbol", "bar_open_ms"]).reset_index(drop=True)

def funding_hour(args):
    _, _, p = args
    rc, sym, rate, nxt = [], [], [], []
    with open(p) as fh:
        for line in fh:
            o = json.loads(line)
            rc.append(iso_us(o["ts"])); sym.append(o["symbol"]); rate.append(o["funding_rate"]); nxt.append(o["next_funding_ts"])
    return pd.DataFrame(dict(symbol=sym, rc_us=rc, rate=rate, nxt_ms=nxt))

def main():
    for sub in ("bars/1m", "funding"):
        os.makedirs(os.path.join(OUT, sub), exist_ok=True)
    nw = int(os.environ.get("NW", "4"))
    spot_days = set(x for x in os.environ.get("SPOT_DAYS", "").split(",") if x)
    with Pool(nw) as pool:
        perp = reduce_minutes(pool.map(trade_hour, hour_paths("crypto_perp"), chunksize=4))
        fparts = pool.map(funding_hour, hour_paths("crypto_funding"), chunksize=4)
        spot = None
        if spot_days:
            sp = [x for x in hour_paths("crypto_spot") if x[0] in spot_days]
            spot = reduce_minutes(pool.map(trade_hour, sp, chunksize=4))
    perp = perp[(perp.bar_open_ms >= S0) & (perp.bar_open_ms < S0 + M * MIN)]
    perp.to_parquet(os.path.join(OUT, "bars/1m/crypto_perp.parquet"), index=False)
    fe = pd.concat(fparts, ignore_index=True).sort_values(["symbol", "rc_us"], kind="mergesort")
    close_ms = S0 + MIN * (np.arange(M, dtype=np.int64) + 1)
    grid = []
    for s in SYMS:
        e = fe[fe.symbol == s]
        idx = np.searchsorted(e.rc_us.values, close_ms * 1000, side="left") - 1
        ok = idx >= 0; j = np.where(ok, idx, 0)
        grid.append(pd.DataFrame(dict(symbol=s, minute_open_ms=close_ms - MIN,
                                      last_funding_rate=np.where(ok, e.rate.values[j], np.nan),
                                      last_next_funding_ts_ms=np.where(ok, e.nxt_ms.values[j], np.nan))))
    pd.concat(grid, ignore_index=True).to_parquet(os.path.join(OUT, "funding/funding_minute_grid.parquet"), index=False)
    if spot is not None:
        spot.to_parquet(os.path.join(OUT, "spot_parity.parquet"), index=False)
    json.dump(dict(missing_hours=MISSING), open(os.path.join(OUT, "missing_hours.json"), "w"), indent=1)
    print("built", OUT, "perp_rows", len(perp), "grid_rows", len(grid) * M, "spot_rows", 0 if spot is None else len(spot))

if __name__ == "__main__":
    main()
