"""Hourly perp bars for the frozen funding-2d symbol list, plus daily bars and funding for the one symbol U1 did not download. Public archive, sha256 checked."""
import os
import numpy as np
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "M1_download.py"), encoding="utf-8").read()
exec("import csv, hashlib, os, re, sys, time, urllib.parse, urllib.request\nfrom concurrent.futures import ThreadPoolExecutor\n" + src[src.index("L = "):src.index('P = "data/spot')])
D0 = os.environ["TRADING_DATA_DIR"]
syms = [str(s) for s in np.load(D0 + "/ir1_panel_full_20261206.npz")["symbols"]]
have = {f.split("-1d-")[0] for f in os.listdir(D0 + "/external/crypto/binance_um_klines_1d_all/zip")}
jobs = [("1h", "data/futures/um/monthly/klines/%s/1h/", s) for s in syms]
jobs += [(n, p, s) for s in syms if s not in have for n, p in (("1d", "data/futures/um/monthly/klines/%s/1d/"), ("funding", "data/futures/um/monthly/fundingRate/%s/"))]
rows = []
for name, pat, s in jobs:
    O = D0 + f"/external/crypto/binance_um_v8/{name}"; os.makedirs(O, exist_ok=True)
    def one(k):
        p = f"{O}/{k.split('/')[-1]}"
        want = get(D + urllib.parse.quote(k) + ".CHECKSUM").decode().split()[0]
        if not (os.path.exists(p) and hashlib.sha256(open(p, "rb").read()).hexdigest() == want):
            b = get(D + urllib.parse.quote(k))
            if hashlib.sha256(b).hexdigest() != want: return (k, "SHA_MISMATCH", want)
            open(p + ".tmp", "wb").write(b); os.replace(p + ".tmp", p)
        return (k, "OK", want)
    ks = [k for k in ls(pat % s, False) if k.endswith(".zip") and "2020-10" <= k[-11:-4] <= "2026-11"]
    with ThreadPoolExecutor(8) as ex: rows += list(ex.map(one, ks))
csv.writer(open(D0 + "/external/crypto/binance_um_v8/MANIFEST.csv", "w")).writerows([("key", "status", "sha256")] + rows)
print("DONE", len(rows), "bad", sum(r[1] != "OK" for r in rows), "symbols", len(syms), "extra", len([s for s in syms if s not in have]))
