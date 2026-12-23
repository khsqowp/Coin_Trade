"""V5 phase 2. Prereg docs/research/V5_PREREG_vrp.md incl. amendments."""
import glob, hashlib, io, json, os, zipfile
import numpy as np, pandas as pd

N = 0.5   # contracts per leg

def value(S, K):      # BTC value of the two short legs at index S
    return N * (np.maximum(S - K, 0) + np.maximum(K - S, 0)) / S

def week(W, prem_c, prem_p, K, ST, haircut):
    fee = sum(min(0.0003 * N, 0.125 * p * N) for p in (prem_c, prem_p))
    net = (1 - haircut) * N * (prem_c + prem_p) - fee
    settle_fee = 0.0003 * N * ((ST > K) + (ST < K))
    return net - value(ST, K) - settle_fee, net

def stats(r):
    v = np.r_[1.0, np.cumprod(1 + r)]
    return {"total": float(v[-1]), "mdd": float((v / np.maximum.accumulate(v) - 1).min())}

def selfcheck():
    assert value(100.0, 100.0) == 0 and abs(value(90.0, 100.0) - 0.5 * 10 / 90) < 1e-12 and abs(value(125.0, 100.0) - 0.1) < 1e-12
    pnl, net = week(1.0, 0.02, 0.02, 100.0, 100.0, 0.2); assert abs(net - (0.8 * 0.02 - 0.0003)) < 1e-12 and abs(pnl - net) < 1e-12

def main():
    selfcheck()
    D = os.environ["TRADING_DATA_DIR"]; O = D + "/external/crypto/deribit_options/"; W_ = D + "/cache/v5_20261223"; os.makedirs(W_, exist_ok=True)
    for line in open(O + "MANIFEST.sha256"):
        h, f = line.split(); assert hashlib.sha256(open(O + f.lstrip("*"), "rb").read()).hexdigest() == h, f
    dl = pd.read_csv(O + "delivery_prices_btc_usd.csv").set_index("date_utc").delivery_price_usd
    hourly = []
    for z in sorted(glob.glob(D + "/external/crypto/binance_spot_1h_all_ext/zip/BTCUSDT-1h-*.zip")):
        if z[-11:-4] < "2024-11": continue
        with zipfile.ZipFile(z) as a, a.open(a.namelist()[0]) as g: b = g.read()
        x = pd.read_csv(io.BytesIO(b), header=None if b[:1].isdigit() else 0).iloc[:, [0, 2, 3]]; x.columns = ["t", "high", "low"]
        t = x.t.astype("int64"); x["t"] = np.where(t > 10**14, t // 1000, t); hourly.append(x)
    hourly = pd.concat(hourly).sort_values("t")
    holds, skipped = [], []
    for line in open(O + "weeks.jsonl"):
        m = json.loads(line)
        if not m.get("file"): continue
        exp = m["weekly_expiry"][:10]
        if exp >= "2026-12-01" or exp not in dl.index: skipped.append((m["friday"], "no settlement before cutoff")); continue
        d = pd.read_csv(O + m["file"]); assert d.timestamp_ms.max() < pd.Timestamp("2026-12-01").value // 10**6
        d = d[d.role == "weekly"]; S0 = m["index_median"]
        K = min(d.strike.unique(), key=lambda k: (abs(k - S0), k))
        legs = {t: d[(d.strike == K) & (d.option_type == t)].price_btc.median() for t in "CP"}
        if any(np.isnan(v) for v in legs.values()): skipped.append((m["friday"], "leg missing")); continue
        assert 0 < legs["C"] + legs["P"] < 0.2
        t0 = pd.Timestamp(m["friday"] + " 12:00").value // 10**6; t1 = pd.Timestamp(exp + " 08:00").value // 10**6
        p = hourly[(hourly.t >= t0) & (hourly.t < t1)]; assert len(p) > 150
        holds.append(dict(friday=m["friday"], S0=S0, ST=float(dl[exp]), K=float(K), c=float(legs["C"]), p=float(legs["P"]), lo=float(p.low.min()), hi=float(p.high.max())))
    x = np.array([h["ST"] / h["S0"] for h in holds]); rbtc = x - 1
    res = {"n": len(holds), "skipped": skipped, "window": [holds[0]["friday"], holds[-1]["friday"]], "btc": stats(rbtc)}
    for hc in (0.2, 0.1):
        W, d, worst_loss, breach, prem = 1.0, [], 0.0, [], []
        for i, h in enumerate(holds):
            if W < 0.6: d.append(0.0); continue
            pnl, net = week(W, h["c"], h["p"], h["K"], h["ST"], hc)
            for S in (h["lo"], h["hi"]):
                if W + net - value(S, h["K"]) < 0.15: breach.append(h["friday"])
            d.append(pnl / W * x[i]); worst_loss = min(worst_loss, pnl / W); prem.append(h["c"] + h["p"]); W += pnl
        d = np.array(d); g = np.random.default_rng(5); n = len(d)
        starts = g.integers(0, n - 3, (10000, int(np.ceil(n / 4)))); idx = (starts[..., None] + np.arange(4)).reshape(10000, -1)[:, :n]
        low = float(np.quantile(d[idx].mean(1), 0.05)); acc = stats(rbtc + d); worst5 = np.argsort(rbtc)[:5]
        res[f"haircut{int(hc * 100)}"] = {"mean_weekly_excess": float(d.mean()), "annual_excess": float(d.mean() * 52), "boot_low95": low, "t": float(d.mean() / d.std(ddof=1) * n ** 0.5),
            "account": acc, "final_btc": float(W), "worst_week_btc_loss": float(worst_loss), "worst_week_excess": float(d.min()), "win_share": float(np.mean(d > 0)), "median_premium_btc": float(np.median(prem)), "breaches": breach,
            "excess_in_5_worst_btc_weeks": [float(v) for v in d[worst5]],
            "C1": n >= 100, "C2": bool(d.mean() > 0), "C3": low > 0, "C5": bool(acc["mdd"] >= res["btc"]["mdd"] and worst_loss >= -0.25), "C6": not breach, "weekly_usd_loss_over_15pct": int(np.sum(rbtc + d < -0.15))}
    r = res["haircut20"]
    res["verdict"] = "INSUFFICIENT" if not r["C1"] else ("FORWARD_CANDIDATE" if all(r[k] for k in ("C2", "C3", "C5", "C6")) and r["weekly_usd_loss_over_15pct"] == 0 else "REJECT")
    json.dump(res, open(W_ + "/v5_results.json", "w"), indent=1); print(json.dumps(res))

if __name__ == "__main__":
    main()
