"""E6 quality checks for spot 1h monthly zips (no return analysis).
Row counts vs expected hours, strictly increasing timestamps, gaps, ms-unit check,
price-level sanity, boundary continuity with the server's existing 2020-01 file, and
byte-equality with the server's existing 2017-2019 hourly copies."""
import csv, glob, hashlib, io, json, os, sys, zipfile, calendar
DL = "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/E6_dl/spot1h"
SRV = "/home/noroot/CODE/Coin_Trade/trading_data/external/binance_vision_2017_2019/hourly"
def rows(path):
    with zipfile.ZipFile(path) as z:
        name = z.namelist()[0]
        with z.open(name) as fh:
            for r in csv.reader(io.TextIOWrapper(fh)):
                if not r or not r[0].isdigit():
                    continue
                yield int(r[0]), float(r[1]), float(r[4])  # open_time, open, close
out = {}
for sym in ["BTCUSDT", "ETHUSDT"]:
    res = []
    for p in sorted(glob.glob(f"{DL}/{sym}-1h-*.zip")):
        ym = os.path.basename(p).split("-1h-")[1][:7]
        y, m = map(int, ym.split("-"))
        exp = calendar.monthrange(y, m)[1] * 24
        ts = []; prices = []
        for t, o, c in rows(p):
            ts.append(t); prices.append(c)
        mono = all(b > a for a, b in zip(ts, ts[1:]))
        diffs = [b - a for a, b in zip(ts, ts[1:])]
        gaps = sum(1 for d in diffs if d != 3600000)
        ms = len(str(ts[0])) == 13
        prices.sort()
        med = prices[len(prices)//2]
        sha_match = None
        s = f"{SRV}/{sym}-1h-{ym}.zip"
        if os.path.exists(s):
            sha_match = hashlib.sha256(open(p,'rb').read()).digest() == hashlib.sha256(open(s,'rb').read()).digest()
        res.append(dict(month=ym, rows=len(ts), expected=exp, rows_ok=len(ts)==exp, monotonic=mono,
                        gaps=gaps, ms_unit=ms, median_close=round(med, 2), same_bytes_as_server=sha_match))
    out[sym] = res
# boundary continuity with server 2019-12 -> 2020-01 (unit sanity)
b = {}
for sym in ["BTCUSDT"]:
    a = list(rows(f"{SRV}/{sym}-1h-2019-12.zip"))[-1]
    n = list(rows(f"/home/noroot/CODE/Coin_Trade/trading_data/external/binance_vision_2017_2019/hourly/{sym}-1h-2020-01.zip"))[0]
    b[sym] = dict(last_2019_12=a[0], first_2020_01=n[0], step_ms=n[0]-a[0], close_last=a[2], open_first=n[1])
out["boundary"] = b
out["n_zips"] = {k: len(v) for k, v in out.items() if isinstance(v, list)}
json.dump(out, open(f"{DL}/E6_qc.json", "w"), indent=1)
bad = [(s, r["month"]) for s in ["BTCUSDT", "ETHUSDT"] for r in out[s] if not (r["rows_ok"] and r["monotonic"] and r["gaps"] == 0 and r["ms_unit"] and r["same_bytes_as_server"] in (True, None))]
print("zips", out["n_zips"], "bad", bad, "boundary", b)
