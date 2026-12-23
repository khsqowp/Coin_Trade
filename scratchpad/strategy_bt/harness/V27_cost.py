import json, os, sys, math
import numpy as np
import pandas as pd

HARN = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HARN)
import V26_B as B  # noqa: E402  loads v25 panel and v26 grid (TRAIN only)

TD = os.environ["TRADING_DATA_DIR"]
OUT = os.path.join(TD, "cache/v27_train")
os.makedirs(OUT, exist_ok=True)
T, N, idx = B.T, B.N, B.idx
Cv = B.panel["C"].to_numpy(float)
Qv, Ov = B.Qv, B.Ov
LB, K, R, NTOP = 14, 8, 3, 45
ANCHOR = pd.Timestamp("2020-03-01")
DAYMOD = np.asarray((idx - ANCHOR).days) % R
HALVES = {"select": B.SEL, "check": B.CHK}
COST_BP = [5, 10]


def rot_target(t):
    W = np.zeros(N)
    if t < LB:
        return W
    lo = max(0, t - 29)
    med = np.nan_to_num(np.median(Qv[lo:t + 1], axis=0))
    ok = np.isfinite(Ov[t]) & np.isfinite(Cv[t]) & np.isfinite(Cv[t - LB]) & (med > 0)
    elig = np.flatnonzero(ok)
    if len(elig) < 10:
        return W
    top = elig[np.argsort(-med[elig], kind="stable")[:NTOP]]
    s = Cv[t, top] / Cv[t - LB, top] - 1
    order = top[np.argsort(s, kind="stable")]
    k = min(K, len(top) // 2)
    W[order[-k:]] = 0.5 / k
    W[order[:k]] = -0.5 / k
    return W


def rot_positions():
    P = np.zeros((T, N))
    sleeves = [np.zeros(N) for _ in range(R)]
    for t in range(T):
        s = DAYMOD[t]
        sleeves[s] = rot_target(t) / R
        P[t] = sum(sleeves)
    return P


def compound(x):
    return float(np.prod(1 + x) - 1)


def metrics(P, lag):
    g, f, tu = B.pnl_parts(P, lag)
    out = {}
    for hn, mk in HALVES.items():
        m = mk[:T - 1]
        gr, t_ = (g + f)[m], tu[m]
        out[hn] = {
            "gross_ret": compound(gr),
            "gross_price_only": compound(g[m]),
            "turnover_ann": float(t_.mean() * 365),
            "breakeven_bp": float(gr.sum() / t_.sum() * 1e4) if t_.sum() > 0 else float("nan"),
        }
        for bp in COST_BP:
            out[hn][f"net_{bp}bp"] = compound(gr - bp / 1e4 * t_)
    return out


def strat_entry(sid, family, P, params):
    e = {"id": sid, "family": family, "params": params}
    for lag in (1, 2):
        e[f"lag{lag}"] = metrics(P, lag)
    e["breakeven_bp_lag1"] = {h: e["lag1"][h]["breakeven_bp"] for h in HALVES}
    e["breakeven_bp_lag2"] = {h: e["lag2"][h]["breakeven_bp"] for h in HALVES}
    return e


def validate(recs):
    stored = json.load(open(os.path.join(B.D, "results.json")))["configs"]
    diff = 0.0
    for r, s in zip(recs, stored):
        assert r["id"] == s["id"]
        for lag in (1, 2):
            for bp in (10, 20):
                for h in HALVES:
                    a = r[f"lag{lag}"][h]
                    if bp == 10:
                        ref = s["metrics"][f"lag{lag}_bp10_{h}"]["total_return"]
                        diff = max(diff, abs(a["net_10bp"] - ref))
    return diff


def main():
    recs = []
    for cfg in B.configs:
        L, Kc, a, Rc = (cfg[k] for k in B.PARAM_KEYS)
        P = B.positions(Ov, Qv, B.Fv, L, Kc, a, Rc)
        recs.append(strat_entry(cfg["id"], "carry", P, {k: cfg[k] for k in B.PARAM_KEYS}))
    rot = rot_positions()
    recs.append(strat_entry("ROT14_L8S8_R3", "rotation", rot,
                            {"lookback": LB, "k": K, "rebalance": R, "universe_top": NTOP}))
    maxdiff = validate(recs[:-1])
    print("validation max |net_10bp diff| vs V26 stored lag1/lag2 totals:", maxdiff, flush=True)
    json.dump({"prereg": "docs/research/V27_PREREG_cost_diagnosis.md",
               "validation_max_abs_diff_vs_v26": maxdiff,
               "strategies": recs}, open(os.path.join(OUT, "results.json"), "w"), indent=1, ensure_ascii=False)
    for e in recs:
        for h in HALVES:
            l1, l2 = e["lag1"][h], e["lag2"][h]
            print(f"{e['id']:<14}{h:<7}gross={l1['gross_ret']:+.3f} to={l1['turnover_ann']:7.1f} "
                  f"be1={l1['breakeven_bp']:+8.2f} be2={l2['breakeven_bp']:+8.2f} "
                  f"L1_5={l1['net_5bp']:+.3f} L1_10={l1['net_10bp']:+.3f} "
                  f"L2_5={l2['net_5bp']:+.3f} L2_10={l2['net_10bp']:+.3f}", flush=True)


if __name__ == "__main__":
    main()
