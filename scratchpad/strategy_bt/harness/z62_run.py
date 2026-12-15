"""Z62 luck test for the Z53 blend S9+BTCfallback9 (rules and nulls in z62_prereg.md).

Frozen code reused unchanged: z52_run (load_windows, simulate, metrics, path_metrics, FEE),
z44_z47_run (FAMILY, signals), z53_run (rule_positions, portfolio_targets, build_window).
New code here: a vectorized engine (many paths at once), gated against the frozen scalar
code (G1), the two pre-registered nulls, episode count, and the 1-year window range.
"""
import json
from math import sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from ba2_eval import holm_adjust
from z44_z47_run import FAMILY, signals
from z52_run import FEE, load_windows, make_orders, path_metrics, simulate
from z53_run import OUT as Z53_OUT, build_window, portfolio_targets, rule_positions

OUT = Path("/home/noroot/CODE/Coin_Trade/trading_data/external/binance_vision_2017_2019/z62/z62_result.json")
SEED_NULL_A = 20261215
SEED_NULL_B = 20261216
N_DRAWS = 10_000
BLOCK_MEAN = 20
CHUNK = 2000
BLEND = "S9+BTCfallback9"
LAST_ALLOWED = pd.Timestamp("2023-10-31")
EPISODE_THRESHOLD = 0.30


def signals_vec(c):
    """Frozen signals on (T, n, 2) prices. Columns of the flattened (T, 2n) frame are independent."""
    T, n, _ = c.shape
    return {k: np.asarray(v).reshape(T, n, 2) for k, v in signals(c.reshape(T, n * 2)).items()}


def orders_vec(c, target, sig, fb):
    """Vector form of z52_run.make_orders (lag 1). Orders land at key i+1, mask marks them."""
    T, n, _ = c.shape
    r = c[1:] / c[:-1] - 1
    tgt = np.zeros((T, n, 2))
    mask = np.zeros((T, n), bool)
    fallback = np.array([1.0, 0.0]) if fb == "btc" else np.zeros(2)
    for i in range(40, T - 1, 7):
        on = sig[i].astype(float)
        none = on.sum(axis=1) == 0
        w = on / np.where(none, 1.0, on.sum(axis=1))[:, None]
        vol = np.std(np.einsum("tnk,nk->tn", r[i - 20:i], w), axis=0, ddof=1) * sqrt(365)
        out = w * np.minimum(1.0, target / 100 / np.maximum(vol, 1e-12))[:, None]
        tgt[i + 1] = np.where(none[:, None], fallback, out)
        mask[i + 1] = True
    return tgt, mask


def sim_vec(o, c, tgt, mask, fee=FEE, want_w=False):
    """Vector form of z52_run.simulate. Returns NAV (T, n) and, if asked, post-trade weights (T, n, 2)."""
    T, n, _ = c.shape
    H = np.zeros((n, 2))
    cash = np.ones(n)
    nav = np.ones((T, n))
    W = np.zeros((T, n, 2)) if want_w else None
    for t in range(1, T):
        H = H * (o[t] / c[t - 1])
        nav_o = H.sum(axis=1) + cash
        m = mask[t]
        if m.any():
            fee_amt = fee * np.abs(tgt[t] * nav_o[:, None] - H).sum(axis=1)
            nav_a = nav_o - fee_amt
            new_h = tgt[t] * nav_a[:, None]
            H = np.where(m[:, None], new_h, H)
            cash = np.where(m, nav_a - new_h.sum(axis=1), cash)
        if want_w:
            W[t] = H / (H.sum(axis=1) + cash)[:, None]
        H = H * (c[t] / o[t])
        nav[t] = H.sum(axis=1) + cash
    nav[-1] -= fee * H.sum(axis=1)
    return nav, W


def fixed_orders(T, n, vec):
    tgt = np.zeros((T, n, 2))
    mask = np.zeros((T, n), bool)
    tgt[1] = vec
    mask[1] = True
    return tgt, mask


def run_world(o, c):
    """Blend (equal-weight mean of the 18 post-trade weight paths, daily rebalanced), B1 and EW navs."""
    T, n, _ = c.shape
    sig_all = signals_vec(c)
    w_sum = np.zeros((T, n, 2))
    for name, target, fb in FAMILY:
        tgt, mask = orders_vec(c, target, sig_all[name], fb)
        _, w = sim_vec(o, c, tgt, mask, want_w=True)
        w_sum += w
    x = w_sum / len(FAMILY)
    blend_mask = np.ones((T, n), bool)
    blend_mask[0] = False
    blend, _ = sim_vec(o, c, x, blend_mask)
    b1, _ = sim_vec(o, c, *fixed_orders(T, n, [1.0, 0.0]))
    ew, _ = sim_vec(o, c, *fixed_orders(T, n, [0.5, 0.5]))
    return dict(blend=blend, b1=b1, ew=ew, x=x)


