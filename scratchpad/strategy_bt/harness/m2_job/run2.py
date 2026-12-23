"""usage: run2.py PANEL OUT ORACLE_REPS NULL_REPS. Fixed order: self-check, oracle gate, real result, nulls."""
import json, os, sys, time
from multiprocessing import Pool
import numpy as np, engine as E, engine2 as X
panel, OUT, NO, NN = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
z = np.load(panel); c, px, q = z["c"], z["px"], z["q"]; A = [str(a) for a in z["assets"]]; B = A.index("BTC#0")
days = np.datetime64("1970-01-01", "D") + np.arange(len(q)) + np.timedelta64(int(z["day0"]), "D"); assert days[-1] == np.datetime64("2023-10-31") and len(X.CFG) == 50688
DELTA = (0., .005, .01, .02)
def oracle(a):
    j, r = a; rng = np.random.default_rng([21, j, r]); p, k = X.synth(c, B, DELTA[j], rng); s, b = E.walk(X.features(p, k, q, B, days)); x = X.daily(s - b)
    return j, E.boot_p(x, rng, 5000), float(x.mean() * 365)
def null(r): return float(E.walk(X.features(X.lagpx(px, c, 1), c, q, B, days, np.random.default_rng([22, r])))[0].sum())
def save(n, d): json.dump(d, open(f"{OUT}/{n}.json", "w"), indent=1); print(n, json.dumps(d)[:2500], flush=True)
def mdd(x): v = np.r_[0, np.cumsum(x)]; return float(np.exp((v - np.maximum.accumulate(v)).min()) - 1)
def stats(x): y = X.daily(x); return dict(cagr=float(np.exp(y.mean() * 365) - 1), log_yr=float(y.mean() * 365), vol=float(y.std() * 365 ** .5), mdd=mdd(x), total=float(np.exp(x.sum())))
def lagrun(kw): h, k = kw; F = X.features(X.lagpx(px, c, h), c, q, B, days); s, b = E.walk(F, **k); return float((s - b).sum())
def selfcheck():
    """Changing the future must not move the past."""
    rng = np.random.default_rng(5); p, k = X.synth(c, B, .01, rng); s = E.walk(X.features(p, k, q, B, days))[0]; cut = 1200 * 6; f = rng.uniform(.5, 2, (len(c) - cut, c.shape[1]))
    p2, k2, q2 = p.copy(), k.copy(), q.copy(); p2[cut:] *= f; k2[cut:] *= f; q2[1200:] *= 3; s2 = E.walk(X.features(p2, k2, q2, B, days))[0]
    n = cut - 1 - 6 * int((np.datetime64("2019-01-01") - days[0]).astype(int)); assert n > 1000 and np.array_equal(s[:n], s2[:n]) and not np.array_equal(s, s2); print("no-lookahead OK over", n, "bars", flush=True)
    F = X.features(p, k, q, B, days); cut = int(np.flatnonzero(F["q"] == F["q0"] + 6)[0]); a = E.walk(F, detail=True)[3]; rng = np.random.default_rng(6); f = rng.uniform(.5, 2, (len(c) - cut, c.shape[1]))
    p2, k2 = p.copy(), k.copy(); p2[cut:] *= f; k2[cut:] *= f; b = E.walk(X.features(p2, k2, q, B, days), detail=True)[3]
    assert all(np.array_equal(a[i], b[i]) for i in range(7)) and not np.array_equal(a[7], b[7]); print("quarter-boundary picks OK", flush=True)
