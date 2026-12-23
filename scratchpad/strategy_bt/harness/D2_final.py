# D2 DESCRIPTIVE final: (a) remaining single-lever sensitivities on the instrumented copies, (b) XS write-off bound table
# at 0/25/50/75/100% spot-leg loss, (c) XS forced-exit event classification. TRAIN window only (<=2023-10-31). No pass claims.
import json, importlib.util, sys
import numpy as np
sys.path.insert(0, "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/jobsrc/xs_006")
JOB = "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/jobsrc"
H = "/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness"
def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m
A3 = load(H + "/D2_A3_engine_instr.py", "D2_A3"); A4 = load(H + "/D2_A4_job_instr.py", "D2_A4")
A = A3.load_real(JOB + "/a3_007/data"); A4data = A4.load_real(JOB + "/a4_009/data")
S0, END = A3.S0, A3.END; DEC = A3.cal_decisions(); T = A3.threshold(4)
SEMI = list(range(S0, END + 1, 180))
def bisect_dec(f, lo, hi, target, n=50):
    if not (f(lo) >= target >= f(hi)): return None
    for _ in range(n):
        mid = 0.5 * (lo + hi)
        if f(mid) >= target: lo = mid
        else: hi = mid
    return 0.5 * (lo + hi)
def a3_ann(coll=1.2, decs=DEC):
    A3.COLL, A3.LIQ_T = coll, coll - 0.055
    try:
        res = A3.sim(A, ("BTC",), 1e-4, False, decs); return A3.metrics(res)["ann"], res["breaches"]
    finally:
        A3.COLL, A3.LIQ_T = 1.2, 1.2 - 0.055
def a4_hg(fee=6e-4, mmin=0.60, mmax=1.60):
    A4.FEE, A4.FEE_S, A4.M_MIN, A4.M_MAX = fee, 2 * fee, mmin, mmax
    try:
        eqs = A4.sleeve(A4data["BTC"], 1e-4, False, DEC, 1.0)
        rb = np.zeros(A3.N_DAYS); e = eqs["eq"]; rb[S0:END + 1] = e[S0:END + 1] / e[S0 - 1:END] - 1.0
        return A3.ann(rb[A4.HG_START:END + 1]), A3.ann(rb[S0:END + 1]), eqs["breaches"]
    finally:
        A4.FEE, A4.FEE_S, A4.M_MIN, A4.M_MAX = 6e-4, 12e-4, 0.60, 1.60
