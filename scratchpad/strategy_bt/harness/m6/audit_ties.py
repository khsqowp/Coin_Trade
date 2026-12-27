import sys, types, json
sys.modules.setdefault("lightgbm", types.ModuleType("lightgbm"))
exec(open("/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/m6/audit_holdings.py").read().split("# run.py as executed")[0])
Pf = P.astype(np.float64)
S_run = R.day_signal(P, e45); H_run = R.held(R.book(S_run, e45[tr], 10))
S_f = V.signal(Pf, e45, tr)
def book_rule(S, rule):
    W = np.zeros(S.shape)
    for a in range(len(tr)):
        v = np.flatnonzero(e45[tr[a]] & np.isfinite(S[a]))
        if v.size < 20: continue
        key = np.round(S[a, v], 12)
        if rule == "low_first": o = v[np.lexsort((v, -key))]
        else: o = v[np.lexsort((-v, -key))]          # high index first among exact ties
        W[a, o[:10]] = 0.05; W[a, o[-10:]] = -0.05
    return W
Wf = book_rule(S_f, "low_first"); Hf = V.held(Wf)
Wr = book_rule(S_f, "high_first"); Hr = V.held(Wr)
d = np.flatnonzero(np.any(Hf != H_run, axis=1))
# every differing name must be an exact tie (rounded to 1e-12) with the cut value on that day
bad = 0
for a in d:
    r = tr[a]; ok_ = np.flatnonzero(e45[r] & np.isfinite(S_f[a]))
    s_sorted = np.sort(S_f[a, ok_])[::-1]
    cut_hi, cut_lo = np.round(s_sorted[9], 12), np.round(s_sorted[-10], 12)
    for i in np.flatnonzero(Hf[a] != H_run[a]):
        v = np.round(S_f[a, i], 12)
        if not (v == cut_hi or v == cut_lo): bad += 1
print("1. differing days run.py vs fixed:", len(d), " differing names NOT at an exact tie with the cut:", bad)
ret = px[tr + 6] / px[tr] - 1
def stats_of(H):
    n10 = V.net(V.account(H, px, fund, tr), 0.001)
    return dict(sharpe=round(V.sharpe(n10), 4), total=round(float(n10.sum()), 5), turn=round(float(np.abs(H - np.vstack([np.zeros((1,H.shape[1])),H[:-1]])).sum(1).mean()), 6))
print("2. tie-rule sensitivity (net10, 1033 days):")
print("   run.py float32 tie rule :", stats_of(H_run))
print("   fixed, low index first  :", stats_of(Hf))
print("   fixed, high index first :", stats_of(Hr))
# 2023 post-hoc diagnostics (fixed low-index rule)
dates = t[tr]; y23 = np.array([int(np.datetime64(int(x), "s").astype("datetime64[Y]").astype(int) + 1970) for x in dates]) == 2023
acc = V.account(Hf, px, fund, tr)
net = acc["gross"] - acc["fund"] - 0.001 * acc["turn"]
print("3. POST-HOC 2023 (fixed holdings; not a pre-registered test)")
print("   days", int(y23.sum()), " 2023 sums: gross %.4f fund %.4f cost10 %.4f net10 %.4f (compounded %.4f)" % (
    acc["gross"][y23].sum(), acc["fund"][y23].sum(), (0.001*acc["turn"])[y23].sum(), net[y23].sum(), np.prod(1+net[y23])-1))
legs = acc["gi"] - acc["fi"] - 0.001 * acc["dH"]
print("   long leg net %.4f  short leg net %.4f" % (legs[y23][Hf[y23] > 0].sum(), legs[y23][Hf[y23] < 0].sum()))
pn = legs[y23].sum(0); o = np.argsort(pn)
print("   2023 per-name net: top10 sum %.4f bottom10 sum %.4f  total %.4f" % (pn[o[::-1][:10]].sum(), pn[o[:10]].sum(), pn.sum()))
print("   worst 5 names 2023:", [(sym[i], round(float(pn[i]),4)) for i in o[:5]])
print("   best 5 names 2023:", [(sym[i], round(float(pn[i]),4)) for i in o[::-1][:5]])
ab = np.abs(Hf[y23]).mean(0); top = np.argsort(-ab)[:10]
print("   concentration: mean |w| top10 names share of gross exposure: %.3f" % (ab[top].sum() / ab.sum()))
btc = px[tr + 6, R.G["D"].get("btc", 0) if False else int(z["btc"])] / px[tr, int(z["btc"])] - 1
print("   BTC 2023 compounded %.4f; sleeve net10 2023 compounded %.4f" % (np.prod(1+btc[y23])-1, np.prod(1+net[y23])-1))
res = json.load(open("trading_data/cache/m6/aws/results.json"))
sec = res["secondary"]
print("4. POST-HOC feature-group ablations from results.json (full-period and H2 only; no 2023-only refit exists):")
for g in ["price","flow","funding","positioning","intraday"]:
    a = sec.get("drop_"+g, {}); b = sec.get("only_"+g, {})
    print("   drop %-12s sharpe %.3f H2 net10 %.4f | only %-12s sharpe %.3f H2 net10 %.4f" % (g, a.get("sharpe_net10", float("nan")), a.get("h2_net10", float("nan")), g, b.get("sharpe_net10", float("nan")), b.get("h2_net10", float("nan"))))
print("   primary H2 net10 (sum) %.4f; comp keys:" % res["primary"]["h2_net10"], [k for k in res["primary"] if k.startswith("comp")])
