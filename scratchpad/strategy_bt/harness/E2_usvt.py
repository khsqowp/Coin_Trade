#!/usr/bin/env python3
"""E2 property test: volatility-target and drawdown-scaled SPY exposure.
Spec: PREREG_E2_USVT_20261223.md. Modes: selftest | mde | full.
Exit: 0 ok, 2 oracle gate fail (no real read), 3 ABORT (date cut, NaN, empty), 1 other error."""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

START = pd.Timestamp("2002-07-30")
CUT = pd.Timestamp("2018-10-26")
BURN = 252
ANN = 252
COST, COST_STRESS = 0.0005, 0.0010
BAND = 0.10
MAX_CHG_YR = 24.0
X_PP = {
    "('V', 20, 0.15)": 20,
    "('V', 20, 0.2)": 17,
    "('V', 63, 0.15)": 19,
    "('V', 63, 0.2)": 16,
    "('D', 126, 0.25)": 25,
    "('D', 126, 0.4)": 20,
    "('D', 252, 0.25)": 27,
    "('D', 252, 0.4)": 21,
}  # pp; ceil of clustered MDE_80, PREREG section 4

SEED = 20261223
B_REAL, B_ORACLE, N_ORACLE, N_MDE = 2000, 500, 200, 300
Z_80 = 1.645 + 0.842
CELLS = [("V", 20, 0.15), ("V", 20, 0.20), ("V", 63, 0.15), ("V", 63, 0.20),
         ("D", 126, 0.25), ("D", 126, 0.40), ("D", 252, 0.25), ("D", 252, 0.40)]
YAHOO = "yahoo_daily_us_etf.parquet"
FF = "F-F_Research_Data_Factors_daily.csv"


def guard(dates):
    d = pd.DatetimeIndex(dates)
    if len(d) and d.max() > CUT:
        raise RuntimeError(f"date cut breached: {d.max().date()}")
    return d


def load_rf(path):
    rows = []
    with open(path) as fh:
        for line in fh:
            parts = [q.strip() for q in line.split(",")]
            if len(parts) < 5 or len(parts[0]) != 8 or not parts[0].isdigit():
                continue
            d = pd.Timestamp(parts[0])
            if d > CUT:
                break
            rf = float(parts[4])
            if rf <= -99:
                continue
            rows.append((d, rf / 100.0))
    return pd.Series(dict(rows), dtype=float).sort_index()


def load_real(inp):
    px = pd.read_parquet(os.path.join(inp, YAHOO), columns=["ticker", "date", "adj_close"],
                         filters=[("date", ">=", START.to_pydatetime()), ("date", "<=", CUT.to_pydatetime()), ("ticker", "==", "SPY")])
    guard(px["date"])
    s = px.set_index("date")["adj_close"].sort_index().dropna()
    df = s.to_frame("p").join(load_rf(os.path.join(inp, FF)).rename("rf"), how="inner").dropna()
    guard(df.index)
    if df.index.min() < START:
        raise RuntimeError(f"start before DEV window: {df.index.min().date()}")
    return df.index, df["p"].to_numpy(float), df["rf"].to_numpy(float)


def simple_ret(p):
    return np.concatenate(([np.nan], p[1:] / p[:-1] - 1.0))


def target_vol(p, L, T):
    sd = pd.Series(simple_ret(p)).rolling(L, min_periods=L).std(ddof=1).to_numpy() * np.sqrt(ANN)
    tgt = np.ones(len(p))
    ok = np.isfinite(sd) & (sd > 0)
    tgt[ok] = np.minimum(1.0, T / sd[ok])
    return tgt


def target_dd(p, W, S):
    peak = pd.Series(p).rolling(W, min_periods=1).max().to_numpy()
    return np.clip(1.0 - np.abs(p / peak - 1.0) / S, 0.0, 1.0)


def target_for(cell, p):
    kind, a, b = cell
    return target_vol(p, a, b) if kind == "V" else target_dd(p, a, b)


def band_path(tgt):
    """Held weight: re-set to the target only when |target - held| > BAND (no-trade band)."""
    w = np.empty(len(tgt))
    cur = 1.0
    for i, g in enumerate(tgt):
        if abs(g - cur) > BAND:
            cur = g
        w[i] = cur
    return w


def earn(w, rx, rf, cost):
    """Weight w_t set at close t earns the return of session t+1 (rx, rf already shifted)."""
    turn = np.abs(np.diff(w, prepend=1.0))
    return w * rx + (1.0 - w) * rf - cost * turn, turn


def depth(r):
    eq = np.concatenate(([1.0], np.cumprod(1.0 + r)))
    return float(1.0 - np.min(eq / np.maximum.accumulate(eq)))


def cagr(r):
    return float(np.prod(1.0 + r) ** (ANN / len(r)) - 1.0)


def evaluate(cell, p, rf, cost=COST):
    """Decisions at t in [BURN, n-2]; returns earned on t+1. Returns (w, r, rx_bh)."""
    n = len(p)
    w_full = band_path(target_for(cell, p))
    d = np.arange(BURN, n - 1)
    rx = simple_ret(p)[d + 1]
    r, _ = earn(w_full[d], rx, rf[d + 1], cost)
    return w_full[d], r, rx


