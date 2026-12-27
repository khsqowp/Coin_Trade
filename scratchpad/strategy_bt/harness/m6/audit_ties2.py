import sys, types
sys.modules.setdefault("lightgbm", types.ModuleType("lightgbm"))
exec(open("/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/m6/audit_holdings.py").read().split("# run.py as executed")[0])
S_run = R.day_signal(P, e45); W_run = R.book(S_run, e45[tr], 10)
S_f = V.signal(P.astype(np.float64), e45, tr); W_f, _ = V.book(S_f, e45, tr)
dd = np.flatnonzero(np.any(W_run != W_f, axis=1))
print("target-level differing days:", len(dd))
gaps = []; nonexact = []
for a in dd:
    v = np.flatnonzero(e45[tr[a]] & np.isfinite(S_f[a])); s = np.sort(S_f[a, v])[::-1]
    cuts = {"hi": s[9], "lo": s[-10]}
    for i in np.flatnonzero(W_run[a] != W_f[a]):
        g = min(abs(S_f[a, i] - cuts["hi"]), abs(S_f[a, i] - cuts["lo"]))
        gaps.append(g)
        if g > 1e-12: nonexact.append((int(t[tr[a]]), sym[i], float(S_f[a, i]), float(g)))
gaps = np.array(gaps)
print("differing name-targets:", gaps.size, " gap to cut: max %.3e, share <1e-12: %.3f, share <1e-9: %.3f" % (gaps.max(), (gaps<1e-12).mean(), (gaps<1e-9).mean()))
print("examples not exact ties:", nonexact[:5])
