#!/usr/bin/env python3
"""L1 XS: market-neutral cross-sectional funding carry (PREREG_COIN_L1_XS_20261222.md, v2 sha b76a867c...).
Order: self-tests on synthetic data (must pass) -> real d1 panel run. Usage: python L1XS_carry.py --panel NPZ --out DIR
"""
import argparse, datetime as dt, json, os, sys
import numpy as np
from multiprocessing import Pool

DAY_MS = 86400000
EPOCH = dt.date(1970, 1, 1)
FEE = 6e-4  # 6 bp per unit traded per leg (base)
STRESS_FEE = 12e-4
CELLS = [dict(L=L, K=K, m=m, gate=g) for L in (30, 90) for K in (3, 10) for m in (0.5, 1.0) for g in ("always", "notbear")]
CID = lambda c: "L%d_K%d_m%s_%s" % (c["L"], c["K"], c["m"], c["gate"])
ORACLE_CELL = dict(L=90, K=10, m=1.0, gate="always")


def dnum(y, mo, d):
    return (dt.date(y, mo, d) - EPOCH).days


def regime_labels(close):
    """0 bull, 1 bear, 2 sideways, -1 n/a. Uses SMA200 and 20-day slope, data <= t only."""
    close = np.asarray(close, float)
    n = len(close)
    lab = np.full(n, -1)
    if n < 220:
        return lab
    cs = np.concatenate([[0.0], np.cumsum(close)])
    sma = np.full(n, np.nan)
    sma[199:] = (cs[200:] - cs[:n - 199]) / 200.0
    slope = np.full(n, np.nan)
    slope[219:] = sma[219:] - sma[199:n - 20]
    bull = (close > sma) & (slope > 0)
    bear = (close < sma) & (slope < 0)
    ok = np.isfinite(slope)
    lab[ok] = np.where(bull, 0, np.where(bear, 1, 2))[ok]
    return lab


def run_cell(D, cell, stress=False, writeoff=True):
    """One cell book. D: S,P,H,F,TR (T,N); HAS (N,); lab (T,); dec (T,) bool (decide at close t); first (int)."""
    S, P, H, F, TR = D["S"], D["P"], D["H"], D["F"], D["TR"]
    lab, dec, first = D["lab"], D["dec"], D["first"]
    T, N = P.shape
    L, K, m = cell["L"], cell["K"], cell["m"]
    fee = STRESS_FEE if stress else FEE
    g_entry = 0.0 if stress else 2.0 / 3.0
    thr = m - 0.055
    E = 1.0
    u = np.zeros(N)
    pref = np.zeros(N)
    entered = np.zeros(N, bool)
    pend = 0.0
    eq = np.full(T, np.nan)
    r = np.zeros(T)
    eq[first - 1] = 1.0
    breaches = 0
    trade_dec = 0
    forced = 0
    for t in range(first - 1, T - 1):
        if dec[t]:
            held = u > 1e-12
            if held.any() and not (np.isfinite(S[t, held]).all() and np.isfinite(P[t, held]).all()):
                raise RuntimeError("missing held price at decision %d" % t)
            new = np.zeros(N)
            lo = t - L + 1
            if lo < 0:
                raise RuntimeError("lookback before data start")
            wS, wP, wF = S[lo:t + 1], P[lo:t + 1], F[lo:t + 1]
            ok = TR[lo:t + 1].all(0) & np.isfinite(wS).all(0) & np.isfinite(wP).all(0) & np.isfinite(wF).all(0) & D["HAS"]
            fmean = np.where(ok, np.nan_to_num(wF).mean(0), -np.inf)
            elig = ok & (fmean > 0)
            gate_on = cell["gate"] == "always" or lab[t] != 1
            cand = np.where(elig)[0]
            if gate_on and len(cand):
                order = cand[np.argsort(-fmean[cand], kind="stable")][:K]
                X = E / (K * (1.0 + m))
                new[order] = X / S[t, order]
            changed = np.abs(new - u) > 1e-12
            cost = fee * float(np.sum(np.abs(new - u)[changed] * (S[t][changed] + P[t][changed])))  # 0*NaN guard: only traded names
            if changed.any():
                trade_dec += 1
            pref = np.where(changed, P[t], pref)
            entered = (u <= 1e-12) & (new > 1e-12)
            pend = cost
            u = new
        d = t + 1
        held = u > 1e-12
        bad = held & ~(np.isfinite(S[d]) & np.isfinite(P[d]) & np.isfinite(F[d]) & np.isfinite(H[d]))
        if bad.any():  # v4: force-close at the last valid close (day t); stress also writes off the spot leg
            forced += int(bad.sum())
            pend += fee * float(np.sum(u[bad] * (S[t][bad] + P[t][bad])))
            if writeoff:  # v4b: base and stress both write off the spot leg of a force-closed pair
                pend += float(np.sum(u[bad] * S[t][bad]))
            u = np.where(bad, 0.0, u)
            held = u > 1e-12
        uh = u[held]
        pnl = float(np.sum(uh * (S[d, held] - S[t, held])) - np.sum(uh * (P[d, held] - P[t, held])))
        g = np.where(entered, g_entry, 1.0)
        pnl += float(np.sum(g[held] * uh * P[d, held] * F[d, held]))
        E_prev = eq[t]
        E = E + pnl - pend
        pend = 0.0
        entered = np.zeros(N, bool)
        if held.any():
            breaches += int(np.sum(H[d, held] / pref[held] - 1.0 >= thr))
        if not np.isfinite(E):
            raise RuntimeError("non-finite equity day %d" % d)
        eq[d] = E
        r[d] = E / E_prev - 1.0
    return dict(r=r, eq=eq, breaches=breaches, trade_dec=trade_dec, forced_exits=forced)


