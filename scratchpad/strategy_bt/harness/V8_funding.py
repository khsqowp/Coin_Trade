"""V8: frozen funding-2d on 2023-11..2026-11. Prereg docs/research/V8_PREREG_funding2d_oos.md."""
import glob, io, json, os, sys, zipfile
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ir1_model as M

def read(z, cols):
    with zipfile.ZipFile(z) as f, f.open(f.namelist()[0]) as g: b = g.read()
    return pd.read_csv(io.BytesIO(b), header=0 if not b[:1].isdigit() else None).iloc[:, cols]

def files(D, sub, extra, s, tag):
    return sorted(glob.glob(f"{D}/external/crypto/{sub}/zip/{s}-{tag}-*.zip") + glob.glob(f"{D}/external/crypto/binance_um_v8/{extra}/{s}-{tag}-*.zip"))

def load(D, symbols, start, end, hourly=False):
    days = pd.date_range(start, end); names = []; P = {k: [] for k in ("open", "close", "volume", "rate", "mid_rate", "day_rate", "mid_cash", "day_cash", "delist")}
    for s in symbols:
        ks = []
        for z in files(D, "binance_um_klines_1d_all", "1d", s, "1d"):
            if start[:7] <= z[-11:-4] <= end[:7]: d = read(z, [0, 1, 4, 7]); d.columns = ["t", "open", "close", "volume"]; ks.append(d)
        if not ks: continue
        k = pd.concat(ks); k = k[k.volume > 0]; k.index = pd.to_datetime(k.t.astype("int64") // 86_400_000, unit="D"); k = k[~k.index.duplicated()].reindex(days)
        fs = []
        for z in files(D, "binance_um_funding_all", "funding", s, "fundingRate"):
            if start[:7] <= z[-11:-4] <= end[:7]: d = read(z, [0, 2]); d.columns = ["t", "r"]; fs.append(d)
        f = pd.concat(fs).drop_duplicates("t") if fs else pd.DataFrame({"t": [], "r": []})
        t = f.t.astype("int64"); day = pd.to_datetime(t // 86_400_000, unit="D"); mid = (t % 86_400_000) < 60_000
        rate = f.r.groupby(day.values).sum().reindex(days)
        mr = f.r.where(mid, 0).groupby(day.values).sum().reindex(days).fillna(0); dr = f.r.where(~mid, 0).groupby(day.values).sum().reindex(days).fillna(0)
        mc = dc = pd.Series(0.0, index=days)
        if hourly:   # funding charged on the price at the settlement hour
            hs = [read(z, [0, 1]) for z in sorted(glob.glob(f"{D}/external/crypto/binance_um_v8/1h/{s}-1h-*.zip"))]
            h = pd.concat([x.set_axis(["t", "open"], axis=1) for x in hs]); h = pd.Series(h.open.values.astype(float), index=h.t.astype("int64").values // 3_600_000)
            h = h[~h.index.duplicated()].sort_index()
            px = h.reindex(t.values // 3_600_000, method="ffill", limit=24).values
            cash = pd.Series(f.r.values.astype(float) * px, index=t.index)
            mc = cash.where(mid, 0).groupby(day.values).sum().reindex(days).fillna(0); dc = cash.where(~mid, 0).groupby(day.values).sum().reindex(days).fillna(0)
        last = k.close.last_valid_index(); dl = np.zeros(len(days))
        if last is not None and last < days[-1] - pd.Timedelta(days=2): dl[days.get_loc(last)] = 1
        names.append(s)
        for key, v in (("open", k.open), ("close", k.close), ("volume", k.volume), ("rate", rate), ("mid_rate", mr), ("day_rate", dr), ("mid_cash", mc), ("day_cash", dc)): P[key].append(v.values.astype(float))
        P["delist"].append(dl)
    return days, names, {k: np.column_stack(v) for k, v in P.items()}

def signal(p, btc):
    raw, controls, beta, eligible = M.features(p, btc, "funding")
    return M.residualize(raw, controls, beta, eligible), beta, eligible

def run(p, score, beta, eligible, first=0, **kw):
    """Trade from row `first`; returns NAV starting at 1 on that row."""
    T = len(score); sched = np.arange(first, T - 1, 2)
    orders = np.full((1, *score.shape), np.nan); orders[0, sched] = M.targets(score[sched], beta[sched], eligible[sched])
    cut = {k: v[first:] for k, v in p.items()}
    return M.account(cut, orders[:, first:], **kw)[0][:, 0]

def net(nav): return float(nav[-1] - 1)
def mdd(nav): return float(np.max(1 - nav / np.maximum.accumulate(nav)))

def main():
    D = os.environ["TRADING_DATA_DIR"]; W = D + "/cache/v8_20261223"; os.makedirs(W, exist_ok=True)
    z = np.load(D + "/ir1_panel_full_20261206.npz"); syms = [str(s) for s in z["symbols"]]; fields = [str(f) for f in z["fields"]]
    old = {k: z["values"][:, i, :] for i, k in enumerate(fields)}
    b = syms.index("BTCUSDT"); n0 = net(run(old, *signal(old, b)))
    res = {"P1_net": n0}; print("P1", n0); assert abs(n0 - 2.4948) < 0.001, "P1 failed"
    days, names, p = load(D, syms, "2020-11-01", "2023-10-31", True); b = names.index("BTCUSDT")
    nav = run(p, *signal(p, b))
    ref = pd.read_csv(D + "/ir1_funding_nav_20261206.csv"); mine = nav[1:] / nav[:-1] - 1; theirs = ref["return"].values[-len(mine):]
    res["P2"] = {"net": net(nav), "corr": float(np.corrcoef(mine, theirs)[0, 1]), "symbols": len(names)}; print("P2", res["P2"])
    if not (1.87 <= res["P2"]["net"] <= 3.11 and res["P2"]["corr"] >= 0.97):
        res["verdict"] = "PARITY_FAIL"; json.dump(res, open(W + "/v8_results.json", "w"), indent=1); raise SystemExit("P2 failed, new window not computed")
    days, names, p = load(D, syms, "2023-08-01", "2026-11-30", True); b = names.index("BTCUSDT"); a = days.get_loc(pd.Timestamp("2023-11-01"))
    s, beta, el = signal(p, b); base = run(p, s, beta, el, a); d = days[a:]
    res["symbols_new"] = len(names); res["net"] = net(base); res["mdd"] = mdd(base)
    res["net_12bp"] = net(run(p, s, beta, el, a, fee=0.0012)); res["net_delay1"] = net(run(p, s, beta, el, a, delay=1))
    r = pd.Series(base[1:] / base[:-1] - 1, index=d)
    res["periods"] = {k: float((1 + r[x:y]).prod() - 1) for k, x, y in (("y1", "2023-11-01", "2024-10-31"), ("y2", "2024-11-01", "2025-10-31"), ("y3", "2025-11-01", "2026-11-30"))}
    g = np.random.default_rng(83); T = len(days) - a; sched = np.arange(a, len(days) - 1, 2); exceed = 0
    for k in g.choice(np.arange(1, T), 1000, replace=False):
        sample = s[a + (sched - a - k) % T]
        orders = np.full((1, *s.shape), np.nan); orders[0, sched] = M.targets(sample, beta[sched], el[sched])
        nv = M.account({kk: v[a:] for kk, v in p.items()}, orders[:, a:])[0][:, 0]
        exceed += net(nv) >= res["net"]
    res["shift_p"] = (exceed + 1) / 1001
    btc = p["close"][a:, b] / p["open"][a, b]; res["btc_hold"] = float(btc[-1] - 1); br = np.r_[btc[0] - 1, btc[1:] / btc[:-1] - 1]
    res["btc_plus_half_sleeve"] = float(np.prod(1 + br + 0.5 * r.values) - 1)
    res["criteria"] = {"G1": res["net"] > 0, "G2": res["net_12bp"] > 0 and res["net_delay1"] > 0, "G3": res["shift_p"] < 0.05, "G4": sum(v > 0 for v in res["periods"].values()) >= 2}
    res["verdict"] = "FORWARD_CANDIDATE" if all(res["criteria"].values()) else "REJECT"
    # report only: point-in-time top 50 by trailing 30-day quote volume
    allsyms = sorted({os.path.basename(f).split("-1d-")[0] for f in glob.glob(D + "/external/crypto/binance_um_klines_1d_all/zip/*USDT-1d-202[3-6]-*.zip")})
    days2, names2, q = load(D, allsyms, "2023-08-01", "2026-11-30"); b2 = names2.index("BTCUSDT")
    s2, beta2, el2 = signal(q, b2); vol = pd.DataFrame(q["volume"]).rolling(30, min_periods=30).mean()
    el2 = el2 & (vol.rank(axis=1, ascending=False).values <= 50)
    raw, controls, beta3, _ = M.features(q, b2, "funding"); s2 = M.residualize(raw, controls, beta3, el2)
    nv = run(q, s2, beta3, el2, a, funding="open")   # report only: daily-open funding price
    res["pit_top50"] = {"net": net(nv), "mdd": mdd(nv), "universe_symbols": len(names2)}
    json.dump(res, open(W + "/v8_results.json", "w"), indent=1); np.save(W + "/v8_nav.npy", base); print(json.dumps(res))

if __name__ == "__main__":
    main()
