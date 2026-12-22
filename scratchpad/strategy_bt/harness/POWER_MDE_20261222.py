"""Power and MDE calculator for round-2 lane L3b (2026-12-22). Read-only on allowed data.

Claims: (a) annual excess vs buy&hold, (b) paired MDD reduction (equal participation, calibration rule),
(c) delta-neutral carry absolute return (coin E2 only). Multiplicity K in {1,6,16,64,300,3000}, one-sided alpha 0.05/K
(Bonferroni = most stringent Holm step), power 0.80.
"""
import os, json
import numpy as np, pandas as pd
from statistics import NormalDist

ND = NormalDist()
TD = os.environ["TRADING_DATA_DIR"]
ROOT = "/home/noroot/CODE/Coin_Trade"
OUT = os.path.join(TD, "power_mde_20261222")
os.makedirs(OUT, exist_ok=True)
KS = [1, 6, 16, 64, 300, 3000]
ZP = ND.inv_cdf(0.8)
BLOCK = 20
B_BOOT = 1000
EW7 = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "LTCUSDT", "ETCUSDT"]


def zk(K):
    return ND.inv_cdf(1 - 0.05 / K)


def vif(x, L=BLOCK):
    """Long-run variance / variance (Bartlett, lag L): squared SE inflation factor."""
    x = x - x.mean()
    T = len(x)
    g0 = x @ x / T
    s = g0
    for k in range(1, L + 1):
        s += 2 * (1 - k / (L + 1)) * (x[k:] @ x[:-k]) / T
    return float(s / g0)


def rho1(x):
    x = x - x.mean()
    return float(x[1:] @ x[:-1] / (x @ x))


def mdd(x):
    eq = np.cumprod(1 + x, axis=-1)
    eq = np.concatenate([np.ones(x.shape[:-1] + (1,)), eq], axis=-1)
    pk = np.maximum.accumulate(eq, axis=-1)
    return (eq / pk - 1).min(axis=-1)


def rule_exposure(price, n=200):
    """Causal calibration rule: exposure 0.5 when close < SMA200, else 1.0, scaled to mean 1 (equal participation)."""
    cs = np.cumsum(price, axis=-1)
    pad = np.zeros(price.shape[:-1] + (1,))
    sma = np.full(price.shape, np.nan)
    sma[..., n - 1:] = (cs[..., n - 1:] - np.concatenate([pad, cs[..., :-n]], axis=-1)) / n
    e = np.where(price < sma, 0.5, 1.0)
    e[..., : n - 1] = 1.0
    return e / e.mean(axis=-1, keepdims=True)


def strat_and_bh(lr, n=200):
    """lr: (..., T) daily log returns. Exposure from price at close t applies to return t+1."""
    x = np.expm1(lr)
    price = np.exp(np.cumsum(lr, axis=-1))
    e = rule_exposure(price, n)
    s = x.copy()
    s[..., 1:] = e[..., :-1] * x[..., 1:]
    return x, s


def boot_idx(n, B, T, rng, mb=BLOCK):
    """Stationary bootstrap indices (Politis-Romano, mean block mb)."""
    idx = np.empty((B, T), dtype=np.int64)
    idx[:, 0] = rng.integers(0, n, B)
    rs = rng.random((B, T)) < 1.0 / mb
    rnd = rng.integers(0, n, (B, T))
    for t in range(1, T):
        idx[:, t] = np.where(rs[:, t], rnd[:, t], (idx[:, t - 1] + 1) % n)
    return idx


