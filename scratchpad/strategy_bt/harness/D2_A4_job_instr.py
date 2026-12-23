#!/usr/bin/env python3
"""A3 engine: PREREG_COIN_L1_A3_20261223.md sections 2-9.
Modes: --selftest_only (synthetic only; includes ONE oracle attempt), --data DIR (real run after self-tests pass).
Day index 0 = 2020-01-01 UTC. Trading 2020-07-01 (idx 182) .. 2023-10-31 (idx 1399)."""
import argparse, datetime as dt, json, os, sys
import numpy as np
from multiprocessing import Pool

DAY = 86400000
T0 = int(dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
N_DAYS = 1400
S0 = 182
END = 1399
LB = 180
COLL = 1.2
LIQ_T = COLL - 0.055  # breach if H/P_fill - 1 >= 1.145
FEE, FEE_S = 6e-4, 12e-4
Z = {1: 1.6448536, 2: 1.9599640, 4: 2.2414027}
CELLS = [("C1", ("BTC",), 1e-4), ("C2", ("BTC",), 2e-4), ("C3", ("BTC", "ETH"), 1e-4), ("C4", ("BTC", "ETH"), 2e-4)]
SUBS = {"2020H2": (182, 365), "2021": (366, 730), "2022": (731, 1095), "2023": (1096, 1399)}


def day_idx(y, m, d):
    return (dt.date(y, m, d) - dt.date(2020, 1, 1)).days


def cal_decisions():
    out = []
    for (y, m) in [(2020, 7), (2020, 10)] + [(y, m) for y in range(2021, 2024) for m in (1, 4, 7, 10)]:
        i = day_idx(y, m, 1)
        if S0 <= i <= END:
            out.append(i)
    return out


def phase_decisions(phase):
    return list(range(S0 + phase, END + 1, 90))


def sim(A, assets, theta, stress, decs, start=S0, end=END, E0=1.0):
    """A[asset]: So, Sc, Po, Pc, Ph, Fday (N_DAYS arrays); st_t (ms, minute-rounded), st_r, st_m (settlements)."""
    na = len(assets)
    fee = FEE_S if stress else FEE
    decset = set(decs)
    st_by_day = {}
    for a in assets:
        d = (A[a]["st_t"] - T0) // DAY
        st_by_day[a] = {}
        for j in range(len(d)):
            st_by_day[a].setdefault(int(d[j]), []).append(j)
    E = E0
    eqs = np.full(N_DAYS, np.nan)
    eqs[start - 1] = E0
    r = np.zeros(N_DAYS)
    u = np.zeros(na)
    Pf = np.zeros(na)
    pending = None
    breaches = 0
    switches = 0
    cost_tot = 0.0
    fund_tot = 0.0
    for k in range(start, end + 1):
        switch_now = None
        if pending is not None and pending[0] == k:
            switch_now = pending[1]
            pending = None
        if k in decset:
            gate = [bool(A[a]["Fday"][k - LB:k].mean() > theta) for a in assets]
            if stress:
                pending = (k + 1, gate)
            else:
                switch_now = gate
        pnl = 0.0
        fund = 0.0
        cost = 0.0
        open_ms = T0 + k * DAY
        if switch_now is not None:
            switches += 1
            sleeve = E / na
            new_u = np.array([(sleeve / (COLL + 1.0)) / A[a]["So"][k] if switch_now[i] else 0.0
                              for i, a in enumerate(assets)])
            for i, a in enumerate(assets):  # old units: marked to the open, credited the 00:00 settlement (held at that instant)
                if u[i] > 0:
                    d = A[a]
                    pnl += u[i] * (d["So"][k] - d["Sc"][k - 1]) - u[i] * (d["Po"][k] - d["Pc"][k - 1])
                    if LIQ_T <= d["Ph"][k] / Pf[i] - 1.0:
                        breaches += 1
                    for j in st_by_day[a].get(k, []):
                        if A[a]["st_t"][j] == open_ms:
                            fund += A[a]["st_r"][j] * u[i] * A[a]["st_m"][j]
            for i, a in enumerate(assets):
                cost += fee * abs(new_u[i] - u[i]) * (A[a]["So"][k] + A[a]["Po"][k])
            for i, a in enumerate(assets):
                if new_u[i] > 0 and (u[i] == 0 or abs(new_u[i] - u[i]) > 1e-15):
                    Pf[i] = A[a]["Po"][k]
            u = new_u
            for i, a in enumerate(assets):  # new units: open to close, credited settlements strictly after the fill (open)
                if u[i] > 0:
                    d = A[a]
                    pnl += u[i] * (d["Sc"][k] - d["So"][k]) - u[i] * (d["Pc"][k] - d["Po"][k])
                    if LIQ_T <= d["Ph"][k] / Pf[i] - 1.0:
                        breaches += 1
                    for j in st_by_day[a].get(k, []):
                        if A[a]["st_t"][j] > open_ms:
                            fund += A[a]["st_r"][j] * u[i] * A[a]["st_m"][j]
            cost_tot += cost
        else:  # held units, no switch: full day, all settlements of the day
            for i, a in enumerate(assets):
                if u[i] > 0:
                    d = A[a]
                    pnl += u[i] * (d["Sc"][k] - d["Sc"][k - 1]) - u[i] * (d["Pc"][k] - d["Pc"][k - 1])
                    if LIQ_T <= d["Ph"][k] / Pf[i] - 1.0:
                        breaches += 1
                    for j in st_by_day[a].get(k, []):
                        fund += A[a]["st_r"][j] * u[i] * A[a]["st_m"][j]
        fund_tot += fund
        Eprev = E
        E = E + pnl + fund - cost
        if not np.isfinite(E):
            raise RuntimeError("non-finite equity day %d" % k)
        eqs[k] = E
        r[k] = E / Eprev - 1.0
    return dict(r=r, eq=eqs, breaches=breaches, switches=switches, cost=cost_tot, funding=fund_tot)


def ann(r):
    return float(np.prod(1.0 + np.asarray(r)) ** (365.25 / len(r)) - 1.0)


def mdd(eq, start, end):
    e = eq[start - 1:end + 1]
    return float(np.min(e / np.maximum.accumulate(e) - 1.0))


def metrics(res, start=S0, end=END):
    rs = res["r"][start:end + 1]
    subs = {}
    for name, (a, b) in SUBS.items():
        lo, hi = max(a, start), min(b, end)
        if lo <= hi:
            subs[name] = ann(res["r"][lo:hi + 1])
    return dict(ann=ann(rs), sub=subs, mdd=mdd(res["eq"], start, end), breaches=res["breaches"],
                switches=res["switches"], cost=res["cost"], funding=res["funding"], rs=rs)


def stat_boot(x, B, rng, block=20, chunk=2000):
    """Recentered stationary bootstrap over days. Returns (one-sided p = share of boot means >= observed mean, observed mean)."""
    x = np.asarray(x, float)
    obs = x.mean()
    z = x - obs
    n = len(z)
    cnt = 0
    done = 0
    while done < B:
        b = min(chunk, B - done)
        starts = rng.integers(0, n, (b, n))
        newb = rng.random((b, n)) < (1.0 / block)
        idx = np.empty((b, n), np.int64)
        idx[:, 0] = starts[:, 0]
        for t in range(1, n):
            idx[:, t] = np.where(newb[:, t], starts[:, t], (idx[:, t - 1] + 1) % n)
        cnt += int(np.sum(z[idx].mean(1) >= obs))
        done += b
    return cnt / B, obs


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


def threshold(K):
    return 0.07 * Z[K] / Z[1]


def gates_for(cells_out, K, B, seed):
    rng = np.random.default_rng(seed)
    T = threshold(K)
    ps = {}
    for cid, m in cells_out.items():
        ps[cid], _ = stat_boot(m["rs"], B, rng)
    ids = list(cells_out)
    adj = dict(zip(ids, holm([ps[c] for c in ids])))
    out = {}
    for cid, m in cells_out.items():
        g = {
            "G1": bool(m["ann"] >= T),
            "G2": bool(len(m["sub"]) == 4 and all(v > 0 for v in m["sub"].values())),
            "G3": bool(m["mdd"] >= -0.10),
            "G4": bool(m["breaches"] == 0),
            "G5": bool(m["stress_ann"] > 0),
            "G6": bool(adj[cid] <= 0.05),
        }
        out[cid] = dict(ann=m["ann"], stress_ann=m["stress_ann"], sub=m["sub"], mdd=m["mdd"], breaches=m["breaches"],
                        switches=m["switches"], p_raw=ps[cid], p_holm=float(adj[cid]), threshold=T, gates=g,
                        all_pass=all(g.values()), rs=m["rs"])
    return out


def run_cell(args):
    cid, assets, theta, A, decs = args
    base = sim(A, assets, theta, False, decs)
    stress = sim(A, assets, theta, True, decs)
    m = metrics(base)
    m["stress_ann"] = ann(stress["r"][S0:END + 1])
    return cid, m


def evaluate(A, cells, decs, B, seed, pool=None):
    args = [(cid, assets, th, A, decs) for cid, assets, th in cells]
    outs = dict(pool.map(run_cell, args)) if pool is not None else dict(run_cell(a) for a in args)
    return gates_for(outs, len(cells), B, seed), outs


# ---------------- synthetic (self-tests only) ----------------
def synth_asset(rng, mu, sd, common, idio_sd=0.5):
    n = N_DAYS
    lr = 0.03 * (np.sqrt(0.7) * common + np.sqrt(0.3) * rng.standard_normal(n))
    Sc = 100 * np.exp(np.cumsum(lr))
    So = np.concatenate([[100.0], Sc[:-1]])
    Pc = Sc * np.exp(0.001 * rng.standard_normal(n))
    Po = np.concatenate([[100.0], Pc[:-1]])
    Ph = np.maximum(Po, Pc) * (1 + np.abs(rng.normal(0, 0.01, n)))
    rates = mu + sd * rng.standard_normal((n, 3))
    st_t = (T0 + np.arange(n)[:, None] * DAY + np.array([0, 8, 16])[None, :] * 3600000).reshape(-1).astype(np.int64)
    return dict(So=So, Sc=Sc, Po=Po, Pc=Pc, Ph=Ph, Fday=rates.sum(1), st_t=st_t, st_r=rates.reshape(-1), st_m=np.repeat(Po, 3))


def synth(seed, mu, sd):
    rng = np.random.default_rng(seed)
    common = rng.standard_normal(N_DAYS)
    return {"BTC": synth_asset(rng, mu, sd, common), "ETH": synth_asset(rng, mu, sd, common)}


def oracle_seed(args):
    seed, mu, sd, B = args
    A = synth(seed, mu, sd)
    ev, _ = evaluate(A, CELLS, cal_decisions(), B, seed)
    return {c: bool(v["all_pass"]) for c, v in ev.items()}


def causality_check(seed):
    A = synth(seed, 0.00025, 0.0001)
    cut = int(np.random.default_rng(seed).integers(300, 1300))
    G = {}
    g = np.random.default_rng(seed + 99)
    for a in A:
        G[a] = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in A[a].items()}
        for k in ("So", "Sc", "Po", "Pc", "Ph"):
            G[a][k][cut + 1:] = g.uniform(1, 2, G[a][k][cut + 1:].shape) * 100
        G[a]["Fday"][cut + 1:] = g.normal(0, 0.01, G[a]["Fday"][cut + 1:].shape)
        future = (G[a]["st_t"] - T0) // DAY > cut  # settlements on days after the cut: rates and marks garbled
        G[a]["st_r"] = G[a]["st_r"].copy()
        G[a]["st_r"][future] = g.normal(0, 0.01, int(future.sum()))
        G[a]["st_m"] = G[a]["st_m"].copy()
        G[a]["st_m"][future] = g.uniform(1, 2, int(future.sum())) * 100
    ok = True
    for cid, assets, th in CELLS:
        a = sim(A, assets, th, False, cal_decisions())["eq"][:cut + 1]
        b = sim(G, assets, th, False, cal_decisions())["eq"][:cut + 1]
        ok &= bool(np.array_equal(a, b, equal_nan=True))
    return ok


