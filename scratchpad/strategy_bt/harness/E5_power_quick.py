import csv, math, os, sys, statistics as st
inp = os.environ["INPUT"] if "INPUT" in os.environ else "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/input/F-F_Research_Data_Factors_daily.csv"
LO, HI = "19260701", "20020729"
rows = []
with open(inp, encoding="latin-1") as f:
    for line in f:
        p = [x.strip() for x in line.split(",")]
        if len(p) == 5 and p[0].isdigit() and len(p[0]) == 8 and LO <= p[0] <= HI:
            rows.append((p[0], float(p[1]) / 100 + float(p[4]) / 100))
years = {}
for d, r in rows:
    years.setdefault(d[:4], []).append(r)
full = {y: math.prod(1 + x for x in v) - 1 for y, v in years.items() if len(v) >= 200}
ann = list(full.values())
m, s = st.mean(ann), st.stdev(ann)
print("days", len(rows), "first", rows[0][0], "last", rows[-1][0], "full_years", len(ann))
print("annual mkt+rf mean %.2f%% sd %.2f%%" % (100 * m, 100 * s))
print("iid MDE (80pct, two-sided .05) for mean gap, N=%d: %.2f%%/yr" % (len(ann), 100 * 2.8 * s / math.sqrt(len(ann))))
