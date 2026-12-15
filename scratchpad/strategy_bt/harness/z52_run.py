"""Z52 one-shot spot confirmation of the 18 frozen Z47 rules (rules in z52_prereg.md).

Reuses unchanged from Z47 (z44_z47_run): FAMILY, TARGETS, signals, sharp, test_p.
Own code: spot daily loader, spot long/cash engine, windows, regimes, pass rule.
"""
import io
import json
from hashlib import sha256
from math import sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from ba2_eval import holm_adjust
from z44_z47_run import FAMILY, TARGETS, sharp, signals, test_p

TRADING = Path("/home/noroot/CODE/Coin_Trade/trading_data")
SPOT = TRADING / "external/crypto/binance/spot_klines_1m"
NPZ = TRADING / "external/binance_vision_2017_2019/panel/coin_pre2020_daily.npz"
NPZ_SHA = "6efc8b4532595864f724c5352e5896c43b21521aa9a3f7c19fcb84c75bb23b20"
OUT = TRADING / "external/binance_vision_2017_2019/z52/z52_result.json"
SYMS = ("BTCUSDT", "ETHUSDT")
FEE = 6 / 10_000
CUMULATIVE = (4_327_751, 5_205_418)


def spot_daily(symbol, start, end, strict=True):
    """UTC day open (first 1m open) and close (last 1m close); same rule as z37_data.btc_spot."""
    frames = []
    for month in pd.period_range(start, end, freq="M").astype(str):
        frame = pd.read_parquet(SPOT / symbol / f"{month}.parquet", columns=["open_time", "open", "close"])
        stamps = pd.to_datetime(frame.open_time, unit="ms", utc=True)
        keys = stamps.dt.normalize()
        first = stamps == keys
        last = stamps == keys + pd.Timedelta(minutes=1439)
        frames.append(pd.DataFrame({
            "open": pd.Series(frame.open[first].to_numpy(float), index=keys[first].dt.tz_localize(None)),
            "close": pd.Series(frame.close[last].to_numpy(float), index=keys[last].dt.tz_localize(None))}))
    days = pd.date_range(start, end, freq="D")
    out = pd.concat(frames).reindex(days)
    if strict and (out.isna().any().any() or (out <= 0).any().any()):
        raise ValueError(f"{symbol} spot daily not complete in {start}..{end}")
    return days, out["open"].to_numpy(), out["close"].to_numpy()


def npz_daily():
    raw = NPZ.read_bytes()
    if sha256(raw).hexdigest() != NPZ_SHA:
        raise ValueError("Z50 panel hash differs from prereg")
    z = np.load(io.BytesIO(raw), allow_pickle=False)
    meta = json.loads(z["meta"].tobytes())
    idx = [meta["symbols"].index(s) for s in SYMS]
    dates = pd.DatetimeIndex(meta["dates"])
    return dates, z["opens"][:, idx].astype(float), z["closes"][:, idx].astype(float)


def load_windows():
    """Each window: dates, opens, closes (T,2) with row 0 = anchor close."""
    d, o, c = npz_daily()
    both = np.isfinite(c).all(axis=1) & np.isfinite(o).all(axis=1)
    a0 = int(np.argmax(both))
    if str(d[-1].date()) != "2019-12-31":
        raise ValueError("A window end mismatch")
    audit = {"A_anchor": str(d[a0].date())}
    # Audit only: npz closes vs 1m-derived closes on the same days (not used for decisions).
    # 2017-08-17 is a partial 1m day (klines start 04:00 UTC), so the audit starts the day after the anchor.
    # Some early 1m days are incomplete (missing or duplicated minutes), so this audit ignores NaN days.
    rel = [np.abs(spot_daily(s, str(d[a0 + 1].date()), "2019-12-31", strict=False)[2] / c[a0 + 1:, k] - 1) for k, s in enumerate(SYMS)]
    audit["A_npz_vs_klines_max_rel"] = float(max(np.nanmax(x) for x in rel))
    audit["A_npz_vs_klines_days"] = int(min(np.isfinite(x).sum() for x in rel))
    windows = {"A": (d[a0:], o[a0:], c[a0:])}
    for name, start, end in (("B", "2020-01-01", "2020-10-31"), ("C", "2020-11-01", "2023-10-31")):
        cols = [spot_daily(s, start, end) for s in SYMS]
        windows[name] = (cols[0][0], np.column_stack([x[1] for x in cols]),
                         np.column_stack([x[2] for x in cols]))
    return windows, audit


