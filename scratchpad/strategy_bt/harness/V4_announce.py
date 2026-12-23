"""V4: short after delisting / monitoring notices, hedged BTC. Prereg docs/research/V4_PREREG_delisting_notice.md."""
import csv, json, os, re, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import U1_short as U

def parse(kind, title):
    pat = r"Monitoring Tag (?:to Include|to)\s+(.*?)(?:,?\s*(?:and )?Remove| on 20\d\d|$)" if kind == "monitoring_tag" else r"(?:Will|to) Delist\s+(.*?)(?: on 20\d\d|$)"
    m = re.search(pat, title)
    return [x for x in re.split(r"\s*(?:,|&| and )\s*", m.group(1).strip()) if re.fullmatch(r"[A-Z0-9]{2,12}", x)] if m else []

def spread(i, t, H, o, h, c, F, btc, ca=15e-4, cb=5e-4):
    p = U.path(i, t, H, o, h, c)
    if p is None: return None
    rows, r, stopped = p
    v = np.cumprod(1 + r); val = np.r_[1.0, v[:-1]] * (1 + r / 2)
    bv = c[rows, btc] / c[t, btc]; rbt = bv[-1] - 1
    fa, fb = F[rows, i].copy(), F[rows, btc] * np.r_[1.0, bv[:-1]]
    if stopped: fa[-1], fb[-1], rbt = min(fa[-1], 0), max(fb[-1], 0), min(rbt, (bv[-2] if len(bv) > 1 else 1.0) - 1)
    return float(rbt - (v[-1] - 1) + (fa * val).sum() - fb.sum() - ca * (1 + v[-1]) - cb * (1 + bv[-1]))

def boot_p(m, group, n=20000, seed=7):
    """One-sided, resampling whole calendar months of notices."""
    g = np.random.default_rng(seed); keys = sorted(set(group))
    tot = np.array([m[[x == k for x in group]].sum() for k in keys]); cnt = np.array([sum(x == k for x in group) for k in keys])
    idx = g.integers(0, len(keys), (n, len(keys)))
    return float((np.sum(tot[idx].sum(1) / cnt[idx].sum(1) - m.mean() >= m.mean()) + 1) / (n + 1))

