"""Coin L1 DEV-reuse run. Usage: TRADING_DATA_DIR=... python3 coin_l1_run.py
Prereg: PREREG_COIN_L1_20261222.md. Writes $TRADING_DATA_DIR/L1_20261222.json.
"""
import json
import os
import sys

import numpy as np

import coin_l1_core as C


def evaluate(D, k0, k2, cell_list):
    """k0: first E index (E1 start); k2: first E2 index (E1 = [k0, k2)). Flat before k0 / k2."""
    close, open_ = D["close"][:, 0], D["open"][:, 0]  # BTC leg; column 0 is BTCUSDT
    fund, lab = D["fund"], D["lab"]
    D = {"close": close, "open": open_, "fund": fund, "lab": lab}
    T = len(close)
    B1 = C.engine(C.held(np.ones(T), k0, 0), close, open_, k0, C.COST, 0.0)
    B1_e2 = C.engine(C.held(np.ones(T), k2, 0), close, open_, k2, C.COST, 0.0)
    rows = []
    for fam, name, p in cell_list:
        w = C.weights(p, D)
        h3 = p["kind"] == "h3"
        ks = k2 if h3 else k0
        bench = B1_e2 if h3 else B1
        if h3:
            H = C.held(w, ks, 0)
            r = C.carry_engine(H, fund, ks, C.COST)
            Hs = C.held(w, ks, 1)
            rs = C.carry_engine(Hs, fund, ks, 2 * C.COST)
        else:
            H = C.held(w, ks, 0)
            r = C.engine(H, close, open_, ks, C.COST, C.FIN_BASE)
            Hs = C.held(w, ks, 1)
            rs = C.engine(Hs, close, open_, ks, 2 * C.COST, C.FIN_STRESS)
        d = r - bench[:len(r)] if not h3 else r - bench
        dk = np.arange(ks, T)
        e1 = dk < k2
        e2 = ~e1
        bull = lab[ks - 1:T - 1] == "bull"
        bear = lab[ks - 1:T - 1] == "bear"
        side = lab[ks - 1:T - 1] == "side"
        Hk = H[ks:]
        trades = np.abs(Hk - H[ks - 1:T - 1]) >= 0.05
        years = len(d) / 365.25
        row = {
            "family": fam, "cell": name, "params": p, "n_days": int(len(d)),
            "mean_d": float(d.mean()), "p_raw": C.boot_p(d),
            "mean_d_E1": float(d[e1].mean()) if e1.any() else None,
            "mean_d_E2": float(d[e2].mean()),
            "mean_d_bull": float(d[bull].mean()) if bull.any() else None,
            "avgH_bull": float(Hk[bull].mean()) if bull.any() else None,
            "sum_bear_strat": float(r[bear].sum()), "sum_bear_btc": float(bench[:len(r)][bear].sum()) if not h3 else float(bench[bear].sum()),
            "avgH_bear": float(Hk[bear].mean()) if bear.any() else None,
            "side_trades_per_yr": float((trades & side).sum() / years),
            "stress_mean_d": float((rs - bench[:len(rs)]).mean()) if not h3 else float((rs - bench).mean()),
            "cagr": C.cagr(r), "mdd": C.mdd(r),
        }
        rows.append(row)
    adj = C.holm([x["p_raw"] for x in rows])
    for x, a in zip(rows, adj):
        x["p_holm"] = float(a)
        h3 = x["family"] == "H3"
        c1 = a <= 0.05
        c2 = x["mean_d_E2"] > 0 if h3 else (x["mean_d_E1"] > 0 and x["mean_d_E2"] > 0)
        c3 = x["mean_d_bull"] is not None and x["mean_d_bull"] > 0 and x["avgH_bull"] >= 0.5
        c4 = x["sum_bear_strat"] >= x["sum_bear_btc"] and x["avgH_bear"] is not None and x["avgH_bear"] <= 0.5
        c5 = x["side_trades_per_yr"] <= 12
        c6 = x["stress_mean_d"] > 0
        x.update({"C1": bool(c1), "C2": bool(c2), "C3": bool(c3), "C4": bool(c4), "C5": bool(c5), "C6": bool(c6)})
        x["pass"] = bool(c1 and c2 and c3 and c4 and c5 and c6)
    return rows


def main():
    D = C.load()
    btc = D["close"][:, 0]
    D["lab"] = C.labels(btc)
    dates = D["dates"]
    k0 = int(np.searchsorted(dates, C.E1_START))
    k2 = int(np.searchsorted(dates, C.E2_START))
    T = len(dates)
    assert dates[k0] == C.E1_START and dates[k2] == C.E2_START and dates[-1] == C.CUT
    assert k0 >= 200 + 20 + 1 and k0 - 1 >= 1
    # regime composition: day k classified by label[k-1] (prereg section 2)
    comp = {}
    for name, a, b in [("E1", k0, k2), ("E2", k2, T), ("E", k0, T)]:
        lp = D["lab"][a - 1:b - 1]
        r_btc = btc[a:b] / btc[a - 1:b - 1] - 1
        comp[name] = {
            "days": int(b - a),
            "bull": int((lp == "bull").sum()), "bear": int((lp == "bear").sum()),
            "side": int((lp == "side").sum()),
            "btc_mean_ret_bull": float(r_btc[lp == "bull"].mean()),
            "btc_mean_ret_bear": float(r_btc[lp == "bear"].mean()),
            "btc_mean_ret_side": float(r_btc[lp == "side"].mean()),
            "regime_switches": int((lp[1:] != lp[:-1]).sum()),
            "btc_total_return": float(btc[b - 1] / btc[a - 1] - 1),
        }
    rows = evaluate(D, k0, k2, C.cells())
    b2 = C.ew7(D["close"], D["open"], k0)
    bench = {"B1_btc_cagr_E": C.cagr(C.engine(C.held(np.ones(T), k0, 0), D["close"], D["open"], k0, C.COST, 0.0)),
             "B2_ew7_cagr_E": C.cagr(b2), "B2_ew7_mdd_E": C.mdd(b2)}
    out = {"prereg": "PREREG_COIN_L1_20261222.md", "prereg_sha256": "76be5fe291f573948d545919f7b8da14dac0721c0fc6e7a3c716162df1fc3278",
           "benchmarks": bench, "composition": comp, "cells": rows,
           "n_pass": int(sum(r["pass"] for r in rows)),
           "min_p_holm": float(min(r["p_holm"] for r in rows))}
    path = os.path.join(os.environ["TRADING_DATA_DIR"], "L1_20261222.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1, default=float)
    print(json.dumps(comp, indent=1))
    for r in rows:
        print(f"{r['cell']:<22} cagr={r['cagr']:+.3f} mdd={r['mdd']:+.3f} meanD={r['mean_d']*1e4:+.2f}bp "
              f"pH={r['p_holm']:.3f} E1={r['mean_d_E1']} E2={r['mean_d_E2']:.5f} "
              f"C={''.join(str(int(r[k])) for k in ['C1','C2','C3','C4','C5','C6'])} "
              f"tr/yr_side={r['side_trades_per_yr']:.1f} pass={r['pass']}")
    print("n_pass", out["n_pass"], "min_p_holm", out["min_p_holm"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
