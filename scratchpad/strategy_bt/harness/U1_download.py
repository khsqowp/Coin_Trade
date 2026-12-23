"""All Binance USDT-margined perps (delisted included): monthly 1d klines and funding rates up to 2026-11, sha256-checked. Static public archive, no key."""
import os
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "M1_download.py"), encoding="utf-8").read()
exec("import csv, hashlib, os, re, sys, time, urllib.parse, urllib.request\nfrom concurrent.futures import ThreadPoolExecutor\n" + src[src.index("L = "):src.index('P = "data/spot')])
END = "2026-11"
for name, root, sub in [("klines_1d", "data/futures/um/monthly/klines/", "/1d/"), ("funding", "data/futures/um/monthly/fundingRate/", "/")]:
    O = os.environ["TRADING_DATA_DIR"] + f"/external/crypto/binance_um_{name}_all"; os.makedirs(O + "/zip", exist_ok=True)
    syms = sorted(s.split("/")[-2] for s in ls(root, True))
    syms = [s for s in syms if s.endswith("USDT") and "_" not in s and s != "T" + "RXUSDT"]
    with ThreadPoolExecutor(8) as ex: ks = [k for r in ex.map(lambda s: [k for k in ls(f"{root}{s}{sub}", False) if k.endswith(".zip") and k[-11:-4] <= END], syms) for k in r]
    print(name, "symbols", len(syms), "files", len(ks), flush=True)
    def one(k):
        p = f"{O}/zip/{k.split('/')[-1]}"
        want = get(D + urllib.parse.quote(k) + ".CHECKSUM").decode().split()[0]
        if not (os.path.exists(p) and hashlib.sha256(open(p, "rb").read()).hexdigest() == want):
            b = get(D + urllib.parse.quote(k))
            if hashlib.sha256(b).hexdigest() != want: return (k, "SHA_MISMATCH", want)
            open(p + ".tmp", "wb").write(b); os.replace(p + ".tmp", p)
        return (k, "OK", want)
    t = time.time(); res = []
    with ThreadPoolExecutor(8) as ex:
        for i, r in enumerate(ex.map(one, ks)):
            res.append(r)
            if i % 4000 == 0: print(i, round(time.time() - t), flush=True)
    csv.writer(open(f"{O}/MANIFEST.csv", "w", encoding="utf-8")).writerows([("key", "status", "sha256")] + res)
    print("DONE", name, len(res), "bad", sum(r[1] != "OK" for r in res), round(time.time() - t), flush=True)
