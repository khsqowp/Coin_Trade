# D2 DESCRIPTIVE: instrumented copies of A3/A4 engines (originals untouched), component waterfall,
# identity and headline checks, and single-lever sensitivities. Not results; no new cells claimed.
import json, importlib.util
import numpy as np
from collections import defaultdict
JOB = "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/jobsrc"
H = "/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness"
def build(src, dst, reps):
    s = open(src).read()
    for old, new in reps:
        assert s.count(old) == 1, (old[:70], s.count(old))
        s = s.replace(old, new)
    open(dst, "w").write(s)
A3_REPS = [
 ("FEE, FEE_S = 6e-4, 12e-4", "FEE, FEE_S = 6e-4, 12e-4\nACC = {'spot':0.0,'perp':0.0,'fee_spot':0.0,'fee_perp':0.0,'exp':{}}"),
 ('pnl += u[i] * (d["So"][k] - d["Sc"][k - 1]) - u[i] * (d["Po"][k] - d["Pc"][k - 1])',
  'pnl += u[i] * (d["So"][k] - d["Sc"][k - 1]) - u[i] * (d["Po"][k] - d["Pc"][k - 1]); ACC["spot"] += u[i] * (d["So"][k] - d["Sc"][k - 1]); ACC["perp"] -= u[i] * (d["Po"][k] - d["Pc"][k - 1])'),
 ('pnl += u[i] * (d["Sc"][k] - d["So"][k]) - u[i] * (d["Pc"][k] - d["Po"][k])',
  'pnl += u[i] * (d["Sc"][k] - d["So"][k]) - u[i] * (d["Pc"][k] - d["Po"][k]); ACC["spot"] += u[i] * (d["Sc"][k] - d["So"][k]); ACC["perp"] -= u[i] * (d["Pc"][k] - d["Po"][k])'),
 ('pnl += u[i] * (d["Sc"][k] - d["Sc"][k - 1]) - u[i] * (d["Pc"][k] - d["Pc"][k - 1])',
  'pnl += u[i] * (d["Sc"][k] - d["Sc"][k - 1]) - u[i] * (d["Pc"][k] - d["Pc"][k - 1]); ACC["spot"] += u[i] * (d["Sc"][k] - d["Sc"][k - 1]); ACC["perp"] -= u[i] * (d["Pc"][k] - d["Pc"][k - 1])'),
 ('cost += fee * abs(new_u[i] - u[i]) * (A[a]["So"][k] + A[a]["Po"][k])',
  'cost += fee * abs(new_u[i] - u[i]) * (A[a]["So"][k] + A[a]["Po"][k]); ACC["fee_spot"] += fee * abs(new_u[i] - u[i]) * A[a]["So"][k]; ACC["fee_perp"] += fee * abs(new_u[i] - u[i]) * A[a]["Po"][k]'),
 ("eqs[k] = E\n", "ACC['exp'][k] = sum(u[i] * A[a]['Sc'][k] for i, a in enumerate(assets))\n        eqs[k] = E\n"),
]
A4_REPS = [
 ("M_MIN, M_MAX, M_TGT = 0.60, 1.60, 1.00", "M_MIN, M_MAX, M_TGT = 0.60, 1.60, 1.00\nACC = {'spot':0.0,'perp':0.0,'top_spot':0.0,'top_perp':0.0,'roll_spot':0.0,'roll_perp':0.0,'exp':{}}"),
 ("cost_tot += cost\n        if u - delta <= 1e-15:", "cost_tot += cost\n        ACC['top_spot'] += fee * abs(delta) * S; ACC['top_perp'] += fee * abs(delta) * P\n        if u - delta <= 1e-15:"),
 ("cost_tot += cost_x", "cost_tot += cost_x; ACC['roll_spot'] += fee * u * So[k]; ACC['roll_perp'] += fee * u * Po[k]"),
 ("cost_tot += fee * u * (So[k] + Po[k])", "cost_tot += fee * u * (So[k] + Po[k]); ACC['roll_spot'] += fee * u * So[k]; ACC['roll_perp'] += fee * u * Po[k]"),
 ("eq[k] = (u * Sc[k] + C + u * (Pref - Pc[k])) if on else cash", "ACC['exp'][k] = (u * Sc[k]) if on else 0.0\n        eq[k] = (u * Sc[k] + C + u * (Pref - Pc[k])) if on else cash"),
]
build(JOB + "/a3_007/A3_engine.py", H + "/D2_A3_engine_instr.py", A3_REPS)
build(JOB + "/a4_009/A4_job.py", H + "/D2_A4_job_instr.py", A4_REPS)
def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); import sys; sys.modules[name] = m; spec.loader.exec_module(m); return m
A3 = load(H + "/D2_A3_engine_instr.py", "D2_A3"); A3o = load(JOB + "/a3_007/A3_engine.py", "A3orig")
A4 = load(H + "/D2_A4_job_instr.py", "D2_A4"); A4o = load(JOB + "/a4_009/A4_job.py", "A4orig")
A = A3.load_real(JOB + "/a3_007/data"); A4data = A4.load_real(JOB + "/a4_009/data")
S0, END = A3.S0, A3.END; NYR = (END - S0 + 1) / 365.25
DEC = A3.cal_decisions()
out = {"checks": {}, "a3": {}, "a4": {}, "sens": {}}
T_A3 = A3.threshold(4)
def a3_run(mod, Ad, assets, theta, decs):
    mod.ACC.update(spot=0.0, perp=0.0, fee_spot=0.0, fee_perp=0.0); mod.ACC["exp"] = {}
    res = mod.sim(Ad, assets, theta, False, decs)
    return res, dict(mod.ACC), mod.ACC["exp"]
