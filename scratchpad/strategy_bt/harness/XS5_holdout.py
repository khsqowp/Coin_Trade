"""One-time holdout of M2. Prereg docs/research/M5_PREREG_m2_holdout.md. usage: XS5_holdout.py EXT_DIR OLD_DIR main|m1"""
import json, os, sys, time; sys.dont_write_bytecode = True
from multiprocessing import Pool
HH = os.path.dirname(os.path.abspath(__file__)); W, OLD, MODE = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, HH + "/m2_job"); import numpy as np, engine as E
NN = int(os.environ.get("NN", 300))
START, END, PAR = np.datetime64("2023-11-01"), np.datetime64("2026-11-30"), np.datetime64("2023-09-30")
def save(n, d): json.dump(d, open(f"{W}/{n}.json", "w"), indent=1); print(n, json.dumps(d), flush=True)
def mdd(x): v = np.r_[0, np.cumsum(x)]; return float(np.exp((v - np.maximum.accumulate(v)).min()) - 1)
def years(D, v): y = D.astype("datetime64[Y]").astype(int) + 1970; return {int(k): float(np.expm1(v[y == k].sum())) for k in np.unique(y)}
def seg(D, s, b, ex, cost=.002):
    """Holdout slice of a running walk; a fresh investor pays one entry on both legs."""
    h = D >= START; x, bt = s[h].copy(), b[h].copy(); x[0] += np.log(1 - cost * ex[h][0]); bt[0] += np.log(1 - cost); return D[h], x, bt
if MODE == "m1":
    z = np.load(W + "/m1_panel.npz"); o, c, q = z["o"], z["c"], z["q"]; A = [str(a) for a in z["assets"]]; B = A.index("BTC#0")
    days = np.datetime64("1970-01-01", "D") + np.arange(len(c)) + np.timedelta64(int(z["day0"]), "D"); assert days[-1] == END
    F = E.features(o, c, q, B, days); s, b, ex, *_ = E.walk(F, detail=True); D, x, bt = seg(days[F["q"] >= F["q0"]], s, b, ex)
    save("m5_m1", dict(total=float(np.exp(x.sum())), btc=float(np.exp(bt.sum())), mdd=mdd(x), excess_log=float((x - bt).sum()), year=years(D, x))); sys.exit(0)
import engine2 as X
z = np.load(W + "/m2_panel.npz"); o2 = np.load(OLD + "/m2_panel.npz"); A = [str(a) for a in z["assets"]]; A0 = [str(a) for a in o2["assets"]]
order = [A.index(a) for a in A0] + [i for i, a in enumerate(A) if a not in set(A0)]      # old column order first, so ties break as before
c, px, q = z["c"][:, order], z["px"][:, :, order], z["q"][:, order]; A = [A[i] for i in order]; B = A.index("BTC#0"); assert int(z["day0"]) == int(o2["day0"])
days = np.datetime64("1970-01-01", "D") + np.arange(len(q)) + np.timedelta64(int(z["day0"]), "D"); assert days[-1] == END and len(X.CFG) == 50688
def walk(h=1, cost=.002, hair=0., rng=None):
    F = X.features(X.lagpx(px, c, h), c, q, B, days, rng); s, b, ex, picks, qs, tn = E.walk(F, cost=cost, hair=hair, detail=True); return F, F["days"][F["q"] >= F["q0"]], s, b, ex
