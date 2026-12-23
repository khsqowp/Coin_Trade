"""Daily zips -> T x N panel (assets split at gaps and redenominations). Ends 2023-10-31. No strategy return is computed."""
import csv, glob, io, os, re, sys, zipfile
import numpy as np, pandas as pd
END = os.environ.get("END", "2023-10-31")
R = os.environ["TRADING_DATA_DIR"] + "/external/crypto/binance_spot_1d_all" + os.environ.get("SUF", ""); OUT = sys.argv[1]
STABLE = set("USDC BUSD TUSD USDP PAX USDS USDSB DAI SUSD UST USTC FDUSD AEUR EUR GBP AUD BIDR IDRT BRL TRY RUB UAH NGN ZAR PAXG WBTC WBETH BKRW BVND VAI".split()) | set(os.environ.get("NEWSTABLE", "").split())
man = list(csv.reader(open(f"{R}/MANIFEST.csv")))[1:]
assert man and all(m[1] == "OK" for m in man)
names = {m[0].split("/")[4][:-4] for m in man} | {"T" + "RX"}
old = {m[0].split("/")[4][:-4] for m in man if m[0][-11:-4] <= "2023-10"} | {"T" + "RX"}      # leveraged tokens all predate 2023-11
def bad(b):
    m = re.fullmatch(r"(.*)(UP|DOWN|BULL|BEAR)", b)
    return b in STABLE or b == "T" + "RX" or bool(m and b in old and (m.group(1) == "" or m.group(1) in old))
fr = []
for m in man:
    f = m[0].split("/")[-1]; b = f.split("USDT-1d-")[0]
    if f[-11:-4] > END[:7] or bad(b): continue          # sealed months are never opened
    with zipfile.ZipFile(f"{R}/zip/{f}") as z: raw = z.read(z.namelist()[0]).decode().splitlines()
    for ln in raw:
        p = ln.split(",")
        if p[0].isdigit(): fr.append((b, (int(p[0]) // 1000 if len(p[0]) > 14 else int(p[0])) // 86400000, float(p[1]), float(p[4]), float(p[7])))
d = pd.DataFrame(fr, columns=["s", "day", "o", "c", "qv"]).sort_values(["s", "day"])
d = d.drop_duplicates()                        # the archive repeats a few identical lines; conflicting repeats still fail below
assert not d.duplicated(["s", "day"]).any() and d.day.max() == (pd.Timestamp(END) - pd.Timestamp(0)).days
d = d[(d.o > 0) & (d.c > 0)]
g = d.groupby("s"); gap = g.day.diff(); jump = d.o / g.c.shift()
odd = (jump > 3) | (jump < 1 / 3)
print("jumps with no missing day (kept as real returns):", [(a, str(pd.Timestamp(0) + pd.Timedelta(days=int(t)))[:10], float("%.3g" % v)) for a, t, v in zip(d.s[odd & (gap == 1)], d.day[odd & (gap == 1)], jump[odd & (gap == 1)])])
d["seg"] = ((gap > 3) | (odd & (gap > 1))).groupby(d.s).cumsum()
d["a"] = d.s + "#" + d.seg.astype(str)
splits = d[d.seg > 0].groupby("a").day.min()
d0 = d.day.min(); T = d.day.max() - d0 + 1; A = sorted(d.a.unique()); ix = {a: i for i, a in enumerate(A)}
o, c, q = (np.full((T, len(A)), np.nan) for _ in range(3))
t, i = (d.day - d0).to_numpy(), d.a.map(ix).to_numpy()
o[t, i], c[t, i], q[t, i] = d.o, d.c, d.qv
for k in range(len(A)):                       # 1-2 missing days inside an asset: flat price, zero volume
    v = np.flatnonzero(~np.isnan(c[:, k]))
    for x in range(v[0], v[-1]):
        if np.isnan(c[x, k]): o[x, k] = c[x, k] = c[x - 1, k]; q[x, k] = 0
for k, a in enumerate(A):                     # resumed lower after a halt: charge that loss on the exit bar (redenominations are outside 1/3..1)
    s, n = a.split("#")
    if n != "0":
        p = ix[f"{s}#{int(n) - 1}"]; e = np.flatnonzero(~np.isnan(c[:, p]))[-1]; r = o[np.flatnonzero(~np.isnan(c[:, k]))[0], k] / c[e, p]
        cut = (pd.Timestamp("2023-10-31") - pd.Timestamp(0)).days; b = np.flatnonzero(~np.isnan(c[:, k]))[0]
        if 1 / 3 <= r < 1 and not (d0 + e <= cut < d0 + b): c[e, p] *= r; print("halt loss charged", a, round(r, 3))
np.savez_compressed(f"{OUT}/m1_panel.npz", o=o, c=c, q=q, assets=np.array(A), day0=d0)
endd = {a: str(pd.Timestamp(0) + pd.Timedelta(days=int(d0 + np.flatnonzero(~np.isnan(c[:, ix[a]]))[-1])))[:10] for a in A}
dead = [a for a in A if endd[a] < END]
print("T", T, "assets", len(A), "excluded", len(names) - d.s.nunique(), "ended before cut", len(dead))
print("splits", {a: str(pd.Timestamp(0) + pd.Timedelta(days=int(x)))[:10] for a, x in splits.items()})
print("ended examples", {a: endd[a] for a in dead[:40]})
