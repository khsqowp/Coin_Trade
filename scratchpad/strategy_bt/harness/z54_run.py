"""Z54 one-shot cross-market check of the frozen Z47 cash-switch rules on US ETFs (rules in z54_prereg.md).

Reuses unchanged: z42_run.us_input (TRAIN guard, adjusted open/close), z44_z47_run (FAMILY, signals, test_p),
ba2_eval.holm_adjust, z52_run (metrics, regime, CUMULATIVE).
Own code: n-asset long/cash engine with the Z52/Z53 accounting, rule weights, blends, benchmarks, halves, pass rule.
"""
import json
import os
from math import sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from ba2_eval import holm_adjust
from z42_run import us_input
from z44_z47_run import FAMILY, signals, test_p
from z52_run import CUMULATIVE, metrics, regime

OUT = Path("/home/noroot/CODE/Coin_Trade/trading_data/external/us_etf_z54/z54_result.json")
CUTOFF = pd.Timestamp("2018-10-26")
HALF_END = pd.Timestamp("2011-12-31")
FEE, FEE_SENS = 5 / 10_000, 10 / 10_000
LAG, LAG_SENS = 1, 2
CASH_CELLS = [cell for cell in FAMILY if cell[2] == "cash"]
WS = (0.25, 0.5, 0.75)
PRIMARY_K = 4
EPISODES = {"2008-09": ("2007-10", "2009-03-31"), "2011": ("2011-04", "2011-10-31"),
            "2015-16": ("2015-05", "2016-02-29"), "2018-Q4": ("2018-09", "2018-10-26")}
CONFIGS = {"base": (FEE, LAG), "cost10": (FEE_SENS, LAG), "delay2": (FEE, LAG_SENS)}


def run(o, c, orders, fee=FEE):
    """Long/cash over n assets, same accounting as z52_run.simulate (generic in n).
    Returns nav (T,), post-trade open weights (T,n) and mean exposure."""
    T, n = c.shape
    H = np.zeros(n)
    cash = 1.0
    nav = np.ones(T)
    weights = np.zeros((T, n))
    expo = np.zeros(T)
    for t in range(1, T):
        H = H * o[t] / c[t - 1]
        nav_o = H.sum() + cash
        if t in orders:
            fee_amt = fee * np.abs(orders[t] * nav_o - H).sum()
            nav_a = nav_o - fee_amt
            H = orders[t] * nav_a
            cash = nav_a - H.sum()
        weights[t] = H / (H.sum() + cash)
        H = H * c[t] / o[t]
        nav[t] = H.sum() + cash
        expo[t] = H.sum() / nav[t]
    nav[-1] -= fee * H.sum()
    return nav, weights, float(expo[1:].mean())


def make_orders(c, target, lag, sig=None):
    """Z52 make_orders for n assets. sig None = same-vol reference (always held, all assets)."""
    r = c[1:] / c[:-1] - 1
    n = c.shape[1]
    out = {}
    for i in range(40, len(c) - lag, 7):
        if sig is None:
            w = np.ones(n)
        else:
            w = sig[i].astype(float)
            if not w.any():
                out[i + lag] = np.zeros(n)
                continue
            w = w / w.sum()
        vol = np.std(r[i - 20:i] @ w, ddof=1) * sqrt(365)
        out[i + lag] = w * min(1., target / 100 / max(vol, 1e-12))
    return out


def const_orders(value, T):
    return {t: value for t in range(1, T)}


def blend_orders(target):
    return {t: target[t] for t in range(1, len(target))}


def monthly_orders(dates, value):
    months = dates.to_period("M")
    starts = {1} | {int(t) for t in np.flatnonzero(months[1:] != months[:-1]) + 1}
    return {t: value for t in starts}


def stats(nav, expo, dates, spy_close, k1):
    """Full path, halves (H2 base = last H1 session) and the preregistered episode windows."""
    return dict(
        path=metrics(nav, (dates[-1] - dates[0]).days, expo),
        H1=metrics(nav[:k1 + 1] / nav[0], (dates[k1] - dates[0]).days),
        H2=metrics(nav[k1:] / nav[k1], (dates[-1] - dates[k1]).days),
        episodes={name: regime(nav, dates, spy_close, peak, end) for name, (peak, end) in EPISODES.items()})


def evaluate(o, c, fee, lag, dates, spy_close, k1):
    """Rules, blends and benchmarks for one asset at one cost and delay. Returns stats and daily log returns."""
    T = len(c)
    sig_all = signals(c)
    weights, rules, navs, stat = {}, {}, {}, {"rules": {}, "portfolios": {}, "benchmarks": {}}
    for cell in CASH_CELLS:
        name, target, _ = cell
        nav, weights[cell], expo = run(o, c, make_orders(c, target, lag, sig_all[name]), fee)
        stat["rules"][f"{name}{target}"] = stats(nav, expo, dates, spy_close, k1)
    share = np.mean([weights[cell] for cell in CASH_CELLS], axis=0)
    targets = {"S": share, **{f"P{w}": w + (1 - w) * share for w in WS}}
    for key, target in targets.items():
        navs[key], _, expo = run(o, c, blend_orders(target), fee)
        stat["portfolios"][key] = stats(navs[key], expo, dates, spy_close, k1)
    bench = {"B1": ({1: np.ones(1)}, c)}
    for tgt in (20, 30, 40):
        bench[f"B2_{tgt}"] = (make_orders(c, tgt, lag, None), c)
    bench["H50"] = (const_orders(np.array([.5]), T), c)
    for key, (orders, _) in bench.items():
        navs[key], _, expo = run(o, c, orders, fee)
        stat["benchmarks"][key] = stats(navs[key], expo, dates, spy_close, k1)
    lr = {key: np.diff(np.log(nav)) for key, nav in navs.items()}
    return dict(stat=stat, lr=lr)


