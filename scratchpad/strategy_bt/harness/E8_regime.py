# E8 DESCRIPTIVE: carry excess over T3M by BTC regime (prior 90d return: bull > +20%, bear < -20%, else sideways; E3 convention).
# Ex-post labels, TRAIN window only. Block bootstrap (20-day blocks, 2000 draws) for a 90% interval on annualized excess.
import sys, importlib.util, json
import numpy as np, pandas as pd
sys.path.insert(0, "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/jobsrc/xs_006")
JOB = "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/jobsrc"
H = "/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness"
def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m
A3 = load(H + "/D2_A3_engine_instr.py", "D2_A3"); A4 = load(H + "/D2_A4_job_instr.py", "D2_A4")
A = A3.load_real(JOB + "/a3_007/data"); A4d = A4.load_real(JOB + "/a4_009/data")
S0, END, N = A3.S0, A3.END, A3.N_DAYS; DEC = A3.cal_decisions()
def eq_to_r(e):
    r = np.zeros(N); r[S0:END+1] = e[S0:END+1] / e[S0-1:END] - 1.0; return r
r3 = A3.sim(A, ("BTC",), 1e-4, False, DEC)["r"]
r4 = eq_to_r(A4.sleeve(A4d["BTC"], 1e-4, False, DEC, 1.0)["eq"])
f = pd.read_parquet("/mnt/hdd2tb/trading_data/external/equities/macro/fred_series.parquet")
d3 = f[f.series == "DGS3MO"].copy(); d3["date"] = pd.to_datetime(d3.date); s3 = d3.set_index("date").value.sort_index()
cal = pd.date_range("2020-01-01", periods=N, freq="D")
v = s3.reindex(cal.union(s3.index)).sort_index().ffill().reindex(cal).values
rc = v / 100.0 / 365.0
Sc = A["BTC"]["Sc"]
days = np.arange(S0, END + 1)
prior = np.array([Sc[d-1] / Sc[d-91] - 1.0 for d in days])
lab = np.where(prior > 0.20, "bull", np.where(prior < -0.20, "bear", "sideways"))
rng = np.random.default_rng(20261223)
def boot(x, B=2000, blk=20):
    n = len(x); k = int(np.ceil(n / blk)); out = np.empty(B)
    for b in range(B):
        starts = rng.integers(0, n - blk + 1, k)
        idx = (starts[:, None] + np.arange(blk)[None, :]).ravel()[:n]
        out[b] = x[idx].mean()
    return out
res = {}
for name, r in (("A3C1", r3), ("A4C1", r4)):
    res[name] = {}
    for L in ("bull", "sideways", "bear", "all"):
        m = np.ones(len(days), bool) if L == "all" else (lab == L)
        ex = (r[days] - rc[days])[m]
        bs = boot(ex) * 365.0
        res[name][L] = dict(days=int(m.sum()), carry_sum=float(r[days][m].sum()), cash_sum=float(rc[days][m].sum()),
            ex_ann_mean=float(ex.mean() * 365.0), ci90=[float(np.percentile(bs, 5)), float(np.percentile(bs, 95))])
json.dump(res, open(H + "/E8_regime.json", "w"), indent=1)
print(json.dumps(res, indent=1))
