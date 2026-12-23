import json, os, sys; sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); W = os.environ["W"]; sys.path.insert(0, H + "/m2_job"); sys.argv = ["x", W + "/m2_panel.npz", "/tmp", "1", "1"]
import numpy as np, run2 as R; X, E = R.X, R.E; NS, MS = (14, 30, 60, 90), (50, 100, 200, 0)
def signals(F, c):
    """Row k: state decided at the close of bar k. Uses rows <= k only."""
    T = len(c); c = c.astype(float); lr = np.zeros_like(c); lr[1:] = c[1:] / c[:-1] - 1; lr = np.nan_to_num(lr); B = R.B
    md = E.roll(R.q, 30, np.median); med = np.full(c.shape, np.nan); med[6:] = np.repeat(md, 6, 0)[:-6]; med[:, B] = np.nan; live = ~np.isnan(c); live[1:] &= live[:-1]
    idx = np.zeros(T)
    for k in range(1, T): v = np.where(live[k], np.nan_to_num(med[k - 1]), 0); u = np.argsort(-v)[:20]; u = u[v[u] > 0]; idx[k] = np.log1p(lr[k, u].mean()) if len(u) else 0
    b0 = np.flatnonzero(live[:, B])[0]; lb = np.log(c[:, B] / c[b0, B]); lb[:b0] = 0; assert np.isfinite(lb).all(); rel = np.cumsum(idx) - lb; alt = {n: np.r_[np.zeros(n * 6, bool), rel[n * 6:] > rel[:-n * 6]] for n in NS}
    up = {m: np.ones(T, bool) if m == 0 else c[:, B] > np.nan_to_num(X.rmean(c[:, [B]], m * 6)[:, 0], nan=np.inf) for m in MS}
    return alt, up
def combine(s, ex, btc, alt, up, cost):
    """s, ex, btc cover the test bars; alt, up are the states known when each bar is traded. leg 0 cash, 1 BTC, 2 rotation."""
    leg = np.where(alt, 2, np.where(up, 1, 0)); prev = np.r_[0, leg[:-1]]; r = np.where(leg == 2, s, np.where(leg == 1, btc, 0.)); ch = leg != prev
    held = np.where(prev == 2, np.r_[0, ex[:-1]], (prev == 1) * 1.); new = np.where(leg == 2, ex, (leg == 1) * 1.); return r + np.where(ch, np.log(1 - cost * (held + new)), 0), leg
def run(h=1, cost=.002, hair=0.):
    F = X.features(X.lagpx(R.px, R.c, h), R.c, R.q, R.B, R.days); s, b, ex, *_ = E.walk(F, cost=cost, hair=hair, detail=True); t = np.flatnonzero(F["q"] >= F["q0"]); alt, up = signals(F, R.c)
    raw = np.log1p(F["ret"][t, R.B].astype(float)); V = {(n, m): combine(s, ex, raw, alt[n][t - 1], up[m][t - 1], cost) for n in NS for m in MS}
    nav = np.mean([np.exp(np.cumsum(v[0])) for v in V.values()], 0); return np.diff(np.log(np.r_[1., nav])), b, V, F["days"][t], s
if __name__ == "__main__":
    # synthetic check: prefix invariance of the switch signal
    c2 = R.c.copy(); c2[9000:] *= np.random.default_rng(0).uniform(.5, 2, c2[9000:].shape).astype(np.float32); a, b = signals(None, R.c), signals(None, c2); assert all(np.array_equal(a[i][k][:9000], b[i][k][:9000]) for i in (0, 1) for k in a[i]); print("no-lookahead OK")
    print("share of bars with alts ahead", {n: round(float(v[3000:].mean()), 3) for n, v in a[0].items()}); assert all(.05 < v[3000:].mean() < .95 for v in a[0].values())
    if os.environ.get("CHECK"): sys.exit()
    x0, b, V, D, s = run(); yr = D.astype("datetime64[Y]").astype(int) + 1970; e = x0 - b; yl = lambda v: {int(y): round(float(np.expm1(v[yr == y].sum())), 3) for y in np.unique(yr)}; ey = {int(y): float(e[yr == y].sum()) for y in np.unique(yr)}
    st = {k: float((lambda r: (r[0] - r[1]).sum())(run(**kw))) for k, kw in dict(cost40=dict(cost=.004), lag4h=dict(h=4), end_loss10=dict(hair=.1)).items()}; p = E.boot_p(X.daily(e), np.random.default_rng(33)); var = {f"n{n}_m{m}": round(float((v[0] - b).sum()), 2) for (n, m), v in V.items()}
    cr = {"1_growth": p <= .01, "2_bear2022": yl(x0)[2022] - yl(b)[2022] >= .15, "3_mdd": R.mdd(x0) > R.mdd(b), "4_stress": all(v > 0 for v in st.values()), "5_drop_best_year": sum(ey.values()) - max(ey.values()) > 0, "6_variants": sum(v > 0 for v in var.values()) >= 12}
    bt = X.daily(b); y = X.daily(x0); beta = float(np.cov(y, bt)[0, 1] / bt.var(ddof=1))
    res = dict(strategy=R.stats(x0), btc=R.stats(b), m2=R.stats(s), p_growth=p, excess_log_yr=float(X.daily(e).mean() * 365), te=float(X.daily(e).std() * 365 ** .5), beta=beta, p_alpha=E.boot_p(y - beta * bt, np.random.default_rng(34)), year_strategy=yl(x0), year_btc=yl(b), year_m2=yl(s), excess_by_year=ey, stress=st, variants=var,
               share_rotation=float(np.mean([(v[1] == 2).mean() for v in V.values()])), share_btc=float(np.mean([(v[1] == 1).mean() for v in V.values()])), switches_per_year=float(np.mean([(np.diff(v[1]) != 0).sum() for v in V.values()]) / len(bt) * 365), criteria={k: bool(v) for k, v in cr.items()}, verdict="STAGE1_PASS" if all(cr.values()) else "REJECT")
    json.dump(res, open(W + "/m3_results.json", "w"), indent=1); print(json.dumps(res))