out = {"T_A3": T, "T_A4_ann": 0.08341014665378123, "HG_floor": 0.03}
c = bisect_dec(lambda x: a3_ann(coll=x)[0], 1.0, 1.2, T)
out["A3_C1_coll_for_G1"] = c
out["A3_C1_coll_for_G1_breaches"] = a3_ann(coll=c)[1] if c else None
out["A3_C1_semiannual_roll"] = {"ann": a3_ann(decs=SEMI)[0], "breaches": a3_ann(decs=SEMI)[1]}
out["A4_C1_HG_fee0"] = a4_hg(fee=0.0)[:2]
out["A4_C1_HG_no_topup"] = a4_hg(mmin=0.0, mmax=99.0)
out["A4_C1_HG_base"] = a4_hg()
import L1XS_carry as X
D, um, days = X.load_real(JOB + "/../input/d1_daily_panels_20261206.npz") if False else X.load_real("/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/input/d1_daily_panels_20261206.npz")
def run(D, cell, wf, log=None):
    S, P, Hh, F, TR = D["S"], D["P"], D["H"], D["F"], D["TR"]
    lab, dec, first = D["lab"], D["dec"], D["first"]
    Tn, N = P.shape; L, K, m = cell["L"], cell["K"], cell["m"]
    fee = X.FEE; g_entry = 2.0 / 3.0; thr = m - 0.055
    E = 1.0; u = np.zeros(N); pref = np.zeros(N); entered = np.zeros(N, bool); pend = 0.0
    eq = np.full(Tn, np.nan); r = np.zeros(Tn); eq[first - 1] = 1.0
    for t in range(first - 1, Tn - 1):
        if dec[t]:
            new = np.zeros(N); lo = t - L + 1
            wS, wP, wF = S[lo:t + 1], P[lo:t + 1], F[lo:t + 1]
            ok = TR[lo:t + 1].all(0) & np.isfinite(wS).all(0) & np.isfinite(wP).all(0) & np.isfinite(wF).all(0) & D["HAS"]
            fmean = np.where(ok, np.nan_to_num(wF).mean(0), -np.inf)
            elig = ok & (fmean > 0); gate_on = cell["gate"] == "always" or lab[t] != 1; cand = np.where(elig)[0]
            if gate_on and len(cand):
                order = cand[np.argsort(-fmean[cand], kind="stable")][:K]
                new[order] = (E / (K * (1.0 + m))) / S[t, order]
            changed = np.abs(new - u) > 1e-12
            cost = fee * float(np.sum(np.abs(new - u)[changed] * (S[t][changed] + P[t][changed])))
            pref = np.where(changed, P[t], pref); entered = (u <= 1e-12) & (new > 1e-12); pend = cost; u = new
        d = t + 1; held = u > 1e-12
        bad = held & ~(np.isfinite(S[d]) & np.isfinite(P[d]) & np.isfinite(F[d]) & np.isfinite(Hh[d]))
        if bad.any():
            pend += fee * float(np.sum(u[bad] * (S[t][bad] + P[t][bad])))
            pend += wf * float(np.sum(u[bad] * S[t][bad]))
            if log is not None:
                for j in np.where(bad)[0]:
                    resumed = bool(np.isfinite(P[d + 1:, j]).any()) if d + 1 < Tn else False
                    log.append(dict(cell=X.CID(cell), day=int(d), name=um[j], perp_nan=bool(not np.isfinite(P[d, j])), spot_nan=bool(not np.isfinite(S[d, j])), resumed_later=resumed))
            u = np.where(bad, 0.0, u); held = u > 1e-12
        uh = u[held]
        pnl = float(np.sum(uh * (S[d, held] - S[t, held])) - np.sum(uh * (P[d, held] - P[t, held])))
        g = np.where(entered, g_entry, 1.0); pnl += float(np.sum(g[held] * uh * P[d, held] * F[d, held]))
        E_prev = eq[t]; E = E + pnl - pend; pend = 0.0; entered = np.zeros(N, bool)
        eq[d] = E; r[d] = E / E_prev - 1.0
    rs = r[first:]
    return float(np.prod(1 + rs) ** (365.25 / len(rs)) - 1)
WF = [0.0, 0.25, 0.5, 0.75, 1.0]
table = {}
for cc in X.CELLS:
    table[X.CID(cc)] = {str(w): round(run(D, cc, w), 5) for w in WF}
out["xs_bound_table"] = table
log = []
for cc in X.CELLS:
    run(D, cc, 1.0, log)
out["xs_events_total"] = len(log)
out["xs_events_by_cell"] = {X.CID(cc): sum(1 for e in log if e["cell"] == X.CID(cc)) for cc in X.CELLS}
out["xs_events_perp_nan"] = sum(e["perp_nan"] for e in log)
out["xs_events_spot_nan"] = sum(e["spot_nan"] for e in log)
out["xs_events_resumed_later_gap_type"] = sum(e["resumed_later"] for e in log)
out["xs_events_permanent"] = sum(not e["resumed_later"] for e in log)
out["xs_unique_leg_events"] = len({(e["name"], e["day"]) for e in log})
json.dump(out, open(H + "/D2_final.json", "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k != "xs_bound_table"}, default=str))
for k in ("L30_K3_m0.5_always", "L30_K10_m0.5_always", "L90_K3_m0.5_always", "L90_K10_m0.5_always"): print(k, table[k])
