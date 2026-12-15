#!/usr/bin/env python3
"""Z61 independent audit of Z52 (18 cash/BTC-switch rules, B1/B2 benchmarks) and the
Z53 S9+BTCfallback9 blend, window A only (2017-08-17..2019-12-31, daily npz).

Written from the Z52/Z53 prereg spec. Does NOT import z44/z52/z53 code.
Accounting: decision at close t, fill at open t+1, fee 6bp on traded notional
(paid from cash), liquidation at last close with one-way fee, no funding, no interest.

Usage: TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data python3 z61_audit.py [--dc-stateless] [--write]
"""
import hashlib
import json
import math
import os
import sys

import numpy as np

FEE = 0.0006
SQRT365 = math.sqrt(365.0)
WARM = 40          # warmup and momentum/Donchian lookback (days)
STEP = 7           # decision every 7 days, first decision at anchor+40
VOL_N = 20         # target-vol lookback (daily basket returns)
TARGETS = (0.20, 0.30, 0.40)
SIGNALS = ("ma", "dc", "mom")
FALLBACKS = ("cash", "btc")
A_START, A_END = "2017-08-17", "2019-12-31"   # holdout guard: nothing after A_END is loaded
NPZ_SHA256 = "6efc8b4532595864f724c5352e5896c43b21521aa9a3f7c19fcb84c75bb23b20"


def trading_dir():
    return os.environ["TRADING_DATA_DIR"]


def npz_path():
    return os.path.join(trading_dir(), "external", "binance_vision_2017_2019", "panel", "coin_pre2020_daily.npz")


def load_window_a(path=None):
    path = path or npz_path()
    raw = open(path, "rb").read()
    assert hashlib.sha256(raw).hexdigest() == NPZ_SHA256, "panel npz hash mismatch"
    z = np.load(path, allow_pickle=False)
    meta = json.loads(bytes(z["meta"]).decode())
    syms = meta["symbols"]
    cols = [syms.index("BTCUSDT"), syms.index("ETHUSDT")]
    dates = np.array(z["dates_ms"], dtype="int64").astype("datetime64[ms]").astype("datetime64[D]")
    close_all, open_all = z["closes"], z["opens"]
    assert np.array_equal(close_all[:, cols], z["view_signal_close"][:, cols], equal_nan=True)
    close, open_ = close_all[:, cols], open_all[:, cols]
    start = int(np.argmax(np.isfinite(close).all(axis=1)))          # first day both closes are finite
    end = int(np.where(dates == np.datetime64(A_END))[0][0])
    d, c, o = dates[start:end + 1], close[start:end + 1], open_[start:end + 1]
    assert str(d[0]) == A_START, f"anchor is {d[0]}"
    assert np.isfinite(c).all() and np.isfinite(o).all(), "BTC/ETH NaN inside window A"
    assert (np.diff(d).astype("int64") == 1).all(), "gap in daily dates"
    assert d[-1] <= np.datetime64(A_END)
    return d, o, c


def on_series(c, kind, dc_mode="state"):
    """Signal state per day using closes up to and including t only."""
    n = len(c)
    on = np.zeros(n, dtype=bool)
    if kind == "ma":
        for t in range(WARM - 1, n):
            on[t] = c[t - 9:t + 1].mean() > c[t - WARM + 1:t + 1].mean()
    elif kind == "dc":
        state = False
        for t in range(WARM, n):
            hi, lo = c[t - WARM:t].max(), c[t - WARM:t].min()
            if dc_mode == "stateless":
                on[t] = c[t] > hi
            else:
                if c[t] > hi:
                    state = True
                elif c[t] < lo:
                    state = False
                on[t] = state
    elif kind == "mom":
        for t in range(WARM, n):
            on[t] = c[t] / c[t - WARM] - 1.0 > 0
    else:
        raise ValueError(kind)
    return on


