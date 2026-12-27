#!/usr/bin/env python3
"""V57 runner (TRAIN only, dates <= 2018-10-26). Spec: docs/research/V57_PREREG_us_volmanaged_leverage.md"""
import hashlib, json, os, sys
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

TD = os.environ.get("TRADING_DATA_DIR", "")
YAHOO = os.path.join(TD, "external/equities/us/yahoo_daily_us_etf.parquet")
FF = os.path.join(TD, "external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv")
OUT = os.path.join(TD, "v57_us_volmanaged")
PREREG = "docs/research/V57_PREREG_us_volmanaged_leverage.md"
CUT = pd.Timestamp("2018-10-26")
I0 = 252            # burn-in sessions
S = I0 - 1          # evaluation start (entry-cost day)
C_BASE, C_STRESS = 0.0010, 0.0020
S_BASE, S_STRESS = 0.0050, 0.0100
EXP = {"SPY": 0.000945 / 252, "TLT": 0.0015 / 252}
BOOT_B, BOOT_L, SEED = 2000, 20, 20261227
H1_END = pd.Timestamp("2010-12-31")
BEAR = (pd.Timestamp("2007-10-01"), pd.Timestamp("2009-06-30"))
N_LIST, TV_A, L_A = [20, 63], [0.10, 0.12, 0.15, 0.18, 0.22], [1.0, 1.5]
TV_B = [0.08, 0.10, 0.12, 0.15]


def simulate(E, R, exp_d, rf, c, s):
    """E: T x K exposure applied to return of the same day. Cost on day t = c*|E[t+1]-E[t]|."""
    tot = E.sum(1)
    pnl = (E * (R - exp_d)).sum(1) + (1.0 - tot) * rf - np.maximum(tot - 1.0, 0.0) * (s / 252.0)
    dE = np.abs(np.diff(E, axis=0)).sum(1)
    return pnl - c * np.append(dE, 0.0)


def selftest():
    rng = np.random.default_rng(1)
    T = 50
    r = rng.normal(0, 0.01, (T, 1))
    p = simulate(np.ones((T, 1)), r, np.zeros(1), np.zeros(T), 0.0, 0.0)
    assert np.allclose(p, r[:, 0]), "B&H identity"
    E2 = np.zeros((T, 1)); E2[10:, 0] = 1.0
    p2 = simulate(E2, r, np.zeros(1), np.zeros(T), 0.001, 0.0)
    assert abs(p2[9] + 0.001) < 1e-12, "trade cost charged on day before change"
    rf = np.full(T, 0.0004)
    p3 = simulate(np.full((T, 1), 2.0), r, np.zeros(1), rf, 0.0, 0.01)
    assert np.allclose(p3, 2 * r[:, 0] - 1.0 * rf - 0.01 / 252), "leverage financing"
    dec = np.zeros(T); dec[5:] = 1.0
    E = np.zeros(T); E[2:] = dec[:-2]
    assert E[6] == 0 and E[7] == 1, "1-day fill delay after decision"
    print("selftest ok")


def load_prices():
    ftype = pq.read_schema(YAHOO).field("date").type
    if pa.types.is_timestamp(ftype):
        ts = CUT.tz_localize(ftype.tz) if getattr(ftype, "tz", None) else CUT
        flt = [("date", "<=", pa.scalar(ts.to_pydatetime(), type=ftype))]
    elif pa.types.is_string(ftype):
        flt = [("date", "<=", "2018-10-26")]
    else:
        raise SystemExit(f"unexpected date type {ftype}")
    t = pq.read_table(YAHOO, columns=["ticker", "date", "adj_close"], filters=flt).to_pandas()
    d = pd.to_datetime(t["date"])
    if getattr(d.dt, "tz", None) is not None:
        d = d.dt.tz_localize(None)
    t = t.assign(date=d)
    t = t[(t["date"] <= CUT) & t["ticker"].isin(["SPY", "TLT", "SSO"])]
    return t.pivot_table(index="date", columns="ticker", values="adj_close", aggfunc="last").sort_index()


def load_rf():
    lines = open(FF, encoding="utf-8", errors="replace").read().splitlines()
    h = next(i for i, l in enumerate(lines) if l.replace(" ", "").startswith(",Mkt-RF"))
    k = [c.strip() for c in lines[h].split(",")].index("RF")
    rows = []
    for l in lines[h + 1:]:
        p = [x.strip() for x in l.split(",")]
        if len(p) > k and len(p[0]) == 8 and p[0].isdigit():
            rows.append((pd.to_datetime(p[0], format="%Y%m%d"), float(p[k]) / 100.0))
        elif rows:
            break
    rf = pd.Series(dict(rows)).sort_index()
    return rf[rf.index <= CUT]