def changes_per_year(w):
    return float(np.sum(np.abs(np.diff(w, prepend=1.0)) > 1e-12) / (len(w) / ANN))


def holm(pv):
    pv = np.asarray(pv, float)
    m = len(pv)
    order = np.argsort(pv)
    adj = np.empty(m)
    run = 0.0
    for k, i in enumerate(order):
        run = max(run, (m - k) * pv[i])
        adj[i] = min(1.0, run)
    return adj


def gate(cell, p, rf, B, seed, x_pp=None):
    """Per-cell gates P1-P4 and circular-shift p-value on the drawdown reduction (vs buy and hold)."""
    x = X_PP[str(cell)] if x_pp is None else x_pp
    w, r, rx = evaluate(cell, p, rf)
    _, rs, _ = evaluate(cell, p, rf, COST_STRESS)
    c_bh, d_bh = cagr(rx), depth(rx)
    red = d_bh - depth(r)
    red_s = d_bh - depth(rs)
    m = len(w)
    rng = np.random.default_rng(seed)
    js = rng.integers(63, m - 63, size=B)
    rf_e = rf[BURN + 1:]
    null = np.array([d_bh - depth(earn(np.roll(w, -int(j)), rx, rf_e, COST)[0]) for j in js])
    pv = (1.0 + np.sum(null >= red)) / (1.0 + B)
    out = dict(cagr_bh=c_bh, depth_bh=d_bh, cagr=cagr(r), depth=depth(r), red_pp=100 * red,
               cagr_stress=cagr(rs), red_stress_pp=100 * red_s, chg_yr=changes_per_year(w), p_shift=float(pv))
    out["P1_return"] = bool(out["cagr"] >= 0.90 * c_bh)
    out["P2_dd"] = bool(100 * red >= x)
    out["P3_trades"] = bool(out["chg_yr"] <= MAX_CHG_YR)
    out["P4_stress"] = bool(out["cagr_stress"] >= 0.90 * c_bh and 100 * red_s >= x)
    out["pass_gates"] = bool(out["P1_return"] and out["P2_dd"] and out["P3_trades"] and out["P4_stress"])
    return out


def garch_path(n, rng, clustered):
    """Daily simple returns, mean 0.03%, sd 1% unconditional, t(5) shocks. clustered: GARCH(1,1) a=0.08 b=0.90."""
    mu, s2u = 0.0003, 1e-4
    z = rng.standard_t(5, n) / np.sqrt(5.0 / 3.0)
    sig = np.full(n, np.sqrt(s2u))
    if clustered:
        a, b = 0.08, 0.90
        om = s2u * (1 - a - b)
        s2 = s2u
        for t in range(n):
            sig[t] = np.sqrt(s2)
            e = sig[t] * z[t]
            s2 = om + a * e * e + b * s2
    r = mu + sig * z
    p = 100.0 * np.cumprod(np.concatenate(([1.0], 1.0 + r[1:])))
    return p, sig


def oracle_target(sig, T):
    sig_next = np.concatenate((sig[1:], [sig[-1]]))
    return np.minimum(1.0, T / (sig_next * np.sqrt(ANN)))


def selftest():
    rng = np.random.default_rng(SEED)
    p = 100.0 * np.cumprod(1.0 + rng.normal(0, 0.01, 600))
    v = target_vol(p, 20, 0.15)
    r = simple_ret(p)
    k = 400
    sd = np.std(r[k - 19:k + 1], ddof=1) * np.sqrt(ANN)
    assert abs(v[k] - min(1.0, 0.15 / sd)) < 1e-12, "vol window"
    p2 = p.copy()
    p2[450:] *= 1.37
    for cell in CELLS:
        a, b = target_for(cell, p)[:450], target_for(cell, p2)[:450]
        assert np.allclose(a, b, atol=1e-12), f"causality {cell}"
    w = np.array([1.0, 0.0, 0.0])
    r_out, _ = earn(w, np.array([0.1, 0.2, 0.3]), np.zeros(3), 0.0)
    assert np.allclose(r_out, [0.1, 0.0, 0.0]), "earn alignment"
    fx = np.concatenate([np.linspace(60, 100, 300), np.linspace(100, 60, 60), np.linspace(60, 100, 200)])
    tr = 359
    assert abs(fx[tr] - 60.0) < 1e-12, "fixture trough"
    for S in (0.25, 0.40):
        assert abs(target_dd(fx, 10**6, S)[tr] - max(0.0, 1.0 - 0.40 / S)) < 1e-12, "dd analytic"
    try:
        guard(pd.DatetimeIndex(["2018-10-25", "2018-10-29"]))
        raise AssertionError("guard missed")
    except RuntimeError:
        pass
    assert np.allclose(holm([0.01, 0.04]), [0.02, 0.04]), "holm"
    return True


