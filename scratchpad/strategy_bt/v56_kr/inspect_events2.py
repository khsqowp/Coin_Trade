from pathlib import Path
import pyarrow.parquet as pq
import pandas as pd, numpy as np
BASE = Path("/mnt/hdd2tb/trading_data/external/equities/kr")
CUT = pd.Timestamp("2018-10-26")
def load(name):
    P = pq.read_table(BASE / f"{name}.parquet", columns=["code","date","open","close","change"],
                      filters=[("date","<=",CUT)]).to_pandas().sort_values(["code","date"]).reset_index(drop=True)
    g = P.groupby("code", sort=False)
    P["prev"] = g.close.shift(); P["ratio"] = P.close / P.prev
    P["src"] = name
    return P
for name in ["daily_stocks_current", "daily_stocks_delisted"]:
    P = load(name)
    lim = np.where(P.date < "2015-06-15", .15, .30)
    over = (P.prev > 0) & ((P.ratio-1).abs() > lim + .01)
    inv = 1/P.ratio
    k = np.round(inv); is_split = (k>=2)&(k<=50)&(np.abs(inv/k-1)<.03)
    ku = np.round(P.ratio); is_up = (ku>=2)&(ku<=50)&(np.abs(P.ratio/ku-1)<.03)
    ratio_stats = P.loc[P.prev>0, "change"]
    print(f"[{name}] rows={len(P)} codes={P.code.nunique()} over_limit={int(over.sum())} split_down={int((over&is_split).sum())} split_up={int((over&is_up).sum())} other_over={int((over&~is_split&~is_up).sum())}")
    print("  over_limit by year", P[over].groupby(P.date.dt.year).size().to_dict())
    print("  change==ratio-1 max abs diff:", float(np.nanmax(np.abs(P.change[P.prev>0]-(P.ratio[P.prev>0]-1)))))
    ev = P[over & is_split].copy()
    ev["k"] = k[over & is_split]
    print("  split_down sample:")
    print(ev.sort_values("date").head(6)[["code","date","prev","close","change","k"]].to_string(index=False))
    print("  split_down by year", ev.groupby(ev.date.dt.year).size().to_dict())
    print("  other_over sample:")
    print(P[over & ~is_split & ~is_up].sort_values("date").head(6)[["code","date","prev","close","change"]].to_string(index=False))