def band_decisions(sig, tv, L, T):
    h = np.zeros(T); prev = 0.0
    for t in range(I0, T):
        w = min(L, tv / sig[t]) if sig[t] > 0 else L
        if abs(w - prev) >= 0.10:
            prev = w
        h[t] = prev
    return h


def decisions_B(spy_p, tlt_p, spy_r, tlt_r, dates, tv, T):
    Rm = np.column_stack([spy_r, tlt_r])
    months = np.asarray(dates.to_period("M"))
    dec = {}
    for m in range(I0, T - 1):
        if months[m] == months[m + 1]:
            continue
        elig = np.array([spy_p[m] > spy_p[m - 209:m + 1].mean(), tlt_p[m] > tlt_p[m - 209:m + 1].mean()])
        if not elig.any():
            dec[m] = np.zeros(2); continue
        W = Rm[m - 62:m + 1]
        sig = W.std(axis=0, ddof=1) * np.sqrt(252)
        iv = np.where(elig, 1.0 / sig, 0.0)
        w = iv / iv.sum()
        sp = np.sqrt(w @ (np.cov(W.T, ddof=1) * 252) @ w)
        dec[m] = (min(1.0, tv / sp) if sp > 0 else 1.0) * w
    hold = np.zeros((T, 2)); cur = np.zeros(2)
    for t in range(T):
        if t in dec:
            cur = dec[t]
        hold[t] = cur
    E = np.zeros((T, 2)); E[2:] = hold[:-2]
    return E


def window_stats(pnl, E, rf, D):
    eq = np.cumprod(1.0 + pnl)
    yrs = len(pnl) / 252.0
    ex = pnl - rf
    sd = ex.std(ddof=1)
    return dict(cagr=float(eq[-1] ** (1 / yrs) - 1),
                mdd=float((eq / np.maximum.accumulate(eq) - 1).min()),
                sharpe=float(ex.mean() / sd * np.sqrt(252)) if sd > 0 else 0.0,
                turnover=float(np.abs(np.diff(E, axis=0)).sum() / yrs),
                exposure=float(E.sum(1).mean()))


def bear_dd(pnl, D):
    m = np.asarray((D >= BEAR[0]) & (D <= BEAR[1]))
    eq = np.cumprod(1.0 + pnl[m])
    return float((eq / np.maximum.accumulate(eq) - 1).min())


def sideways(E, spy_r, dates, mask):
    yrs = np.asarray(dates.year)
    dE = np.append(np.abs(np.diff(E, axis=0)).sum(1), 0.0)
    vals = []
    for y in np.unique(yrs[mask]):
        mm = mask & (yrs == y)
        tot = np.prod(1 + spy_r[mm]) - 1
        if -0.05 <= tot <= 0.05:
            vals.append(dE[mm].sum())
    return (float(np.mean(vals)) if vals else float("nan")), len(vals)


def boot_p(d):
    """Stationary block bootstrap; one-sided p = share of bootstrap means <= 0."""
    rng = np.random.default_rng(SEED)
    n = len(d); t = np.arange(n)
    flag = rng.random((BOOT_B, n)) < (1.0 / BOOT_L); flag[:, 0] = True
    starts = rng.integers(0, n, size=(BOOT_B, n))
    last = np.maximum.accumulate(np.where(flag, t, 0), axis=1)
    idx = (np.take_along_axis(starts, last, axis=1) + (t - last)) % n
    return float((d[idx].mean(axis=1) <= 0).mean())


def holm(ps):
    ps = np.asarray(ps, float); K = len(ps); o = np.argsort(ps); adj = np.empty(K); run = 0.0
    for rank, i in enumerate(o):
        run = max(run, min(1.0, (K - rank) * ps[i])); adj[i] = run
    return adj


def evaluate(pnl, E, pnl_spy, E_spy, stress, dates, rf, spy_r, s0):
    sl = slice(s0, None); D = dates[sl]
    h1 = np.asarray(D <= H1_END); h2 = ~h1
    p, q = pnl[sl], pnl_spy[sl]
    mask = np.zeros(len(dates), bool); mask[s0:] = True
    out = dict(full=window_stats(p, E[sl], rf[sl], D), spy=window_stats(q, E_spy[sl], rf[sl], D))
    out["h1"] = window_stats(p[h1], E[sl][h1], rf[sl][h1], D[h1])
    out["h2"] = window_stats(p[h2], E[sl][h2], rf[sl][h2], D[h2])
    out["h1_spy"] = window_stats(q[h1], E_spy[sl][h1], rf[sl][h1], D[h1])
    out["h2_spy"] = window_stats(q[h2], E_spy[sl][h2], rf[sl][h2], D[h2])
    out["bear"] = dict(cell=bear_dd(p, D), spy=bear_dd(q, D))
    out["sideways_to"], out["sideways_n"] = sideways(E, spy_r, dates, mask)
    out["stress_cagr"] = window_stats(stress[sl], E[sl], rf[sl], D)["cagr"]
    dd = np.log1p(p) - np.log1p(q)
    out["p_full"], out["p_h1"], out["p_h2"] = boot_p(dd), boot_p(dd[h1]), boot_p(dd[h2])
    return out