def selfcheck():
    assert parse("delisting", "Binance Will Delist ABC, DE & FGH on 2025-01-01") == ["ABC", "DE", "FGH"]
    assert parse("monitoring_tag", "Binance Will Extend the Monitoring Tag to Include AA & BB, Remove the Monitoring Tag for CC") == ["AA", "BB"]
    assert parse("delisting", "Binance P2P Will Delist 5 DAI Trading Pairs") == []
    c = np.full((30, 2), 100.0); c[:, 1] = 100 * 0.98 ** np.arange(30); F = np.zeros((30, 2))
    s = spread(1, 5, 7, c, c, c, F, 0); assert abs(s - (1 - 0.98 ** 7 - 15e-4 * (1 + 0.98 ** 7) - 1e-3)) < 1e-12
    F[:, 1] = 0.01; assert spread(1, 5, 7, c, c, c, F, 0) > s
    g = np.random.default_rng(1); k = [i // 3 for i in range(60)]; assert boot_p(g.normal(0.05, 0.02, 60), k, 2000) < 0.01 < boot_p(g.normal(0, 0.1, 60), k, 2000)

def main():
    selfcheck()
    D = os.environ["TRADING_DATA_DIR"]; W = D + "/cache/v4_20261223"; os.makedirs(W, exist_ok=True)
    days, syms, o, h, c, F = U.load(D + "/external/crypto"); date = pd.to_datetime(days, unit="D"); btc = syms.index("BTCUSDT")
    by_base = {}
    for i, s in sorted(enumerate(syms), key=lambda x: int(np.argmax(np.isfinite(c[:, x[0]])))): by_base.setdefault(U.base(s), []).append(i)
    notices, named, skipped = [], {}, 0
    for r in csv.DictReader(open(D + "/external/crypto/binance_announcements/events.csv", encoding="utf-8")):
        if not (r["event_type"] == "monitoring_tag" or (r["event_type"], r["subtype"]) == ("delisting", "spot")): continue
        names = parse(r["event_type"], r["title"])
        ts = pd.Timestamp(r["publish_utc"]).tz_localize(None)
        for nm in names: named[nm] = min(named.get(nm, ts), ts)
        if ts < pd.Timestamp("2020-01-01"): continue
        t = date.searchsorted((ts + pd.Timedelta(hours=1)).normalize())
        cols = []
        for nm in names:
            hit = [i for i in by_base.get(nm, []) if t < len(c) and np.isfinite(c[t, i])]
            if hit: cols.append(hit[0])
            else: skipped += 1
        if cols: notices.append((r["event_type"], str(ts)[:10], int(t), cols))
    first = np.array([int(np.argmax(np.isfinite(c[:, i]))) for i in range(len(syms))])
    known = [named.get(U.base(s)) for s in syms]   # first notice of each name; only past ones exclude it from the placebo
    def per_notice(H, ca=15e-4):
        out = []
        for kind, d, t, cols in notices:
            v = [s for i in cols for s in [spread(i, t, H, o, h, c, F, btc, ca)] if s is not None]
            if v: out.append((kind, d, t, float(np.mean(v)), v))
        return out
    main7 = per_notice(7); m = np.array([x[3] for x in main7]); ev = [s for x in main7 for s in x[4]]
    g = np.random.default_rng(11); pools = {t: [j for j in range(len(syms)) if j != btc and first[j] < t - 180 and np.isfinite(c[t, j]) and not (known[j] is not None and known[j] <= date[t] + pd.Timedelta(days=1))] for _, _, t, _, _ in main7}
    fake = []
    for _ in range(500):
        fm = []
        for _, _, t, _, v in main7:
            fm.append(np.mean([spread(int(j), t, 7, o, h, c, F, btc) for j in g.choice(pools[t], len(v), replace=False)]))
        fake.append(float(np.mean(fm)))
    stress = np.array([x[3] for x in per_notice(7, 40e-4)])
    res = {"notices": len(m), "events": len(ev), "names_without_perp": skipped, "mean": float(m.mean()), "median": float(np.median(m)), "p": boot_p(m, [x[1][:7] for x in main7]), "sd": float(m.std(ddof=1)),
           "mean_40bp": float(stress.mean()), "mean_without_best5": float(np.sort(m)[:-5].mean()), "worst_event": float(min(ev)), "win_share": float(np.mean(m > 0)),
           "placebo_q05_50_95": [float(q) for q in np.quantile(fake, [0.05, 0.5, 0.95])], "placebo_share_below": float(np.mean(np.array(fake) < m.mean())),
           "other_horizons": {H: [float(np.mean([x[3] for x in per_notice(H)])), float(np.median([x[3] for x in per_notice(H)]))] for H in (1, 3, 14)},
           "by_kind": {k: [sum(x[0] == k for x in main7), float(np.mean([x[3] for x in main7 if x[0] == k]))] for k in {x[0] for x in main7}},
           "by_year": {y: [sum(x[1][:4] == y for x in main7), float(np.mean([x[3] for x in main7 if x[1][:4] == y]))] for y in sorted({x[1][:4] for x in main7})}}
    ov, n = U.overlay([(i, t) for _, _, t, cols in notices for i in cols], 0, 7, o, h, c, F, btc, 15e-4)
    a = date.searchsorted(pd.Timestamp("2020-01-01")); rb = np.r_[0.0, c[1:, btc] / c[:-1, btc] - 1][a:]; ov = ov[a:]
    res["overlay_descriptive"] = {"port": float(np.prod(1 + rb + ov)), "btc": float(np.prod(1 + rb)), "mdd": U.mdd(rb + ov), "btc_mdd": U.mdd(rb)}
    res["criteria"] = {"E1": res["mean"] > 0 and res["p"] < 0.05, "E2": res["median"] > 0, "E3": res["mean_40bp"] > 0 and res["mean_without_best5"] > 0, "E4": res["placebo_share_below"] > 0.95}
    res["verdict"] = "VALIDATION_REQUIRED" if all(res["criteria"].values()) else "REJECT"
    json.dump(res, open(W + "/v4_results.json", "w"), indent=1); print(json.dumps(res))

if __name__ == "__main__":
    if sys.argv[1:] == ["selfcheck"]: selfcheck(); print("selfcheck ok")
    else: main()