def stat_boot_p(x, rng, B=2000, block=20):
    """Recentered stationary bootstrap, one-sided p = share of bootstrap means >= observed mean."""
    x = np.asarray(x, float)
    obs = x.mean()
    z = x - obs
    n = len(z)
    starts = rng.integers(0, n, (B, n))
    newb = rng.random((B, n)) < (1.0 / block)
    idx = np.empty((B, n), int)
    idx[:, 0] = starts[:, 0]
    for t in range(1, n):
        idx[:, t] = np.where(newb[:, t], starts[:, t], (idx[:, t - 1] + 1) % n)
    means = z[idx].mean(1)
    return float(np.mean(means >= obs))


def holm(p):
    p = np.asarray(p, float)
    m = len(p)
    o = np.argsort(p)
    adj = np.empty(m)
    run = 0.0
    for rank, i in enumerate(o):
        run = max(run, (m - rank) * p[i])
        adj[i] = min(run, 1.0)
    return adj


def ann(r):
    n = len(r)
    if n == 0:
        return float("nan")
    return float(np.prod(1.0 + r) ** (365.25 / n) - 1.0)


def book_metrics(res, D):
    f, sub, lab = D["first"], D["sub"], D["lab"]
    rs = res["r"][f:]
    e = np.cumprod(1 + rs)
    mdd = float(np.min(e / np.maximum.accumulate(e) - 1.0))
    subs = {}
    for s, name in ((0, "S1"), (1, "S2"), (2, "S3")):
        subs[name] = ann(rs[sub[f:] == s])
    lp = lab[f - 1:len(lab) - 1]  # regime at day d-1 for the return on day d
    reg = {}
    for j, name in ((0, "bull"), (1, "bear"), (2, "side")):
        msk = lp == j
        reg[name] = dict(days=int(msk.sum()), sum_ret=float(rs[msk].sum()), mean_ret=float(rs[msk].mean()) if msk.any() else None)
    years = len(rs) / 365.25
    btc = D["btc"]
    btc_net = float((btc[-1] / btc[f - 1]) * (1 - FEE) ** 2 - 1)
    btc_net_s = float((btc[-1] / btc[f - 1]) * (1 - STRESS_FEE) ** 2 - 1)
    return dict(ann=ann(rs), sub=subs, mdd=mdd, breaches=res["breaches"], forced_exits=res["forced_exits"], trades_per_year=res["trade_dec"] / years,
                regime=reg, btc_bh_ann=float((1 + btc_net) ** (1 / years) - 1),
                btc_bh_stress_ann=float((1 + btc_net_s) ** (1 / years) - 1), rs=rs)


