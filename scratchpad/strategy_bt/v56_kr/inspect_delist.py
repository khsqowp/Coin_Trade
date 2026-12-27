from pathlib import Path
import pyarrow.parquet as pq
import pandas as pd
BASE = Path("/mnt/hdd2tb/trading_data/external/equities/kr")
CUT = pd.Timestamp("2018-10-26")
L = pq.read_table(BASE / "listing_krx_delisted.parquet").to_pandas()
print("delisting cols", L.columns.tolist())
L["Symbol"] = L["Symbol"].astype(str).str.zfill(6)
L["DelistingDate"] = pd.to_datetime(L["DelistingDate"])
W = L[(L.DelistingDate <= CUT) & (L.DelistingDate >= "1996-01-30")]
P = pq.read_table(BASE / "daily_stocks_delisted.parquet", columns=["code","date"], filters=[("date","<=",CUT)]).to_pandas()
g = P.groupby("code").date.agg(["min","max","count"])
W = W.merge(g, left_on="Symbol", right_index=True, how="left")
print("delistings in TRAIN window", len(W), "| with any price rows", int(W["count"].notna().sum()), "| without", int(W["count"].isna().sum()))
ok = W[W["count"].notna()]
gap = (ok.DelistingDate - ok["max"]).dt.days
print("with prices: last price within 7 days of delisting", int((gap<=7).sum()), "| >7 days", int((gap>7).sum()))
print("price codes not in delisting list", len(set(g.index) - set(L.Symbol)))