for cid, assets, th in [("C1", ("BTC",), 1e-4), ("C3", ("BTC", "ETH"), 1e-4)]:
    res, acc, exp = a3_run(A3, A, assets, th, DEC)
    orig = A3o.sim(A, assets, th, False, DEC)
    eq_diff = float(np.nanmax(np.abs(res["eq"] - orig["eq"])))
    ann_i = A3.metrics(res)["ann"]; ann_o = A3o.metrics(orig)["ann"]
    E_end = res["eq"][END]
    ident = abs((E_end - 1.0) - (acc["spot"] + acc["perp"] + res["funding"] - res["cost"]))
    fee_ident = abs(acc["fee_spot"] + acc["fee_perp"] - res["cost"])
    idle = np.array([1.0 - exp[k] / res["eq"][k] for k in range(S0, END + 1)])
    out["checks"]["A3_%s_ann_instr" % cid] = ann_i
    out["checks"]["A3_%s_ann_orig" % cid] = ann_o
    out["checks"]["A3_%s_eq_maxdiff_vs_orig" % cid] = eq_diff
    out["checks"]["A3_%s_identity_err" % cid] = ident
    out["checks"]["A3_%s_fee_identity_err" % cid] = fee_ident
    out["a3"][cid] = dict(ann=ann_i, cum_spot_pnl=acc["spot"], cum_perp_pnl=acc["perp"], cum_basis=acc["spot"] + acc["perp"],
        cum_funding=res["funding"], cum_fee_spot=acc["fee_spot"], cum_fee_perp=acc["fee_perp"], cum_roll_cost=res["cost"],
        cum_topup_drag=0.0, per_yr_funding=res["funding"] / NYR, per_yr_cost=res["cost"] / NYR, per_yr_basis=(acc["spot"] + acc["perp"]) / NYR,
        mean_idle_collateral_share=float(idle.mean()), mean_spot_notional_share=float(1 - idle.mean()), switches=res["switches"], breaches=res["breaches"])
def a4_run(mod, Ad, assets, theta, decs):
    eqs = []; tot = defaultdict(float); exp_sum = np.zeros(A3.N_DAYS); top = 0; rel = 0; rebal = 0.0; fund = 0.0; cost = 0.0; br = 0
    for a in assets:
        mod.ACC.update(spot=0.0, perp=0.0, top_spot=0.0, top_perp=0.0, roll_spot=0.0, roll_perp=0.0); mod.ACC["exp"] = {}
        s = mod.sleeve(Ad[a], theta, False, decs, 1.0 / len(assets))
        eqs.append(s["eq"]); fund += s["funding"]; cost += s["cost"]; top += s["topups"]; rel += s["releases"]; rebal += s["rebal_notional"]; br += s["breaches"]
        for k, v in mod.ACC["exp"].items(): exp_sum[k] += v
        for kk in ("top_spot", "top_perp", "roll_spot", "roll_perp"): tot[kk] += mod.ACC[kk]
    eqb = sum(eqs); rb = np.zeros(A3.N_DAYS); rb[S0:END + 1] = eqb[S0:END + 1] / eqb[S0 - 1:END] - 1.0
    return dict(ann=A3.ann(rb[S0:END + 1]), hg=A3.ann(rb[A4.HG_START:END + 1]), eqEnd=eqb[END], fund=fund, cost=cost, topups=top, releases=rel,
                rebal=rebal, breaches=br, tot=dict(tot), exp_share=float(np.mean(exp_sum[S0:END + 1] / eqb[S0:END + 1])))
for cid, assets, th in [("C1", ("BTC",), 1e-4), ("C3", ("BTC", "ETH"), 1e-4)]:
    r = a4_run(A4, A4data, assets, th, DEC)
    cost_split = r["tot"]["roll_spot"] + r["tot"]["roll_perp"] + r["tot"]["top_spot"] + r["tot"]["top_perp"]
    basis = (r["eqEnd"] - 1.0) - r["fund"] + r["cost"]
    out["checks"]["A4_%s_ann_instr" % cid] = r["ann"]
    out["checks"]["A4_%s_hg_instr" % cid] = r["hg"]
    out["checks"]["A4_%s_cost_split_err" % cid] = abs(cost_split - r["cost"])
    out["a4"][cid] = dict(ann=r["ann"], hg=r["hg"], cum_funding=r["fund"], cum_cost=r["cost"], cum_basis_derived=basis,
        cum_fee_spot_roll=r["tot"]["roll_spot"], cum_fee_perp_roll=r["tot"]["roll_perp"], cum_topup_fee_spot=r["tot"]["top_spot"], cum_topup_fee_perp=r["tot"]["top_perp"],
        topups=r["topups"], releases=r["releases"], rebal_notional=r["rebal"], mean_spot_notional_share=r["exp_share"], breaches=r["breaches"])
