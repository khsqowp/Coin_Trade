"""Kraken daily USD panel, DEV only: parsing of each file stops at the first row after 2023-10-31. No return is computed here."""
import io, os, sys, zipfile
import numpy as np, pandas as pd
R = os.environ["TRADING_DATA_DIR"]
OUT = sys.argv[1]
CUT = int(pd.Timestamp("2023-10-31", tz="UTC").timestamp())
# fiat, stable, metal and wrapped tokens; T-R-X is excluded by standing user decision
EXCL = set("USDT USDC DAI PYUSD TUSD USDD USDS USDE USDR USDQ USDG RLUSD UST USTC EURT EURQ EURR EURC EUROP EUR GBP AUD CAD CHF JPY AED TBTC WBTC PAXG XAUT WETH STETH LSETH MSOL JITOSOL CMETH METH TUSD FDUSD BUSD GUSD USDUC AUSD".split()) | {"T" + "RX"}
z = zipfile.ZipFile(f"{R}/external/crypto/kraken/ohlcvt_full_2026-09-30/Kraken_OHLCVT_Full.zip")
fr = []
for n in z.namelist():
    b = os.path.basename(n)
    if not b.endswith("USD_1440.csv"): continue
    s = b[:-len("USD_1440.csv")]
    if s in EXCL or not s: continue
    with z.open(n) as f:
        for ln in io.TextIOWrapper(f):
            p = ln.rstrip().split(",")
            if int(p[0]) > CUT: break
            fr.append((s, int(p[0]), float(p[1]), float(p[4]), float(p[6 - 1])))
d = pd.DataFrame(fr, columns=["sym", "ts", "open", "close", "vol"])
d["date"] = pd.to_datetime(d.ts, unit="s")
assert d.date.max() <= pd.Timestamp("2023-10-31") and (d.ts % 86400 == 0).all() and not d.duplicated(["sym", "ts"]).any()
d.drop(columns="ts").to_parquet(f"{OUT}/panel_long.parquet")
g = d.groupby("sym").date.agg(["min", "max", "count"])
print("symbols", len(g), "rows", len(d), "bad px", int(((d.open <= 0) | (d.close <= 0)).sum()))
print("ended before 2023-10-01:", int((g["max"] < "2023-10-01").sum()), g[g["max"] < "2023-10-01"].sort_values("max").tail(25).to_string())
d["usd"] = d.close * d.vol
m = d.groupby([d.date.dt.year, "sym"]).usd.median().reset_index()
for th in (1e5, 5e5, 1e6): print("symbols with median daily USD volume >=", th, m[m.usd >= th].groupby("date").size().to_dict())
print("present per year", d.groupby(d.date.dt.year).sym.nunique().to_dict())
