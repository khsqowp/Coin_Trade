"""V56 step 1: verify whether KR 'change' column is split-adjusted, on named TRAIN-period events."""
import sys
from pathlib import Path
import pyarrow.parquet as pq
import pandas as pd

BASE = Path("/mnt/hdd2tb/trading_data/external/equities/kr")
CUT = pd.Timestamp("2018-10-26")
CASES = {"005930": ("2018-04-25", "2018-05-15"), "035420": ("2018-09-28", "2018-10-24")}
for code, (a, b) in CASES.items():
    t = pq.read_table(BASE / "daily_stocks_current.parquet", columns=["code", "date", "open", "close", "volume", "change"],
                      filters=[("code", "=", code), ("date", "<=", CUT), ("date", ">=", pd.Timestamp(a))]).to_pandas()
    t = t[(t.date >= a) & (t.date <= b)].sort_values("date")
    t["ratio_close"] = t.close / t.close.shift() - 1
    print(f"== {code} {a}..{b}")
    print(t.to_string(index=False))
