"""U1: short new perps against BTC as an overlay on BTC hold. Prereg docs/research/U1_PREREG_new_perp_short.md. Modes: (none)=DEV, confirm."""
import glob, io, json, os, re, sys, urllib.request, zipfile
import numpy as np, pandas as pd

COST_ALT, COST_BTC, SLOT, CAP, STOP, AGE = 10e-4, 5e-4, 0.05, 0.5, 2.0, 180
RENAMED = "POL S A SKY RENDER KAIA G BEAMX LUNA2 DODOX ELIZAOS BTTC LUNC".split()
NONCOIN = "USDC BUSD TUSD FDUSD USDP DAI EUR BTCDOM DEFI BLUEBIRD FOOTBALL ALL XAU XAG XPT XPD PAXG XAUT DOTECO".split()

def day(ms):
    ms = np.asarray(ms, dtype=np.int64); ms = np.where(ms > 10**14, ms // 1000, ms)
    return ms // 86_400_000

def read(z, cols):
    with zipfile.ZipFile(z) as f, f.open(f.namelist()[0]) as g: b = g.read()
    d = pd.read_csv(io.BytesIO(b), header=0 if not b[:1].isdigit() else None)
    return d.iloc[:, cols]

def load(W):
    k, f = [], []
    for z in sorted(glob.glob(W + "/binance_um_klines_1d_all/zip/*.zip")):
        s = os.path.basename(z).split("-1d-")[0]; d = read(z, [0, 1, 2, 4, 5]); d.columns = list("tohcv")
        k.append(d.assign(s=s, day=day(d.t)))
    for z in sorted(glob.glob(W + "/binance_um_funding_all/zip/*.zip")):
        s = os.path.basename(z).split("-fundingRate-")[0]; d = read(z, [0, 2]); d.columns = ["t", "r"]
        f.append(d.assign(s=s, day=day(d.t.astype(np.int64) - 60_000)))  # the 00:00 charge belongs to the day that ends there
    k = pd.concat(k); k = k[k.v > 0].drop_duplicates(["s", "day"])
    f = pd.concat(f).drop_duplicates(["s", "t"]).groupby(["day", "s"]).r.sum()
    days = np.arange(k.day.min(), k.day.max() + 1)
    P = {c: k.pivot(index="day", columns="s", values=c).reindex(days) for c in "ohc"}
    F = f.unstack().reindex(index=days, columns=P["c"].columns).fillna(0.0)
    return days, list(P["c"].columns), P["o"].values.astype(float), P["h"].values.astype(float), P["c"].values.astype(float), F.values.astype(float)

def base(s):
    return re.sub(r"^(1000000|1000|1M)(?=[A-Z])", "", s[:-4])

def path(i, t0, H, o, h, c, end_loss=0.0):
    """Short entered at close of row t0. Returns (rows, daily price return, stopped on the last row) or None."""
    if t0 >= len(c) or not np.isfinite(c[t0, i]): return None
    e, prev, rows, ret, stop = c[t0, i], c[t0, i], [], [], False
    for t in range(t0 + 1, min(t0 + H + 1, len(c))):
        if not np.isfinite(c[t, i]): rows.append(t); ret.append(end_loss); break
        stop = h[t, i] >= STOP * e
        px = max(STOP * e, o[t, i]) if stop else c[t, i]
        rows.append(t); ret.append(px / prev - 1); prev = px
        if stop: break
    return (np.array(rows), np.array(ret), bool(stop)) if rows else None

def overlay(ev, k, H, o, h, c, F, btc, cost_alt=COST_ALT, end_loss=0.0):
    """ev: list of (column, event row). Daily overlay return on the panel calendar."""
    T = len(c); paths = [(i, p) for i, E in ev for p in [path(i, E + k, H, o, h, c, end_loss)] if p]
    n = np.zeros(T)
    for _, (rows, _, _) in paths: n[rows] += 1
    w = np.where(n > 0, np.minimum(SLOT, CAP / np.maximum(n, 1)), 0.0)
    rb = np.r_[0.0, c[1:, btc] / c[:-1, btc] - 1]
    gross = np.zeros(T)
    for i, (rows, r, stopped) in paths:
        fa, fb, hedge = F[rows, i].copy(), F[rows, btc].copy(), rb[rows].copy()
        if stopped:  # intraday order unknown: keep only what hurts on the stop day
            fa[-1], fb[-1], hedge[-1] = min(fa[-1], 0), max(fb[-1], 0), min(hedge[-1], 0)
        gross[rows] += w[rows] * (-r + fa * (1 + r / 2) + hedge - fb * (1 + rb[rows] / 2))
    g = 1 + rb + gross                     # equity growth of BTC hold plus overlay, to restate carried positions
    tr_a, N = np.zeros(T), np.zeros(T)
    for i, (rows, r, _) in paths:
        wr = w[rows]; carried = wr * (1 + r) / g[rows]
        tr_a[rows - 1] += np.abs(wr - np.r_[0.0, carried[:-1]]); tr_a[rows[-1]] += carried[-1]; N[rows] += wr
    carried = N * (1 + rb) / g             # one netted BTC position
    tr_b = np.abs(np.r_[N[1:], 0.0] - carried)
    return gross - cost_alt * tr_a - COST_BTC * tr_b, len(paths)

def mdd(r):
    v = np.r_[1.0, np.cumprod(1 + r)]
    return float((v / np.maximum.accumulate(v) - 1).min())

def boot_p(x, n=20000, block=30, seed=7):
    g = np.random.default_rng(seed); T = len(x); hit = 0
    for _ in range(0, n, 1000):
        new = g.random((1000, T)) < 1 / block; new[:, 0] = True
        start = g.integers(0, T, (1000, T)); pos = np.where(new, np.arange(T), 0); np.maximum.accumulate(pos, axis=1, out=pos)
        idx = (np.take_along_axis(start, pos, 1) + np.arange(T) - pos) % T
        hit += int(((x[idx].mean(1) - x.mean()) >= x.mean()).sum())
    return (hit + 1) / (n + 1)

def selfcheck():
    T = 60; c = np.full((T, 2), 100.0); c[:, 1] = 100 * 0.99 ** np.arange(T); o, h, F = c.copy(), c.copy(), np.zeros((T, 2))
    x, n = overlay([(1, 0)], 7, 30, o, h, c, F, 0)
    assert n == 1 and x[:7].max() <= 0 and abs(x[8:38].sum() - 30 * 0.05 * 0.01) < 1e-3 and x[38:].sum() == 0
    F[:, 1] = 0.001; y, _ = overlay([(1, 0)], 7, 30, o, h, c, F, 0); assert y.sum() > x.sum()  # short receives positive funding
    h[10, 1] = 500; z, _ = overlay([(1, 0)], 7, 30, o, h, c, F, 0); assert z.sum() < -0.05 and z[11:].sum() == 0  # stop
    c2 = c.copy(); c2[8:, 1] = np.nan; u, m = overlay([(1, 0)], 7, 30, o, h, c2, F, 0); assert m == 1 and u[7] < 0 and -2e-4 < u.sum() < 0  # settled, costs charged
    g = np.random.default_rng(1); assert boot_p(g.normal(0.01, 0.01, 500), 2000) < 0.01 < boot_p(g.normal(0, 0.01, 500), 2000)

def noncoin_names():
    with urllib.request.urlopen("https://fapi.binance.com/fapi/v1/exchangeInfo", timeout=30) as r: info = json.load(r)["symbols"]
    return {s["symbol"] for s in info if s.get("underlyingType") not in ("COIN", "PREMARKET")}

def main(confirm, names=False):
    selfcheck()
    D = os.environ["TRADING_DATA_DIR"]; W = D + "/cache/u1_20261223"
    days, syms, o, h, c, F = load(D + "/external/crypto")
    date = pd.to_datetime(days, unit="D"); btc = syms.index("BTCUSDT")
    drop = noncoin_names() | {a + "USDT" for a in NONCOIN + RENAMED} | {"BTCUSDT"}
    drop |= {s for s in syms if s[:-4] in set(open(os.path.join(os.path.dirname(__file__), "XS5_newstable.txt")).read().split())}
    first = np.array([int(np.argmax(np.isfinite(c[:, i]))) for i in range(len(syms))])
    seen, ev = set(), []
    for i in sorted(range(len(syms)), key=lambda i: (first[i], syms[i])):
        if syms[i] in drop: continue
        b = base(syms[i])
        if b in seen: continue
        seen.add(b)
        if date[first[i]] > pd.Timestamp("2020-01-01"): ev.append((i, int(first[i])))
    lo, hi = ("2023-11-01", "2026-11-30") if confirm else ("2020-01-01", "2023-10-31")
    a, z = date.searchsorted(pd.Timestamp(lo)), date.searchsorted(pd.Timestamp(hi), "right")
    o, h, c, F = o[:z], h[:z], c[:z], F[:z]          # nothing after the window end is visible
    mature = [i for i in range(len(syms)) if syms[i] not in drop]
    def pool_at(t): return [j for j in mature if first[j] < t - AGE and np.isfinite(c[t, j])]
    ev = [(i, E) for i, E in ev if a <= E < z]
    rb = np.r_[0.0, c[1:, btc] / c[:-1, btc] - 1][a:]
    total = lambda x: float(np.log1p(rb + x).sum() - np.log1p(rb).sum())
    pools = {}
    def schedule(k):   # events that can be entered and have a matched placebo pool; same list for real and placebo
        out = []
        for i, E in ev:
            t = E + k
            if t < z and np.isfinite(c[t, i]):
                if t not in pools: pools[t] = pool_at(t)
                if pools[t]: out.append((i, E))
        return out
    def cell(k, H, cost=COST_ALT, end_loss=0.0):
        x, n = overlay(schedule(k), k, H, o, h, c, F, btc, cost, end_loss); return x[a:], n
    if names:
        print(len(ev), " ".join(syms[i][:-4] for i, _ in ev)); print("excluded:", " ".join(x[:-4] for x in sorted(drop & set(syms)))); return
    if confirm: assert json.load(open(W + "/u1_dev.json"))["verdict"] == "PASS", "CONFIRM is closed: DEV did not pass"
    res = {"window": [lo, hi], "events": len(ev), "listed": [[syms[i], str(date[E].date())] for i, E in ev], "excluded": sorted(drop & set(syms)), "cells": {}}
    for k, H in [(7, 30), (1, 30), (30, 30), (1, 90), (7, 90), (30, 90)]:
        x, n = cell(k, H)
        yr = pd.Series(x, index=date[a:z]).groupby(date[a:z].year).sum()
        res["cells"][f"k{k}_H{H}"] = {"trades": n, "mean_ann": float(x.mean() * 365), "log_excess": total(x), "mdd": mdd(rb + x), "btc_mdd": mdd(rb),
                                      "port": float(np.prod(1 + rb + x)), "btc": float(np.prod(1 + rb)), "by_year": {int(y): float(v) for y, v in yr.items()}}
    x, _ = cell(7, 30); x30, _ = cell(7, 30, 30e-4, 0.10); P = res["cells"]["k7_H30"]
    g = np.random.default_rng(11); sched = schedule(7)
    real = total(x); fake = []
    for _ in range(int(os.environ.get("NN", "500"))):
        fe = [(int(g.choice(pools[E + 7])), E) for _, E in sched]
        fake.append(total(overlay(fe, 7, 30, o, h, c, F, btc)[0][a:]))
    res["placebo"] = {"real": real, "q05_50_95": [float(q) for q in np.quantile(fake, [0.05, 0.5, 0.95])], "share_below": float(np.mean(np.array(fake) < real))}
    res["p"] = boot_p(x); res["mean_ann_30bp"] = float(x30.mean() * 365)
    res["without_best_year"] = float(x.sum() - max(P["by_year"].values()))
    crit = {"mean_pos": bool(x.mean() > 0), "cost30": bool(x30.mean() > 0), "placebo95": res["placebo"]["share_below"] > 0.95, "mdd": P["mdd"] >= P["btc_mdd"]}
    if not confirm: crit |= {"p05": res["p"] < 0.05, "no_best_year": res["without_best_year"] > 0}
    res["criteria"] = crit; res["verdict"] = "PASS" if all(crit.values()) else "REJECT"
    json.dump(res, open(W + f"/u1_{'confirm' if confirm else 'dev'}.json", "w"), indent=1)
    np.savez(W + f"/u1_{'confirm' if confirm else 'dev'}.npz", overlay=x, btc=rb, day=days[a:z])
    print(json.dumps({k: v for k, v in res.items() if k not in ("excluded", "listed")}), "\nexcluded", len(res["excluded"]))

if __name__ == "__main__":
    if sys.argv[1:] == ["selfcheck"]: selfcheck(); print("selfcheck ok")
    elif sys.argv[1:] == ["names"]: main(False, True)
    else: main(sys.argv[1:] == ["confirm"])