def flat_base():
    n = N_DAYS
    return dict(So=np.full(n, 100.0), Sc=np.full(n, 100.0), Po=np.full(n, 100.0), Pc=np.full(n, 100.0),
                Ph=np.full(n, 100.0), Fday=np.full(n, 0.0009),
                st_t=(T0 + np.arange(n * 3) // 3 * DAY + (np.arange(n * 3) % 3) * 8 * 3600000).astype(np.int64),
                st_r=np.full(n * 3, 0.0003), st_m=np.full(n * 3, 100.0))


def closed_form_tests():
    out = {}
    # 1: base fill at the open of S0; spot close +1 and perp close +2 on S0 and S0+1 (flat afterwards)
    A = {"BTC": flat_base()}
    A["BTC"]["Sc"][S0] = 101.0
    A["BTC"]["Pc"][S0] = 102.0
    A["BTC"]["Sc"][S0 + 1] = 101.0
    A["BTC"]["Pc"][S0 + 1] = 102.0
    res = sim(A, ("BTC",), 1e-4, False, [S0], start=S0, end=S0 + 1)
    u = (1.0 / 2.2) / 100.0
    cost = FEE * u * (100 + 100)
    pnl0 = u * (101 - 100) - u * (102 - 100)
    fund0 = 2 * 0.0003 * u * 100  # 00:00 excluded (fill instant), 08:00 and 16:00 credited
    fund1 = 3 * 0.0003 * u * 100
    closed = 1.0 + pnl0 + fund0 - cost + fund1
    out["fill_closed_form_err"] = float(abs(res["eq"][S0 + 1] - closed))
    # 2: stress one-day delay: decision S0, fill at S0+1 open; S0 holds nothing
    A2 = {"BTC": flat_base()}
    res2 = sim(A2, ("BTC",), 1e-4, True, [S0], start=S0, end=S0 + 2)
    u2 = (1.0 / 2.2) / 100.0
    closed2 = 1.0 - FEE_S * u2 * 200 + 2 * 0.0003 * u2 * 100 + 3 * 0.0003 * u2 * 100
    out["delay_closed_form_err"] = float(abs(res2["eq"][S0 + 2] - closed2))
    out["delay_no_position_day0"] = bool(abs(res2["eq"][S0] - 1.0) < 1e-15)
    # 3: liquidation boundary at H/P_fill - 1 = LIQ_T -/+ 1e-4 (P_fill = open 100)
    for lab, hi, want in (("below", 100 * (1 + LIQ_T - 1e-4), 0), ("above", 100 * (1 + LIQ_T + 1e-4), 1)):
        B3 = {"BTC": flat_base()}
        B3["BTC"]["Ph"][S0] = hi
        r3 = sim(B3, ("BTC",), 1e-4, False, [S0], start=S0, end=S0)
        out["liq_%s_breaches" % lab] = int(r3["breaches"])
        out["liq_%s_ok" % lab] = bool(r3["breaches"] == want)
    out["closed_form_ok"] = bool(out["fill_closed_form_err"] < 1e-9 and out["delay_closed_form_err"] < 1e-9
                                 and out["delay_no_position_day0"] and out["liq_below_ok"] and out["liq_above_ok"])
    return out


def selftest(pool, B_oracle, n_seeds):
    chk = closed_form_tests()
    chk["causality_all"] = all(causality_check(s) for s in range(5))
    planted = list(pool.map(oracle_seed, [(s, 0.00025, 0.0001, B_oracle) for s in range(n_seeds)]))
    null = list(pool.map(oracle_seed, [(s + 1000, 0.0, 0.00015, B_oracle) for s in range(n_seeds)]))
    chk["oracle_C1_pass_rate"] = float(np.mean([p["C1"] for p in planted]))
    chk["null_any_pass_rate"] = float(np.mean([any(v.values()) for v in null]))
    chk["oracle_ok"] = chk["oracle_C1_pass_rate"] >= 0.80
    chk["null_ok"] = chk["null_any_pass_rate"] <= 0.10
    chk["all_ok"] = bool(chk["closed_form_ok"] and chk["causality_all"] and chk["oracle_ok"] and chk["null_ok"])
    chk["oracle_B"] = B_oracle
    chk["oracle_seeds"] = n_seeds
    return chk


def load_real(data):
    A = {}
    for sym, name in (("BTC", "BTCUSDT"), ("ETH", "ETHUSDT")):
        z = np.load(os.path.join(data, "A3_%s.npz" % name))
        a = {"st_t": z["st_t"], "st_r": z["st_r"], "st_m": z["st_m"]}
        a["So"], a["Sc"], a["Po"], a["Pc"], a["Ph"] = z["S_o"], z["S_c"], z["P_o"], z["P_c"], z["P_h"]
        a["Fday"] = np.bincount(((z["st_t"] - T0) // DAY).astype(int), weights=z["st_r"], minlength=N_DAYS)
        A[sym] = a
    return A


def real_run(args, pool):
    qa = json.load(open(os.path.join(args.data, "A3_qa.json")))
    eth = qa["ETHUSDT"]
    eth_ok = (eth["spot_minutes_missing"] / (N_DAYS * 1440) <= 0.01 and eth["perp_minutes_missing"] / (N_DAYS * 1440) <= 0.01
              and eth["days_with_3_settlements"] / N_DAYS >= 0.99 and qa["d1_crosscheck"]["pass_1e8"])
    cells = [c for c in CELLS if eth_ok or c[1] == ("BTC",)]
    A = load_real(args.data)
    decs = cal_decisions()
    ev, outs = evaluate(A, cells, decs, args.B, 20261223, pool)
    rob = {}
    for cid, assets, th in cells:
        full = sim(A, assets, th, False, decs)
        r_full = full["r"]
        phases = [ann(sim(A, assets, th, False, phase_decisions(ph))["r"][S0:END + 1]) for ph in range(90)]
        starts = [ann(r_full[s:END + 1]) for s in range(S0, S0 + 365)]
        loyo = {}
        for y, (a, b) in SUBS.items():
            loyo[y] = ann(np.delete(r_full[S0:END + 1], np.arange(a - S0, b - S0 + 1)))
        rob[cid] = dict(phase_ann_min=float(min(phases)), phase_ann_median=float(np.median(phases)),
                        phase_ann_max=float(max(phases)),
                        phase_share_ge_threshold=float(np.mean(np.array(phases) >= threshold(len(cells)))),
                        start_date_ann_min=float(min(starts)), start_date_ann_median=float(np.median(starts)),
                        loyo_ann=loyo)
    reg = np.load(os.path.join(args.data, "A3_btc_regime.npz"))
    c = reg["c"]
    sma = np.full(len(c), np.nan)
    cs = np.concatenate([[0.0], np.cumsum(c)])
    sma[199:] = (cs[200:] - cs[:len(c) - 199]) / 200.0
    slope = np.full(len(c), np.nan)
    slope[219:] = sma[219:] - sma[199:len(c) - 20]
    lab_reg = np.where(np.isfinite(slope), np.where((c > sma) & (slope > 0), 0, np.where((c < sma) & (slope < 0), 1, 2)), -1)
    off = day_idx(2020, 1, 1) + 365
    labs = lab_reg[off:off + N_DAYS]
    regime = {}
    for cid, assets, th in cells:
        rr = outs[cid]["rs"]
        lp = labs[S0 - 1:END]
        regime[cid] = {name: dict(days=int((lp == j).sum()), sum_ret=float(rr[lp == j].sum()))
                       for j, name in ((0, "bull"), (1, "bear"), (2, "sideways"))}
    funding = {}
    for sym in ("BTC", "ETH"):
        F = A[sym]["Fday"]
        funding[sym] = {y: dict(mean=float(F[a:b + 1].mean()), median=float(np.median(F[a:b + 1])),
                                share_pos=float(np.mean(F[a:b + 1] > 0)))
                        for y, (a, b) in (("2020", (0, 365)), ("2021", (366, 730)), ("2022", (731, 1095)), ("2023", (1096, 1399)))}
    for cid in ev:
        ev[cid].pop("rs", None)
    return dict(eth_included=bool(eth_ok), K=len(cells), threshold=threshold(len(cells)), cells=ev, robustness=rob,
                regime=regime, funding_by_year=funding, data_qa=qa)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--oracle_B", type=int, default=1000000)
    ap.add_argument("--oracle_seeds", type=int, default=50)
    ap.add_argument("--B", type=int, default=1000000)
    ap.add_argument("--selftest_only", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    workers = os.cpu_count() or 1
    print("workers", workers, flush=True)
    with Pool(workers) as pool:
        st = selftest(pool, args.oracle_B, args.oracle_seeds)
        json.dump(st, open(os.path.join(args.out, "selftest.json"), "w"), indent=1)
        print("selftest", json.dumps(st), flush=True)
        if not st["all_ok"]:
            print("SELFTEST FAILED: no real-data result produced", flush=True)
            sys.exit(2)
        if args.selftest_only:
            return
        if args.data is None:
            raise SystemExit("--data required for the real run")
        res = real_run(args, pool)
    res["selftest"] = st
    json.dump(res, open(os.path.join(args.out, "L1A3_results.json"), "w"), indent=1, default=str)
    print("round_pass", any(v["all_pass"] for v in res["cells"].values()), flush=True)


# ===== A4 =====
#!/usr/bin/env python3
"""A4 engine (PREREG_COIN_L1_A4_20261223.md). Reuses A3_engine helpers (data, bootstrap, Holm, metrics, synth).
Sleeve state per asset: units u, perp account C, reference P_ref, flat cash. Equity E = u*S + C + u*(P_ref - P) when on, cash when flat."""
import argparse, json, os, sys
import numpy as np
from multiprocessing import Pool
A3 = sys.modules[__name__]  # A3 helpers are defined above in this single file

S0, END, T0, DAY, N_DAYS, LB = A3.S0, A3.END, A3.T0, A3.DAY, A3.N_DAYS, A3.LB
FEE, FEE_S = 6e-4, 12e-4
M_MIN, M_MAX, M_TGT = 0.60, 1.60, 1.00
ACC = {'spot':0.0,'perp':0.0,'top_spot':0.0,'top_perp':0.0,'roll_spot':0.0,'roll_perp':0.0,'exp':{}}
BREACH_K = 0.055
CELLS = [("C1", ("BTC",), 1e-4), ("C3", ("BTC", "ETH"), 1e-4)]
HG_START, HG_FLOOR = 731, 0.03  # 2022-01-01 index, floor 3.0%/yr


def sleeve(Ad, theta, stress, decs, E0, start=S0, end=END, events=None):
    fee = FEE_S if stress else FEE
    decset = set(decs)
    st_day = {}
    d = (Ad["st_t"] - T0) // DAY
    for j in range(len(d)):
        st_day.setdefault(int(d[j]), []).append(j)
    st_t, st_r, st_m = Ad["st_t"], Ad["st_r"], Ad["st_m"]
    So, Sc, Po, Pc, Ph, F = Ad["So"], Ad["Sc"], Ad["Po"], Ad["Pc"], Ad["Ph"], Ad["Fday"]
    on = False
    u = 0.0
    C = 0.0
    Pref = 0.0
    cash = E0
    eq = np.full(N_DAYS, np.nan)
    eq[start - 1] = E0
    pend_switch = None
    pend_rebal = False
    breaches = topups = releases = rolls = 0
    cost_tot = rebal_not = 0.0
    fund_tot = 0.0

    def act(k):
        """Top-up (delta > 0) or release (delta < 0) at the close of day k. Equity changes only by the cost."""
        nonlocal u, C, Pref, on, cash, topups, releases, cost_tot, rebal_not
        S, P = Sc[k], Pc[k]
        pre = u * S + C + u * (Pref - P)
        A = C + u * (Pref - P)
        delta = (u * P - A) / (S + P)
        if delta > u:
            delta = u
        cost = fee * abs(delta) * (S + P)
        cost_tot += cost
        ACC['top_spot'] += fee * abs(delta) * S; ACC['top_perp'] += fee * abs(delta) * P
        if u - delta <= 1e-15:  # full de-risk
            cash = A + u * S - cost
            u, C, Pref, on = 0.0, 0.0, 0.0, False
            return
        C = A + delta * S - cost
        u = u - delta
        Pref = P
        rebal_not += abs(delta) * (S + P)
        kind = "topup" if delta > 0 else "release"
        if delta > 0:
            topups += 1
        else:
            releases += 1
        if events is not None:
            events.append(dict(k=k, kind=kind, pre=pre, post=u * S + C, cost=cost, delta=delta, u=u, C=C, S=S, P=P))

    for k in range(start, end + 1):
        open_ms = T0 + k * DAY
        switch_now = None
        if pend_switch is not None and pend_switch[0] == k:
            switch_now = pend_switch[1]
            pend_switch = None
        if k in decset:
            gate = bool(F[k - LB:k].mean() > theta)
            if stress:
                pend_switch = (k + 1, gate)
            else:
                switch_now = gate
        switched = switch_now is not None
        if switched:
            rolls += 1
            if on:  # old units: the 00:00 settlement is credited (held at that instant), then closed at the open
                for j in st_day.get(k, []):
                    if st_t[j] == open_ms:
                        fund_tot += st_r[j] * u * st_m[j]
                        C += st_r[j] * u * st_m[j]
                E_open = u * So[k] + C + u * (Pref - Po[k])
                cost_x = fee * u * (So[k] + Po[k])
                cost_tot += cost_x; ACC['roll_spot'] += fee * u * So[k]; ACC['roll_perp'] += fee * u * Po[k]
                cash = E_open - cost_x
                u, C, Pref, on = 0.0, 0.0, 0.0, False
            if switch_now:
                u = cash / ((So[k] + Po[k]) * (1 + fee))
                C = u * Po[k]
                Pref = Po[k]
                cost_tot += fee * u * (So[k] + Po[k]); ACC['roll_spot'] += fee * u * So[k]; ACC['roll_perp'] += fee * u * Po[k]
                cash = 0.0
                on = True
        pending_now = pend_rebal and on  # stress: a trigger from the previous close acts at this close
        pend_rebal = False
        if on:  # day P&L; breach test at the intraday high with the account before today's funding
            if C + u * (Pref - Ph[k]) <= BREACH_K * u * Ph[k]:
                breaches += 1
            for j in st_day.get(k, []):
                if switched and st_t[j] <= open_ms:
                    continue  # already credited to the old units, or before the new fill
                fund_tot += st_r[j] * u * st_m[j]
                C += st_r[j] * u * st_m[j]
        if pending_now and on:
            act(k)
        if on:
            m = (C + u * (Pref - Pc[k])) / (u * Pc[k])
            if m < M_MIN or m > M_MAX:
                if stress:
                    pend_rebal = True
                else:
                    act(k)
        ACC['exp'][k] = (u * Sc[k]) if on else 0.0
        eq[k] = (u * Sc[k] + C + u * (Pref - Pc[k])) if on else cash
        if not np.isfinite(eq[k]):
            raise RuntimeError("non-finite equity day %d" % k)
    return dict(eq=eq, breaches=breaches, topups=topups, releases=releases, rolls=rolls, cost=cost_tot,
                rebal_notional=rebal_not, funding=fund_tot)

def run_cell(args):
    cid, assets, theta, A, decs, stress_flag = args
    return cid, _cell(A, assets, theta, decs)


def _cell(A, assets, theta, decs):
    na = len(assets)
    evs = []
    base = []
    stress = []
    for a in assets:
        ev = []
        base.append(sleeve(A[a], theta, False, decs, 1.0 / na, events=ev))
        evs += ev
    for a in assets:
        stress.append(sleeve(A[a], theta, True, decs, 1.0 / na))
    eqb = sum(s["eq"] for s in base)
    eqs = sum(s["eq"] for s in stress)
    rb = np.zeros(A3.N_DAYS)
    rs = np.zeros(A3.N_DAYS)
    rb[S0:END + 1] = eqb[S0:END + 1] / eqb[S0 - 1:END] - 1.0
    rs[S0:END + 1] = eqs[S0:END + 1] / eqs[S0 - 1:END] - 1.0
    res = dict(r=rb, eq=eqb, breaches=sum(s["breaches"] for s in base), switches=sum(s["rolls"] for s in base),
               cost=sum(s["cost"] for s in base), funding=sum(s["funding"] for s in base))
    m = A3.metrics(res)
    m["stress_ann"] = A3.ann(rs[S0:END + 1])
    m["topups"] = int(sum(s["topups"] for s in base))
    m["releases"] = int(sum(s["releases"] for s in base))
    m["rebal_notional"] = float(sum(s["rebal_notional"] for s in base))
    m["hg_ann"] = A3.ann(rb[HG_START:END + 1])
    m["hg_days"] = int(END + 1 - HG_START)
    m["ident_err"] = float(max([abs(e["pre"] - e["cost"] - e["post"]) for e in evs] + [0.0]))
    m["margin_err"] = float(max([abs((e["C"] + e["cost"]) / (e["u"] * e["P"]) - M_TGT) for e in evs] + [0.0]))
    m["n_events"] = len(evs)
    return m


def gates4(outs, B, seed):
    K = len(outs)
    T = A3.threshold(K)
    rng = np.random.default_rng(seed)
    ps = {c: A3.stat_boot(m["rs"], B, rng)[0] for c, m in outs.items()}
    ids = list(outs)
    adj = dict(zip(ids, A3.holm([ps[c] for c in ids])))
    res = {}
    for cid, m in outs.items():
        g = {"G1": bool(m["ann"] >= T), "G2": bool(len(m["sub"]) == 4 and all(v > 0 for v in m["sub"].values())),
             "G3": bool(m["mdd"] >= -0.10), "G4": bool(m["breaches"] == 0), "G5": bool(m["stress_ann"] > 0),
             "G6": bool(adj[cid] <= 0.05), "HG": bool(m["hg_ann"] >= HG_FLOOR)}
        res[cid] = dict(ann=m["ann"], stress_ann=m["stress_ann"], sub=m["sub"], mdd=m["mdd"], breaches=m["breaches"],
                        topups=m["topups"], releases=m["releases"], rebal_notional=m["rebal_notional"],
                        ident_err=m["ident_err"], margin_err=m["margin_err"], n_events=m["n_events"],
                        hg_ann=m["hg_ann"], rolls=m["switches"], cost=m["cost"], funding=m["funding"],
                        p_raw=ps[cid], p_holm=float(adj[cid]), threshold=T, gates=g, all_pass=all(g.values()))
    return res


def evaluate(A, cells, decs, B, seed, pool=None):
    args = [(cid, assets, th, A, decs, False) for cid, assets, th in cells]
    outs = dict(pool.map(run_cell, args)) if pool is not None else dict(run_cell(a) for a in args)
    return gates4(outs, B, seed), outs


def closed_form_tests():
    out = {}
    n = N_DAYS
    def flat(fund=0.0003, price=100.0):
        return dict(So=np.full(n, price), Sc=np.full(n, price), Po=np.full(n, price), Pc=np.full(n, price),
                    Ph=np.full(n, price), Fday=np.full(n, 3 * fund),
                    st_t=(T0 + np.arange(n * 3) // 3 * DAY + (np.arange(n * 3) % 3) * 8 * 3600000).astype(np.int64),
                    st_r=np.full(n * 3, fund), st_m=np.full(n * 3, price))
    # 1: entry at open S0 (flat prices), then hold: E = 1/(1+fee) + funding
    d = flat()
    eq = sleeve(d, 1e-4, False, [S0], 1.0, start=S0, end=S0 + 2)["eq"]
    u = 1.0 / ((200.0) * (1 + FEE))
    e_fill = 1.0 / (1 + FEE) + 2 * 0.0003 * u * 100
    closed1 = e_fill
    out["entry_err"] = float(abs(eq[S0] - closed1))
    closed2 = e_fill + 3 * 0.0003 * u * 100
    out["hold_err"] = float(abs(eq[S0 + 1] - closed2))
    # 2: equity identity across a top-up: E_pre == E_post + cost
    S, P, Cc, uu, Pr = 100.0, 150.0, 60.0, 1.0, 100.0
    A_ = Cc + uu * (Pr - P)
    E_pre = uu * S + Cc + uu * (Pr - P)
    dl, cost = None, None
    dl = (uu * P - A_) / (S + P)
    cost = FEE * abs(dl) * (S + P)
    C_post = A_ + dl * S - cost
    u_post = uu - dl
    E_post = u_post * S + C_post + u_post * (P - P)
    out["topup_identity_err"] = float(abs(E_pre - (E_post + cost)))
    out["topup_delta_neutral_margin_err"] = float(abs((C_post + cost) / (u_post * P) - M_TGT))  # target is pre-cost
    # 3: liquidation formula: breach iff C + u(P - H) <= K*u*H; edge at H* = (C + uP)/(u(1+K))
    Cb, ub, Pb = 100.0, 1.0, 100.0
    Hs = (Cb + ub * Pb) / (ub * (1 + BREACH_K))
    def breach(H):
        return bool(Cb + ub * (Pb - H) <= BREACH_K * ub * H)
    out["liq_breach_above_edge"] = breach(Hs * (1 + 1e-6))
    out["liq_no_breach_below_edge"] = not breach(Hs * (1 - 1e-6))
    # 4: forced top-up (both legs +70% on day S0+1) and release (both legs back on day S0+2)
    n_ = N_DAYS
    fd = flat(0.0003)
    fd["So"] = fd["So"].copy(); fd["Sc"] = fd["Sc"].copy(); fd["Po"] = fd["Po"].copy(); fd["Pc"] = fd["Pc"].copy(); fd["Ph"] = fd["Ph"].copy()
    fd["So"][S0 + 1], fd["Sc"][S0 + 1], fd["Po"][S0 + 1], fd["Pc"][S0 + 1], fd["Ph"][S0 + 1] = 100.0, 170.0, 100.0, 170.0, 170.0
    fd["So"][S0 + 2], fd["Sc"][S0 + 2], fd["Po"][S0 + 2], fd["Pc"][S0 + 2], fd["Ph"][S0 + 2] = 170.0, 100.0, 170.0, 100.0, 170.0
    evs = []
    sleeve(fd, 1e-4, False, [S0], 1.0, start=S0, end=S0 + 2, events=evs)
    out["forced_topup_seen"] = bool(any(e["kind"] == "topup" for e in evs))
    out["forced_release_seen"] = bool(any(e["kind"] == "release" for e in evs))
    out["forced_ident_err"] = float(max([abs(e["pre"] - e["cost"] - e["post"]) for e in evs] + [0.0]))
    out["forced_margin_err"] = float(max([abs((e["C"] + e["cost"]) / (e["u"] * e["P"]) - M_TGT) for e in evs] + [0.0]))
    out["forced_ok"] = bool(out["forced_topup_seen"] and out["forced_release_seen"] and out["forced_ident_err"] < 1e-9 and out["forced_margin_err"] < 1e-9)
    out["closed_form_ok"] = bool(out["entry_err"] < 1e-9 and out["hold_err"] < 1e-9 and out["topup_identity_err"] < 1e-9
                                 and out["topup_delta_neutral_margin_err"] < 1e-9 and out["liq_breach_above_edge"] and out["liq_no_breach_below_edge"] and out["forced_ok"])
    return out


def causality_check(seed):
    A = A3.synth(seed, 0.0002, 0.0001)
    cut = int(np.random.default_rng(seed).integers(300, 1300))
    G = {}
    g = np.random.default_rng(seed + 77)
    for a in A:
        G[a] = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in A[a].items()}
        for k in ("So", "Sc", "Po", "Pc", "Ph"):
            G[a][k][cut + 1:] = g.uniform(1, 2, G[a][k][cut + 1:].shape) * 100
        G[a]["Fday"][cut + 1:] = g.normal(0, 0.01, G[a]["Fday"][cut + 1:].shape)
        fut = (G[a]["st_t"] - T0) // DAY > cut
        G[a]["st_r"] = G[a]["st_r"].copy()
        G[a]["st_r"][fut] = g.normal(0, 0.01, int(fut.sum()))
        G[a]["st_m"] = G[a]["st_m"].copy()
        G[a]["st_m"][fut] = g.uniform(1, 2, int(fut.sum())) * 100
    ok = True
    decs = A3.cal_decisions()
    for cid, assets, th in CELLS:
        for stress in (False, True):
            a = sleeve(A[assets[0]], th, stress, decs, 1.0)["eq"][:cut + 1]
            b = sleeve(G[assets[0]], th, stress, decs, 1.0)["eq"][:cut + 1]
            ok &= bool(np.array_equal(a, b, equal_nan=True))
    return ok


def oracle_seed(args):
    seed, mu, sd, B = args
    A = A3.synth(seed, mu, sd)
    ev, _ = evaluate(A, CELLS, A3.cal_decisions(), B, seed)
    return {c: bool(v["all_pass"]) for c, v in ev.items()}


def selftest(pool, B_oracle, n_seeds):
    chk = closed_form_tests()
    chk["causality_all"] = all(causality_check(s) for s in range(5))
    if not (chk["closed_form_ok"] and chk["causality_all"]):  # no oracle attempt is spent on a failing pre-test
        chk.update(oracle_skipped=True, oracle_ok=False, null_ok=False, all_ok=False, oracle_B=B_oracle, oracle_seeds=n_seeds)
        return chk
    planted = list(pool.map(oracle_seed, [(s, 0.0002, 0.0001, B_oracle) for s in range(n_seeds)]))
    null = list(pool.map(oracle_seed, [(s + 1000, 0.0, 0.00015, B_oracle) for s in range(n_seeds)]))
    chk["oracle_C1_pass_rate"] = float(np.mean([p["C1"] for p in planted]))
    chk["null_any_pass_rate"] = float(np.mean([any(v.values()) for v in null]))
    chk["oracle_ok"] = chk["oracle_C1_pass_rate"] >= 0.80
    chk["null_ok"] = chk["null_any_pass_rate"] <= 0.10
    chk["all_ok"] = bool(chk["closed_form_ok"] and chk["causality_all"] and chk["oracle_ok"] and chk["null_ok"])
    chk["oracle_B"] = B_oracle
    chk["oracle_seeds"] = n_seeds
    return chk


def real_run(args, pool):
    qa = json.load(open(os.path.join(args.data, "A3_qa.json")))
    A = A3.load_real(args.data)
    decs = A3.cal_decisions()
    ev, outs = evaluate(A, CELLS, decs, args.B, 20261223, pool)
    rob = {}
    for cid, assets, th in CELLS:
        full = _cell(A, assets, th, decs)
        r_full = full["rs"]  # indices relative to S0
        phases = []
        for ph in range(90):
            phases.append(A3.ann(_cell(A, assets, th, A3.phase_decisions(ph))["rs"]))
        starts = [A3.ann(r_full[s - S0:]) for s in range(S0, S0 + 365)]
        loyo = {y: A3.ann(np.delete(r_full, np.arange(a - S0, b - S0 + 1))) for y, (a, b) in A3.SUBS.items()}
        rob[cid] = dict(phase_ann_min=float(min(phases)), phase_ann_median=float(np.median(phases)),
                        phase_ann_max=float(max(phases)),
                        phase_share_ge_T=float(np.mean(np.array(phases) >= A3.threshold(len(CELLS)))),
                        start_date_ann_min=float(min(starts)), start_date_ann_median=float(np.median(starts)),
                        loyo_ann=loyo)
    reg = np.load(os.path.join(args.data, "A3_btc_regime.npz"))
    c = reg["c"]
    sma = np.full(len(c), np.nan)
    cs = np.concatenate([[0.0], np.cumsum(c)])
    sma[199:] = (cs[200:] - cs[:len(c) - 199]) / 200.0
    slope = np.full(len(c), np.nan)
    slope[219:] = sma[219:] - sma[199:len(c) - 20]
    lab_reg = np.where(np.isfinite(slope), np.where((c > sma) & (slope > 0), 0, np.where((c < sma) & (slope < 0), 1, 2)), -1)
    labs = lab_reg[A3.day_idx(2020, 1, 1) + 365:A3.day_idx(2020, 1, 1) + 365 + N_DAYS]
    regime = {}
    for cid, assets, th in CELLS:
        rr = outs[cid]["rs"]
        lp = labs[S0 - 1:END]
        regime[cid] = {name: dict(days=int((lp == j).sum()), sum_ret=float(rr[lp == j].sum()))
                       for j, name in ((0, "bull"), (1, "bear"), (2, "sideways"))}
    funding = {}
    for sym in ("BTC", "ETH"):
        F = A[sym]["Fday"]
        funding[sym] = {y: dict(mean=float(F[a:b + 1].mean()), median=float(np.median(F[a:b + 1])),
                                share_pos=float(np.mean(F[a:b + 1] > 0)))
                        for y, (a, b) in (("2020", (0, 365)), ("2021", (366, 730)), ("2022", (731, 1095)), ("2023", (1096, 1399)))}
    for cid in ev:
        pass
    return dict(K=len(CELLS), threshold=A3.threshold(len(CELLS)), cells=ev, robustness=rob, regime=regime,
                funding_by_year=funding, data_qa=qa)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--oracle_B", type=int, default=1000000)
    ap.add_argument("--oracle_seeds", type=int, default=50)
    ap.add_argument("--B", type=int, default=1000000)
    ap.add_argument("--selftest_only", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    workers = os.cpu_count() or 1
    print("workers", workers, flush=True)
    with Pool(workers) as pool:
        st = selftest(pool, args.oracle_B, args.oracle_seeds)
        json.dump(st, open(os.path.join(args.out, "selftest.json"), "w"), indent=1)
        print("selftest", json.dumps(st), flush=True)
        if not st["all_ok"]:
            print("SELFTEST FAILED: no real-data result produced", flush=True)
            sys.exit(2)
        if args.selftest_only:
            return
        if args.data is None:
            raise SystemExit("--data required")
        res = real_run(args, pool)
    res["selftest"] = st
    json.dump(res, open(os.path.join(args.out, "L1A4_results.json"), "w"), indent=1, default=str)
    print("round_pass", any(v["all_pass"] for v in res["cells"].values()), flush=True)


if __name__ == "__main__":
    main()