def weights_at(t, on, ret, tgt, fb):
    """Target NAV fractions (BTC, ETH) decided at close t."""
    s = on[t]
    if not s.any():
        return np.array([1.0, 0.0]) if fb == "btc" else np.zeros(2)
    eq = s.astype(float) / s.sum()
    basket = ret[t - VOL_N + 1:t + 1] @ eq
    vol = basket.std(ddof=1) * SQRT365
    e = 1.0 if vol <= 0 else min(1.0, tgt / vol)
    return e * eq


def decision_days(n):
    return [t for t in range(WARM, n - 1) if (t - WARM) % STEP == 0]


def fill_nav(value, held, w, fee=FEE):
    """NAV after paying fee on traded notional |w*N - held| (fixed point)."""
    n = value
    for _ in range(200):
        n_new = value - fee * np.abs(w * n - held).sum()
        if abs(n_new - n) <= 1e-15 * value:
            return n_new
        n = n_new
    raise RuntimeError("fill did not converge")


def simulate(o, c, orders=None, daily=None, fee=FEE):
    """orders[t]: decided at close t, filled at open t+1. daily[t]: filled at open t every day."""
    n = len(c)
    sh = np.zeros(2)
    cash = 1.0
    nav = np.ones(n)
    inv = np.zeros(n)
    post = np.zeros((n, 2))
    for t in range(1, n):
        held = sh * o[t]
        value = cash + held.sum()
        if daily is not None:
            w = daily[t]
        else:
            w = orders.get(t - 1) if orders else None
        if w is not None:
            m = fill_nav(value, held, w, fee)
            sh = w * m / o[t]
            cash = m * (1.0 - w.sum())
            value = m
        post[t] = sh * o[t] / value
        inv[t] = (sh * c[t]).sum()
        nav[t] = cash + inv[t]
    nav_f = nav.copy()
    nav_f[-1] = nav[-1] - fee * inv[-1]            # liquidate at last close, one-way fee
    return {"nav": nav_f, "expo": inv[1:] / nav[1:], "post": post}


def metrics(d, nav, expo):
    cal = int((d[-1] - d[0]).astype(int))
    final = float(nav[-1])
    cagr = final ** (365.0 / cal) - 1.0
    mdd = float((1.0 - nav / np.maximum.accumulate(nav)).max())
    r = nav[1:] / nav[:-1] - 1.0
    sharpe = SQRT365 * r.mean() / r.std(ddof=0)
    return {"net": final - 1.0, "cagr": cagr, "mdd": mdd, "sharpe": float(sharpe),
            "calmar": cagr / mdd, "exposure": float(expo.mean()), "days": cal}


def regime_2018(d, nav, c):
    ds = d.astype(str)
    cand = np.where(np.char.startswith(ds, "2017-12"))[0]
    start = int(cand[np.argmax(c[cand, 0])])
    end = int(np.where(ds == "2018-12-31")[0][0])
    seg = nav[start:end + 1]
    return {"start": str(d[start]), "end": "2018-12-31", "ret": float(seg[-1] / seg[0] - 1.0),
            "mdd": float((1.0 - seg / np.maximum.accumulate(seg)).max())}


def run_all(d, o, c, dc_mode="state"):
    n = len(c)
    ret = np.zeros((n, 2))
    ret[1:] = c[1:] / c[:-1] - 1.0
    ons = {k: np.column_stack([on_series(c[:, 0], k, dc_mode), on_series(c[:, 1], k, dc_mode)]) for k in SIGNALS}
    dec = decision_days(n)
    res = {}
    for sig in SIGNALS:
        for tgt in TARGETS:
            for fb in FALLBACKS:
                orders = {t: weights_at(t, ons[sig], ret, tgt, fb) for t in dec}
                res["%s_%d_%s" % (sig, int(tgt * 100), fb)] = simulate(o, c, orders=orders)
    btc_on = np.column_stack([np.ones(n, bool), np.zeros(n, bool)])
    res["B1"] = simulate(o, c, orders={0: np.array([1.0, 0.0])})
    for tgt in TARGETS:
        orders = {t: weights_at(t, btc_on, ret, tgt, "cash") for t in dec}
        res["B2_%d" % int(tgt * 100)] = simulate(o, c, orders=orders)
    cash9 = [k for k in res if k.endswith("_cash") and k.split("_")[0] in SIGNALS]
    all18 = [k for k in res if k.split("_")[0] in SIGNALS]
    for name, keys in (("S", cash9), ("S9+BTCfallback9", all18)):
        daily = np.mean([res[k]["post"] for k in keys], axis=0)
        res[name] = simulate(o, c, daily=daily)
    out = {}
    for name, r in res.items():
        out[name] = {"A": metrics(d, r["nav"], r["expo"]), "reg2018": regime_2018(d, r["nav"], c)}
    return out


