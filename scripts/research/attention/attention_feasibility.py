"""Attention lane feasibility gate (TRAIN only, no returns).
PIT top-45 USDT-M by ADV30 (same rule as R2C), then Wikipedia article existence by creation date.
Filters zip filenames to months <= 2023-10 before opening anything."""
import csv, io, json, os, re, sys, time, zipfile, urllib.parse, urllib.request
import numpy as np, pandas as pd

ROOT = "/home/noroot/CODE/Coin_Trade"
ZDIR = f"{ROOT}/trading_data/external/crypto/binance_um_klines_1d_all/zip"
OUT = f"{ROOT}/trading_data/cache/attention"
TRAIN_LAST_MONTH = "2023-10"
N_TOP, AGE_MIN = 45, 14
EXCL = {"BTCDOMUSDT", "DEFIUSDT", "USDCUSDT", "FOOTBALLUSDT", "BLUEBIRDUSDT"}
UA = "attention-research-bot/0.1 (non-commercial research)"
PAT = re.compile(r"^(.+)-1d-(\d{4})-(\d{2})\.zip$")


def read_zip(path):
    rows = []
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            with z.open(name) as f:
                for r in csv.reader(io.TextIOWrapper(f, encoding="utf-8")):
                    if len(r) > 7 and r[0].isdigit():
                        ts = int(r[0]); ts = ts // 1000 if ts > 1e14 else ts
                        rows.append((ts, float(r[7])))
    return rows


def build_panel():
    files = {}
    for fn in os.listdir(ZDIR):
        m = PAT.match(fn)
        if not m:
            continue
        sym, ym = m.group(1), f"{m.group(2)}-{m.group(3)}"
        if ym > TRAIN_LAST_MONTH or "_" in sym or sym in EXCL:
            continue
        files.setdefault(sym, []).append(fn)
    cols = {}
    for sym, fns in files.items():
        rows = []
        for fn in sorted(fns):
            rows += read_zip(os.path.join(ZDIR, fn))
        if not rows:
            continue
        s = pd.Series({pd.Timestamp(t, unit="ms").normalize(): q for t, q in rows})
        cols[sym] = s[~s.index.duplicated()].sort_index()
    panel = pd.DataFrame(cols).sort_index()
    return panel


def membership(panel):
    first_day = panel.apply(lambda c: c.first_valid_index())
    out = []
    for M in pd.date_range("2020-02-01", f"{TRAIN_LAST_MONTH}-01", freq="MS"):
        w = panel.loc[M - pd.Timedelta(days=30): M - pd.Timedelta(days=1)]
        cnt = w.notna().sum()
        ok = [s for s in w.columns if cnt[s] >= 5 and first_day[s] is not None and first_day[s] <= M - pd.Timedelta(days=AGE_MIN)]
        adv = w[ok].fillna(0).mean().sort_values(ascending=False).head(N_TOP)
        for r, (s, v) in enumerate(adv.items()):
            out.append((M.strftime("%Y-%m"), s, r + 1, float(v), first_day[s].strftime("%Y-%m-%d")))
    return pd.DataFrame(out, columns=["month", "sym", "rank", "adv30", "first_bar"])


def base_name(sym):
    b = sym[:-4] if sym.endswith("USDT") else sym
    return re.sub(r"^(1000000|10000|1000|1M)", "", b)


CACHE = f"{OUT}/wiki_cache.json"


def _get(params):
    api = "https://en.wikipedia.org/w/api.php"
    q = dict(params, action="query", format="json", formatversion="2")
    req = urllib.request.Request(api + "?" + urllib.parse.urlencode(q), headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, "stop for good", flush=True); sys.exit(2)
    if "error" in data:
        print("API error", data["error"].get("code"), "stop", flush=True); sys.exit(2)
    time.sleep(1.0)
    return data.get("query", {}).get("pages", [])


def wiki_creation(names):
    """Batched existence (<=50 titles/query), then one creation lookup per existing article. Cached to disk."""
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    cands = {n: [f"{n} (cryptocurrency)", n] for n in names}
    titles = sorted({t for v in cands.values() for t in v if t not in cache.get("exist", {})})
    exist = cache.setdefault("exist", {})
    for i in range(0, len(titles), 50):
        for p in _get({"redirects": "1", "prop": "pageprops", "ppprop": "disambiguation",
                       "titles": "|".join(titles[i:i + 50])}):
            key = p.get("title")
            exist[key] = {"ok": not p.get("missing") and "pageprops" not in p, "norm": p.get("title")}
    for n in names:
        for t in cands[n]:
            if exist.get(t, {}).get("ok"):
                break
        else:
            continue
    res, todo = {}, []
    for n in names:
        res[n] = (None, None)
        for t in cands[n]:
            if exist.get(t, {}).get("ok"):
                key = "cre:" + t
                if key not in cache:
                    todo.append((n, t))
                break
    for n, t in todo:
        p = _get({"prop": "revisions", "rvdir": "newer", "rvlimit": "1", "rvprop": "timestamp",
                  "redirects": "1", "titles": t})
        revs = (p[0].get("revisions") or []) if p else []
        cache["cre:" + t] = revs[0]["timestamp"][:10] if revs else None
        json.dump(cache, open(CACHE, "w"))
    json.dump(cache, open(CACHE, "w"))
    for n in names:
        for t in cands[n]:
            if exist.get(t, {}).get("ok"):
                res[n] = (t, cache.get("cre:" + t))
                break
    return res


def main():
    os.makedirs(OUT, exist_ok=True)
    panel = build_panel()
    mem = membership(panel)
    mem.to_csv(f"{OUT}/pit_membership_train.csv.gz", index=False)
    first = mem.groupby("sym").month.min()
    print("panel symbols", panel.shape[1], "PIT distinct TRAIN", len(first), "months", mem.month.nunique())
    names = sorted({base_name(s) for s in first.index})
    wiki = wiki_creation(names)
    rows = []
    for s, fm in first.items():
        n = base_name(s)
        title, cre = wiki[n]
        mstart = pd.Timestamp(fm + "-01")
        status = "none"
        if cre:
            c = pd.Timestamp(cre)
            if c > mstart:
                status = "created_after_entry"
            elif c <= mstart - pd.Timedelta(days=90):
                status = "exists_90d_before"
            else:
                status = "exists_under_90d"
        rows.append((s, fm, n, title, cre, status))
    cov = pd.DataFrame(rows, columns=["sym", "first_member_month", "name", "title", "creation", "status"])
    cov.to_csv(f"{OUT}/wiki_coverage_train.csv", index=False)
    print(cov.status.value_counts().to_string())
    print("symbols with any article (exists_90d_before)", int((cov.status == "exists_90d_before").sum()), "of", len(cov))
    print("ambiguous (title picked, creation <90d before entry)", int((cov.status == "exists_under_90d").sum()))


if __name__ == "__main__":
    main()
