"""V67 runner: F4 four-signal BTC/cash gate on Kraken XBTUSD daily 2013-10..2018-12, plus weekly-refresh variant. Prereg: docs/research/V67_PREREG_gate_oldbtc.md"""
import sys, os, json, zipfile
import numpy as np
sys.dont_write_bytecode = True
TD = os.environ["TRADING_DATA_DIR"]
OUT = TD + "/cache/v67_gate_oldbtc_20261228"; os.makedirs(OUT, exist_ok=True)
END = np.datetime64("2018-12-31", "D"); W = 199; COSTS = (0.0010, 0.0040)
res = {}

def signals(p):
    T = len(p); sig = np.zeros((4, T), bool); cs = np.r_[0.0, np.cumsum(p)]
    for k, n in enumerate((50, 100, 200)):
        sig[k, n - 1:] = p[n - 1:] > (cs[n:] - cs[:-n]) / n
    sig[3, 30:] = p[30:] > p[:-30]
    return sig.mean(0)

# Binance panel (F4 input) and Kraken daily (substitute)
zp = np.load(TD + "/cache/m5_holdout_20261223/m1_panel.npz")
A = [str(a) for a in zp["assets"]]; bp = zp["c"][:, A.index("BTC#0")]
bd = (np.arange(len(bp)) + int(zp["day0"])).astype("datetime64[D]")
ok = np.isfinite(bp) & (bd <= END); bd, bp = bd[ok], bp[ok]
zk = zipfile.ZipFile(TD + "/external/crypto/kraken/ohlcvt_full_2026-09-30/Kraken_OHLCVT_Full.zip")
rows = [l.decode().split(",") for l in zk.open("XBTUSD_1440.csv")]
kd = np.array([int(r[0]) // 86400 for r in rows]).astype("datetime64[D]")
kc = np.array([float(r[4]) for r in rows]); keep = kd <= END; kd, kc = kd[keep], kc[keep]
ki = kd.astype(int); assert np.all(np.diff(ki) > 0) and np.all(kc > 0) and np.max(np.diff(ki)) <= 3, "Kraken QC failed"
full = np.arange(ki[0], ki[-1] + 1); pos = np.searchsorted(ki, full, side="right") - 1   # Amendment A: missing day = previous close
kc = kc[pos]; kd = full.astype("datetime64[D]"); kfilled = int(len(full) - len(ki))

res["kraken_filled_days"] = kfilled
# 1. parity (V67b): gate-position agreement on the whole overlap 2017-08-17..2018-12-31, common history from 2017-08-17, no day dropped
ov = np.intersect1d(kd[kd >= np.datetime64("2017-08-17")], bd[bd >= np.datetime64("2017-08-17")])
kk = kd >= np.datetime64("2017-08-17"); bb = bd >= np.datetime64("2017-08-17")
wK = signals(kc[kk]); wK[:W] = 0.0; wB = signals(bp[bb]); wB[:W] = 0.0
wK = wK[np.isin(kd[kk], ov)]; wB = wB[np.isin(bd[bb], ov)]; assert len(wK) == len(wB) == len(ov)
agree = np.isclose(wK, wB, atol=1e-12); post = ov >= np.datetime64("2018-03-05")
kcv = kc[np.isin(kd, ov)]; bcv = bp[np.isin(bd, ov)]; med = float(np.median(np.abs(kcv / bcv - 1)))
res["parity"] = {"n_days": int(len(ov)), "gate_agree_all": round(float(agree.mean()), 4), "n_disagree": int((~agree).sum()),
                 "n_warmup_days_before_2018-03-05": int((~post).sum()), "gate_agree_post_warmup_reported_not_gated": round(float(agree[post].mean()), 4),
                 "median_abs_rel_close_diff": round(med, 4),
                 "pass": bool(agree.mean() >= 0.95 and med <= 0.01)}
print("parity (V67b)", res["parity"])

# 2. reproduction of XS6 on Binance column, 20 bp, 2018-03-05..2018-12-31
wb = signals(bp); hb = np.r_[0, 0, wb[:-2]]; rb = np.r_[0, bp[1:] / bp[:-1] - 1]
xb = np.log1p(hb * rb) + np.log1p(-0.002 * np.abs(np.diff(np.r_[0, hb])))
m = (bd >= np.datetime64("2018-03-05")) & (bd <= END)
rep = {"rule": round(float(np.exp(xb[m].sum())), 2), "btc": round(float(np.exp(np.log1p(rb[m]).sum())), 2)}
res["reproduction_xs6_2018"] = {**rep, "expected": {"rule": 0.58, "btc": 0.32}, "pass": rep == {"rule": 0.58, "btc": 0.32}}
print("reproduction", res["reproduction_xs6_2018"])
if not res["parity"]["pass"] or not res["reproduction_xs6_2018"]["pass"]:
    json.dump(res, open(OUT + "/checks_v67b.json", "w"), indent=1); print("STOP: parity or reproduction failed"); sys.exit(1)

# 3. old-BTC evaluation (window: signal day W = first all-valid day, cash before)
p = kc; T = len(p); days = kd; r = np.r_[0, p[1:] / p[:-1] - 1]; lb = np.log1p(r)
w = signals(p); w[:W] = 0.0
dow = (days.astype(int) + 3) % 7                          # 0=Mon .. 6=Sun
wk = np.zeros(T); last = 0.0
for t in range(T):
    if dow[t] == 6 and t >= W: last = w[t]
    wk[t] = last
variants = {"V67-C": np.r_[0, 0, w[:-2]], "V67-W": np.r_[0, 0, wk[:-2]]}
years = (days[-1] - days[W]).astype(int) / 365.25
def eq_of(x): return np.exp(np.r_[0, np.cumsum(x[W + 1:])])
def mdd(e): return float((e / np.maximum.accumulate(e) - 1).min())
eb = eq_of(lb); b_cagr = float(eb[-1] ** (1 / years) - 1); b_mdd = mdd(eb)
res["window"] = {"start": str(days[W]), "end": str(days[-1]), "years": round(years, 3), "btc_final": round(float(eb[-1]), 3), "btc_cagr": round(b_cagr, 4), "btc_mdd": round(b_mdd, 4)}
res["variants"] = {}
for name, held in variants.items():
    dh = np.abs(np.diff(np.r_[0, held])); out = {"per_cost": {}}
    for c in COSTS:
        x = np.log1p(held * r) + np.log1p(-c * dh); e = eq_of(x)
        cg = float(e[-1] ** (1 / years) - 1); md = mdd(e)
        applicable = b_mdd < -0.40
        a_ok = bool(applicable and md >= b_mdd + 0.15); b_ok = bool(cg >= b_cagr)
        out["per_cost"][str(c)] = {"final": round(float(e[-1]), 3), "cagr": round(cg, 4), "mdd": round(md, 4),
            "turnover_per_yr": round(float(dh[W + 1:].sum() / years), 3), "changes_per_yr": round(float((dh[W + 1:] > 1e-12).sum() / years), 2),
            "dd_claim_applicable": bool(applicable), "dd_reduction_pts": round(100 * (md - b_mdd), 1), "dd_ok": a_ok, "cagr_ok": b_ok, "pass_at_cost": a_ok and b_ok}
    out["pass"] = all(v["pass_at_cost"] for v in out["per_cost"].values())
    res["variants"][name] = out
# regime table (labels fixed: calendar-year BTC return, bull >= +50%, bear <= -30%, else sideways)
yr = days.astype("datetime64[Y]").astype(int) + 1970; lab = {}
for y in range(2014, 2019):
    base = np.where(days <= np.datetime64(f"{y-1}-12-31"))[0][-1]; end = np.where(days <= np.datetime64(f"{y}-12-31"))[0][-1]
    yret = p[end] / p[base] - 1; lab[y] = "bull" if yret >= 0.5 else ("bear" if yret <= -0.30 else "sideways")
    res.setdefault("year_labels", {})[y] = {"btc_year_ret": round(float(yret), 3), "label": lab[y]}
ylab = np.array([lab.get(int(v), "") for v in yr]); inwin = np.arange(T) >= W
res["regimes"] = {}
for L in ("bull", "bear", "sideways"):
    mk = inwin & (ylab == L); idx = np.where(mk)[0]; ny = len([y for y in lab if lab[y] == L])
    if len(idx) == 0: res["regimes"][L] = {"years": 0}; continue
    row = {"years": ny, "btc_ret": round(float(np.exp(lb[idx].sum()) - 1), 3), "btc_mdd": round(mdd(np.exp(np.cumsum(lb[idx]))), 3)}
    for name, held in variants.items():
        dh = np.abs(np.diff(np.r_[0, held])); x = np.log1p(held * r) + np.log1p(-COSTS[0] * dh)
        row[name] = {"ret_10bp": round(float(np.exp(x[idx].sum()) - 1), 3), "mdd_10bp": round(mdd(np.exp(np.cumsum(x[idx]))), 3),
                     "turnover_per_yr_10bp": round(float(dh[idx].sum() / ny), 3)}
    res["regimes"][L] = row
json.dump(res, open(OUT + "/v67_results.json", "w"), indent=1)
print(json.dumps({k: res[k] for k in ("window", "variants", "year_labels", "regimes")}, indent=1))