def make_orders(c, target, lag, sig=None, fallback="cash"):
    """Z47 rule logic on spot. sig None = same-vol-target BTC reference (BTC always held)."""
    r = c[1:] / c[:-1] - 1
    out = {}
    for i in range(40, len(c) - lag, 7):
        if sig is None:
            w = np.array([1., 0.])
        else:
            w = sig[i].astype(float)
            if not w.any():
                out[i + lag] = np.array([1., 0.]) if fallback == "btc" else np.zeros(2)
                continue
            w = w / w.sum()
        vol = np.std(r[i - 20:i] @ w, ddof=1) * sqrt(365)
        out[i + lag] = w * min(1., target / 100 / max(vol, 1e-12))
    return out


def simulate(o, c, orders, fee=FEE):
    """Spot long/cash. Orders are target weights (BTC, ETH) of NAV, executed at open of key day.
    Holdings drift open->close. Final close liquidation pays one fee. Returns nav (T,), mean exposure."""
    T = len(c)
    H = np.zeros(2)
    cash = 1.0
    nav = np.ones(T)
    expo = np.zeros(T)
    for t in range(1, T):
        H = H * o[t] / c[t - 1]
        nav_o = H.sum() + cash
        if t in orders:
            fee_amt = fee * np.abs(orders[t] * nav_o - H).sum()
            nav_a = nav_o - fee_amt
            H = orders[t] * nav_a
            cash = nav_a - H.sum()
        H = H * c[t] / o[t]
        nav[t] = H.sum() + cash
        expo[t] = H.sum() / nav[t]
    nav[-1] -= fee * H.sum()
    return nav, float(expo[1:].mean())


def maxdd(nav):
    nav = np.asarray(nav, float)
    return float(np.max(1 - nav / np.maximum.accumulate(nav)))


def metrics(nav, days, exposure=None):
    lr = np.diff(np.log(nav))
    cagr = float(nav[-1] ** (365 / days) - 1)
    mdd = maxdd(nav)
    return dict(net=float(nav[-1] - 1), cagr=cagr, mdd=mdd, sharpe=sharp(lr),
                calmar=float(cagr / mdd) if mdd > 0 else None, exposure=exposure, days=int(days))


def regime(nav, dates, closes_btc, peak_month, end_day):
    """Window from the BTC close peak in peak_month to end_day; return and MDD inside it."""
    idx = np.flatnonzero(dates.to_period("M").astype(str) == peak_month)
    j0 = int(idx[np.argmax(closes_btc[idx])])
    j1 = int(np.flatnonzero(dates <= pd.Timestamp(end_day))[-1])
    seg = nav[j0:j1 + 1]
    return dict(start=str(dates[j0].date()), end=str(dates[j1].date()),
                ret=float(seg[-1] / seg[0] - 1), mdd=maxdd(seg))


def run_window(o, c):
    """All strategy, sensitivity and benchmark NAV paths for one window."""
    res = {"B1": simulate(o, c, {1: np.array([1., 0.])}),
           "B3": simulate(o, c, {1: np.array([.5, 0.])})}
    for target in TARGETS:
        res[("B2", target)] = simulate(o, c, make_orders(c, target, 1))
    sig_all = signals(c)
    for cell in FAMILY:
        name, target, fb = cell
        sig = sig_all[name]
        res[("rule", cell)] = simulate(o, c, make_orders(c, target, 1, sig, fb))
        res[("cost12", cell)] = simulate(o, c, make_orders(c, target, 1, sig, fb), fee=12 / 10_000)
        res[("delay2", cell)] = simulate(o, c, make_orders(c, target, 2, sig, fb))
    return res