def gates_A_or_B(o, holm_p):
    f, s = o["full"], o["spy"]
    P1 = (f["cagr"] - s["cagr"] > 0) and (o["h1"]["cagr"] - o["h1_spy"]["cagr"] > 0) and (o["h2"]["cagr"] - o["h2_spy"]["cagr"] > 0)
    P2 = (-f["mdd"] < -s["mdd"]) and (o["bear"]["cell"] - o["bear"]["spy"] >= 0.05)
    P3 = (holm_p <= 0.05) and (o["p_h1"] <= 0.05) and (o["p_h2"] <= 0.05)
    P4 = (o["stress_cagr"] - s["cagr"] > 0)
    P5 = (not np.isnan(o["sideways_to"])) and o["sideways_to"] <= 1.0 and f["turnover"] <= 4.0
    return dict(P1=bool(P1), P2=bool(P2), P3=bool(P3), P4=bool(P4), P5=bool(P5), PASS=bool(P1 and P2 and P3 and P4 and P5))


def walk_forward(cells, E_bh, pnl_spy_full, dates, T):
    """Yearly re-selection from 2005 using only sessions before each year (base-cost pnl)."""
    E_wf = np.zeros((T, 1)); log = []
    years = np.asarray(dates.year)
    for Y in range(2005, 2019):
        yidx = np.where(years == Y)[0]
        if len(yidx) == 0:
            continue
        sY = yidx[0]
        eY = np.where(years == Y + 1)[0]
        eY = eY[0] if len(eY) else T
        past = slice(S, sY)
        mdd_spy = abs(window_stats(pnl_spy_full[past], E_bh[past], np.zeros(sY - S), dates[past])["mdd"])
        best, best_obj = None, -np.inf
        for name, c in cells.items():
            pk = c["pnl"][past]
            mdd = abs(window_stats(pk, c["E"][past], np.zeros(sY - S), dates[past])["mdd"])
            obj = float(np.sum(np.log1p(pk)))
            if mdd <= mdd_spy and obj > best_obj:
                best, best_obj = name, obj
        src = cells[best]["E"] if best else E_bh
        E_wf[sY:eY, 0] = src[sY:eY, 0]
        log.append((int(Y), best or "SPY_BH"))
    return E_wf, log