def stress(kw): F, D, s, b, ex = walk(**kw); _, x, bt = seg(D, s, b, ex, kw.get("cost", .002)); return float((x - bt).sum())
def null(r): F, D, s, b, ex = walk(rng=np.random.default_rng([52, r])); return float(seg(D, s, b, ex)[1].sum())
def signals(F):
    cc = c.astype(float); T = len(cc); lr = np.zeros_like(cc); lr[1:] = cc[1:] / cc[:-1] - 1; lr = np.nan_to_num(lr)
    md = E.roll(q, 30, np.median); med = np.full(cc.shape, np.nan); med[6:] = np.repeat(md, 6, 0)[:-6]; med[:, B] = np.nan; live = ~np.isnan(cc); live[1:] &= live[:-1]; idx = np.zeros(T)
    for k in range(1, T): v = np.where(live[k], np.nan_to_num(med[k - 1]), 0); u = np.argsort(-v)[:20]; u = u[v[u] > 0]; idx[k] = np.log1p(lr[k, u].mean()) if len(u) else 0
    b0 = np.flatnonzero(live[:, B])[0]; lb = np.log(cc[:, B] / cc[b0, B]); lb[:b0] = 0; assert np.isfinite(lb).all(); rel = np.cumsum(idx) - lb
    alt = {n: np.r_[np.zeros(n * 6, bool), rel[n * 6:] > rel[:-n * 6]] for n in (14, 30, 60, 90)}
    up = {m: np.ones(T, bool) if m == 0 else cc[:, B] > np.nan_to_num(X.rmean(cc[:, [B]], m * 6)[:, 0], nan=np.inf) for m in (50, 100, 200, 0)}
    return alt, up
def parity():
    """Before anything after 2023-10-31 is used: identical panel data, then identical strategy on the truncated panel."""
    Td = len(o2["q"]); nb = Td * 6; cut = int((PAR - np.datetime64("1970-01-01", "D")).astype(int)) - int(z["day0"]) + 1; n0 = len(A0)
    eq = lambda a, b: bool(np.array_equal(a, b, equal_nan=True))
    data = dict(c=eq(c[:cut * 6, :n0], o2["c"][:cut * 6]), px=eq(px[:, :cut * 6 - 1, :n0], o2["px"][:, :cut * 6 - 1]), q=eq(q[:cut, :n0], o2["q"][:cut]), no_new_history=bool(np.isnan(c[:cut * 6, n0:]).all()))
    diff_assets = [A[i] for i in range(n0) if not eq(c[:cut * 6, i], o2["c"][:cut * 6, i])][:20]
    old = np.load(OLD + "/results_m2/oos.npz"); F = X.features(X.lagpx(px[:, :nb], c[:nb], 1), c[:nb], q[:Td], B, days[:Td]); s, b, ex, *_ = E.walk(F, detail=True); D = F["days"][F["q"] >= F["q0"]]
    od = np.datetime64("1970-01-01", "D") + old["days"].astype("timedelta64[D]"); m, mo = D <= PAR, od <= PAR; assert m.sum() == mo.sum() and np.array_equal(D[m], od[mo])
    par = dict(data=data, differing_assets=diff_assets, diff=float(s[m].sum() - old["strategy"][mo].sum()), max_bar_diff=float(np.abs(s[m] - old["strategy"][mo]).max()), bars=int(m.sum()))
    save("m5_parity", par)
    if not (all(data.values()) and par["max_bar_diff"] < 1e-6): print("PARITY FAIL, holdout not computed"); sys.exit(3)
    return old
def btc_gates(F, D, b):
    """Secondary: BTC held only while gate g is on, five gates averaged."""
    ta = np.flatnonzero(F["q"] >= F["q0"]); R = []; L = []
    for g in range(1, 6):
        leg = F["gate"][g, ta - 1].astype(float); L.append(leg)
        R.append(np.where(leg > 0, np.log1p(F["ret"][ta, B].astype(float)), 0.) + np.log(1 - .002 * np.abs(np.diff(np.r_[0., leg]))))
    nv = np.mean([np.exp(np.cumsum(r)) for r in R], 0); gx = np.diff(np.log(np.r_[1., nv])); _, gh, gb = seg(D, gx, b, np.mean(L, 0))
    save("m5_btc_gates", dict(total=float(np.exp(gh.sum())), btc=float(np.exp(gb.sum())), mdd=mdd(gh), excess_log=float((gh - gb).sum())))
