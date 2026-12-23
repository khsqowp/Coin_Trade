import json, os, pickle, math
import numpy as np

TD = os.environ["TRADING_DATA_DIR"]
D = os.path.join(TD, "cache/v26_train/B")
grid = json.load(open(os.path.join(D, "grid.json")))
configs = grid["configs"]
panel = pickle.load(open(os.path.join(TD, "cache/v25_train/panel.pkl"), "rb"))
O = panel["O"]
idx = O.index
cols = list(O.columns)
Ov = O.to_numpy(float)
Qv = np.nan_to_num(panel["Q"].to_numpy(float))
Fv = np.nan_to_num(panel["F"].to_numpy(float))
Off = O.ffill().to_numpy(float)
T, N = Ov.shape
BTC = cols.index("BTCUSDT")
SEL = np.asarray((idx >= "2020-03-01") & (idx <= "2021-12-31"))
CHK = np.asarray((idx >= "2022-01-01") & (idx <= "2023-11-05"))
COSTS = [10, 20]
LAGS = [1, 2]
PARAM_KEYS = ["L_funding_days", "leg_frac", "alpha_turnover_smoothing", "rebalance_days"]
VALS = {k: sorted(set(c[k] for c in configs)) for k in PARAM_KEYS}


def target_at(t, L, K, Fa, Oa, Qa):
    # Fa, Oa, Qa are history slices ending at day t (inclusive); nothing after t is read
    W = np.zeros(N)
    lo = max(0, t - 29)
    valid = np.isfinite(Oa[t]) & (Qa[lo:t + 1].mean(axis=0) >= 1e6)
    elig = np.flatnonzero(valid)
    n = len(elig)
    if n < 10:
        return W
    s = Fa[max(0, t - L + 1): t + 1][:, elig].mean(axis=0)
    order = elig[np.argsort(s, kind="stable")]
    k = max(1, int(math.floor(K * n)))
    W[order[:k]] = 0.5 / k
    W[order[-k:]] = -0.5 / k
    return W


def positions(Oa, Qa, Fa, L, K, a, R):
    T_use = Oa.shape[0]
    P = np.zeros((T_use, N))
    pos = np.zeros(N)
    for t in range(T_use):
        if t % R == 0:
            tg = target_at(t, L, K, Fa[:t + 1], Oa[:t + 1], Qa[:t + 1])
            pos = pos + a * (tg - pos)
        P[t] = pos
    return P


def pnl_parts(P, lag):
    H = np.zeros_like(P)
    H[lag:] = P[:len(P) - lag]
    with np.errstate(invalid="ignore", divide="ignore"):
        ret = np.nan_to_num(Off[1:] / Off[:-1] - 1)
    He = H[:-1]
    gross = (He * ret).sum(1)
    fund = -(He * Fv[:-1]).sum(1)
    dH = np.diff(np.vstack([np.zeros((1, N)), H]), axis=0)[:-1]
    turn = np.abs(dH).sum(1)
    return gross, fund, turn


def stats(net, g, f, tu, mk):
    m = mk[:T - 1]
    x = net[m]
    eq = np.cumprod(1 + x)
    full = np.concatenate([[1.0], eq])
    dd = float(np.min(full / np.maximum.accumulate(full) - 1))
    sd = x.std(ddof=1)
    return {
        "n_days": int(len(x)),
        "total_return": float(eq[-1] - 1),
        "sharpe": float(x.mean() / sd * math.sqrt(365)) if sd > 0 else 0.0,
        "t_stat": float(x.mean() / sd * math.sqrt(len(x))) if sd > 0 else 0.0,
        "max_dd": dd,
        "turnover_mean_daily": float(tu[m].mean()),
        "funding_sum": float(f[m].sum()),
        "price_sum": float(g[m].sum()),
    }


def Phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def main():
    nC = len(configs)
    recs = []
    Pfull = {}
    for cfg in configs:
        L, K, a, R = (cfg[k] for k in PARAM_KEYS)
        P = positions(Ov, Qv, Fv, L, K, a, R)
        Pfull[cfg["id"]] = P
        rec = {"id": cfg["id"], "params": {k: cfg[k] for k in PARAM_KEYS},
               "coords": [VALS[k].index(cfg[k]) for k in PARAM_KEYS], "metrics": {}}
        for lag in LAGS:
            g, f, tu = pnl_parts(P, lag)
            for bp in COSTS:
                net = g + f - bp / 1e4 * tu
                for hn, mk in [("select", SEL), ("check", CHK)]:
                    rec["metrics"][f"lag{lag}_bp{bp}_{hn}"] = stats(net, g, f, tu, mk)
        recs.append(rec)
        print("done", cfg["id"], flush=True)

    z = np.zeros(T - 1)
    btc_r = np.nan_to_num(Off[1:, BTC] / Off[:-1, BTC] - 1)
    btc = {hn: stats(btc_r, z, z, z, mk) for hn, mk in [("select", SEL), ("check", CHK)]}

    cuts = {}
    for name, d in [("2022-06-30", "2022-06-30"), ("2023-03-31", "2023-03-31")]:
        cuts[name] = int(np.flatnonzero(idx == d)[0]) + 1
    for rec, cfg in zip(recs, configs):
        L, K, a, R = (cfg[k] for k in PARAM_KEYS)
        tr = {}
        for name, c in cuts.items():
            Pc = positions(Ov[:c], Qv[:c], Fv[:c], L, K, a, R)
            tr[name] = bool(np.allclose(Pc, Pfull[cfg["id"]][:c], rtol=0, atol=1e-12))
        rec["truncation_ok"] = tr
        rec["truncation_pass"] = all(tr.values())

    def ok(m):
        return m["total_return"] > 0

    for rec in recs:
        M = rec["metrics"]
        rec["pass_base"] = bool(all(ok(M[f"lag1_bp{b}_{h}"]) for b in COSTS for h in ["select", "check"]))
        rec["pass_delay"] = bool(all(ok(M[f"lag2_bp{b}_{h}"]) for b in COSTS for h in ["select", "check"]))
        rec["pass_full"] = rec["pass_base"] and rec["pass_delay"] and rec["truncation_pass"]
        t = M["lag1_bp20_check"]["t_stat"]
        rec["bonferroni_N"] = nC
        rec["bonferroni_p_check_bp20"] = float(min(1.0, 2 * (1 - Phi(abs(t))) * nC))
    for rec in recs:
        nb = [o for o in recs if o is not rec and sum(abs(x - y) for x, y in zip(o["coords"], rec["coords"])) == 1]
        rec["neighbours"] = len(nb)
        rec["neighbour_pass_frac"] = float(sum(o["pass_full"] for o in nb) / len(nb)) if nb else 0.0
        rec["survive"] = bool(rec["pass_full"] and rec["neighbour_pass_frac"] >= 0.7)
    survivors = [r["id"] for r in recs if r["survive"]]
    out = {
        "family": "B",
        "F_check": {
            "F_median_nonzero": float(np.median(Fv[Fv != 0])),
            "FO_median_nonzero": float(np.median(panel["FO"].to_numpy(float)[panel["FO"].to_numpy(float) != 0])),
            "interpretation": "F = sum of funding settlement rates in the UTC day; FO = settlement count per day",
        },
        "benchmark_btc_hold_gross": btc,
        "truncation_cuts": cuts,
        "survivors": survivors,
        "frozen_candidates_by_grid_order": survivors[:2],
        "configs": recs,
    }
    json.dump(out, open(os.path.join(D, "results.json"), "w"), indent=1)
    print("survivors", survivors, flush=True)
    print("pass_full count", sum(r["pass_full"] for r in recs), "truncation all ok", all(r["truncation_pass"] for r in recs), flush=True)


if __name__ == "__main__":
    main()
