# D2 DESCRIPTIVE: replays xs_006 book with the job's own helpers and logs each forced-exit event. TRAIN window only (<=2023-10-31).
import sys, json, datetime as dt
import numpy as np
sys.path.insert(0, "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/jobsrc/xs_006")
import L1XS_carry as X
PANEL = "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/input/d1_daily_panels_20261206.npz"
D, um, days = X.load_real(PANEL)
def dd(i): return str(dt.date(1970,1,1)+dt.timedelta(days=int(days[i])))
def run(D, cell, writeoff=True, log=None):
    S, P, H, F, TR = D["S"], D["P"], D["H"], D["F"], D["TR"]
    lab, dec, first = D["lab"], D["dec"], D["first"]
    T, N = P.shape; L, K, m = cell["L"], cell["K"], cell["m"]
    fee = X.FEE; g_entry = 2.0/3.0; thr = m - 0.055
    E = 1.0; u = np.zeros(N); pref = np.zeros(N); entered = np.zeros(N, bool); pend = 0.0
    eq = np.full(T, np.nan); r = np.zeros(T); eq[first-1] = 1.0; forced = 0
    for t in range(first-1, T-1):
        if dec[t]:
            new = np.zeros(N); lo = t-L+1
            wS, wP, wF = S[lo:t+1], P[lo:t+1], F[lo:t+1]
            ok = TR[lo:t+1].all(0) & np.isfinite(wS).all(0) & np.isfinite(wP).all(0) & np.isfinite(wF).all(0) & D["HAS"]
            fmean = np.where(ok, np.nan_to_num(wF).mean(0), -np.inf)
            elig = ok & (fmean > 0); gate_on = cell["gate"] == "always" or lab[t] != 1; cand = np.where(elig)[0]
            if gate_on and len(cand):
                order = cand[np.argsort(-fmean[cand], kind="stable")][:K]
                new[order] = (E/(K*(1.0+m)))/S[t, order]
            changed = np.abs(new-u) > 1e-12
            cost = fee*float(np.sum(np.abs(new-u)[changed]*(S[t][changed]+P[t][changed])))
            pref = np.where(changed, P[t], pref); entered = (u <= 1e-12) & (new > 1e-12); pend = cost; u = new
        d = t+1; held = u > 1e-12
        bad = held & ~(np.isfinite(S[d]) & np.isfinite(P[d]) & np.isfinite(F[d]) & np.isfinite(H[d]))
        if bad.any():
            forced += int(bad.sum())
            pend += fee*float(np.sum(u[bad]*(S[t][bad]+P[t][bad])))
            if writeoff: pend += float(np.sum(u[bad]*S[t][bad]))
            if log is not None:
                for j in np.where(bad)[0]:
                    fin = np.where(np.isfinite(S[:, j]))[0]
                    alive_after = bool(np.isfinite(S[d:, j]).any())
                    last_S = float(S[fin[-1], j]) if len(fin) else float("nan")
                    log.append(dict(cell=X.CID(cell), day=dd(d), name=um[j], t_close=dd(t), E_before=E,
                        spot_alive_after=alive_after, perp_nan=bool(not np.isfinite(P[d,j])), spot_nan=bool(not np.isfinite(S[d,j])),
                        writeoff_frac_of_E=float(u[j]*S[t,j]/E), spot_last_close_vs_t=float(last_S/S[t,j]-1)))
            u = np.where(bad, 0.0, u); held = u > 1e-12
        uh = u[held]
        pnl = float(np.sum(uh*(S[d,held]-S[t,held])) - np.sum(uh*(P[d,held]-P[t,held])))
        g = np.where(entered, g_entry, 1.0); pnl += float(np.sum(g[held]*uh*P[d,held]*F[d,held]))
        E_prev = eq[t]; E = E + pnl - pend; pend = 0.0; entered = np.zeros(N, bool)
        eq[d] = E; r[d] = E/E_prev-1.0
    return r, forced
def ann(r, first):
    rs = r[first:]; return float(np.prod(1+rs)**(365.25/len(rs))-1)
log = []; out = {}
for c in X.CELLS:
    rw, fw = run(D, c, True, log); rn, fn = run(D, c, False, None)
    out[X.CID(c)] = dict(ann_writeoff=ann(rw, D["first"]), ann_no_writeoff=ann(rn, D["first"]), forced=fw)
    print(X.CID(c), "ann_w %.4f ann_now %.4f forced %d" % (out[X.CID(c)]["ann_writeoff"], out[X.CID(c)]["ann_no_writeoff"], fw), flush=True)
for e in log:
    if e["cell"] == "L30_K3_m0.5_always": print(e)
for cid in out:
    es = [e for e in log if e["cell"] == cid]
    print(cid, "events", len(es), "perp_nan", sum(e["perp_nan"] for e in es), "spot_alive_after", sum(e["spot_alive_after"] for e in es), "writeoff_frac_sum", round(sum(e["writeoff_frac_of_E"] for e in es), 4))
json.dump(dict(out=out, events=log), open("/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/D2_xs_events.json", "w"), indent=1, default=str)