def stat_vec(nav, days):
    """CAGR, MDD, Calmar per column (same definitions as z52_run.metrics)."""
    cagr = nav[-1] ** (365 / days) - 1
    mdd = np.max(1 - nav / np.maximum.accumulate(nav, axis=0), axis=0)
    return cagr, mdd, cagr / mdd


def pooled_nav(navs, days):
    """Z52 path convention: concatenate the daily log returns of the window navs (days unused here)."""
    lr = np.concatenate([np.diff(np.log(nv), axis=0) for nv in navs], axis=0)
    return np.exp(np.vstack([np.zeros((1, lr.shape[1])), np.cumsum(lr, axis=0)]))


def stationary_indices(rng, n_steps, n_days, n_paths):
    """Stationary bootstrap day indices: restart with prob 1/BLOCK_MEAN, else next day (wrap)."""
    J = np.empty((n_steps, n_paths), dtype=np.int64)
    J[0] = rng.integers(n_days, size=n_paths)
    restart = rng.random((n_steps, n_paths)) < 1 / BLOCK_MEAN
    fresh = rng.integers(n_days, size=(n_steps, n_paths))
    for t in range(1, n_steps):
        J[t] = np.where(restart[t], fresh[t], (J[t - 1] + 1) % n_days)
    return J


def decompose(o, c):
    """Per day i>=1: overnight gap g_i = ln(O_i/C_{i-1}) and intraday r_i = ln(C_i/O_i), per coin."""
    return np.log(o[1:] / c[:-1]), np.log(c[1:] / o[1:])


def synthetic_prices(c, g, r, J):
    """Rebuild (T, n, 2) prices from resampled gap/intraday pairs; row 0 is the real anchor close."""
    G, R = g[J], r[J]
    logc = np.log(c[0]) + np.cumsum(G + R, axis=0)
    c_s = np.concatenate([np.broadcast_to(c[0], (1,) + logc.shape[1:]), np.exp(logc)])
    o_s = np.concatenate([c_s[:1], c_s[:-1] * np.exp(G)])
    return o_s, c_s


def scramble_idx(s, T):
    """Row t (t>=1) reads the blend target of day 1 + ((t-1+s) mod (T-1)); s in {1..T-2}."""
    t = np.arange(T)[:, None]
    return 1 + ((t - 1 + s[None, :]) % (T - 1))


def episodes(close, dates, thr=EPISODE_THRESHOLD):
    """Peak-to-recovery episodes whose max drawdown exceeds thr (BTC daily closes)."""
    out = []
    peak, peak_i = close[0], 0
    trough, trough_i = close[0], 0
    active = False
    for i in range(1, len(close)):
        if close[i] >= peak:
            if active and 1 - trough / peak > thr:
                out.append(dict(peak=str(dates[peak_i].date()), trough=str(dates[trough_i].date()),
                                recovered=str(dates[i].date()), mdd=float(1 - trough / peak)))
            peak, peak_i = close[i], i
            trough, trough_i = close[i], i
            active = False
        else:
            active = True
            if close[i] < trough:
                trough, trough_i = close[i], i
    if active and 1 - trough / peak > thr:
        out.append(dict(peak=str(dates[peak_i].date()), trough=str(dates[trough_i].date()),
                        recovered=None, mdd=float(1 - trough / peak)))
    return out


def pct(x, qs=(5, 25, 50, 75, 95)):
    return {str(q): float(np.percentile(x, q)) for q in qs}


def p_one_sided(draws, obs_val):
    return float((1 + np.sum(draws >= obs_val)) / (len(draws) + 1))


def gate_g1(windows):
    """Vector engine equals the frozen scalar code on the real windows (NAV, max abs diff < 1e-12)."""
    worst = 0.0
    for dates, o, c in windows.values():
        sig_all = signals(c)
        o3, c3 = o[:, None, :], c[:, None, :]
        sig3 = signals_vec(c3)
        for name, target, fb in FAMILY:
            ref_nav, _ = simulate(o, c, make_orders(c, target, 1, sig_all[name], fb))
            tgt, mask = orders_vec(c3, target, sig3[name], fb)
            nav, _ = sim_vec(o3, c3, tgt, mask)
            worst = max(worst, float(np.abs(nav[:, 0] - ref_nav).max()))
        _, w_cell = rule_positions(o, c)
        navs, _ = build_window(o, c, w_cell)
        res = run_world(o3, c3)
        worst = max(worst, float(np.abs(res["blend"][:, 0] - navs[BLEND]).max()))
        worst = max(worst, float(np.abs(res["b1"][:, 0] - navs["B1"]).max()))
    assert worst < 1e-12, f"G1 failed: max abs NAV diff {worst}"
    return worst