def evaluate(D, runs, rng, B=2000):
    """runs: cid -> (base_res, stress_res, status). Returns cid -> dict with gates."""
    ids = list(runs)
    ps = {}
    base = {}
    ms_forced = {}
    for cid in ids:
        b, s, st = runs[cid]
        if st != "OK":
            base[cid] = None
            continue
        mb = book_metrics(b, D)
        ms = book_metrics(s, D)
        mb["stress_ann"] = ms["ann"]
        ms_forced[cid] = ms["forced_exits"]
        base[cid] = mb
        ps[cid] = stat_boot_p(mb["rs"], rng, B=B)
    # ABORT cells stay in the Holm family (16 cells) with p = 1.0; the family never shrinks
    adj = dict(zip(ids, holm([ps.get(c, 1.0) for c in ids])))
    out = {}
    for cid in ids:
        mb = base[cid]
        if mb is None:
            out[cid] = dict(status="ABORT", all_pass=False)
            continue
        g = {
            "G1": bool(adj[cid] <= 0.05 and mb["rs"].mean() > 0),
            "G2": bool(all(v > 0 for v in mb["sub"].values())),
            "G3": bool(mb["mdd"] >= -0.10),
            "G4": bool(mb["breaches"] == 0),
            "G5": bool(mb["stress_ann"] > 0),
            "G6": bool(mb["ann"] >= 0.07),
        }
        out[cid] = dict(status="OK", p_raw=ps[cid], p_holm=float(adj[cid]), ann=mb["ann"], stress_ann=mb["stress_ann"], forced_exits=mb["forced_exits"], stress_forced_exits=ms_forced[cid],
                        sub=mb["sub"], mdd=mb["mdd"], breaches=mb["breaches"], trades_per_year=mb["trades_per_year"],
                        regime=mb["regime"], btc_bh_ann=mb["btc_bh_ann"], btc_bh_stress_ann=mb["btc_bh_stress_ann"], gates=g, all_pass=all(g.values()))
    return out


def run_all(D):
    res = {}
    for c in CELLS:
        try:
            b = run_cell(D, c, stress=False)
            s = run_cell(D, c, stress=True)
            res[CID(c)] = (b, s, "OK")
        except RuntimeError as e:
            res[CID(c)] = (None, None, "ABORT:" + str(e))
    return res


