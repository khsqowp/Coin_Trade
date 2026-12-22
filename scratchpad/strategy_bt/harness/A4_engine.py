#!/usr/bin/env python3
"""A4 engine (PREREG_COIN_L1_A4_20261223.md). Reuses A3_engine helpers (data, bootstrap, Holm, metrics, synth).
Sleeve state per asset: units u, perp account C, reference P_ref, flat cash. Equity E = u*S + C + u*(P_ref - P) when on, cash when flat."""
import argparse, json, os, sys
import numpy as np
from multiprocessing import Pool
import A3_engine as A3

S0, END, T0, DAY, N_DAYS, LB = A3.S0, A3.END, A3.T0, A3.DAY, A3.N_DAYS, A3.LB
FEE, FEE_S = 6e-4, 12e-4
M_MIN, M_MAX, M_TGT = 0.60, 1.60, 1.00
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
                cost_tot += cost_x
                cash = E_open - cost_x
                u, C, Pref, on = 0.0, 0.0, 0.0, False
            if switch_now:
                u = cash / ((So[k] + Po[k]) * (1 + fee))
                C = u * Po[k]
                Pref = Po[k]
                cost_tot += fee * u * (So[k] + Po[k])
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