def path_metrics(navs, first_day, last_day):
    """Chain A, B, C daily log returns into one path (1-day gaps ignored)."""
    lr = np.concatenate([np.diff(np.log(nav)) for nav in navs])
    nav = np.exp(np.r_[0., np.cumsum(lr)])
    return metrics(nav, (last_day - first_day).days), lr


def bear_ok(rule, base):
    return all(rule[y]["mdd"] <= base[y]["mdd"] - 0.25 and rule[y]["ret"] > base[y]["ret"]
               for y in ("2018", "2022"))


def build_rules(windows, runs, keys_all):
    """Per-rule record and the 18 frozen-rule pass flags. Keys: ('rule', cell), ('B1', None), ('B2', t), ('B3', None)."""
    a0, c_end = windows["A"][0][0], windows["C"][0][-1]
    path, lr, win, reg = {}, {}, {}, {}
    for key in keys_all:
        navs = [runs[n][key][0] for n in ("A", "B", "C")]
        path[key], lr[key] = path_metrics(navs, a0, c_end)
        win[key] = {n: metrics(runs[n][key][0], (windows[n][0][-1] - windows[n][0][0]).days, runs[n][key][1])
                    for n in ("A", "B", "C")}
        reg[key] = {
            "2018": regime(runs["A"][key][0], windows["A"][0], windows["A"][2][:, 0], "2017-12", "2018-12-31"),
            "2022": regime(runs["C"][key][0], windows["C"][0], windows["C"][2][:, 0], "2021-11", "2022-12-31")}
    pvals = [test_p(lr[("rule", cell)], lr[("B2", cell[1])]) for cell in FAMILY]
    holm18 = holm_adjust(pvals, 18)
    holm_sens = [holm_adjust(pvals, n) for n in CUMULATIVE]
    b1 = "B1"
    rows = []
    for i, cell in enumerate(FAMILY):
        key, ref = ("rule", cell), ("B2", cell[1])
        r1 = bear_ok(reg[key], reg[b1])
        r2 = (path[key]["cagr"] >= 0.5 * path[b1]["cagr"] and path[key]["calmar"] is not None
              and path[b1]["calmar"] is not None and path[key]["calmar"] > path[b1]["calmar"])
        r3 = all(win[key][n]["net"] > win[b1][n]["net"] for n in ("A", "B", "C"))
        r4 = path[key]["net"] > 0
        r5 = holm18[i] <= .05
        rows.append(dict(cell=list(cell), p=pvals[i], holm18=holm18[i],
                         holm_sens=[holm_sens[0][i], holm_sens[1][i]],
                         path=path[key], windows=win[key], regime=reg[key],
                         ref_path=path[ref], ref_windows=win[ref], ref_regime=reg[ref],
                         sens={k: dict(path=path[(k, cell)], R1_bear=bool(bear_ok(reg[(k, cell)], reg[b1])))
                               for k in ("cost12", "delay2")},
                         R1_bear=bool(r1), R2_path=bool(r2), R3_sign=bool(r3), R4_net=bool(r4), R5_holm=bool(r5),
                         **{"pass": bool(r1 and r2 and r3 and r4 and r5)}))
    base = dict(path=path[b1], windows=win[b1], regime=reg[b1])
    return rows, base


def main():
    if OUT.exists():
        raise FileExistsError("Z52 is one-shot; result exists")
    windows, audit = load_windows()
    runs = {n: run_window(o, c) for n, (dates, o, c) in windows.items()}
    keys_all = list(runs["A"].keys())
    rows, base = build_rules(windows, runs, keys_all)
    result = dict(audit=audit,
                  windows={n: dict(first=str(d[0].date()), last=str(d[-1].date()), rows=len(d))
                           for n, (d, _, _) in windows.items()},
                  fee=FEE, K=len(rows), rules=rows, benchmark_b1=base,
                  passes=int(sum(r["pass"] for r in rows)), cumulative_denominators=list(CUMULATIVE))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "x") as handle:
        json.dump(result, handle, default=float, ensure_ascii=False, indent=1)
    print("passes", result["passes"], "of", len(rows))
    print(OUT)


if __name__ == "__main__":
    main()