def asset_stats(lr, A, label):
    """lr: one asset's daily log returns (T,). A: periods per year."""
    T = len(lr)
    n = 200 if T >= 400 else max(3, T // 5)  # short tick sample: SMA window scaled, else the rule never fires
    x, s = strat_and_bh(lr, n)
    d = s - x
    sd_x = float(x.std(ddof=1))
    sd_d = float(d.std(ddof=1))
    rng = np.random.default_rng(20261222)
    idx = boot_idx(T, B_BOOT, T, rng)
    xb, sb = strat_and_bh(lr[idx], n)
    red = mdd(sb) - mdd(xb)  # positive = shallower strategy drawdown
    return dict(label=label, T=T, years=T / A, ann_vol=sd_x * np.sqrt(A), rho1_x=rho1(lr),
                vif_x=vif(lr), sd_d=sd_d, vif_d=vif(d), ann_excess_mean=float(A * d.mean()),
                sd_x=sd_x, A=A,
                mdd_bh=float(mdd(x)), mdd_strat=float(mdd(s)), mdd_red_real=float(mdd(s) - mdd(x)),
                se_mdd_red_boot=float(red.std(ddof=1)), mean_mdd_red_boot=float(red.mean()), d_daily=d)


def mde_rows(o):
    T, A = o["T"], o["A"]
    rows = {}
    for K in KS:
        z = zk(K) + ZP
        rows[K] = dict(
            z=z,
            a_rule=z * o["sd_d"] * np.sqrt(o["vif_d"] / T) * A,
            a_half=z * 0.5 * o["sd_x"] * np.sqrt(o["vif_x"] / T) * A,
            a_full=z * 1.0 * o["sd_x"] * np.sqrt(o["vif_x"] / T) * A,
            b_pp=z * o["se_mdd_red_boot"] * 100,
        )
    return rows


def years_needed(sd_daily_excess, A, vif_val, z, p_annual):
    """Years of data for z*SE(annual mean) <= p_annual, SE_ann = sd*sqrt(A*VIF/years)."""
    return float((z * sd_daily_excess * np.sqrt(A * vif_val) / p_annual) ** 2)


def pooled_factor(dmat):
    """Pooled cross-section SE shrink sqrt((1+(N-1)rho)/N); rho = mean pairwise corr of excess series."""
    N = dmat.shape[0]
    if N < 2:
        return 1.0, 0.0
    c = np.corrcoef(dmat)
    rho = float((c.sum() - N) / (N * (N - 1)))
    return float(np.sqrt((1 + (N - 1) * rho) / N)), rho


def closes_window(dt, mat, syms, start, end, names):
    m = (dt >= pd.Timestamp(start)) & (dt <= pd.Timestamp(end))
    cols = [syms.index(n) for n in names]
    return mat[m][:, cols]


def main():
    res = {}
    d = np.load(os.path.join(TD, "d1_daily_panels_20261206.npz"), allow_pickle=True)
    dt = pd.to_datetime(d["spot_index_ms"], unit="ms")
    syms = [str(s) for s in d["spot_symbols"]]
    spot = d["spot_closes"]
    # coin daily windows (closes inclusive, T returns = closes - 1)
    for lab, (s0, s1) in {"coin_E2_2020-11..2023-10": ("2020-10-31", "2023-10-31"),
                          "coin_pre2020_2018-07..2020-10": ("2018-07-01", "2020-10-31")}.items():
        c = closes_window(dt, spot, syms, s0, s1, ["BTCUSDT"])[:, 0]
        o = asset_stats(np.diff(np.log(c)), 365.0, lab + "|BTC")
        res[lab + "|BTC"] = o
        cm = closes_window(dt, spot, syms, s0, s1, EW7)
        good = np.all(np.isfinite(cm), axis=0)
        names_ok = [n for n, g in zip(EW7, good) if g]
        lrm = np.diff(np.log(cm[:, good]), axis=0)
        dmat = np.array([asset_stats(lrm[:, j], 365.0, "")["d_daily"] for j in range(lrm.shape[1])])
        f, rho = pooled_factor(dmat)
        res[lab + "|pooledEW"] = dict(N=len(names_ok), names=names_ok, shrink=f, rho_excess=rho, T=lrm.shape[0])
    # US ETF: SPY/QQQ adj_close, DEV cut 2002-07-30..2018-10-26
    etf = pd.read_parquet(os.path.join(ROOT, "trading_data/external/equities/us/yahoo_daily_us_etf.parquet"))
    etf["date"] = pd.to_datetime(etf["date"])
    etf = etf[(etf["date"] >= "2002-07-30") & (etf["date"] <= "2018-10-26")]
    piv = etf.pivot_table(index="date", columns="ticker", values="adj_close").sort_index()[["SPY", "QQQ"]].dropna()
    lrq = np.diff(np.log(piv.values), axis=0)
    res["US_SPY_2002-07..2018-10|SPY"] = asset_stats(lrq[:, 0], 252.0, "US SPY")
    f, rho = pooled_factor(np.array([asset_stats(lrq[:, j], 252.0, "")["d_daily"] for j in range(2)]))
    res["US_2002-07..2018-10|pooled SPY+QQQ"] = dict(N=2, shrink=f, rho_excess=rho, T=lrq.shape[0])
    # Tick 1m DEV (T2 panel): full UTC days only, consecutive-day returns
    tp = np.load(os.path.join(TD, "cache/t2_20261216/job_t2/inputs/t2_panel_dev_1m.npz"), allow_pickle=True)
    tsyms = [str(s) for s in tp["symbols"]]
    day = tp["ts"] // 86_400_000
    good_row = np.all(np.isfinite(tp["open"]), axis=1) & np.all(np.isfinite(tp["close"]), axis=1) & np.all(np.isfinite(tp["spot_close"]), axis=1)
    ud, cnt = np.unique(day[good_row], return_counts=True)
    full = set(int(x) for x in ud[cnt == 1440])  # full UTC day = all 1440 minutes complete for all 6 symbols
    last_idx = {}
    for i, dy in enumerate(day):
        if int(dy) in full:
            last_idx[int(dy)] = i
    fdays = sorted(last_idx)
    print('tick full UTC days', len(fdays))
    px = np.array([tp["spot_close"][last_idx[dy]] for dy in fdays])
    cons = [i for i in range(1, len(fdays)) if fdays[i] - fdays[i - 1] == 1]
    lt = np.diff(np.log(px), axis=0)[[i - 1 for i in cons]]
    res["tick_DEV_1m|BTC"] = asset_stats(lt[:, tsyms.index("BTCUSDT")], 365.0, "tick BTC")
    res["tick_DEV_1m|BTC"]["n_full_days"] = len(fdays)
    res["tick_DEV_1m|BTC"]["n_consecutive_returns"] = int(len(lt))
    f, rho = pooled_factor(np.array([asset_stats(lt[:, j], 365.0, "")["d_daily"] for j in range(lt.shape[1])]))
    res["tick_DEV_1m|pooled"] = dict(N=lt.shape[1], shrink=f, rho_excess=rho, T=len(lt), syms=tsyms)
    # Carry (c): spot long + perp short, E2 window 2020-11-01..2023-10-31
    um_dt = pd.to_datetime(d["um_index_ms"], unit="ms")
    um_syms = [str(s) for s in d["um_symbols"]]
    mm = (um_dt >= pd.Timestamp("2020-11-01")) & (um_dt <= pd.Timestamp("2023-10-31"))
    carry = {}
    for name in EW7:
        if name not in um_syms:  # no perp listed for this name (e.g. XRP in this file)
            continue
        j = um_syms.index(name)
        uc = d["um_closes"][mm][:, j]
        fu = d["um_funding"][: int(mm.sum())][:, j]  # funding rows align with first N-1 index rows (2023-11-01 excluded)
        sc = closes_window(dt, spot, syms, "2020-11-01", "2023-10-31", [name])[:, 0]  # aligned with um closes
        if not np.all(np.isfinite(np.concatenate([uc, fu, sc]))):
            continue
        r_sp, r_pp = np.expm1(np.diff(np.log(sc))), np.expm1(np.diff(np.log(uc)))
        pnl = (r_sp - r_pp) + fu[1:]  # short perp receives funding when positive
        carry[name] = dict(pnl=pnl, fund=fu[1:], basis=r_sp - r_pp)
    cres = {}
    if "BTCUSDT" in carry:
        p, T = carry["BTCUSDT"]["pnl"], len(carry["BTCUSDT"]["pnl"])
        v = vif(p)
        cres["BTC"] = dict(T=T, ann_carry_mean=float(365 * p.mean()), ann_funding_mean=float(365 * carry["BTCUSDT"]["fund"].mean()),
                           sd_pnl=float(p.std(ddof=1)), basis_sd_daily=float(carry["BTCUSDT"]["basis"].std(ddof=1)), vif=v,
                           mde_annual={K: float((zk(K) + ZP) * p.std(ddof=1) * np.sqrt(v / T) * 365) for K in KS})
    names = list(carry)
    P = np.array([carry[n]["pnl"] for n in names])
    f, rho = pooled_factor(P)
    pm = P.mean(axis=0)
    cres["pooled_EW7"] = dict(N=len(names), names=names, shrink=f, rho=rho, T=P.shape[1],
                              ann_carry_mean=float(365 * pm.mean()),
                              mde_annual={K: float((zk(K) + ZP) * pm.std(ddof=1) * np.sqrt(vif(pm) / P.shape[1]) * 365) for K in KS})
    if "BTCUSDT" in carry:
        c_ = cres["BTC"]
        cres["BTC"]["years_needed"] = {f"p{pp}_K{K}": years_needed(c_["sd_pnl"], 365.0, c_["vif"], zk(K) + ZP, pp)
                                        for pp in [0.03, 0.05, 0.10] for K in [1, 64, 3000]}
    res["carry_E2"] = cres
    for k, v in res.items():
        if isinstance(v, dict) and "sd_d" in v:
            z1 = {}
            for pp in [0.03, 0.05, 0.10]:
                for K in [1, 64, 3000]:
                    z1[f"a_rule_p{pp}_K{K}"] = years_needed(v["sd_d"], v["A"], v["vif_d"], zk(K) + ZP, pp)
            v["years_needed_claim_a"] = z1
            # claim b: SE_b ~ 1/sqrt(years) (rough; drawdown reductions are episode-driven)
            v["years_needed_claim_b"] = {f"pp{pp}_K{K}": float(v["T"] / v["A"] * (((zk(K) + ZP) * v["se_mdd_red_boot"]) / pp) ** 2)
                                         for pp in [0.10, 0.15] for K in [1, 64, 3000]}
    dump = {}
    for k, v in res.items():
        if isinstance(v, dict):
            dump[k] = {kk: vv for kk, vv in v.items() if kk != "d_daily"}
            if "T" in v and "sd_d" in v:
                dump[k]["mde"] = {str(K): r for K, r in mde_rows(v).items()}
    with open(os.path.join(OUT, "power_mde_20261222.json"), "w") as fh:
        json.dump(dump, fh, indent=1, ensure_ascii=False, default=float)
    return res


if __name__ == "__main__":
    R = main()
    for k, v in R.items():
        if k == "carry_E2":
            for kk, vv in v.items():
                print("CARRY", kk, {a: b for a, b in vv.items() if a != "mde_annual"})
                for K, m in vv.get("mde_annual", {}).items():
                    print("   K=%s carry MDE annual=%.4f" % (K, m))
            continue
        if "sd_d" in v:
            print(k, "T=%d yrs=%.2f ann_vol=%.3f rho1=%.3f vif_x=%.3f vif_d=%.3f sd_d/sd_x=%.3f ann_excess_mean=%.4f mdd_bh=%.3f mdd_strat=%.3f mdd_red_real=%.3f se_mdd_red_boot=%.4f" % (
                v["T"], v["years"], v["ann_vol"], v["rho1_x"], v["vif_x"], v["vif_d"], v["sd_d"] / v["sd_x"], v["ann_excess_mean"], v["mdd_bh"], v["mdd_strat"], v["mdd_red_real"], v["se_mdd_red_boot"]))
            for K, row in mde_rows(v).items():
                print("   K=%s z=%.3f a_rule=%.4f a_half=%.4f a_full=%.4f b_pp=%.2f" % (K, row["z"], row["a_rule"], row["a_half"], row["a_full"], row["b_pp"]))
        else:
            print(k, {a: b for a, b in v.items() if a != "names"})
