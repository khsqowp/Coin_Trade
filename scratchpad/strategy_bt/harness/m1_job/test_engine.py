import numpy as np, engine as E, time
def ref(F, f, cost, delay, hair):
    """Independent dictionary-based reference."""
    o, K, R, g, ab, buf, v = map(int, f); hold = {}; lastreb = None; on = False; out = np.zeros(F["T"])
    for d in range(F["d0"], F["T"]):
        s = d - 1 - delay; fee = 0.
        if not F["gate"][g, s]:
            fee = cost * sum(hold.values()); hold = {}; on = False
        elif not on or d - lastreb >= R:
            n = F["cnt"][o, s]; n = min(n, F["npos"][o, s]) if ab else n; L = [int(i) for i in F["ord"][o, s, :n]]
            keep = [i for i in hold if buf > 1 and i in L[:buf * K]][:K]
            new = keep + [i for i in L if i not in keep and F["alive"][d, i]][:K - len(keep)]
            tg = {i: float(F["sc"][v, s]) / K for i in new}
            fee = cost * sum(abs(tg.get(i, 0) - hold.get(i, 0)) for i in set(tg) | set(hold)); hold = tg; on = True; lastreb = d
        val = {i: w * (1 + float(F["ret"][d, i])) * ((1 - hair) * (1 - cost) if F["last"][d, i] else 1) for i, w in hold.items()}
        gr = 1 + sum(val.values()) - sum(hold.values()); out[d] = np.log((1 - fee) * gr)
        hold = {i: x / gr for i, x in val.items() if not F["last"][d, i]}
    return out
rng = np.random.default_rng(1); T, N = 1100, 70; days = np.datetime64("2017-08-17") + np.arange(T)
c = np.ones((T, N)); st = rng.integers(0, 500, N); en = rng.integers(700, 1400, N); st[0] = 0; en[0] = 9999
for i in range(N): c[:st[i], i] = np.nan; c[en[i]:, i] = np.nan
q = np.where(np.isnan(c), np.nan, np.exp(rng.normal(15, 1, (T, N)))); c = np.where(np.isnan(c), np.nan, 100 * np.exp(np.cumsum(rng.normal(0, .04, (T, N)), 0)))
o, c2 = E.synth(c, c, 0, .004, rng); F = E.features(o, c2, q, 0, days)
pick = rng.choice(len(E.CFG), 250, replace=False); mx = 0
for cost, delay, hair in ((.002, 0, 0.), (.004, 1, .1)):
    D = E.sim(F, E.CFG[pick], cost, delay, hair, True)[1]
    for k, p in enumerate(pick): mx = max(mx, np.abs(D[k] - ref(F, E.CFG[p], cost, delay, hair)).max())
FF = {**F, **{k: np.asfortranarray(F[k]) for k in ("ret", "alive", "last")}}; assert np.array_equal(E.sim(F, E.CFG[pick], .002, daily=True)[1], E.sim(FF, E.CFG[pick], .002, daily=True)[1]), "memory layout changes results"
print("configs", len(E.CFG), "kernel vs reference max diff", mx); assert len(E.CFG) == 87552 and mx < 1e-6
s, b = E.walk(F); cut = 900; o3, c3, q3 = o.copy(), c2.copy(), q.copy()   # future change must not move the past
o3[cut:], c3[cut:], q3[cut:] = o3[cut:] * rng.uniform(.5, 2, (T - cut, N)), c3[cut:] * rng.uniform(.5, 2, (T - cut, N)), q3[cut:] * 3
s3, _ = E.walk(E.features(o3, c3, q3, 0, days)); k = cut - 1 - int(np.searchsorted(days, np.datetime64("2019-01-01")))
assert k > 100 and np.array_equal(s[:k], s3[:k]) and not np.array_equal(s, s3); print("no-lookahead OK over", k, "days")
x = rng.normal(0, 1, (300, 800)); fp = np.mean([E.boot_p(v, rng, 1000) <= .05 for v in x]); print("bootstrap size", fp); assert fp < .1
t = time.time(); E.sim(F, E.CFG, .002); print("full grid secs", round(time.time() - t, 1), "PASS")