# ---------- synthetic data (self-tests only) ----------
def synth(seed, mu, fsd, pre=260, win=1095, N=34):
    rng = np.random.default_rng(seed)
    T = pre + win
    drift = np.zeros(T)
    drift[:pre + 400] = 0.0015
    drift[pre + 400:pre + 700] = -0.0015
    drift[pre + 700:] = 0.0
    common = rng.standard_normal(T)
    lognoise = 0.03 * (np.sqrt(0.7) * common[:, None] + np.sqrt(0.3) * rng.standard_normal((T, N)))
    S = np.exp(np.cumsum(drift[:, None] + lognoise, axis=0)) * 100.0
    P = S * np.exp(0.001 * rng.standard_normal((T, N)))
    Pprev = np.vstack([P[:1], P[:-1]])
    H = np.maximum(P, Pprev) * (1 + np.abs(rng.normal(0, 0.01, (T, N))))
    F = mu + fsd * rng.standard_normal((T, N))
    TR = np.ones((T, N), bool)
    HAS = np.ones(N, bool)
    lab = regime_labels(S[:, 0])
    return make_D(S, P, H, F, TR, HAS, lab, S[:, 0], first=pre,
                  decisions=list(range(pre - 1, T - 1, 30)), sub_edges=(pre + win // 3, pre + 2 * win // 3), T=T)


def make_D(S, P, H, F, TR, HAS, lab, btc, first, decisions, sub_edges, T):
    dec = np.zeros(T, bool)
    dec[decisions] = True
    sub = np.full(T, -1)
    idx = np.arange(first, T)
    sub[first:] = np.where(idx < sub_edges[0], 0, np.where(idx < sub_edges[1], 1, 2))
    return dict(S=S, P=P, H=H, F=F, TR=TR, HAS=HAS, lab=lab, btc=btc, dec=dec, first=first, sub=sub)


def _seed_job(args):
    seed, mu, fsd = args
    D = synth(seed, mu, fsd)
    ev = evaluate(D, run_all(D), np.random.default_rng(20261222 + seed), B=2000)
    return {c: bool(v.get("all_pass", False)) for c, v in ev.items()}


def selftest(workers):
    checks = {}
    # closed form: one fixed pair, no rebalance, K=1, m=0.5, funding g=2/3 on entry day
    T = 12
    S = np.linspace(100, 120, T) * (1 + 0.01 * np.sin(np.arange(T)))
    P = S * 1.002
    H = P * 1.001
    F = np.full((T, 1), 1e-7)
    D = make_D(S[:, None], P[:, None], H[:, None], F, np.ones((T, 1), bool), np.ones(1, bool), np.full(T, 2),
               S, first=1, decisions=[0], sub_edges=(4, 8), T=T)
    dec_arr = np.zeros(T, bool)
    dec_arr[0] = True
    D["dec"] = dec_arr
    res = run_cell(D, dict(L=1, K=1, m=0.5, gate="always"), stress=False)
    u = (1.0 / 1.5) / S[0]
    cost = FEE * u * (S[0] + P[0])
    fund = sum((2.0 / 3.0 if d == 1 else 1.0) * u * P[d] * F[d, 0] for d in range(1, T))
    closed = 1.0 + u * (S[T - 1] - S[0]) - u * (P[T - 1] - P[0]) + fund - cost
    checks["closed_form_abs_err"] = float(abs(res["eq"][T - 1] - closed))
    checks["closed_form"] = bool(checks["closed_form_abs_err"] < 1e-9)

    # NaN robustness: an ineligible name with NaN spot everywhere must not poison the book
    nanD = synth(3, 0.0005, 0.0001)
    nanD["S"][:, 5] = np.nan
    rn = run_cell(nanD, dict(L=30, K=10, m=1.0, gate="always"))
    checks["nan_robust"] = bool(np.isfinite(rn["eq"][nanD["first"]:]).all())
    # v4 force-close: a name that is always the top pick loses its data at day 400 while held
    fx = synth(5, 0.0005, 0.0001)
    fx["F"][:, 3] = 0.01
    fx["S"][400:, 3] = np.nan
    rf = run_cell(fx, dict(L=30, K=10, m=1.0, gate="always"))
    rfs = run_cell(fx, dict(L=30, K=10, m=1.0, gate="always"), stress=True)
    checks["forced_exit_ok"] = bool(rf["forced_exits"] > 0 and np.isfinite(rf["eq"][fx["first"]:]).all() and np.isfinite(rfs["eq"][fx["first"]:]).all())
    # v4b closed form: one fixed pair, series ends at day 7 (forced close on day 7, last valid day 6)
    fT = 12
    Sc = np.linspace(100, 110, fT)
    Pc = Sc * 1.002
    Sc_nan = Sc.copy()
    Sc_nan[7:] = np.nan
    Dc = make_D(Sc_nan[:, None], Pc[:, None], (Pc * 1.001)[:, None], np.full((fT, 1), 1e-7), np.ones((fT, 1), bool),
                np.ones(1, bool), np.full(fT, 2), Sc, first=1, decisions=[0], sub_edges=(4, 8), T=fT)
    Dc["dec"] = np.zeros(fT, bool)
    Dc["dec"][0] = True
    rc = run_cell(Dc, dict(L=1, K=1, m=0.5, gate="always"))
    tl = 6
    uc = (1.0 / 1.5) / Sc[0]
    fund_c = sum((2.0 / 3.0 if dd == 1 else 1.0) * uc * Pc[dd] * 1e-7 for dd in range(1, tl + 1))
    closed_c = 1.0 + uc * (Sc[tl] - Sc[0]) - uc * (Pc[tl] - Pc[0]) + fund_c - FEE * uc * (Sc[0] + Pc[0]) - FEE * uc * (Sc[tl] + Pc[tl]) - uc * Sc[tl]
    checks["forced_closed_form_err"] = float(max(abs(rc["eq"][7] - closed_c), abs(rc["eq"][fT - 1] - closed_c)))
    checks["forced_closed_form"] = bool(checks["forced_closed_form_err"] < 1e-9 and rc["forced_exits"] == 1)

    # causality: garbage after a random cut must not change equity up to the cut (5 seeds, all cells)
    caus = True
    for sd in range(5):
        rng = np.random.default_rng(7 + sd)
        base = synth(11 + sd, 0.0005, 0.0001)
        cut = int(rng.integers(300, len(base["lab"]) - 20))
        G = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in base.items()}
        for k in ("S", "P", "H"):
            G[k][cut + 1:] = rng.uniform(1, 2, G[k][cut + 1:].shape) * 100
        G["F"][cut + 1:] = rng.normal(0, 0.01, G["F"][cut + 1:].shape)
        G["lab"][cut + 1:] = rng.integers(0, 3, len(G["lab"][cut + 1:]))
        G["btc"][cut + 1:] = 100.0
        for c in CELLS:
            a = run_cell(base, c)["eq"][:cut + 1]
            b = run_cell(G, c)["eq"][:cut + 1]
            caus &= bool(np.array_equal(a, b, equal_nan=True))
    checks["causality"] = caus

    seeds = list(range(50))
    if workers > 1:
        with Pool(workers) as pool:
            oracle = pool.map(_seed_job, [(s, 0.0005, 0.0001) for s in seeds])
            null = pool.map(_seed_job, [(s + 1000, 0.0, 0.0003) for s in seeds])
    else:
        oracle = [_seed_job((s, 0.0005, 0.0001)) for s in seeds]
        null = [_seed_job((s + 1000, 0.0, 0.0003)) for s in seeds]
    planted = CID(ORACLE_CELL)
    checks["oracle_planted_pass_rate"] = float(np.mean([o[planted] for o in oracle]))
    checks["null_false_pass_rate"] = float(np.mean([any(v.values()) for v in null]))
    checks["oracle_ok"] = checks["oracle_planted_pass_rate"] >= 0.80
    checks["null_ok"] = checks["null_false_pass_rate"] <= 0.10
    checks["all_ok"] = bool(checks["closed_form"] and checks["causality"] and checks["nan_robust"] and checks["forced_exit_ok"] and checks["forced_closed_form"] and checks["oracle_ok"] and checks["null_ok"])
    return checks


# ---------- real panel ----------
def load_real(path):
    z = np.load(path, allow_pickle=True)
    um = [str(s) for s in z["um_symbols"]]
    sp = [str(s) for s in z["spot_symbols"]]
    ui = z["um_index_ms"] // DAY_MS
    w0, w1 = dnum(2020, 11, 1), dnum(2023, 10, 31)
    assert ui[0] == w0 and ui[1094] == w1 and ui[1095] == dnum(2023, 11, 1), "perp date axis mismatch"
    days = ui[:1095]
    si_all = z["spot_index_ms"] // DAY_MS
    keep = si_all <= dnum(2023, 10, 31)  # spot rows after the window (2023-11-01 boundary) are never loaded
    si = si_all[keep]
    pos = {int(d): i for i, d in enumerate(si)}
    rows = np.array([pos[int(d)] for d in days])
    P = z["um_closes"][:1095].astype(float)
    H = z["um_highs"][:1095].astype(float)
    F = z["um_funding"][:1095].astype(float)
    TR = z["um_tradable"][:1095].astype(bool)
    spos = {s: j for j, s in enumerate(sp)}
    HAS = np.array([s in spos for s in um])
    SC = z["spot_closes"][keep].astype(float)
    S = np.full(P.shape, np.nan)
    for j, s in enumerate(um):
        if s in spos:
            S[:, j] = SC[rows, spos[s]]
    btc_full = SC[:, spos["BTCUSDT"]]
    lab = regime_labels(btc_full)[rows]
    btc = btc_full[rows]
    T = len(days)
    t_jan31 = int(np.where(days == dnum(2021, 1, 31))[0][0])
    first = t_jan31 + 1
    dec = np.zeros(T, bool)
    for t in range(T - 1):
        nd = EPOCH + dt.timedelta(days=int(days[t + 1]))
        if nd.day == 1 and dnum(2021, 2, 1) <= days[t + 1] <= dnum(2023, 10, 1):
            dec[t] = True
    sub = np.full(T, -1)
    for t in range(first, T):
        y = (EPOCH + dt.timedelta(days=int(days[t]))).year
        sub[t] = 0 if y == 2021 else (1 if y == 2022 else 2)
    D = dict(S=S, P=P, H=H, F=F, TR=TR, HAS=HAS, lab=lab, btc=btc, dec=dec, first=first, sub=sub)
    return D, um, days


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--loadcheck", action="store_true", help="shapes and dates only, no strategy")
    ap.add_argument("--selftest_only", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    workers = os.cpu_count() or 1
    print("workers", workers, flush=True)
    if a.loadcheck:
        D, um, days = load_real(a.panel)
        print("loadcheck ok: T=%d N=%d HAS=%d decisions=%d first=%d" % (len(days), len(um), int(D["HAS"].sum()), int(D["dec"].sum()), D["first"]))
        return
    st = selftest(workers)
    json.dump(st, open(os.path.join(a.out, "selftest.json"), "w"), indent=1)
    print("selftest", json.dumps(st), flush=True)
    if not st["all_ok"]:
        print("SELFTEST FAILED: no real-data result produced", flush=True)
        sys.exit(2)
    if a.selftest_only:
        return
    D, um, days = load_real(a.panel)
    runs = run_all(D)
    ev = evaluate(D, runs, np.random.default_rng(20261222), B=2000)
    diag = {}
    for c in CELLS:
        try:
            diag[CID(c)] = book_metrics(run_cell(D, c, writeoff=False), D)["ann"]
        except RuntimeError as e:
            diag[CID(c)] = None
    first_ok = next((v for v in runs.values() if v[2] == "OK"), None)
    btc = book_metrics(first_ok[0], D)["btc_bh_ann"] if first_ok else None
    out = dict(universe_with_spot=[u for u, h in zip(um, D["HAS"]) if h], decisions=int(D["dec"].sum()),
               btc_bh_ann_reported=btc, diagnostic_no_writeoff_ann=diag, cells=ev, round_pass=any(v.get("all_pass") for v in ev.values()))
    json.dump(out, open(os.path.join(a.out, "L1XS_results.json"), "w"), indent=1, default=str)
    print("round_pass", out["round_pass"], flush=True)


if __name__ == "__main__":
    main()
