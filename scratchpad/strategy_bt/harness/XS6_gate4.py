"""Descriptive (consumed data): BTC/cash by the share of four daily signals that are on. Signal at the close of t, held from the close of t+1, 20 bp per unit traded."""
import numpy as np, os
z = np.load(os.environ["TRADING_DATA_DIR"] + "/cache/m5_holdout_20261223/m1_panel.npz"); A = [str(a) for a in z["assets"]]; p = z["c"][:, A.index("BTC#0")]
days = np.datetime64("1970-01-01", "D") + np.arange(len(p)) + np.timedelta64(int(z["day0"]), "D"); assert not np.isnan(p).any()
T = len(p); sig = np.zeros((4, T), bool)
for k, n in enumerate((50, 100, 200)):
    for t in range(n - 1, T): sig[k, t] = p[t] > p[t - n + 1:t + 1].mean()
sig[3, 30:] = p[30:] > p[:-30]
w = sig.mean(0); r = np.r_[0, p[1:] / p[:-1] - 1]
held = np.r_[0, 0, w[:-2]]                       # weight over day t comes from the close of t-2: one full day of delay
def run(cost): return np.log1p(held * r) + np.log(1 - cost * np.abs(np.diff(np.r_[0, held])))
def show(name, a, b, x, bt):
    t = (days >= np.datetime64(a)) & (days <= np.datetime64(b)); f = lambda v: (np.exp(v.sum()), np.exp((np.r_[0, v.cumsum()] - np.maximum.accumulate(np.r_[0, v.cumsum()])).min()) - 1)
    (s, sm), (h, hm) = f(x[t]), f(bt[t]); print("%-20s rule %.2fx MDD %.0f%% | BTC %.2fx MDD %.0f%% | mean weight %.2f" % (name, s, sm * 100, h, hm * 100, held[t].mean()))
for cost in (.001, .002):
    x = run(cost); bt = np.log1p(r); print("cost", cost)
    for name, a, b in (("2018", "2018-03-05", "2018-12-31"), ("2019-01..2023-10", "2019-01-01", "2023-10-31"), ("2023-11..2026-11", "2023-11-01", "2026-11-30"), ("all 2018-03..2026-11", "2018-03-05", "2026-11-30")): show(name, a, b, x, bt)
    y = days.astype("datetime64[Y]").astype(int) + 1970
    print(" years rule-BTC:", {int(k): (round(float(np.expm1(x[(y == k) & (days >= np.datetime64("2018-03-05"))].sum())), 2), round(float(np.expm1(bt[(y == k) & (days >= np.datetime64("2018-03-05"))].sum())), 2)) for k in range(2018, 2027)})
import sys; sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/m1_job"); import engine as E
x, bt = run(.002), np.log1p(r); t = days >= np.datetime64("2018-03-05")
print("one-sided p, growth above BTC:", round(E.boot_p((x - bt)[t], np.random.default_rng(61)), 3), "| excess without best year:", round(float((x - bt)[t].sum() - max((x - bt)[t & (days.astype("datetime64[Y]").astype(int) + 1970 == k)].sum() for k in range(2018, 2027))), 2))
for k, n in enumerate(("SMA50", "SMA100", "SMA200", "30d momentum", "all four equal weight, rebalanced")):
    held = np.r_[0, 0, (sig[k] if k < 4 else sig.mean(0)).astype(float)[:-2]]; y = run(.002); print("  %-34s %.1fx  2023-11.. %.2fx" % (n, np.exp(y[t].sum()), np.exp(y[days >= np.datetime64("2023-11-01")].sum())))
