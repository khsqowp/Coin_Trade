"""V10 D4: frozen drawdown-2d on 2023-11..2026-11. Prereg docs/research/V10_PREREG_frozen_candidates_2.md and V9_PREREG_frozen_candidates_oos.md.
Uses the independent ir1_model (signal "drawdown", peak "high", 42-day) and V8_funding loaders; adds the high field here."""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ir1_model as M
import V8_funding as V8

NAME = "drawdown"
REF_NET = 1.1806            # IR1 reported drawdown-2d net on 2020-11..2023-10 (+118.06 percent)
HOLM = 0.05 / 9             # V10 bound: nine rules across V9 and V10
PERIODS = (("y1", "2023-11-01", "2024-10-31"), ("y2", "2024-11-01", "2025-10-31"), ("y3", "2025-11-01", "2026-11-30"))


def net(nav): return float(nav[-1] - 1)
def mdd(nav): return float(np.max(1 - nav / np.maximum.accumulate(nav)))


def high_for(D, names, start, end, days):
    cols = []
    for s in names:
        ks = []
        for z in V8.files(D, "binance_um_klines_1d_all", "1d", s, "1d"):
            if start[:7] <= z[-11:-4] <= end[:7]:
                d = V8.read(z, [0, 2, 7]); d.columns = ["t", "high", "volume"]; ks.append(d)
        k = pd.concat(ks); k = k[k.volume > 0]
        k.index = pd.to_datetime(k.t.astype("int64") // 86_400_000, unit="D")
        cols.append(k[~k.index.duplicated()].reindex(days).high.values.astype(float))
    return np.column_stack(cols)


def signal(p, btc):
    raw, controls, beta, eligible = M.features(p, btc, NAME)
    return M.residualize(raw, controls, beta, eligible), beta, eligible


def run(p, score, beta, eligible, first=0, phase=0, **kw):
    """Rebalance every 2 days from row first+phase; returns NAV starting at 1 on row first."""
    T = len(score); sched = np.arange(first + phase, T - 1, 2)
    orders = np.full((1, *score.shape), np.nan)
    orders[0, sched] = M.targets(score[sched], beta[sched], eligible[sched])
    cut = {k: v[first:] for k, v in p.items()}
    return M.account(cut, orders[:, first:], **kw)[0][:, 0]


def shift_p(p, s, beta, el, a, phase, observed):
    g = np.random.default_rng(83); T = len(s) - a
    sched = np.arange(a + phase, len(s) - 1, 2); exceed = 0
    for k in g.choice(np.arange(1, T), 1000, replace=False):
        sample = s[a + (sched - a - k) % T]
        orders = np.full((1, *s.shape), np.nan)
        orders[0, sched] = M.targets(sample, beta[sched], el[sched])
        nv = M.account({kk: v[a:] for kk, v in p.items()}, orders[:, a:])[0][:, 0]
        exceed += net(nv) >= observed
    return (exceed + 1) / 1001


def parity(D, syms):
    z = np.load(D + "/ir1_panel_full_20261206.npz"); fields = [str(f) for f in z["fields"]]
    old = {k: z["values"][:, i, :] for i, k in enumerate(fields)}; old["delist"] = np.nan_to_num(old["delist"])
    n0 = net(run(old, *signal(old, syms.index("BTCUSDT"))))
    days, names, p = V8.load(D, syms, "2020-11-01", "2023-10-31", True)
    p["high"] = high_for(D, names, "2020-11-01", "2023-10-31", days)
    nav = run(p, *signal(p, names.index("BTCUSDT")))
    mine = nav[1:] / nav[:-1] - 1
    ref = pd.read_csv(D + "/ir1_drawdown_nav_20261206.csv"); theirs = ref["return"].values[-len(mine):]
    n2 = net(nav); corr = float(np.corrcoef(mine, theirs)[0, 1])
    ok = abs(n0 - REF_NET) < 0.001 and abs(n2 - REF_NET) <= 0.25 * REF_NET and corr >= 0.97
    return ok, {"P1_old_panel_net": n0, "P2_rebuilt_net": n2, "P2_corr": corr, "symbols": len(names),
                "reference_net": REF_NET, "rel_tol": 0.25, "corr_min": 0.97, "verdict": "PASS" if ok else "NOT_EVALUABLE"}


def main():
    D = os.environ["TRADING_DATA_DIR"]; W = D + "/cache/v10_20261223/D4"; os.makedirs(W, exist_ok=True)
    syms = [str(s) for s in np.load(D + "/ir1_panel_full_20261206.npz")["symbols"]]
    print("panel symbols", len(syms))
    ok, par = parity(D, syms)
    json.dump(par, open(W + "/parity.json", "w"), indent=1); print("PARITY", json.dumps(par))
    if not ok:
        raise SystemExit("NOT_EVALUABLE: parity failed, new window not computed")

    days, names, p = V8.load(D, syms, "2023-08-01", "2026-11-30", True)
    p["high"] = high_for(D, names, "2023-08-01", "2026-11-30", days)
    b = names.index("BTCUSDT"); a = days.get_loc(pd.Timestamp("2023-11-01"))
    s, beta, el = signal(p, b); d = days[a:]
    per, rets = {}, []
    for phase in (0, 1):
        base = run(p, s, beta, el, a, phase)
        r = pd.Series(base[1:] / base[:-1] - 1, index=d); rets.append(r.values)
        res = {"net": net(base), "mdd": mdd(base),
               "net_12bp": net(run(p, s, beta, el, a, phase, fee=0.0012)),
               "net_delay1": net(run(p, s, beta, el, a, phase, delay=1))}
        res["periods"] = {k: float((1 + r[x:y]).prod() - 1) for k, x, y in PERIODS}
        res["shift_p"] = shift_p(p, s, beta, el, a, phase, res["net"])
        per[str(phase)] = res; print("offset", phase, json.dumps(res))

    avg = lambda key: float(np.mean([per[k][key] for k in per]))
    avg_periods = {k: float(np.mean([per[ph]["periods"][k] for ph in per])) for k, _, _ in PERIODS}
    avg_net, avg_12, avg_delay, avg_p = avg("net"), avg("net_12bp"), avg("net_delay1"), avg("shift_p")
    btc = p["close"][a:, b] / p["open"][a, b]; br = np.r_[btc[0] - 1, btc[1:] / btc[:-1] - 1]
    out = {"offsets": per, "avg": {"net": avg_net, "net_12bp": avg_12, "net_delay1": avg_delay,
                                   "shift_p": avg_p, "periods": avg_periods, "mdd": avg("mdd")},
           "btc_hold": float(btc[-1] - 1), "btc_plus_half_sleeve": float(np.prod(1 + br + 0.5 * np.mean(rets, axis=0)) - 1),
           "symbols_new": len(names), "holm_bound": HOLM}
    crit = {"G1": avg_net > 0, "G2": avg_12 > 0 and avg_delay > 0, "G3": avg_p < HOLM,
            "G4": sum(v > 0 for v in avg_periods.values()) >= 2}
    out["criteria"] = crit
    out["verdict"] = "FORWARD_CANDIDATE" if all(crit.values()) else "REJECT"
    json.dump(out, open(W + "/result.json", "w"), indent=1); print("RESULT", json.dumps(out))


if __name__ == "__main__":
    main()