def judge(port, bh, p_value, holm_p=None):
    """C1-C4 as preregistered; C5 (Holm, SPY primary) only when holm_p is given."""
    cagr_ok = port["path"]["cagr"] >= 0.8 * bh["path"]["cagr"]
    calmar_ok = (port["path"]["calmar"] is not None and bh["path"]["calmar"] is not None
                 and port["path"]["calmar"] > bh["path"]["calmar"])
    bear_ok = port["episodes"]["2008-09"]["mdd"] <= bh["episodes"]["2008-09"]["mdd"] - 0.15
    halves_ok = all(port[h]["calmar"] - bh[h]["calmar"] > 0 for h in ("H1", "H2"))
    row = dict(C1=bool(cagr_ok), C2=bool(calmar_ok), C3=bool(bear_ok), C4=bool(halves_ok), p=float(p_value))
    if holm_p is None:
        row["pass_without_holm"] = bool(cagr_ok and calmar_ok and bear_ok and halves_ok)
        row["raw_p_below_05"] = bool(p_value < .05)
    else:
        row["holm"] = float(holm_p)
        row["C5"] = bool(holm_p < .05)
        row["pass"] = bool(cagr_ok and calmar_ok and bear_ok and halves_ok and holm_p < .05)
    return row


def main():
    if OUT.exists():
        raise FileExistsError("Z54 is one-shot; result exists")
    if os.environ.get("TRADING_DATA_DIR") != "/home/noroot/CODE/Coin_Trade/trading_data":
        raise ValueError("TRADING_DATA_DIR must be the server trading_data directory")
    opening, close, qa = us_input()
    if close.index.max() > CUTOFF:
        raise ValueError("US row after TRAIN cutoff")
    dates = pd.DatetimeIndex(close.index)
    k1 = int(np.flatnonzero(dates <= HALF_END)[-1])
    O, C = opening.to_numpy(float), close.to_numpy(float)
    col = {s: i for i, s in enumerate(close.columns)}
    spy_close = C[:, col["SPY"]]
    assets = {s: (O[:, [col[s]]], C[:, [col[s]]]) for s in ("SPY", "QQQ", "EFA")}
    o2, c2 = O[:, [col["SPY"], col["IEF"]]], C[:, [col["SPY"], col["IEF"]]]

    out_configs, passes = {}, {}
    for label, (fee, lag) in CONFIGS.items():
        out_configs[label] = {}
        for sym, (o, c) in assets.items():
            ev = evaluate(o, c, fee, lag, dates, spy_close, k1)
            if sym == "SPY":
                nav60, _, expo60 = run(o2, c2, monthly_orders(dates, np.array([.6, .4])), fee)
                ev["stat"]["benchmarks"]["M6040"] = stats(nav60, expo60, dates, spy_close, k1)
                ev["lr"]["M6040"] = np.diff(np.log(nav60))
            keys = list(ev["stat"]["portfolios"])
            pvals = {k: test_p(ev["lr"][k], ev["lr"]["B2_30"]) for k in keys}
            holm = dict(zip(keys, holm_adjust([pvals[k] for k in keys], PRIMARY_K))) if sym == "SPY" else {}
            bh = ev["stat"]["benchmarks"]["B1"]
            judged = {k: judge(ev["stat"]["portfolios"][k], bh, pvals[k], holm.get(k)) for k in keys}
            entry = dict(portfolios={k: dict(ev["stat"]["portfolios"][k], judge=judged[k]) for k in keys},
                         benchmarks=ev["stat"]["benchmarks"], rules=ev["stat"]["rules"], p_vs_B2_30=pvals)
            if sym == "SPY":
                entry["holm_sensitivity"] = {str(n): dict(zip(keys, holm_adjust(
                    [pvals[k] for k in keys], n))) for n in CUMULATIVE}
            out_configs[label][sym] = entry
        passes[label] = sum(out_configs[label]["SPY"]["portfolios"][k]["judge"]["pass"]
                            for k in out_configs[label]["SPY"]["portfolios"])

    result = dict(audit=dict(qa=qa, rows=len(dates), first=str(dates[0].date()), last=str(dates[-1].date()),
                             cutoff=str(CUTOFF.date()), half_split=str(dates[k1].date()),
                             fee=FEE, fee_sens=FEE_SENS, lag=LAG, lag_sens=LAG_SENS),
                  K=PRIMARY_K, passes=passes, configs=out_configs,
                  cumulative_denominators=list(CUMULATIVE),
                  excluded=["BTCfallback variants", "S9+BTCfallback9 (18 rules)"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "x") as handle:
        json.dump(result, handle, default=float, ensure_ascii=False, indent=1)
    print("passes", passes, "of", PRIMARY_K)
    print(OUT)


if __name__ == "__main__":
    main()
