# Metadata only: ticker list, row counts and first date inside the TRAIN cutoff. No prices returned.
import pandas as pd
P = "trading_data/external/equities/us/yahoo_daily_us_etf.parquet"
df = pd.read_parquet(P, columns=["ticker", "date"])
d = pd.to_datetime(df["date"])
if getattr(d.dt, "tz", None) is not None:
    d = d.dt.tz_localize(None)
df = df.assign(date=d)
df = df[df["date"] <= "2018-10-26"]
g = df.groupby("ticker")["date"].agg(["min", "count"])
want = ["SPY","QQQ","IWM","EFA","EEM","TLT","IEF","SHY","GLD","LQD","HYG","TIP","DBC","VNQ","AGG","BIL","UUP","XLU","XLP","VEA"]
print("n_tickers", len(g))
for t in want:
    if t in g.index:
        print(t, g.loc[t,"min"].date(), int(g.loc[t,"count"]))
print("missing:", [t for t in want if t not in g.index])
