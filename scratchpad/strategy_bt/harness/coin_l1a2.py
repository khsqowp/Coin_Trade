"""A2 carry rule. Prereg: PREREG_COIN_L1_A2_20261222.md (sha256 49ffe70d...3d80). Run once.
Modes: timing (DEV tick funding events, DEV rows only) and screen (TRAIN E2, d1 panel).
"""
import datetime as dt
import json
import os
import sys

import numpy as np
import pyarrow.parquet as pq

import coin_l1_core as C

FEE = 0.0006
LIQ_MOVE = 0.45
MIN_MU = 0.07
MAX_DD = -0.10
FIRST_DEC = np.datetime64("2021-04-01")
LAST_DEC = np.datetime64("2023-10-01")
E2_START = np.datetime64("2020-11-01")
CUT = np.datetime64("2023-10-31")
TRAIL = 90
SUB = {"S1": ("2021-04-01", "2021-12-31"), "S2": ("2022-01-01", "2022-12-31"), "S3": ("2023-01-01", "2023-10-31")}


def ms_us(d):
    return int(dt.datetime(*d, tzinfo=dt.timezone.utc).timestamp() * 1e6)


def timing_check(tdir):
    """DEV rows only (2026-10-28..2026-11-30 UTC). Verifies settlement times and which rate is settled."""
    p = os.path.join(tdir, "tick_bars_20261216", "funding", "funding_events.parquet")
    a = ms_us((2026, 10, 28))
    b = ms_us((2026, 12, 1))
    t = pq.read_table(p, columns=["symbol", "ts", "next_funding_ts", "funding_rate"],
                      filters=[("symbol", "=", "BTC"), ("ts", ">=", a), ("ts", "<", b)]).to_pandas()
    t = t.sort_values("ts").reset_index(drop=True)
    nxt = t["next_funding_ts"].to_numpy()
    ch = np.where(np.diff(nxt) != 0)[0] + 1
    settle_ms = nxt[ch]
    hours = (settle_ms // 3_600_000) % 24
    mins = (settle_ms // 60_000) % 60
    rate_before = t["funding_rate"].to_numpy()[ch - 1]
    ok_boundary = bool(np.all(settle_ms % (8 * 3_600_000) == 0))
    ok_hours = bool(set(np.unique(hours).tolist()) <= {0, 8, 16} and np.all(mins == 0))
    # time of the first event after each change (should be the new settlement interval)
    first_after = t["ts"].to_numpy()[ch] // 1000
    lag_ms = (first_after - settle_ms) if len(ch) else np.array([])
    out = {"dev_rows": int(len(t)), "n_settlements": int(len(ch)),
           "settle_hours_utc": sorted(set(int(h) for h in hours)),
           "all_on_8h_boundary": ok_boundary, "all_on_00_08_16_utc": ok_hours,
           "rate_before_change_median": float(np.median(rate_before)) if len(ch) else None,
           "first_event_minus_settle_ms_median": float(np.median(lag_ms)) if len(ch) else None,
           "settle_times": [dt.datetime.fromtimestamp(s / 1000, dt.timezone.utc).isoformat() for s in settle_ms[:6]]}
    out["verified"] = bool(ok_boundary and ok_hours and len(ch) >= 60)
    return out


def load_train(path):
    z = np.load(path, allow_pickle=True)
    d_um = z["um_index_ms"].astype("int64").astype("datetime64[ms]").astype("datetime64[D]")
    d_sp = z["spot_index_ms"].astype("int64").astype("datetime64[ms]").astype("datetime64[D]")
    um_s = [str(s) for s in z["um_symbols"]]
    sp_s = [str(s) for s in z["spot_symbols"]]
    m = (d_um >= E2_START) & (d_um <= CUT)
    dates = d_um[m]
    perp = z["um_closes"][m][:, um_s.index("BTCUSDT")]
    nf = z["um_funding"].shape[0]
    fa = np.full(len(d_um), np.nan)
    fa[:nf] = z["um_funding"][:, um_s.index("BTCUSDT")]
    fund_full = fa
    spot_all = z["spot_closes"][:, sp_s.index("BTCUSDT")]
    pos = np.searchsorted(d_sp, dates)
    assert np.all(d_sp[pos] == dates)
    spot = spot_all[pos]
    lab = C.labels(spot_all)[pos]
    # 90-day trailing funding for decisions may reach back before E2 only if available; not used before 2021-01
    return {"dates": dates, "perp": perp, "spot": spot, "fund": fa[m], "fund_full": fund_full, "lab": lab,
            "m_start": int(np.where(m)[0][0])}


def run(D, cost=FEE, g_entry=2 / 3, delay_ok=True):
    dates, S, P, F = D["dates"], D["spot"], D["perp"], D["fund"]
    T = len(dates)
    r = np.zeros(T)
    E = 1.0
    pos_on = False
    u = 0.0
    entry_eff = -1
    Pref = None
    breaches = []
    trades = []
    dec_idx = [k for k in range(T) if FIRST_DEC <= dates[k] <= LAST_DEC and
               (dates[k].astype("datetime64[M]").astype(int) % 12) in (0, 3, 6, 9) and
               dates[k].astype("datetime64[D]").astype(object).day == 1]
    dec_set = set(dec_idx)
    equity = np.zeros(T)
    k_start = dec_idx[0] if dec_idx else T
    for k in range(k_start, T):
        E_start = E
        if pos_on and k >= 1:
            g = g_entry if k == entry_eff else 1.0
            E += u * (S[k] - S[k - 1]) - u * (P[k] - P[k - 1]) + g * u * P[k] * F[k]
            if P[k] / Pref - 1 >= LIQ_MOVE:
                breaches.append(str(dates[k]))
        if k in dec_set:
            # decision uses funding through day k-1: F_q = mean(f[k-90..k-1])
            hist = D["fund_full_aligned"][k - TRAIL:k]
            Fq = float(np.mean(hist))
            want = Fq > 0
            if want:
                if pos_on:
                    u_new = E / (S[k] + P[k] / 2)
                    c = cost * abs(u_new - u) * (S[k] + P[k])
                else:
                    u_new = E / (S[k] + P[k] / 2)
                    c = cost * u_new * (S[k] + P[k])
                E -= c
                u = E / (S[k] + P[k] / 2)
                pos_on = True
                entry_eff = k + 1
                Pref = P[k]
                trades.append((str(dates[k]), "hold", round(Fq, 8), round(c / max(E_start, 1e-12), 6)))
            else:
                if pos_on:
                    c = cost * u * (S[k] + P[k])
                    E -= c
                    trades.append((str(dates[k]), "flat", round(Fq, 8), round(c / max(E_start, 1e-12), 6)))
                pos_on = False
                u = 0.0
        equity[k] = E
        r[k] = E / E_start - 1 if E_start > 0 else 0.0
    return r, equity, trades, breaches, dec_idx


def metrics(r, dates, lab, k0):
    rr = r[k0:]
    idx = np.arange(k0, len(r))
    out = {}
    eq = np.cumprod(1 + rr)
    dd = eq / np.maximum.accumulate(eq) - 1
    out["days"] = int(len(rr))
    out["ann_net"] = float(eq[-1] ** (365.25 / len(rr)) - 1)
    out["max_dd"] = float(dd.min())
    for name, (a, b) in SUB.items():
        m = (dates[idx] >= np.datetime64(a)) & (dates[idx] <= np.datetime64(b))
        x = rr[m]
        e = np.cumprod(1 + x)
        out[name] = {"days": int(m.sum()), "net_total": float(e[-1] - 1), "ann_net": float(e[-1] ** (365.25 / m.sum()) - 1),
                     "max_dd": float((e / np.maximum.accumulate(e) - 1).min())}
    lp = lab[idx - 1]
    prof = {}
    for L in ("bull", "bear", "side"):
        m = lp == L
        prof[L] = {"days": int(m.sum()), "net_sum": float(rr[m].sum()), "mean_daily": float(rr[m].mean()) if m.any() else None}
    out["regime"] = prof
    return out


def funding_by_year(D):
    fr = {}
    dates, F = D["dates"], D["fund_full_aligned"][: len(D["dates"])]
    years = sorted(set(int(str(d)[:4]) for d in dates))
    for y in years:
        m = np.array([int(str(d)[:4]) == y for d in dates])
        f = F[m]
        fr[str(y)] = {"days": int(m.sum()), "mean_daily": float(np.mean(f)), "median_daily": float(np.median(f)),
                      "share_positive": float(np.mean(f > 0)), "ann_gross_simple": float(np.mean(f) * 365.25)}
    return fr


def main():
    tdir = os.environ["TRADING_DATA_DIR"]
    timing = timing_check(tdir)
    D = load_train(os.path.join(tdir, "d1_daily_panels_20261206.npz"))
    # aligned funding series over E2 with pre-E2 history: needed for trailing 90 days at 2021-04 onward
    z_path = os.path.join(tdir, "d1_daily_panels_20261206.npz")
    z = np.load(z_path, allow_pickle=True)
    d_um = z["um_index_ms"].astype("int64").astype("datetime64[ms]").astype("datetime64[D]")
    um_s = [str(s) for s in z["um_symbols"]]
    nf = z["um_funding"].shape[0]
    fa = np.full(len(d_um), np.nan)
    fa[:nf] = z["um_funding"][:, um_s.index("BTCUSDT")]
    m = (d_um >= E2_START) & (d_um <= CUT)
    D["fund_full_aligned"] = fa[m]
    D["fund"] = fa[m]
    r, equity, trades, breaches, dec_idx = run(D)
    k0 = int(np.where(D["dates"] >= FIRST_DEC)[0][0])
    res = metrics(r, D["dates"], D["lab"], k0)
    # stress: 12bp per leg (double cost) and no funding credit on entry day
    D2 = dict(D)
    rs, _, _, b2, _ = run(D2, cost=2 * FEE, g_entry=0.0)
    res_s = metrics(rs, D2["dates"], D2["lab"], k0)
    fy = funding_by_year(D)
    gates = {
        "G1_ann_net_ge_7pct": res["ann_net"] >= MIN_MU,
        "G2_positive_each_subyear": all(res[s]["ann_net"] > 0 for s in SUB),
        "G3_max_dd_ge_-10pct": res["max_dd"] >= MAX_DD,
        "G4_no_liq_breach": len(breaches) == 0,
        "G5_stress_ann_net_ge_7pct": res_s["ann_net"] >= MIN_MU,
    }
    passed = all(gates.values()) and timing["verified"]
    out = {"prereg": "PREREG_COIN_L1_A2_20261222.md", "prereg_sha256": "49ffe70d2866f663bf8b0d16452f4187d1bdcb3c649c93fc050bbef077803d80",
           "timing_check_DEV": timing, "decision_dates": [str(D["dates"][k]) for k in dec_idx], "trades": trades,
           "breaches": breaches, "base": res, "stress": res_s, "funding_by_year": fy, "gates": gates,
           "verdict": "PASS" if passed else "FAIL"}
    path = os.path.join(tdir, "L1A2_carry_20261222.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1, default=float)
    print(json.dumps(out, indent=1, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