def oracle_gate(log):
    rng = np.random.default_rng(SEED + 1)
    rec = {}
    for cell in [c for c in CELLS if c[0] == "V"]:
        red_r, red_o = [], []
        for _ in range(N_ORACLE):
            p, sig = garch_path(4343, rng, True)
            rf = np.zeros(len(p))
            w, r, rx = evaluate(cell, p, rf)
            wo = band_path(oracle_target(sig, cell[2]))[BURN:len(p) - 1]
            ro, _ = earn(wo, rx, rf[BURN + 1:], COST)
            red_r.append(depth(rx) - depth(r))
            red_o.append(depth(rx) - depth(ro))
        rec[str(cell)] = float(np.mean(red_r) / np.mean(red_o))
    log["oracle_recovery"] = rec
    log["ok_recovery"] = bool(all(v >= 0.80 for v in rec.values()))
    false_pass = 0
    for _ in range(N_ORACLE):
        p, _ = garch_path(4343, rng, False)
        rf = np.zeros(len(p))
        hits = [gate(c, p, rf, B_ORACLE, int(rng.integers(1 << 30)))["pass_gates"] for c in CELLS]
        false_pass += int(any(hits))
    log["null_false_pass"] = false_pass / N_ORACLE
    log["ok_null"] = bool(log["null_false_pass"] <= 0.10)
    return log["ok_recovery"] and log["ok_null"]


def mde(log):
    """Synthetic only. MDE_80 = (z_.05 + z_.80) * SD across paths of the drawdown reduction (pp) and of the CAGR gap (pp).
    Two nulls: i.i.d. returns and GARCH(1,1) clustering (the clustered null is the one used to set X)."""
    for clustered, seed, tag in ((False, SEED + 2, "iid"), (True, SEED + 3, "clustered")):
        rng = np.random.default_rng(seed)
        dd = {str(c): [] for c in CELLS}
        dc = {str(c): [] for c in CELLS}
        for _ in range(N_MDE):
            p, _ = garch_path(4343, rng, clustered)
            rf = np.zeros(len(p))
            for c in CELLS:
                w, r, rx = evaluate(c, p, rf)
                dd[str(c)].append(100 * (depth(rx) - depth(r)))
                dc[str(c)].append(100 * (cagr(r) - cagr(rx)))
        log[f"mde_dd_pp_{tag}"] = {k: float(Z_80 * np.std(v, ddof=1)) for k, v in dd.items()}
        log[f"mde_cagr_pp_{tag}"] = {k: float(Z_80 * np.std(v, ddof=1)) for k, v in dc.items()}
        log[f"mean_dd_pp_{tag}"] = {k: float(np.mean(v)) for k, v in dd.items()}
        log[f"mean_cagr_gap_pp_{tag}"] = {k: float(np.mean(v)) for k, v in dc.items()}
    return log


def full(inp, out):
    log = {"selftest": "PASS" if selftest() else "FAIL"}
    ok = oracle_gate(log)
    log["oracle"] = "PASS" if ok else "FAIL"
    with open(os.path.join(out, "E2_oracle.json"), "w") as fh:
        json.dump(log, fh, indent=1)
    if not ok:
        print("ORACLE_FAIL", json.dumps(log))
        return 2
    idx, p, rf = load_real(inp)
    rows, pvals = [], []
    for i, c in enumerate(CELLS):
        g = gate(c, p, rf, B_REAL, SEED + 10 + i)
        g["cell"] = str(c)
        g["x_pp"] = X_PP[str(c)]
        rows.append(g)
        pvals.append(g["p_shift"])
    adj = holm(pvals)
    for g, a in zip(rows, adj):
        g["holm_p"] = float(a)
        g["verdict"] = "PASS_DEV_SCREEN" if (g["pass_gates"] and a < 0.05) else "FAIL"
    df = pd.DataFrame(rows)
    num = df.select_dtypes(include=[np.number]).to_numpy()
    if len(df) == 0 or not np.all(np.isfinite(num)):
        print("ABORT non-finite or empty")
        return 3
    df.to_csv(os.path.join(out, "E2_cells.csv"), index=False)
    fam = "SCREEN_CANDIDATE" if any(g["verdict"] == "PASS_DEV_SCREEN" for g in rows) else "REJECT"
    res = dict(family_verdict=fam, cells=len(rows), first=str(idx[0].date()), last=str(idx[-1].date()),
               n_days=int(len(p)), x_pp=X_PP, rows=rows)
    with open(os.path.join(out, "E2_results.json"), "w") as fh:
        json.dump(res, fh, indent=1, default=float)
    print("E2_DONE", fam, "cells", len(rows), "last_date", str(idx[-1].date()))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="full", choices=["selftest", "mde", "full"])
    ap.add_argument("--input", default=os.environ.get("INPUT", ""))
    ap.add_argument("--out", default="out")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.mode == "selftest":
        selftest()
        print("SELFTEST_OK")
        return 0
    if a.mode == "mde":
        log = mde({})
        with open(os.path.join(a.out, "E2_mde.json"), "w") as fh:
            json.dump(log, fh, indent=1)
        print("MDE_OK", json.dumps(log["mde_dd_pp_clustered"]))
        return 0
    return full(a.input, a.out)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as exc:
        print(f"ABORT {exc}")
        sys.exit(3)
