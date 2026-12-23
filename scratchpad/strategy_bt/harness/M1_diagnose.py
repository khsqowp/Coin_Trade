"""Descriptive only, after the M1 result was opened. Same grid and costs; no new configuration."""
import os, sys; sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/m1_job")
import numpy as np, engine as E, M1_trace as TR
z = np.load(os.environ["W"] + "/m1_panel.npz"); o, c, q = z["o"], z["c"], z["q"]; A = [str(a) for a in z["assets"]]; b = A.index("BTC#0")
days = np.datetime64("1970-01-01", "D") + np.arange(len(c)) + np.timedelta64(int(z["day0"]), "D"); F = E.features(o, c, q, b, days)
s, m, ex, picks, qs, tn = E.walk(F, detail=True); x = s - m; D = days[F["q"] >= F["q0"]]; yr = D.astype("datetime64[Y]").astype(int) + 1970
print("total excess", round(x.sum(), 3))
for k in (5, 10, 20): print("without best", k, "strategy days: strategy log", round(s.sum() - np.sort(s)[-k:].sum(), 2), "| BTC without its best", k, round(m.sum() - np.sort(m)[-k:].sum(), 2))
mo = D.astype("datetime64[M]"); em = {str(u): float(x[mo == u].sum()) for u in np.unique(mo)}; print("best months", sorted(em.items(), key=lambda t: -t[1])[:6]); print("months ahead of BTC", sum(v > 0 for v in em.values()), "of", len(em))
sg = {}
for kw in (dict(), dict(cost=0.), dict(delay=1), dict(cost=0., delay=1)):
    a, B = E.walk(F, **kw); sg[str(kw)] = {int(y): round(float((a - B)[yr == y].sum()), 2) for y in np.unique(yr)} | {"all": round(float((a - B).sum()), 2)}
for k, v in sg.items(): print("excess", k, v)
P = np.concatenate(picks); print("median picked: L", np.median([E.LS[i] for i in E.CFG[P][:, 0] // 8]), "K", np.median(E.CFG[P][:, 1]), "R", np.median(E.CFG[P][:, 2]), "turnover/yr of picks", round(float(np.median(tn[P])) / (len(days) - F["d0"]) * 365, 1))
yq = lambda y: [k for k in range(F["q0"], qs.shape[1]) if str(days[F["q"] == k][0])[:4] == str(y)]
for y in range(2019, 2024): e = qs[:, yq(y)].sum(1) - m[yr == y].sum(); print(y, "share of 87,552 configs ahead of BTC", round(float((e > 0).mean()), 3))
# coin contribution, final-quarter independent: equal average of each quarter's top 10 picks through the reference simulator
con = {}
for j, k in enumerate(range(F["q0"], qs.shape[1])):
    for i in picks[j][:10]:
        for (d, a, v) in TR.trace(F, E.CFG[i], .002):
            if F["q"][d] == k: con[A[a]] = con.get(A[a], 0) + v / 10
t = sorted(con.items(), key=lambda t: -t[1]); tot = sum(con.values()); print("sum of weight*return", round(tot, 2), "top coins", [(a, round(v, 2)) for a, v in t[:10]], "worst", [(a, round(v, 2)) for a, v in t[-5:]], "coins", len(t))