def ref_entries(z52_path, z53_path):
    """Reference A-window values from the Z52/Z53 result JSONs (read-only comparison)."""
    ref = {}
    z52 = json.load(open(z52_path))
    for r in z52["rules"]:
        sig, tgt, fb = r["cell"]
        ref["%s_%d_%s" % (sig, tgt, fb)] = {"A": r["windows"]["A"], "reg2018": r["regime"]["2018"]}
    ref["B1"] = {"A": z52["benchmark_b1"]["windows"]["A"], "reg2018": z52["benchmark_b1"]["regime"]["2018"]}
    z53 = json.load(open(z53_path))
    b = z53["benchmarks"]["B2_30"]
    ref["B2_30"] = {"A": b["windows"]["A"], "reg2018": b["regime"]["2018"]}
    for p in z53["portfolios"]:
        if p["portfolio"] in ("S", "S9+BTCfallback9"):
            ref[p["portfolio"]] = {"A": p["windows"]["A"], "reg2018": p["regime"]["2018"]}
    return ref


def compare(mine, ref, tol_cagr=0.005, tol_mdd=0.01):
    rows, flags = [], []
    for key in sorted(ref):
        if key not in mine:
            continue
        a, b = mine[key]["A"], ref[key]["A"]
        rows.append((key, a, b, mine[key]["reg2018"], ref[key]["reg2018"]))
        if abs(a["cagr"] - b["cagr"]) > tol_cagr or abs(a["mdd"] - b["mdd"]) > tol_mdd:
            flags.append(key)
    return rows, flags


def main(argv):
    dc_mode = "stateless" if "--dc-stateless" in argv else "state"
    d, o, c = load_window_a()
    mine = run_all(d, o, c, dc_mode)
    tdir = trading_dir()
    ref = ref_entries(os.path.join(tdir, "external/binance_vision_2017_2019/z52/z52_result.json"),
                      os.path.join(tdir, "external/binance_vision_2017_2019/z53/z53_result.json"))
    rows, flags = compare(mine, ref)
    print("window A: %s..%s, dc_mode=%s" % (d[0], d[-1], dc_mode))
    for key, a, b, m18, r18 in rows:
        print("%-16s net %8.4f/%8.4f | cagr %.4f/%.4f (d %+.4f) | mdd %.4f/%.4f (d %+.4f) | "
              "calmar %.3f/%.3f | sharpe %.3f/%.3f | 2018 ret %+.4f/%+.4f mdd %.4f/%.4f"
              % (key, a["net"], b["net"], a["cagr"], b["cagr"], a["cagr"] - b["cagr"],
                 a["mdd"], b["mdd"], a["mdd"] - b["mdd"], a["calmar"], b["calmar"],
                 a["sharpe"], b["sharpe"], m18["ret"], r18["ret"], m18["mdd"], r18["mdd"]))
    print("flags (|dCAGR|>0.5pp or |dMDD|>1pp):", flags)
    if "--write" in argv:
        out = os.path.join(tdir, "external/binance_vision_2017_2019/z61")
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "z61_result_%s.json" % dc_mode), "x") as f:
            json.dump({"window": "A", "dc_mode": dc_mode, "mine": mine, "flags": flags}, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