def main():
    if OUT.exists():
        raise FileExistsError("Z62 is one-shot; result exists")
    windows, audit = load_windows()
    last_read = max(d[-1] for d, _, _ in windows.values())
    assert last_read <= LAST_ALLOWED, "holdout guard"
    g1_worst = gate_g1(windows)

    obs = {}
    for n, (dates, o, c) in windows.items():
        _, w_cell = rule_positions(o, c)
        navs, _ = build_window(o, c, w_cell)
        navs["EW"] = simulate(o, c, {1: np.array([.5, .5])})[0]
        obs[n] = dict(dates=dates, o=o, c=c, blend=navs[BLEND], b1=navs["B1"], ew=navs["EW"],
                      x=portfolio_targets(w_cell, len(c))[BLEND], days=(dates[-1] - dates[0]).days)
    a0, c_end = windows["A"][0][0], windows["C"][0][-1]
    days_path = (c_end - a0).days
    ref_row = next(r for r in json.loads(Z53_OUT.read_text())["portfolios"] if r["portfolio"] == BLEND)
    path_b, _ = path_metrics([obs[n]["blend"] for n in "ABC"], a0, c_end)
    path_1, _ = path_metrics([obs[n]["b1"] for n in "ABC"], a0, c_end)
    g2 = max(abs(path_b[k] - ref_row["path"][k]) for k in ("cagr", "mdd", "calmar", "net"))
    assert g2 < 1e-9, f"G2 failed vs z53_result.json: {g2}"

    def window_D(blend, b1, days):
        _, mb, kb = stat_vec(blend, days)
        _, m1, k1 = stat_vec(b1, days)
        return kb - k1, m1 - mb

    observed = {}
    for n in "ABC":
        d_cal, d_mdd = window_D(obs[n]["blend"][:, None], obs[n]["b1"][:, None], obs[n]["days"])
        d_ew = stat_vec(obs[n]["blend"][:, None], obs[n]["days"])[2][0] - \
            stat_vec(obs[n]["ew"][:, None], obs[n]["days"])[2][0]
        observed[n] = dict(D_cal=float(d_cal[0]), D_mdd=float(d_mdd[0]), D_ew=float(d_ew))
    obs_cal = path_b["calmar"] - path_1["calmar"]
    obs_mdd = path_1["mdd"] - path_b["mdd"]

    rng_a = np.random.default_rng(SEED_NULL_A)
    J = {n: stationary_indices(rng_a, len(obs[n]["c"]) - 1, len(obs[n]["c"]) - 1, N_DRAWS) for n in "ABC"}
    rng_b = np.random.default_rng(SEED_NULL_B)
    S = {n: rng_b.integers(1, len(obs[n]["c"]) - 1, size=N_DRAWS) for n in "ABC"}
    dec = {n: decompose(obs[n]["o"], obs[n]["c"]) for n in "ABC"}

    null_a = {n: {"cal": [], "mdd": [], "ew": []} for n in "ABC"}
    null_b = {n: {"cal": [], "mdd": []} for n in "ABC"}
    pool_a = {"cal": [], "mdd": []}
    pool_b = {"cal": [], "mdd": []}
    for k0 in range(0, N_DRAWS, CHUNK):
        sl = slice(k0, min(k0 + CHUNK, N_DRAWS))
        nav_a, nav_b = {}, {}
        for n in "ABC":
            o, c = obs[n]["o"], obs[n]["c"]
            T, days = len(c), obs[n]["days"]
            g, r = dec[n]
            o_s, c_s = synthetic_prices(c, g, r, J[n][:, sl])
            res = run_world(o_s, c_s)
            nav_a[n] = (res["blend"], res["b1"])
            n_chunk = c_s.shape[1]
            mask = np.ones((T, n_chunk), bool)
            mask[0] = False
            scr, _ = sim_vec(np.broadcast_to(o[:, None, :], (T, n_chunk, 2)),
                             np.broadcast_to(c[:, None, :], (T, n_chunk, 2)),
                             obs[n]["x"][scramble_idx(S[n][sl], T)], mask)
            b1_scr = np.broadcast_to(obs[n]["b1"][:, None], scr.shape)
            nav_b[n] = (scr, b1_scr)
            dc, dm = window_D(res["blend"], res["b1"], days)
            null_a[n]["cal"].append(dc)
            null_a[n]["mdd"].append(dm)
            null_a[n]["ew"].append(stat_vec(res["blend"], days)[2] - stat_vec(res["ew"], days)[2])
            dc, dm = window_D(scr, b1_scr, days)
            null_b[n]["cal"].append(dc)
            null_b[n]["mdd"].append(dm)
        for store, pair in ((pool_a, nav_a), (pool_b, nav_b)):
            blend_p = pooled_nav([pair[n][0] for n in "ABC"], days_path)
            b1_p = pooled_nav([pair[n][1] for n in "ABC"], days_path)
            store["cal"].append(stat_vec(blend_p, days_path)[2] - stat_vec(b1_p, days_path)[2])
            store["mdd"].append(stat_vec(b1_p, days_path)[1] - stat_vec(blend_p, days_path)[1])

    pool_a = {k: np.concatenate(v) for k, v in pool_a.items()}
    pool_b = {k: np.concatenate(v) for k, v in pool_b.items()}
    p_pool = dict(
        T1_null_B_calmar=p_one_sided(pool_b["cal"], obs_cal),
        T2_null_B_mdd=p_one_sided(pool_b["mdd"], obs_mdd),
        T3_null_A_calmar=p_one_sided(pool_a["cal"], obs_cal),
    )
    holm = holm_adjust(list(p_pool.values()), 3)
    verdict = ("DISTINGUISHABLE FROM LUCK" if all(h < 0.05 for h in holm)
               else "CANNOT DISTINGUISH FROM LUCK at this sample size")

    per_win = {}
    for n in "ABC":
        cal_a, mdd_a = np.concatenate(null_a[n]["cal"]), np.concatenate(null_a[n]["mdd"])
        cal_b, mdd_b = np.concatenate(null_b[n]["cal"]), np.concatenate(null_b[n]["mdd"])
        ew_a = np.concatenate(null_a[n]["ew"])
        per_win[n] = dict(
            observed=observed[n],
            nullA_p_calmar=p_one_sided(cal_a, observed[n]["D_cal"]),
            nullA_p_mdd=p_one_sided(mdd_a, observed[n]["D_mdd"]),
            nullA_p_calmar_vs_EW=p_one_sided(ew_a, observed[n]["D_ew"]),
            nullB_p_calmar=p_one_sided(cal_b, observed[n]["D_cal"]),
            nullB_p_mdd=p_one_sided(mdd_b, observed[n]["D_mdd"]),
            nullA_D_mdd_pct=pct(mdd_a), nullB_D_mdd_pct=pct(mdd_b),
            min_detectable_mdd_reduction_nullB_p05=float(np.quantile(mdd_b, 0.95)),
            min_detectable_mdd_reduction_nullA_p05=float(np.quantile(mdd_a, 0.95)),
        )

    fwd = {}
    for n in ("A", "C"):
        o, c = obs[n]["o"], obs[n]["c"]
        starts = range(0, len(c) - 366 + 1)
        o_w = np.stack([o[s:s + 366] for s in starts], axis=1)
        c_w = np.stack([c[s:s + 366] for s in starts], axis=1)
        res = run_world(o_w, c_w)
        _, mb, kb = stat_vec(res["blend"], 365)
        cb, m1, k1 = stat_vec(res["b1"], 365)
        fwd[n] = dict(count=len(starts), blend_cagr=pct(stat_vec(res["blend"], 365)[0]), b1_cagr=pct(cb),
                      blend_mdd=pct(mb), b1_mdd=pct(m1),
                      share_blend_mdd_lower=float(np.mean(mb < m1)),
                      share_blend_calmar_higher=float(np.mean(kb > k1)))

    result = dict(
        prereg="z62_prereg.md",
        gates=dict(G1_max_abs_nav_diff=g1_worst, G2_max_abs_diff_vs_z53=g2, last_date_read=str(last_read.date())),
        audit=audit,
        observed_pooled=dict(blend=path_b, b1=path_1, D_cal=obs_cal, D_mdd=obs_mdd),
        pooled_p=p_pool, pooled_holm3=holm, verdict=verdict,
        per_window=per_win,
        episodes={n: episodes(obs[n]["c"][:, 0], obs[n]["dates"]) for n in "ABC"},
        forward_1y=fwd,
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "x") as handle:
        json.dump(result, handle, default=float, ensure_ascii=False, indent=1)
    print("verdict", verdict, "pooled_p", p_pool, "holm3", holm)
    print(OUT)


if __name__ == "__main__":
    main()