o = A4o._cell(A4data, ("BTC",), 1e-4, DEC)
out["checks"]["A4_C1_orig_ann"] = float(o["ann"]); out["checks"]["A4_C1_orig_hg"] = float(o["hg_ann"])
def bisect_dec(f, lo, hi, target, n=50):
    if not (f(lo) >= target >= f(hi)): return None
    for _ in range(n):
        mid = 0.5 * (lo + hi)
        if f(mid) >= target: lo = mid
        else: hi = mid
    return 0.5 * (lo + hi)
MON = [A3.day_idx(y, m, 1) for y in range(2020, 2024) for m in range(1, 13) if S0 <= A3.day_idx(y, m, 1) <= END]
SEMI = list(range(S0, END + 1, 180))
def a3_ann(theta=1e-4, fee=6e-4, coll=1.2, decs=DEC, assets=("BTC",)):
    A3.FEE, A3.FEE_S, A3.COLL, A3.LIQ_T = fee, 2 * fee, coll, coll - 0.055
    try:
        res = A3.sim(A, assets, theta, False, decs); return A3.metrics(res)["ann"], res["breaches"]
    finally:
        A3.FEE, A3.FEE_S, A3.COLL, A3.LIQ_T = 6e-4, 12e-4, 1.2, 1.2 - 0.055
base_ann = a3_ann()[0]
s3 = {"T": T_A3, "base_ann": base_ann, "shortfall_pt": (T_A3 - base_ann) * 100}
fb = bisect_dec(lambda f: a3_ann(fee=f)[0], 0.0, 6e-4, T_A3)
s3["fee_bp_for_T"] = None if fb is None else fb * 1e4
s3["ann_fee0"] = a3_ann(fee=0.0)[0]
s3["theta_scan"] = {str(t): round(a3_ann(theta=t)[0], 5) for t in [0.0, 0.5e-4, 1e-4, 2e-4, 3e-4]}
s3["coll_scan"] = {str(c): {"ann": round(a3_ann(coll=c)[0], 5), "breaches": a3_ann(coll=c)[1]} for c in [1.2, 1.15, 1.1, 1.05, 1.0]}
cb = bisect_dec(lambda c: -a3_ann(coll=c)[0], 1.0, 1.2, -T_A3)
s3["coll_for_T"] = cb
s3["roll"] = {"quarterly": round(base_ann, 5), "monthly": round(a3_ann(decs=MON)[0], 5), "semiannual": round(a3_ann(decs=SEMI)[0], 5)}
out["sens"]["A3_C1"] = s3
def a4_hg(theta=1e-4, fee=6e-4, mmin=0.60, mmax=1.60, decs=DEC, assets=("BTC",)):
    A4.FEE, A4.FEE_S, A4.M_MIN, A4.M_MAX = fee, 2 * fee, mmin, mmax
    try:
        r = a4_run(A4, A4data, assets, theta, decs); return r["hg"], r["ann"]
    finally:
        A4.FEE, A4.FEE_S, A4.M_MIN, A4.M_MAX = 6e-4, 12e-4, 0.60, 1.60
hg_base, ann_base = a4_hg()
s4 = {"HG_base": hg_base, "ann_base": ann_base, "HG_floor": 0.03, "ann_T": 0.08341014665378123}
fb4 = bisect_dec(lambda f: a4_hg(fee=f)[0], 0.0, 6e-4, 0.03)
s4["fee_bp_for_HG"] = None if fb4 is None else fb4 * 1e4
s4["theta_scan"] = {str(t): [round(a4_hg(theta=t)[0], 5), round(a4_hg(theta=t)[1], 5)] for t in [0.0, 0.5e-4, 1e-4, 2e-4]}
s4["band_scan_hg_ann"] = {"%.2f_%.2f" % (lo, hi): [round(a4_hg(mmin=lo, mmax=hi)[0], 5), round(a4_hg(mmin=lo, mmax=hi)[1], 5)] for lo in (0.6, 0.5, 0.4, 0.3) for hi in (1.6, 2.0, 2.5)}
s4["roll_monthly_hg_ann"] = [round(a4_hg(decs=MON)[0], 5), round(a4_hg(decs=MON)[1], 5)]
s4["roll_semiannual_hg_ann"] = [round(a4_hg(decs=SEMI)[0], 5), round(a4_hg(decs=SEMI)[1], 5)]
out["sens"]["A4_C1"] = s4
json.dump(out, open(H + "/D2_waterfall.json", "w"), indent=1, default=str)
print(json.dumps(out, indent=1, default=str))
