from pathlib import Path
import pyarrow.parquet as pq
import pandas as pd
BASE = Path("/mnt/hdd2tb/trading_data/external/equities/kr")
L = pq.read_table(BASE / "listing_krx_current.parquet", columns=["Code", "Name", "Marcap", "Market"]).to_pandas()
P = pq.read_table(BASE / "daily_stocks_current.parquet", columns=["code", "date"]).to_pandas()
g = P.groupby("code").date.agg(["min", "max", "count"])
L["Code"] = L.Code.astype(str).str.zfill(6)
L = L.merge(g, left_on="Code", right_index=True, how="left")
print("listing", len(L), "with prices", L["count"].notna().sum())
miss = L[L["count"].isna()].sort_values("Marcap", ascending=False)
print("missing count", len(miss), "missing marcap share %.3f" % (miss.Marcap.sum() / L.Marcap.sum()))
print(miss.head(15).to_string(index=False))
print("top50 by marcap missing:", miss.head(50).shape[0] and int(L.sort_values("Marcap", ascending=False).head(50)["count"].isna().sum()))
print("prices codes not in listing:", len(set(P.code) - set(L.Code)))
print(g.loc[[c for c in ["000660", "005380", "035720", "005490", "207940", "068270"] if c in g.index]].to_string())
