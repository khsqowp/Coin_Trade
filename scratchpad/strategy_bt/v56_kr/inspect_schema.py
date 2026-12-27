from pathlib import Path
import pyarrow.parquet as pq
BASE = Path("/mnt/hdd2tb/trading_data/external/equities/kr")
f = pq.ParquetFile(BASE / "daily_stocks_current.parquet")
print(f.schema_arrow)
print("rows", f.metadata.num_rows)
t = pq.read_table(BASE / "daily_stocks_current.parquet", columns=["code", "date", "close", "change"]).to_pandas()
print(t.dtypes.to_dict())
s = t[t.code.astype(str).str.contains("005930")]
print("samsung rows", len(s), s.code.unique()[:5])
print(s.head(3).to_string()); print(s[(s.date>="2018-04-27")&(s.date<="2018-05-08")].to_string())
print("max date", t.date.max())
