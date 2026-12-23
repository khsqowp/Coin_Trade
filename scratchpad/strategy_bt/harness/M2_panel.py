"""1h zips -> 4h bars on the M1 assets and dates. px0/px1/px2 = open of hour 4k+0/1/2 (next real open if missing). No return is computed."""
import csv, os, sys, zipfile
import numpy as np
R = os.environ["TRADING_DATA_DIR"] + "/external/crypto/binance_spot_1h_all" + os.environ.get("SUF", ""); W = sys.argv[1]
z = np.load(f"{W}/m1_panel.npz"); c1, q1 = z["c"], z["q"]; A = [str(a) for a in z["assets"]]; d0 = int(z["day0"]); T, N = c1.shape
man = list(csv.reader(open(f"{R}/MANIFEST.csv")))[1:]; assert all(m[1] == "OK" for m in man)
files = {}
last_month = str(np.datetime64("1970-01-01", "D") + np.timedelta64(d0 + T - 1, "D"))[:7]
for m in man:
    f = m[0].split("/")[-1]
    if f[-11:-4] <= last_month: files.setdefault(f.split("USDT-1h-")[0], []).append(f)
c = np.full((T * 6, N), np.nan); px = np.full((3, T * 6, N), np.nan); worst = 0.
for b in sorted({a.split("#")[0] for a in A}):
    o, cl = np.full(T * 24, np.nan), np.full(T * 24, np.nan)
    for f in files[b]:
        with zipfile.ZipFile(f"{R}/zip/{f}") as y:
            for ln in y.read(y.namelist()[0]).decode().splitlines():
                p = ln.split(",")
                if p[0].isdigit():
                    h = (int(p[0]) // 1000 if len(p[0]) > 14 else int(p[0])) // 3600000 - d0 * 24
                    if 0 <= h < T * 24: o[h], cl[h] = float(p[1]), float(p[4])
    for k in [i for i, a in enumerate(A) if a.split("#")[0] == b]:
        d = np.flatnonzero(~np.isnan(c1[:, k])); s, e = d[0] * 24, (d[-1] + 1) * 24
        v = np.flatnonzero(~np.isnan(cl[s:e])) + s; s = v[0]; final = c1[d[-1], k]   # final close carries the M1 halt loss
        i = np.arange(s, v[-1] + 1); back = v[np.searchsorted(v, i, "right") - 1]; nxt = v[np.searchsorted(v, i)]
        C, O = cl[back], o[nxt]; ks = np.arange(-(-s // 4), v[-1] // 4 + 1)
        if not len(ks): print("shorter than one bar, skipped", A[k]); continue
        c[ks, k] = C[np.minimum(4 * ks + 3 - s, len(C) - 1)]; c[ks[-1], k] = final
        for j in range(3): t = 4 * ks + j - s; px[j, ks, k] = np.where(t < len(O), O[np.minimum(t, len(O) - 1)], final)
        x = c[5::6, k][d[d * 6 + 5 <= ks[-1]]]; y1 = c1[d[d * 6 + 5 <= ks[-1]], k]; g = ~np.isnan(x); worst = max(worst, np.nanmax(np.abs(x[g] / y1[g] - 1), initial=0))
np.savez_compressed(f"{W}/m2_panel.npz", c=c.astype(np.float32), px=px.astype(np.float32), q=q1, assets=z["assets"], day0=d0)
print("bars", c.shape, "assets", N, "max daily-close mismatch vs 1d file", worst)
