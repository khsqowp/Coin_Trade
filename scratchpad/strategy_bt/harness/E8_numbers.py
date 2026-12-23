# E8 DESCRIPTIVE: carry vs cash (DTB3) and vs BTC buy-and-hold, by calendar year. TRAIN window only (2020-01-01..2023-10-31).
# Re-runs the stored D2 instrumented engines (same parameters as the closed A3 C1 / A4 C1 / A4 C3 runs). No new trials, no gates.
import sys, importlib.util, json
import numpy as np, pandas as pd
sys.path.insert(0, "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/jobsrc/xs_006")
JOB = "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/jobsrc"
H = "/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness"
def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m
A3 = load(H + "/D2_A3_engine_instr.py", "D2_A3"); A4 = load(H + "/D2_A4_job_instr.py", "D2_A4")
A = A3.load_real(JOB + "/a3_007/data"); A4d = A4.load_real(JOB + "/a4_009/data")
S0, END, N = A3.S0, A3.END, A3.N_DAYS; DEC = A3.cal_decisions(); di = A3.day_idx
SEG = {"2020H2": (di(2020,7,1), di(2021,1,1)-1), "2021": (di(2021,1,1), di(2022,1,1)-1),
       "2022": (di(2022,1,1), di(2023,1,1)-1), "2023JanOct": (di(2023,1,1), END)}
def eq_to_r(e):
    r = np.zeros(N); r[S0:END+1] = e[S0:END+1] / e[S0-1:END] - 1.0; return r
def seg_tot(r, a, b): return float(np.prod(1.0 + r[a:b+1]) - 1.0)
def ann(tot, n): return float((1.0 + tot) ** (365.25 / n) - 1.0)
def worst_week(r): return float(min(np.prod(1.0 + r[d-6:d+1]) - 1.0 for d in range(S0 + 6, END + 1)))
def mdd_r(r): e = np.cumprod(1.0 + r[S0:END+1]); return float((e / np.maximum.accumulate(e) - 1.0).min())
res3 = A3.sim(A, ("BTC",), 1e-4, False, DEC)
r_a3 = eq_to_r(res3["eq"])
r_a4c1 = eq_to_r(A4.sleeve(A4d["BTC"], 1e-4, False, DEC, 1.0)["eq"])
r_a4c3 = eq_to_r(sum(A4.sleeve(A4d[a], 1e-4, False, DEC, 0.5)["eq"] for a in ("BTC", "ETH")))
Sc = A["BTC"]["Sc"]; r_btc = np.zeros(N); r_btc[S0:END+1] = Sc[S0:END+1] / Sc[S0-1:END] - 1.0
f = pd.read_parquet("/mnt/hdd2tb/trading_data/external/equities/macro/fred_series.parquet")
d3 = f[f.series == "DGS3MO"].copy(); d3["date"] = pd.to_datetime(d3.date); s3 = d3.set_index("date").value.sort_index()
cal = pd.date_range("2020-01-01", periods=N, freq="D")
v = s3.reindex(cal.union(s3.index)).sort_index().ffill().reindex(cal).values
assert not np.isnan(v[S0:END+1]).any(), "DTB3 gap"
r_cash = v / 100.0 / 365.0
S = {"A3C1": r_a3, "A4C1": r_a4c1, "A4C3": r_a4c3, "BTC_BH": r_btc, "cash_T3M": r_cash}
out = {"check_full_ann": {}, "by_period": {}, "risk": {}, "funding": {}}
full = (S0, END)
for k, r in S.items(): out["check_full_ann"][k] = ann(seg_tot(r, *full), END - S0 + 1)
for name, (a, b) in SEG.items():
    n = b - a + 1; row = {"days": n}
    for k, r in S.items():
        tot = seg_tot(r, a, b); row[k] = {"period": tot, "ann": ann(tot, n)}
    for k in ("A3C1", "A4C1", "A4C3", "BTC_BH"):
        row["excess_" + k] = ann(seg_tot(S[k], a, b), n) - row["cash_T3M"]["ann"]
    out["by_period"][name] = row
for k in ("A3C1", "A4C1", "A4C3", "BTC_BH", "cash_T3M"):
    r = S[k]
    out["risk"][k] = dict(worst_day=float(r[S0:END+1].min()), worst_week=worst_week(r), mdd=mdd_r(r))
Fd = A["BTC"]["Fday"][S0:END+1]; neg = Fd < 0
best = run = 0
for x in neg:
    run = run + 1 if x else 0; best = max(best, run)
out["funding"] = dict(days=int(len(Fd)), neg_days=int(neg.sum()), neg_share=float(neg.mean()), longest_neg_run=int(best),
    worst_day_rate=float(Fd.min()), paid_per_unit_notional_sum=float(-Fd[neg].sum()),
    paid_per_equity_A3=float(-Fd[neg].sum() / 2.2), paid_per_equity_A4=float(-Fd[neg].sum() * 0.497),
    by_period={name: dict(neg_days=int(neg[a-S0:b-S0+1].sum()), n=b-a+1, paid_per_unit_notional=float(-Fd[a-S0:b-S0+1][neg[a-S0:b-S0+1]].sum()), net_funding_per_unit_notional=float(Fd[a-S0:b-S0+1].sum())) for name, (a, b) in SEG.items()})
json.dump(out, open(H + "/E8_numbers.json", "w"), indent=1)
print(json.dumps(out, indent=1))
