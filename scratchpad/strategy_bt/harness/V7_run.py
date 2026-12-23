"""V7 historical (descriptive) test. Prereg docs/research/V7_PREREG_flows.md incl. amendments."""
import json, os
import numpy as np, pandas as pd

def composite(flows, supply, days, lag):
    """Weight decided at each close, from inputs dated <= day - lag."""
    idx = pd.date_range(min(flows.index[0], days[0]), days[-1])
    net = (flows.FlowInExNtv - flows.FlowOutExNtv).reindex(idx)
    f7 = net.rolling(7).sum(); prior = f7.shift(1).rolling(365, min_periods=360)
    z = (f7 - prior.mean()) / prior.std()
    s = supply.reindex(idx).ffill(limit=3); g = np.log(s / s.shift(90))
    z, g = z.shift(lag).reindex(days), g.shift(lag).reindex(days)
    a = np.where(z > 1, 0.0, 1.0); b = np.where(g < 0, 0.0, 1.0)
    return (a + b) / 2, int(z.isna().sum()), int(g.isna().sum())

def path(w, r, cost=0.002):
    held = np.r_[0.0, 0.0, w[:-2]]
    return (1 + held * r) * (1 - cost * np.abs(np.diff(np.r_[0.0, held]))) - 1

def stats(x):
    v = np.r_[1.0, np.cumprod(1 + x)]; mdd = float((v / np.maximum.accumulate(v) - 1).min()); cagr = v[-1] ** (365 / len(x)) - 1
    return {"total": float(v[-1]), "cagr": float(cagr), "mdd": mdd, "calmar": float(cagr / -mdd) if mdd < 0 else 0.0}

def episodes(x_btc, depth=-0.4):
    v = np.cumprod(1 + x_btc); peak = np.maximum.accumulate(v); out, s = [], None
    for t in range(len(v)):
        if v[t] >= peak[t]:
            if s is not None and (v[s:t] / v[s] - 1).min() <= depth: out.append((s, t))
            s = t
    if (v[s:] / v[s] - 1).min() <= depth: out.append((s, len(v)))
    return out

def selfcheck():
    days = pd.date_range("2020-01-01", periods=500); flows = pd.DataFrame({"FlowInExNtv": 1.0, "FlowOutExNtv": 0.0}, index=days)
    flows.iloc[::2, 0] = 1.1; flows.iloc[450, 0] = 100; supply = pd.Series(np.arange(500) + 100.0, index=days)
    w, _, _ = composite(flows, supply, days, 3); assert w[452] == 1 and w[453] == 0.5   # spike dated day 450 is first usable on day 453
    r = np.zeros(10); r[5] = 0.1; w = np.zeros(10); w[3] = 1; assert abs(path(w, r, 0)[5] - 0.1) < 1e-12 and abs(path(w, r, 0).sum() - 0.1) < 1e-12
    assert episodes(np.r_[0.0, -0.5, 1.5, 0.0]) == [(0, 2)]

def main():
    selfcheck()
    D = os.environ["TRADING_DATA_DIR"]; W = D + "/cache/v7_20261223"; os.makedirs(W, exist_ok=True)
    z = np.load(D + "/cache/m5_holdout_20261223/m1_panel.npz"); A = [str(a) for a in z["assets"]]; p = z["c"][:, A.index("BTC#0")]
    days = pd.to_datetime(np.arange(len(p)) + int(z["day0"]), unit="D")
    F = D + "/external/crypto/flows/"
    flows = pd.read_csv(F + "cm_btc_flows_daily.csv", parse_dates=["date"]).set_index("date")
    supply = pd.read_csv(F + "defillama_stablecoin_supply_daily.csv", parse_dates=["date"]).set_index("date").total_circulating_usd
    assert days[-1] < pd.Timestamp("2026-12-01") and flows.index.max() < pd.Timestamp("2026-12-01") and supply.index.max() < pd.Timestamp("2026-12-01")
    a = days.searchsorted(pd.Timestamp("2018-03-05")); r = np.r_[0.0, p[1:] / p[:-1] - 1]; s = pd.Series(p)
    above = np.array([(s > s.rolling(n).mean()).values for n in (50, 100, 200)] + [np.r_[np.zeros(30, bool), p[30:] > p[:-30]]])
    f4 = above.mean(0); P = above[2].astype(float)
    cut = lambda w: path(w[a:], r[a:])        # every strategy starts flat on the first test day
    btc = path(np.ones(len(p) - a), r[a:]); B = stats(btc)
    res = {"window": [str(days[a].date()), str(days[-1].date())], "btc": B, "f4": stats(cut(f4))}
    for lag in (3, 7, 14):
        w, nz, ng = composite(flows, supply, days, lag); w = w[a:]; x = path(w, r[a:]); S = stats(x)
        f = float(np.clip((w.mean() - P[a:].mean()) / (1 - P[a:].mean()), 0, 1)); price = stats(path(P[a:] + (1 - P[a:]) * f, r[a:]))
        g = np.random.default_rng(71 + lag); N = len(w); real = S["calmar"] - B["calmar"]
        shift = [stats(path(np.roll(w, int(k)), r[a:]))["calmar"] - B["calmar"] for k in g.integers(30, N - 30, 1000)]
        blocks = [w[i:i + 60] for i in range(0, N, 60)]
        perm = [stats(path(np.concatenate([blocks[j] for j in g.permutation(len(blocks))]), r[a:]))["calmar"] - B["calmar"] for _ in range(1000)]
        eps = [{"start": str(days[a + i].date()), "btc_mdd": stats(btc[i:j])["mdd"], "v7_mdd": stats(x[i:j])["mdd"]} for i, j in episodes(btc)]
        res[f"lag{lag}"] = {**S, "mean_weight": float(w.mean()), "undefined_days": [nz, ng], "price_rule": price, "price_offweight": f,
            "shift_share_below": float(np.mean(np.array(shift) < real)), "block_share_below": float(np.mean(np.array(perm) < real)), "episodes": eps,
            "c1": S["calmar"] > B["calmar"] and S["calmar"] > price["calmar"],
            "c2": float(np.mean(np.array(shift) < real)) > 0.95 and float(np.mean(np.array(perm) < real)) > 0.95,
            "c4": all(e["v7_mdd"] - e["btc_mdd"] >= 0.15 for e in eps) and S["total"] >= 0.75 * B["total"]}
    ok = all(res[f"lag{l}"][c] for l in (3, 7) for c in ("c1", "c2")) and res["lag3"]["c4"]
    res["verdict"] = "HISTORICAL_PASS_provisional" if ok else "REJECT"
    json.dump(res, open(W + "/v7_results.json", "w"), indent=1); print(json.dumps(res))

if __name__ == "__main__":
    main()
