# independent per-event check on the DEV window only, no portfolio code
import json, sys, os, numpy as np, pandas as pd
sys.path.insert(0, "scratchpad/strategy_bt/harness"); import U1_short as U
D = os.environ["TRADING_DATA_DIR"]
days, syms, o, h, c, F = U.load(D + "/external/crypto")
date = pd.to_datetime(days, unit="D"); z = date.searchsorted(pd.Timestamp("2023-10-31"), "right")
r = json.load(open(D + "/cache/u1_20261223/u1_dev.json")); idx = {s: i for i, s in enumerate(syms)}; b = idx["BTCUSDT"]
rows = []
for s, d in r["listed"]:
    i = idx[s]; t = date.searchsorted(pd.Timestamp(d)) + 7; end = min(t + 30, z - 1)
    if t >= z or not np.isfinite(c[t, i]): continue
    good = np.where(np.isfinite(c[t + 1:end + 1, i]))[0]
    if len(good) == 0: continue
    last = t + 1 + good.max()
    stop = np.where(h[t + 1:last + 1, i] >= 2 * c[t, i])[0]
    if len(stop): last = t + 1 + stop[0]; px = max(2 * c[t, i], o[last, i])
    else: px = c[last, i]
    rc, rbt = px / c[t, i] - 1, c[last, b] / c[t, b] - 1
    fund = F[t + 1:last + 1, i].sum() - F[t + 1:last + 1, b].sum()
    rows.append((s, d[:4], rbt - rc + fund - 0.003, rc, fund, bool(len(stop)), last - t < 30 and not len(stop)))
x = pd.DataFrame(rows, columns="s y spread coin fund stop early".split())
print(x.groupby("y").agg(n=("spread", "size"), mean=("spread", "mean"), med=("spread", "median"), win=("spread", lambda v: (v > 0).mean()), coin=("coin", "median"), fund=("fund", "mean"), stop=("stop", "sum"), early=("early", "sum")).round(3).to_string())
print("all n", len(x), "mean", round(x.spread.mean(), 4), "t", round(x.spread.mean() / x.spread.std() * len(x) ** 0.5, 2), "median", round(x.spread.median(), 4))
m = x.assign(m=pd.to_datetime([d for _, d in r["listed"] if True][:0] or x.y, format="%Y")).s  # noqa
print("top5", x.nlargest(5, "spread")[["s", "spread"]].round(2).values.tolist()); print("worst5", x.nsmallest(5, "spread")[["s", "spread", "fund"]].round(2).values.tolist())
print("mean without best 10 events", round(x.spread.sort_values().iloc[:-10].mean(), 4))
n = np.load(D + "/cache/u1_20261223/u1_dev.npz"); v = n["overlay"]
print("overlay daily min max", round(v.min(), 4), round(v.max(), 4), "sum", round(v.sum(), 3), "zero-days", int((v == 0).sum()), "of", len(v))
