from pathlib import Path
import pyarrow.parquet as pq
BASE = Path("/mnt/hdd2tb/trading_data/external/equities/kr")
L = pq.read_table(BASE / "listing_krx_current.parquet").to_pandas()
print(L.columns.tolist()); print(L.head(3).to_string())
name_col = [c for c in L.columns if "Name" in c or "name" in c]
if name_col:
    print(L[L[name_col[0]].astype(str).str.contains("삼성전자|NAVER|네이버")].head(10).to_string())
t = pq.read_table(BASE / "daily_stocks_current.parquet", columns=["code"]).to_pandas()
codes = sorted(t.code.unique())
print("n codes", len(codes), codes[:5], codes[-5:])
print([c for c in codes if c.endswith("930") or c.startswith("0059")][:20])
print([c for c in codes if c in ("035420","35420")])
