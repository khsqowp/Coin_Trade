"""usage: run.py PANEL OUT [oracle_reps null_reps]. Order is fixed: oracle gate, then real result, then nulls."""
import json, os, sys, time
from multiprocessing import Pool
import numpy as np, engine as E
panel, OUT = sys.argv[1:3]; NO, NN = (int(x) for x in (sys.argv[3:5] or (200, 1000)))
z = np.load(panel); o, c, q = z["o"], z["c"], z["q"]; A = [str(a) for a in z["assets"]]
days = np.datetime64("1970-01-01") + int(z["day0"]) + np.arange(len(c)); BTC = A.index("BTC#0")
assert days[-1] == np.datetime64("2023-10-31") and not np.isnan(c[:, BTC]).any()
DELTA = (0., .003, .006, .01)
def oracle(a):
    j, r = a; rng = np.random.default_rng([11, j, r]); so, sc = E.synth(o, c, BTC, DELTA[j], rng)
    s, b = E.walk(E.features(so, sc, q, BTC, days)); x = s - b
    return j, E.boot_p(x, rng, 2000), float(x.mean() * 365)
def null(a):
    kind, r = a; rng = np.random.default_rng([12, kind, r])
    F = E.features(o, c, q, BTC, days, rng if kind == 0 else None, 0 if kind == 0 else int(rng.integers(180, len(c) - 380)))
    return kind, float(E.walk(F)[0].sum())
def save(n, d): json.dump(d, open(f"{OUT}/{n}.json", "w"), indent=1); print(n, json.dumps(d)[:3000], flush=True)
def mdd(x): v = np.r_[0, np.cumsum(x)]; return float(np.exp((v - np.maximum.accumulate(v)).min()) - 1)
def stats(x): return dict(cagr=float(np.exp(x.mean() * 365) - 1), log_yr=float(x.mean() * 365), vol=float(x.std() * 365 ** .5), mdd=mdd(x), sharpe0=float(x.mean() / x.std() * 365 ** .5), total=float(np.exp(x.sum())))
if __name__ == "__main__":
    t0 = time.time(); W = os.cpu_count()
    with Pool(W) as p: R = list(p.imap_unordered(oracle, [(j, r) for r in range(NO) for j in range(4)]))
    po = [dict(delta=DELTA[j], n=NO, pass_rate=float(np.mean([a[1] <= .05 for a in R if a[0] == j])), median_excess_log_yr=float(np.median([a[2] for a in R if a[0] == j]))) for j in range(4)]
    ok = po[0]["pass_rate"] <= .10 and po[3]["pass_rate"] >= .80
    save("oracle", dict(gate="PASS" if ok else "FAIL", curve=po, secs=time.time() - t0))
    if not ok: save("results", dict(verdict="NOT_EVALUABLE")); sys.exit(4)
    F = E.features(o, c, q, BTC, days); s, b, ex, picks, qs, tn = E.walk(F, detail=True); D = days[F["q"] >= F["q0"]]; yr = D.astype("datetime64[Y]").astype(int) + 1970
    x = s - b; ey = {int(y): float(x[yr == y].sum()) for y in np.unique(yr)}; best = max(ey, key=ey.get)
    st = {k: float((lambda a: a[0].sum() - a[1].sum())(E.walk(F, **kw))) for k, kw in dict(cost40=dict(cost=.004), delay1=dict(delay=1), end_loss10=dict(hair=.1)).items()}
    beta = float(np.cov(s, b)[0, 1] / b.var(ddof=1)); prior90 = np.array([b[max(0, i - 90):i].sum() for i in range(len(b))]); side = np.abs(np.expm1(prior90)) <= .2
    med = np.nan_to_num(E.roll(q, 30, np.median)); ew = []
    for d in np.flatnonzero(F["q"] >= F["q0"]): u = np.argsort(-np.where(F["alive"][d] > 0, med[d - 1], -1))[:20]; ew.append(np.log1p(F["ret"][d, u].astype(float).mean()))
    yl = lambda v: {int(y): float(np.expm1(v[yr == y].sum())) for y in np.unique(yr)}
    cr = {"1_growth": E.boot_p(x, np.random.default_rng(13)) <= .05, "2_bear2022": yl(s)[2022] - yl(b)[2022] >= .15, "3_mdd": mdd(s) > mdd(b), "4_stress": all(v > 0 for v in st.values()), "5_drop_best_year": x.sum() - ey[best] > 0}
    res = dict(window=[str(D[0]), str(D[-1])], strategy=stats(s), btc=stats(b), ew20_gross=stats(np.array(ew)), p_growth=E.boot_p(x, np.random.default_rng(13)), excess_log_yr=float(x.mean() * 365), te=float(x.std() * 365 ** .5),
               beta=beta, alpha_log_yr=float((s.mean() - beta * b.mean()) * 365), p_alpha=E.boot_p(s - beta * b, np.random.default_rng(14)), year_strategy=yl(s), year_btc=yl(b), excess_by_year=ey, stress_total_log_excess=st, mean_exposure=float(ex.mean()),
               sideways_days=int(side.sum()), sideways_exposure=float(ex[side].mean()), criteria={k: bool(v) for k, v in cr.items()})
    names = ("ord", "K", "R", "gate", "absmom", "buffer", "vt"); full = qs[:, F["q0"]:].sum(1) - b.sum()
    lab = lambda i: dict(L=E.LS[E.CFG[i][0] // 8], volscore=int(E.CFG[i][0] % 8 // 4), U=E.US[E.CFG[i][0] % 4], **{n: int(v) for n, v in zip(names[1:], E.CFG[i][1:])})
    save("results", res)
    save("grid", dict(share_configs_above_btc_oos=float((full > 0).mean()), quantiles_total_log_excess=np.quantile(full, [0, .05, .25, .5, .75, .95, 1]).tolist(), median_excess_by_gate={g: float(np.median(full[E.CFG[:, 3] == g])) for g in range(6)},
         median_excess_by_L={L: float(np.median(full[E.CFG[:, 0] // 8 == i])) for i, L in enumerate(E.LS)}, median_excess_by_K={k: float(np.median(full[E.CFG[:, 1] == k])) for k in E.KS}, median_excess_by_vt={v: float(np.median(full[E.CFG[:, 6] == v])) for v in range(3)},
         picks_first_quarter=[lab(i) for i in picks[0][:3]], picks_last_quarter=[lab(i) for i in picks[-1][:5]], final_top50=[lab(i) for i in np.argsort(-qs.sum(1), kind="stable")[:50]]))
    np.savez_compressed(f"{OUT}/oos_daily.npz", days=D.astype(int), strategy=s, btc=b, exposure=ex, ew20=ew, picks=np.array(picks))
    with Pool(W) as p: R = list(p.imap_unordered(null, [(k, r) for r in range(NN) for k in range(2)]))
    S = s.sum(); pv = [float((1 + sum(v >= S for k, v in R if k == j)) / (NN + 1)) for j in range(2)]
    cr["6_selection_null"] = pv[0] <= .05
    save("nulls", dict(n=NN, strategy_total_log=float(S), p_selection=pv[0], p_timing=pv[1], q=[np.quantile([v for k, v in R if k == j], [.05, .5, .95]).tolist() for j in range(2)]))
    res["criteria"] = {k: bool(v) for k, v in cr.items()}; res["verdict"] = "STAGE1_PASS" if all(cr.values()) else "REJECT"; res["secs"] = time.time() - t0; save("results", res)
