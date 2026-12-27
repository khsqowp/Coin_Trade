import pandas as pd
import pyarrow.parquet as pq
P = "trading_data/external/equities/us/yahoo_daily_us_etf.parquet"
t = pq.read_table(P, columns=["ticker"]).to_pandas()
names = set(t["ticker"].unique())
print("has", {k: (k in names) for k in ["SSO","UPRO","TMF","TQQQ","QLD","SPXL","SH","SPXU","SDS","VXX"]})
