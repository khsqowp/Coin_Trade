import sys, types
sys.modules.setdefault("lightgbm", types.ModuleType("lightgbm"))
exec(open("/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/m6/audit_holdings.py").read().split("# run.py as executed")[0])
S_run = R.day_signal(P, e45); W_run = R.book(S_run, e45[tr], 10); H_run = R.held(W_run)
Pf = P.astype(np.float64)
Hf = V.pipeline(Pf, e45, px, fund, tr, 0)["H"]
d = np.flatnonzero(np.any(Hf != H_run, axis=1))
print("fixed verifier vs run.py: days with different holdings", len(d), "of", len(tr))
ret = px[tr + 6] / px[tr] - 1
print("missing-px held events: run.py", int(((H_run != 0) & ~np.isfinite(ret)).sum()), " fixed", int(((Hf != 0) & ~np.isfinite(ret)).sum()))
for a in d[:6]:
    r = tr[a]
    dn = np.flatnonzero(Hf[a] != H_run[a])
    print(" day", int(t[r]), [(sym[i], "run", float(H_run[a,i]), "fixed", float(Hf[a,i])) for i in dn[:4]])