if __name__ == "__main__":
    t0 = time.time(); W = os.cpu_count(); selfcheck()
    with Pool(W) as p: R = list(p.imap_unordered(oracle, [(j, r) for r in range(NO) for j in range(4)]))
    po = [dict(delta=DELTA[j], n=NO, pass_rate=float(np.mean([a[1] <= .01 for a in R if a[0] == j])), median_excess_log_yr=float(np.median([a[2] for a in R if a[0] == j]))) for j in range(4)]
    ok = po[0]["pass_rate"] <= .10 and po[3]["pass_rate"] >= .80; save("oracle", dict(gate="PASS" if ok else "FAIL", curve=po, secs=time.time() - t0))
    if not ok: save("results", dict(verdict="NOT_EVALUABLE")); sys.exit(4)
    F = X.features(X.lagpx(px, c, 1), c, q, B, days); s, b, ex, picks, qs, tn = E.walk(F, detail=True); D = F["days"][F["q"] >= F["q0"]]; yr = D.astype("datetime64[Y]").astype(int) + 1970
    x = s - b; ey = {int(y): float(x[yr == y].sum()) for y in np.unique(yr)}; best = max(ey, key=ey.get); yl = lambda v: {int(y): float(np.expm1(v[yr == y].sum())) for y in np.unique(yr)}
    jobs = {"cost40": (1, dict(cost=.004)), "lag4h": (4, {}), "end_loss10": (1, dict(hair=.1)), "lag0h": (0, {}), "lag2h": (2, {}), "lag12h": (12, {}), "lag24h": (24, {}), "cost0": (1, dict(cost=0.)), "cost10": (1, dict(cost=.001))}
    with Pool(9) as p: st = dict(zip(jobs, p.map(lagrun, jobs.values())))
    dx, ds, db = X.daily(x), X.daily(s), X.daily(b); beta = float(np.cov(ds, db)[0, 1] / db.var(ddof=1)); pg = E.boot_p(dx, np.random.default_rng(23))
    cr = {"1_growth": pg <= .01, "2_bear2022": yl(s)[2022] - yl(b)[2022] >= .15, "3_mdd": mdd(s) > mdd(b), "4_stress": all(st[k] > 0 for k in ("cost40", "lag4h", "end_loss10")), "5_drop_best_year": x.sum() - ey[best] > 0}
    full = qs[:, F["q0"]:].sum(1) - np.log1p(F["ret"][F["qsel"] >= F["q0"], B].astype(float)).sum(); g = lambda col, vals: {str(v): float(np.median(full[X.CFG[:, col] == v])) for v in vals}; P = np.concatenate(picks)
    res = dict(strategy=stats(s), btc=stats(b), p_growth=pg, excess_log_yr=float(dx.mean() * 365), te=float(dx.std() * 365 ** .5), beta=beta, alpha_log_yr=float((ds.mean() - beta * db.mean()) * 365), p_alpha=E.boot_p(ds - beta * db, np.random.default_rng(24)),
               year_strategy=yl(s), year_btc=yl(b), excess_by_year=ey, total_log_excess_base=float(x.sum()), total_log_excess=st, mean_exposure=float(ex.mean()), turnover_per_year_of_picks=float(np.median(tn[P]) / (F["T"] - F["d0"]) * 6 * 365),
               grid=dict(share_above_btc=float((full > 0).mean()), by_L_bars={str(L): float(np.median(full[X.CFG[:, 0] // 6 == i])) for i, L in enumerate(X.LB)}, by_K=g(1, X.KS), by_R_bars=g(2, X.RS), by_gate=g(3, range(6)), q=np.quantile(full, [0, .05, .25, .5, .75, .95, 1]).tolist()),
               pick_median=dict(L_bars=float(np.median(np.array(X.LB)[X.CFG[P, 0] // 6])), K=float(np.median(X.CFG[P, 1])), R_bars=float(np.median(X.CFG[P, 2]))), criteria={k: bool(v) for k, v in cr.items()})
    save("results", res); np.savez_compressed(f"{OUT}/oos.npz", days=D.astype(int), strategy=s, btc=b, exposure=ex, picks=np.array(picks))
    with Pool(W) as p: V = list(p.imap_unordered(null, range(NN)))
    pv = float((1 + sum(v >= s.sum() for v in V)) / (NN + 1)); cr["6_selection_null"] = pv <= .05; save("nulls", dict(n=NN, strategy_total_log=float(s.sum()), p_selection=pv, q=np.quantile(V, [.05, .5, .95]).tolist()))
    res["criteria"] = {k: bool(v) for k, v in cr.items()}; res["verdict"] = "STAGE1_PASS" if all(cr.values()) else "REJECT"; res["secs"] = time.time() - t0; save("results", res)