if __name__ == "__main__":
    t0 = time.time(); old = parity(); F, D, s, b, ex = walk(); btc_gates(F, D, b)
    Dh, x, bt = seg(D, s, b, ex); e = x - bt; de = X.daily(e); yx, yb = years(Dh, x), years(Dh, bt); yr = Dh.astype("datetime64[Y]").astype(int) + 1970; ey = {int(k): float(e[yr == k].sum()) for k in np.unique(yr)}
    with Pool(3) as p: st = dict(zip(("cost40", "lag4h", "end_loss10"), p.map(stress, (dict(cost=.004), dict(h=4), dict(hair=.1)))))
    pg = E.boot_p(de, np.random.default_rng(53)); down = [k for k, v in yb.items() if v < 0]
    cr = {"H1_growth": pg <= .05, "H2_positive": x.sum() > 0, "H3_mdd": mdd(x) > mdd(bt), "H4_stress": all(v > 0 for v in st.values()), "H5_drop_best_year": sum(ey.values()) - max(ey.values()) > 0, "H6_down_years": all(yx[k] - yb[k] >= .15 for k in down)}
    months = Dh.astype("datetime64[M]"); em = sorted((float(e[months == u].sum()) for u in np.unique(months)), reverse=True)
    res = dict(window=[str(Dh[0]), str(Dh[-1])], total=float(np.exp(x.sum())), btc_total=float(np.exp(bt.sum())), cagr=float(np.exp(X.daily(x).mean() * 365) - 1), btc_cagr=float(np.exp(X.daily(bt).mean() * 365) - 1), mdd=mdd(x), btc_mdd=mdd(bt), p_growth=pg,
               excess_log=float(e.sum()), excess_without_best3months=float(e.sum() - sum(em[:3])), year_strategy=yx, year_btc=yb, excess_by_year=ey, btc_down_years=down, stress=st, mean_exposure=float(ex[D >= START].mean()), criteria={k: bool(v) for k, v in cr.items()})
    save("m5_results", res)
    # secondary: frozen configurations, then the M3 switch
    picks = old["picks"][-1]; _, DD, Ex, _ = E.sim(F, X.CFG[picks], .002, 0, 0., True); t = np.flatnonzero((F["days"] >= START)); nav = np.exp(np.cumsum(DD[:, t].astype(float), 1)).mean(0); fx = np.diff(np.log(np.r_[1., nav])); fx[0] += np.log(1 - .002 * Ex[:, t[0]].mean())
    save("m5_frozen", dict(total=float(np.exp(fx.sum())), btc=float(np.exp(bt.sum())), mdd=mdd(fx), excess_log=float((fx - bt).sum()), year=years(F["days"][t], fx)))
    ta = np.flatnonzero(F["q"] >= F["q0"]); alt, up = signals(F); raw = np.log1p(F["ret"][ta, B].astype(float))
    def combine(al, u):
        leg = np.where(al, 2, np.where(u, 1, 0)); prev = np.r_[0, leg[:-1]]; r = np.where(leg == 2, s, np.where(leg == 1, raw, 0.)); held = np.where(prev == 2, np.r_[0, ex[:-1]], (prev == 1) * 1.); new = np.where(leg == 2, ex, (leg == 1) * 1.)
        return r + np.where(leg != prev, np.log(1 - .002 * (held + new)), 0), new
    V = [combine(alt[n][ta - 1], up[mm][ta - 1]) for n in alt for mm in up]; nv = np.mean([np.exp(np.cumsum(v[0])) for v in V], 0); m3 = np.diff(np.log(np.r_[1., nv])); _, y, _ = seg(D, m3, b, np.mean([v[1] for v in V], 0))
    save("m5_m3", dict(total=float(np.exp(y.sum())), btc=float(np.exp(bt.sum())), mdd=mdd(y), excess_log=float((y - bt).sum()), year=years(Dh, y)))
    np.savez_compressed(W + "/m5_oos.npz", days=Dh.astype(int), strategy=x, btc=bt, frozen=fx, m3=y)
    workers = max(1, min(os.cpu_count(), int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 6e9)))
    with Pool(workers) as p: V = list(p.imap_unordered(null, range(NN)))
    pn = float((1 + sum(v >= x.sum() for v in V)) / (NN + 1)); cr["H7_selection_null"] = pn <= .05; save("m5_nulls", dict(n=NN, p_selection=pn, strategy_log=float(x.sum()), q=np.quantile(V, [.05, .5, .95]).tolist()))
    res["criteria"] = {k: bool(v) for k, v in cr.items()}; res["verdict"] = "CONFIRMED_CANDIDATE" if all(cr.values()) else "NOT_CONFIRMED"; res["secs"] = time.time() - t0; save("m5_results", res)
