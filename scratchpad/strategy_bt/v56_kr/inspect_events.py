from pathlib import Path
import pyarrow.parquet as pq
import pandas as pd, numpy as np
BASE = Path("/mnt/hdd2tb/trading_data/external/equities/kr")
CUT = pd.Timestamp("2018-10-26")
P = pq.read_table(BASE / "daily_stocks_current.parquet", columns=["code","date","open","close","change"],
                  filters=[("date","<=",CUT)]).to_pandas().sort_values(["code","date"])
g = P.groupby("code", sort=False)
P["prev"] = g.close.shift(); P["nxt"] = g.close.shift(-1); P["ratio"] = P.close / P.prev
P["d"] = P.date.dt.to_period("Y")
lim = np.where(P.date < "2015-06-15", .15, .30)
over = (P.ratio-1).abs() > lim + .01
inv = 1/P.ratio
k = np.round(inv); is_int = (k>=2)&(k<=50)&(np.abs(inv/k-1)<.03)
print("rows", len(P), "codes", P.code.nunique())
print("over-limit moves", int(over.sum()), "of which ratio ~ 1/k integer:", int((over & is_int).sum()), "| ~k integer up:", int((over & (np.round(P.ratio)>=2) & (np.abs(P.ratio/np.round(P.ratio)-1)<.03)).sum()))
print("over-limit by year", P[over].groupby(P.date.dt.year).size().to_dict())
s = P[over & is_int & (P.prev>0)].copy()
# persistence: is level near new scale 5 trading days later?
pers = []
for idx, r in s.head(4000).iterrows():
    seg = P[(P.code==r.code)&(P.date>r.date)].head(5)
    if len(seg)==0: continue
    pers.append(abs(seg.close.median()/r.close-1) < .25)
print("split-like events sampled", len(pers), "level persists within 25% over next 5 sessions:", float(np.mean(pers)) if pers else None)
print("change == close ratio-1 at split-like rows (median abs diff):", float(np.median(np.abs(s.change-(s.ratio-1)))))
print(s.sample(5, random_state=1)[["code","date","prev","close","change"]].to_string(index=False))
print("sample dates", s.date.dt.year.value_counts().sort_index().to_dict())
