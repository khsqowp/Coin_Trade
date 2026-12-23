"""All Binance spot USDT pairs (delisted included), monthly zips (interval = argv 1, default 1d) up to 2023-10 only, sha256-checked. Static public archive, no key."""
import csv, hashlib, os, re, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
IV = sys.argv[1] if len(sys.argv) > 1 else "1d"
QT, END = (sys.argv[2:4] + ["USDT", "2023-10"][len(sys.argv[2:4]):])
assert END <= "2026-11"
O = os.environ["TRADING_DATA_DIR"] + f"/external/crypto/binance_spot_{IV}_all" + ("" if QT == "USDT" else "_" + QT) + os.environ.get("SUF", "")
L = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
D = "https://data.binance.vision/"
def get(u):
    for k in range(9):
        try:
            with urllib.request.urlopen(u, timeout=30) as r: return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 418, 429): print("BLOCKED", e.code, u, flush=True); os._exit(3)
            if k == 8: raise
        except OSError:
            if k == 8: raise
        time.sleep(min(60, 2 ** k))
def ls(prefix, delim):
    out, mk = [], ""
    while True:
        x = get(f"{L}?prefix={urllib.parse.quote(prefix)}&marker={urllib.parse.quote(mk)}" + ("&delimiter=/" if delim else "")).decode()
        ks = re.findall(r"<Prefix>([^<]+)</Prefix>" if delim else r"<Key>([^<]+)</Key>", x)
        ks = [k for k in ks if k != prefix]; out += ks
        if "<IsTruncated>true" not in x: return out
        m = re.search(r"<NextMarker>([^<]+)<", x); mk = m.group(1) if m else ks[-1]
P = "data/spot/monthly/klines/"
syms = [s.split("/")[-2] for s in ls(P, True)]
syms = sorted(s for s in syms if s.endswith(QT) and s != "T" + "RX" + QT)
print(QT, "symbols", len(syms), flush=True)
def keys(s): return [k for k in ls(f"{P}{s}/{IV}/", False) if k.endswith(".zip") and k[-11:-4] <= END]
with ThreadPoolExecutor(8) as ex: ks = [k for r in ex.map(keys, syms) for k in r]
print("files", len(ks), "symbols with data", len({k.split("/")[4] for k in ks}), flush=True)
def one(k):
    p = f"{O}/zip/{k.split(chr(47))[-1]}"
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
        if i % 2000 == 0: print(i, round(time.time() - t), flush=True)
csv.writer(open(f"{O}/MANIFEST.csv", "w", encoding="utf-8")).writerows([("key", "status", "sha256")] + res)
print("DONE", len(res), "bad", sum(r[1] != "OK" for r in res), round(time.time() - t), flush=True)
