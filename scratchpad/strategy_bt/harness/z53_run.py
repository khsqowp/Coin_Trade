"""Z53 one-shot blend of the frozen Z52 rule positions (rules in z53_prereg.md).

Reuses unchanged: z52_run (load_windows, make_orders, simulate, metrics, regime, path_metrics,
FEE, CUMULATIVE, OUT), z44_z47_run (FAMILY, signals, test_p), ba2_eval (holm_adjust).
Own code: position extraction (held), blend targets, monthly capture, pass rule.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ba2_eval import holm_adjust
from z44_z47_run import FAMILY, signals, test_p
from z52_run import (CUMULATIVE, FEE, OUT as Z52_OUT, load_windows, make_orders, metrics,
                     path_metrics, regime, simulate)

OUT = Path("/home/noroot/CODE/Coin_Trade/trading_data/external/binance_vision_2017_2019/z53/z53_result.json")
CASH_CELLS = [cell for cell in FAMILY if cell[2] == "cash"]
BTC_HALF = np.array([.5, 0.])
BTC_ONLY = np.array([1., 0.])
BLEND_K = 6


def held(o, c, orders, fee=FEE):
    """Same loop as z52_run.simulate; also returns post-trade open weights W (T,2), NAV of BTC/ETH fractions."""
    T = len(c)
    H = np.zeros(2)
    cash = 1.0
    nav = np.ones(T)
    W = np.zeros((T, 2))
    for t in range(1, T):
        H = H * o[t] / c[t - 1]
        nav_o = H.sum() + cash
        if t in orders:
            fee_amt = fee * np.abs(orders[t] * nav_o - H).sum()
            nav_a = nav_o - fee_amt
            H = orders[t] * nav_a
            cash = nav_a - H.sum()
        W[t] = H / (H.sum() + cash)
        H = H * c[t] / o[t]
        nav[t] = H.sum() + cash
    nav[-1] -= fee * H.sum()
    return nav, W


def blend_orders(target):
    """Daily target fractions at every open after the anchor (daily rebalance)."""
    return {t: target[t] for t in range(1, len(target))}


def rule_positions(o, c):
    """Per-cell NAV and post-trade weights for one window; NAV must equal Z52 simulate."""
    sig_all = signals(c)
    navs, weights = {}, {}
    for cell in FAMILY:
        name, target, fb = cell
        orders = make_orders(c, target, 1, sig_all[name], fb)
        nav, W = held(o, c, orders)
        ref_nav, _ = simulate(o, c, orders)
        assert np.allclose(nav, ref_nav, rtol=0, atol=1e-12), ("NAV mismatch", cell)
        navs[cell], weights[cell] = nav, W
    return navs, weights


def portfolio_targets(weights, T):
    """Blend target fractions per day (T,2) for all K=6 portfolios plus BTC/cash reference."""
    x_s = np.mean([weights[cell] for cell in CASH_CELLS], axis=0)
    x_all = np.mean([weights[cell] for cell in FAMILY], axis=0)
    out = {"S": x_s}
    for w in (0.25, 0.5, 0.75):
        out[f"P{w}"] = w * BTC_ONLY + (1 - w) * x_s
    out["S9+BTCfallback9"] = x_all
    out["BTC50/cash50"] = np.tile(BTC_HALF, (T, 1))
    return out


def build_window(o, c, weights_by_cell):
    """All NAVs in one window: portfolios, B1, B2 at 20/30/40."""
    T = len(c)
    navs, expo = {}, {}
    for key, tgt in portfolio_targets(weights_by_cell, T).items():
        navs[key], expo[key] = simulate(o, c, blend_orders(tgt))
    navs["B1"], expo["B1"] = simulate(o, c, {1: BTC_ONLY})
    for target in (20, 30, 40):
        navs[f"B2_{target}"], expo[f"B2_{target}"] = simulate(o, c, make_orders(c, target, 1))
    return navs, expo


def monthly(lr_series):
    m = lr_series.groupby(lr_series.index.to_period("M")).sum()
    return np.expm1(m)


def capture(port_lr, btc_lr):
    pm, bm = monthly(port_lr), monthly(btc_lr)
    up, down = bm > 0, bm < 0
    return dict(up=float(pm[up].mean() / bm[up].mean()), down=float(pm[down].mean() / bm[down].mean()),
                up_months=int(up.sum()), down_months=int(down.sum()))


def main():
    if OUT.exists():
        raise FileExistsError("Z53 is one-shot; result exists")
    windows, audit = load_windows()
    z52 = json.loads(Z52_OUT.read_text())
    z52_by_cell = {tuple(r["cell"]): r for r in z52["rules"]}

    per_window = {}
    for n, (dates, o, c) in windows.items():
        navs_cell, w_cell = rule_positions(o, c)
        navs, expo = build_window(o, c, w_cell)
        per_window[n] = dict(dates=dates, navs=navs, expo=expo, cell_navs=navs_cell, w_cell=w_cell)
    # Reproduction: rule net per window must match the frozen Z52 result.
    for cell in FAMILY:
        for n in ("A", "B", "C"):
            net = float(per_window[n]["cell_navs"][cell][-1] - 1)
            ref = z52_by_cell[cell]["windows"][n]["net"]
            assert abs(net - ref) < 1e-9, ("Z52 reproduction failed", cell, n, net, ref)

    keys = list(per_window["A"]["navs"].keys())
    a0, c_end = windows["A"][0][0], windows["C"][0][-1]
    path, lr = {}, {}
    for key in keys:
        path[key], lr[key] = path_metrics([per_window[n]["navs"][key] for n in ("A", "B", "C")], a0, c_end)
    win = {key: {n: metrics(per_window[n]["navs"][key], (windows[n][0][-1] - windows[n][0][0]).days,
                            per_window[n]["expo"][key]) for n in ("A", "B", "C")} for key in keys}
    reg = {key: {"2018": regime(per_window["A"]["navs"][key], windows["A"][0], windows["A"][2][:, 0],
                                "2017-12", "2018-12-31"),
                 "2022": regime(per_window["C"]["navs"][key], windows["C"][0], windows["C"][2][:, 0],
                                "2021-11", "2022-12-31")} for key in keys}
    lr_index = pd.DatetimeIndex(np.concatenate([per_window[n]["dates"][1:] for n in ("A", "B", "C")]))
    lr_s = {key: pd.Series(lr[key], index=lr_index) for key in keys}
    cap = {key: capture(lr_s[key], lr_s["B1"]) for key in keys}

    ports = ["S", "P0.25", "P0.5", "P0.75", "S9+BTCfallback9", "BTC50/cash50"]
    assert len(ports) == BLEND_K
    pvals = [test_p(lr[p], lr["B2_30"]) for p in ports]
    holm = holm_adjust(pvals, BLEND_K)
    holm_sens = [holm_adjust(pvals, n) for n in CUMULATIVE]

    # Cost sensitivity 12 bp (report only): re-run blend engine with 12bp on the same daily targets.
    cost12_nav = {}
    for n in ("A", "B", "C"):
        _, o, c = windows[n]
        tg = portfolio_targets(per_window[n]["w_cell"], len(c))
        cost12_nav[n] = {p: simulate(o, c, blend_orders(tg[p]), fee=12 / 10_000)[0] for p in ports}
    cost12_path = {p: path_metrics([cost12_nav[n][p] for n in ("A", "B", "C")], a0, c_end)[0] for p in ports}

    b1 = path["B1"]
    rows = []
    for i, p in enumerate(ports):
        m = path[p]
        r = {
            "portfolio": p,
            "path": m,
            "windows": win[p],
            "regime": reg[p],
            "capture": cap[p],
            "p": pvals[i],
            "holm6": holm[i],
            "holm_sens": {str(k): holm_sens[j][i] for j, k in enumerate(CUMULATIVE)},
            "cost12_path": cost12_path[p],
            "exposure_path": float(np.mean([per_window[n]["expo"][p] for n in ("A", "B", "C")])),
            "C1_cagr": bool(m["cagr"] >= 0.8 * b1["cagr"]),
            "C2_calmar": bool(m["calmar"] is not None and b1["calmar"] is not None and m["calmar"] > b1["calmar"]),
            "C3_bear_mdd": bool(all(reg[p][y]["mdd"] <= reg["B1"][y]["mdd"] - 0.15 for y in ("2018", "2022"))),
            "C4_excess_calmar_sign": bool(all(win[p][n]["calmar"] - win["B1"][n]["calmar"] > 0 for n in ("A", "B", "C"))),
            "C5_holm": bool(holm[i] < 0.05),
            "C6_net_pos": bool(m["net"] > 0),
        }
        r["pass"] = bool(all(r[k] for k in ("C1_cagr", "C2_calmar", "C3_bear_mdd", "C4_excess_calmar_sign",
                                            "C5_holm", "C6_net_pos")))
        rows.append(r)

    refs = {k: dict(path=path[k], windows=win[k], regime=reg[k]) for k in ("B1", "B2_20", "B2_30", "B2_40")}
    result = dict(audit=audit, fee=FEE, K=BLEND_K, portfolios=rows, benchmarks=refs,
                  passes=int(sum(r["pass"] for r in rows)), cumulative_denominators=list(CUMULATIVE))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "x") as handle:
        json.dump(result, handle, default=float, ensure_ascii=False, indent=1)
    print("passes", result["passes"], "of", BLEND_K)
    print(OUT)


if __name__ == "__main__":
    main()
