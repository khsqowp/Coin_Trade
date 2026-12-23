"""V20: 14/3/8 cross-sectional momentum on French 30 US industries (VW daily), to 2018-10-26.
Prereg: docs/research/V20_PREREG_rotation_us_industries.md @3f5cdeb. Holdout rows dropped inside V18_ind.load_ind."""
import os, json, importlib.util
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("V18", os.path.join(HERE, "V18_ind.py"))
V18 = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(V18)

OUT = os.environ["TRADING_DATA_DIR"] + "/cache/v20_20261224/result.json"
HOLDOUT_END = V18.HOLDOUT_END
LOOK, REB, N_SIDE, K_LAG = 14, 3, 8, 2   # K_LAG: decide at close t, trade t+1, earn from t+2
COST, COST_LO, COST_HI = 0.0010, 0.0, 0.0020
N_SHIFT = 1000

def weights(R):
    """Mean of three offset sub-books. Each sub-book rebalances every 3 days, long top 8 / short bottom 8 at +-1/8."""
    T, N = R.shape
    W = np.zeros((T, N))
    for o in range(REB):
        S = np.zeros((T, N))
        for d in range(o, T, REB):
            if d < LOOK - 1:
                continue
            ret = np.prod(1 + R[d - LOOK + 1:d + 1], axis=0) - 1
            ok = np.where(np.isfinite(ret))[0]
            if len(ok) < 2 * N_SIDE:
                continue
            order = ok[np.argsort(ret[ok], kind="stable")]
            w = np.zeros(N)
            w[order[-N_SIDE:]] = 1.0 / N_SIDE
            w[order[:N_SIDE]] = -1.0 / N_SIDE
            S[d + K_LAG:min(d + REB + K_LAG, T)] = w
        W += S / REB
    return W

def net_series(W, R, cost):
    gross = (W * np.where(np.isnan(R), 0.0, R)).sum(1)
    turn = np.abs(np.diff(np.vstack([np.zeros((1, W.shape[1])), W]), axis=0)).sum(1)
    return gross - cost * turn

def total(x):
    return float(np.expm1(np.log1p(x).sum()))

def causality_check(R, K=6000):
    """Look-ahead assert: weights from a prefix ending at K must equal full-sample weights before K - K_LAG."""
    assert R.shape[0] > K
    W_f, W_p = weights(R), weights(R[:K])
    assert np.array_equal(W_f[:K - K_LAG], W_p[:K - K_LAG]), "weights use data after t"

def main():
    days, R = V18.load_ind()
    assert max(days) == HOLDOUT_END, ("max date", max(days))
    T, N = R.shape
    causality_check(R)
    W = weights(R)
    assert not np.isnan(R[W != 0]).any(), "held industry has missing return"
    span = np.arange(LOOK - 1 + K_LAG, T)
    net = {c: net_series(W, R, c) for c in (COST_LO, COST, COST_HI)}
    tot = {c: total(net[c][span]) for c in net}
    parts = []
    for idx in np.array_split(span, 3):
        parts.append({"from": str(days[idx[0]]), "to": str(days[idx[-1]]), "total": total(net[COST][idx])})
    pos = sum(p["total"] > 0 for p in parts)
    null = np.empty(N_SHIFT)
    for k in range(1, N_SHIFT + 1):
        Wk = np.zeros_like(W); Wk[k:] = W[:-k]
        null[k - 1] = total(net_series(Wk, R, COST)[span])
    p = (1 + int((null >= tot[COST]).sum())) / (1 + N_SHIFT)
    yrs = np.array([d.year for d in days[span]]) // 10 * 10
    decades = {f"{int(dec)}s": round(total(net[COST][span][yrs == dec]) * 100, 2) for dec in sorted(set(yrs))}
    verdict = "PASS" if (tot[COST] > 0 and pos >= 2 and p < 0.05) else "FAIL"
    res = {"prereg": "docs/research/V20_PREREG_rotation_us_industries.md @3f5cdeb", "verdict": verdict,
           "span": [str(days[span[0]]), str(days[-1])], "rows": T, "holdout_max_date_loaded": str(days[-1]),
           "total_pct": {"0bp": round(tot[COST_LO] * 100, 2), "10bp": round(tot[COST] * 100, 2), "20bp": round(tot[COST_HI] * 100, 2)},
           "periods_10bp": parts, "periods_positive": int(pos), "p_lag_shift": round(p, 4),
           "decade_pct_10bp": decades, "look_ahead_check": "PASS",
           "sha256_ind30_daily_csv": V18.sha256(V18.IND_CSV)}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f: json.dump(res, f, indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False))

if __name__ == "__main__":
    main()
