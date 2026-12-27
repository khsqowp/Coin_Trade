import sys, types
sys.modules.setdefault("lightgbm", types.ModuleType("lightgbm"))
exec(open("/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/m6/audit_holdings.py").read().split("# run.py as executed")[0])
S_f = V.signal(P.astype(np.float64), e45, tr)
def book_rule(S, rule):
    W = np.zeros(S.shape)
    for a in range(len(tr)):
        v = np.flatnonzero(e45[tr[a]] & np.isfinite(S[a]))
        if v.size < 20: continue
        key = np.round(S[a, v], 12)
        o = v[np.lexsort((v, -key))] if rule == "low" else v[np.lexsort((-v, -key))]
        W[a, o[:10]] = 0.05; W[a, o[-10:]] = -0.05
    return W
dates = t[tr]; h2 = dates >= V.ep("2022-06-01")
for rule in ("low", "high"):
    n20 = V.net(V.account(V.held(book_rule(S_f, rule)), px, fund, tr), 0.002)
    print(rule, "H2 compounded net20 %.5f  H1 %.5f" % (np.prod(1+n20[h2])-1, np.prod(1+n20[~h2])-1))