def main():
    if "--selftest" in sys.argv:
        selftest(); return
    selftest()
    px = load_prices(); rf_s = load_rf()
    idx = px[["SPY", "TLT"]].dropna().index.intersection(rf_s.index).sort_values()
    idx = idx[idx <= CUT]
    P = px.reindex(idx)
    R = P.pct_change(fill_method=None).fillna(0.0)
    dates = pd.DatetimeIndex(idx); T = len(dates)
    assert dates.max() <= CUT
    rf = rf_s.reindex(idx).values
    spy_r, tlt_r, sso_r = R["SPY"].values, R["TLT"].values, R["SSO"].values
    spy_p, tlt_p = P["SPY"].values, P["TLT"].values
    sso_first = int(np.argmax(P["SSO"].notna().values))
    print(f"sessions {T} from {dates[0].date()} to {dates[-1].date()} (cutoff {CUT.date()}); SSO first {dates[sso_first].date()}")

    E_bh = np.zeros((T, 1)); E_bh[I0 + 2:, 0] = 1.0
    pnl_spy = simulate(E_bh, spy_r[:, None], np.array([EXP["SPY"]]), rf, C_BASE, S_BASE)
    spy_stress = simulate(E_bh, spy_r[:, None], np.array([EXP["SPY"]]), rf, C_STRESS, S_STRESS)

    cells = {}
    for N in N_LIST:
        sig = pd.Series(spy_r).rolling(N).std(ddof=1).values * np.sqrt(252)
        for tv in TV_A:
            for L in L_A:
                h = band_decisions(sig, tv, L, T)
                E = np.zeros((T, 1)); E[2:, 0] = h[:-2]
                cells[f"A_N{N}_tv{tv:.2f}_L{L:.1f}"] = dict(family="A", E=E, R=spy_r[:, None], exp=np.array([EXP["SPY"]]))
    for tv in TV_B:
        E = decisions_B(spy_p, tlt_p, spy_r, tlt_r, dates, tv, T)
        cells[f"B_tv{tv:.2f}"] = dict(family="B", E=E, R=np.column_stack([spy_r, tlt_r]),
                                      exp=np.array([EXP["SPY"], EXP["TLT"]]))
    for name, c in cells.items():
        c["pnl"] = simulate(c["E"], c["R"], c["exp"], rf, C_BASE, S_BASE)
        c["stress"] = simulate(c["E"], c["R"], c["exp"], rf, C_STRESS, S_STRESS)

    res = {}
    for name, c in cells.items():
        res[name] = evaluate(c["pnl"], c["E"], pnl_spy, E_bh, c["stress"], dates, rf, spy_r, S)
    for fam in ["A", "B"]:
        names = [k for k in cells if cells[k]["family"] == fam]
        adj = holm([res[k]["p_full"] for k in names])
        for k, a in zip(names, adj):
            res[k]["holm_p"] = float(a)
            res[k]["gates"] = gates_A_or_B(res[k], a)

    E_wf, wf_log = walk_forward(cells, E_bh, pnl_spy, dates, T)
    S_WF = int(np.where(np.asarray(dates.year) == 2005)[0][0]) - 1
    pnl_wf = simulate(E_wf, spy_r[:, None], np.array([EXP["SPY"]]), rf, C_BASE, S_BASE)
    wf = evaluate(pnl_wf, E_wf, pnl_spy, E_bh, pnl_wf, dates, rf, spy_r, S_WF)
    P6 = bool(wf["full"]["cagr"] > wf["spy"]["cagr"] and -wf["full"]["mdd"] < -wf["spy"]["mdd"]
              and wf["h1"]["cagr"] > wf["h1_spy"]["cagr"] and wf["h2"]["cagr"] > wf["h2_spy"]["cagr"]
              and wf["bear"]["cell"] - wf["bear"]["spy"] >= 0.05)
    # real-instrument robustness: SSO at 2x, weight y = e/2, no financing (embedded in SSO price)
    s0 = max(sso_first + 1, S_WF)
    E_sso = E_wf / 2.0
    pnl_sso = simulate(E_sso, sso_r[:, None], np.zeros(1), rf, C_BASE, 0.0)
    sso = dict(cell=window_stats(pnl_sso[s0:], E_sso[s0:], rf[s0:], dates[s0:]),
               spy=window_stats(pnl_spy[s0:], E_bh[s0:], rf[s0:], dates[s0:]),
               start=str(dates[s0].date()))

    os.makedirs(OUT, exist_ok=True)
    summary = dict(
        runner_sha256=hashlib.sha256(open(__file__, "rb").read()).hexdigest(),
        prereg_sha256=hashlib.sha256(open(os.path.join(os.getcwd(), PREREG), "rb").read()).hexdigest(),
        sessions=T, first=str(dates[0].date()), last=str(dates[-1].date()),
        spy_full=res[next(iter(cells))]["spy"], wf_log=wf_log, wf=wf, wf_P6=P6, sso_check=sso,
        cells={k: res[k] for k in cells},
    )
    with open(os.path.join(OUT, "V57_results.json"), "w") as fh:
        json.dump(summary, fh, indent=1, default=float)
    print("SPY B&H base:", {k: round(v, 4) for k, v in res[next(iter(cells))]["spy"].items()})
    print(f"{'cell':26s} {'cagr':>7s} {'dCAGR':>7s} {'mdd':>7s} {'mddSPY':>7s} {'bearD':>6s} {'holm':>5s} {'pH1':>5s} {'pH2':>5s} {'strCAGR':>7s} {'turn':>6s} {'side':>5s}  gates")
    for k in cells:
        o = res[k]; f = o["full"]; sp = o["spy"]; g = o["gates"]
        print(f"{k:26s} {f['cagr']:7.4f} {f['cagr']-sp['cagr']:7.4f} {f['mdd']:7.3f} {sp['mdd']:7.3f} {o['bear']['cell']-o['bear']['spy']:6.3f} "
              f"{o['holm_p']:5.2f} {o['p_h1']:5.2f} {o['p_h2']:5.2f} {o['stress_cagr']:7.4f} {f['turnover']:6.2f} {o['sideways_to']:5.2f}  "
              + "".join(str(int(g[x])) for x in ["P1", "P2", "P3", "P4", "P5"]) + (" PASS" if g["PASS"] else ""))
    print("WF log:", wf_log)
    print("WF OOS 2005-2018:", {k: round(v, 4) for k, v in wf["full"].items()}, "SPY", {k: round(v, 4) for k, v in wf["spy"].items()})
    print("WF P6:", P6, "bear cell/spy", round(wf["bear"]["cell"], 3), round(wf["bear"]["spy"], 3))
    print("SSO check from", sso["start"], "cell", {k: round(v, 4) for k, v in sso["cell"].items()}, "spy", {k: round(v, 4) for k, v in sso["spy"].items()})


if __name__ == "__main__":
    main()
