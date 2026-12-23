"""Descriptive, after the M5 result: how alt coins did against BTC by period. Daily panel, no costs, no strategy."""
import numpy as np, os, warnings; warnings.filterwarnings("ignore")
z = np.load(os.environ["TRADING_DATA_DIR"] + "/cache/m5_holdout_20261223/m1_panel.npz"); c, q = z["c"], z["q"]; A = [str(a) for a in z["assets"]]; B = A.index("BTC#0")
days = np.datetime64("1970-01-01", "D") + np.arange(len(c)) + np.timedelta64(int(z["day0"]), "D")
r = np.full(c.shape, np.nan); r[1:] = c[1:] / c[:-1] - 1
med = np.full(c.shape, np.nan)
for t in range(30, len(c)): med[t] = np.median(q[t - 30:t], axis=0)          # volume through yesterday
for name, a, b in (("2019-01..2023-10", "2019-01-01", "2023-10-31"), ("2023-11..2026-11", "2023-11-01", "2026-11-30")):
    t = np.flatnonzero((days >= np.datetime64(a)) & (days <= np.datetime64(b)))
    alt, share, n30 = [], [], []
    for d in t:
        e = np.flatnonzero(~np.isnan(r[d]) & (med[d] >= 1e6)); e = e[e != B]; u = e[np.argsort(-med[d, e])][:20]; alt.append(np.log1p(r[d, u].mean()))
    btc = np.log1p(r[t, B]); alt = np.array(alt)
    for d in t[::30]:
        e = np.flatnonzero(~np.isnan(c[d]) & (med[d] >= 1e6)); e = e[e != B]
        if d + 30 < len(c) and len(e): f = c[d + 30, e] / c[d, e] - 1; f = np.where(np.isnan(f), -1 + 0 * f, f); share.append(float((f > c[d + 30, B] / c[d, B] - 1).mean())); n30.append(len(e))
    years = len(t) / 365
    print(name, "BTC log/yr %.2f" % (btc.sum() / years), "top20 alts equal weight log/yr %.2f" % (alt.sum() / years), "share of coins beating BTC over 30 days: mean %.2f, months above half %d of %d" % (np.mean(share), sum(s > .5 for s in share), len(share)), "eligible median", int(np.median(n30)))
