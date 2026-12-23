"""E9 blind replication of the A4 delta-neutral funding carry, written from the PREREG text only.

Descriptive verification. Adds 0 cells to the denominator.
Data: daily arrays from trading_data/cache/goal_20261223/a3 (2020-01-01..2023-10-31 only).
"""
import datetime as dt
import json
import sys

import numpy as np

D = "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/a3/"
OUT = "/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/E9_blind_result.json"
N, START, END = 1400, 182, 1399  # 2020-07-01 .. 2023-10-31
T0_MS = 1577836800000
EPOCH = dt.date(2020, 1, 1)
QD = {i for i in range(N) if (EPOCH + dt.timedelta(days=i)).day == 1
      and (EPOCH + dt.timedelta(days=i)).month in (1, 4, 7, 10)}
THETA = 1e-4
MAINT = 0.055


def load(sym):
    z = np.load(D + f"A3_{sym}USDT.npz")
    t = z["st_t"]
    assert np.array_equal((t - T0_MS) // (8 * 3600 * 1000), np.arange(3 * N)), "settlement grid"
    return dict(So=z["S_o"], Sc=z["S_c"], Po=z["P_o"], Ph=z["P_h"], Pc=z["P_c"],
                r=z["st_r"].reshape(N, 3), m=z["st_m"].reshape(N, 3))


def gate_of(x):
    fs = x["r"].sum(axis=1)
    g = np.zeros(N, dtype=bool)
    for d in range(START, END + 1):
        g[d] = fs[d - 180:d].mean() > THETA  # window [d-180, d-1]
    return g


def is_breach(C, u, Pref, H):
    return C + u * (Pref - H) <= MAINT * u * H


def sleeve(x, gate, E0, bp, delay):
    c = bp * 1e-4
    So, Sc, Po, Ph, Pc, r, m = (x[k] for k in ("So", "Sc", "Po", "Ph", "Pc", "r", "m"))
    pos, u, C, Pref, cash = False, 0.0, 0.0, 0.0, E0
    eq = np.full(N, np.nan)
    eq[START - 1] = E0
    pend_roll, pend_act = None, None
    ev = dict(rolls=0, entries=0, topups=0, releases=0, notional=0.0, id_err=0.0,
              margin_err=0.0, clamp=0, bA=[], bB=[])
    for d in range(START, END + 1):
        S_o, P_o = So[d], Po[d]
        if pos:
            C += r[d, 0] * u * m[d, 0]  # 00:00 settlement credited to units held at open
        want = None
        if pend_roll is not None:
            want, pend_roll = pend_roll, None
        elif d in QD and delay == 0:
            want = bool(gate[d])
        if want is not None:
            if pos:
                notional = u * (S_o + P_o)
                eqn = u * S_o + C + u * (Pref - P_o) - c * notional
                ev["notional"] += notional
                ev["rolls"] += 1
            else:
                eqn = cash
            pos, u, C, pend_act = False, 0.0, 0.0, None
            if want:
                u = eqn / (S_o + P_o)
                C = u * P_o - c * u * (S_o + P_o)
                Pref, pos, cash = P_o, True, 0.0
                ev["notional"] += u * (S_o + P_o)
                ev["entries"] += 1
                ev["id_err"] = max(ev["id_err"], abs((u * S_o + C) - (eqn - c * u * (S_o + P_o))))
            else:
                cash = eqn
        H = Ph[d]
        if pos and is_breach(C, u, Pref, H):
            ev["bA"].append(d)
        if pos:
            C += r[d, 1] * u * m[d, 1] + r[d, 2] * u * m[d, 2]  # 08:00, 16:00 to new units
            if is_breach(C, u, Pref, H):
                ev["bB"].append(d)
        if pos:
            P_c, S_c = Pc[d], Sc[d]
            A = C + u * (Pref - P_c)
            mg = A / (u * P_c)
            trig = "top" if mg < 0.6 else ("rel" if mg > 1.6 else None)
            if delay == 0:
                kind = trig
            else:
                kind, pend_act = pend_act, trig
            if kind is not None:
                delta = (u * P_c - A) / (S_c + P_c)
                if delta > u:
                    delta = u
                    ev["clamp"] += 1
                if delta != 0.0:
                    cost = c * abs(delta) * (S_c + P_c)
                    C_new = A + delta * S_c - cost
                    u_new = u - delta
                    ev["id_err"] = max(ev["id_err"], abs((u * S_c + A) - (u_new * S_c + C_new) - cost))
                    ev["margin_err"] = max(ev["margin_err"], abs(C_new + cost - u_new * P_c))
                    u, C, Pref = u_new, C_new, P_c
                    ev["notional"] += abs(delta) * (S_c + P_c)
                    ev["topups" if delta > 0 else "releases"] += 1
            eq[d] = u * S_c + C + u * (Pref - P_c)  # v2: include perp unrealized PnL
        else:
            eq[d] = cash
        if delay == 1 and d in QD:
            pend_roll = bool(gate[d])
    return eq, ev


def ann(eqv, s, e):
    return (eqv[e] / eqv[s]) ** (365.0 / (e - s)) - 1.0


def mdd(eqv):
    seg = eqv[START - 1:END + 1]
    return float(np.min(seg / np.maximum.accumulate(seg) - 1.0))


PERIODS = {"2020H2": (181, 365), "2021": (365, 730), "2022": (730, 1095),
           "2023JanOct": (1095, 1399), "HG_2022_2023Oct": (730, 1399), "full": (181, 1399)}


def metrics(eqv, ev):
    out = {k: ann(eqv, s, e) for k, (s, e) in PERIODS.items()}
    out["mdd"] = mdd(eqv)
    out["breach_days_A"] = len(ev["bA"])
    out["breach_days_B"] = len(ev["bB"])
    out["entries"] = ev["entries"]
    out["rolls_with_close"] = ev["rolls"]
    out["topups"] = ev["topups"]
    out["releases"] = ev["releases"]
    out["rebalance_notional_x_equity"] = ev["notional"]
    out["max_identity_err"] = ev["id_err"]
    out["max_margin_err_precost"] = ev["margin_err"]
    out["clamps"] = ev["clamp"]
    return out


def selftests():
    n = N
    flat = dict(So=np.full(n, 100.0), Sc=np.full(n, 100.0), Po=np.full(n, 100.0),
                Ph=np.full(n, 100.0), Pc=np.full(n, 100.0),
                r=np.full((n, 3), 1e-4), m=np.full((n, 3), 100.0))
    eq, ev = sleeve(flat, np.ones(n, dtype=bool), 1.0, 0, 0)
    assert abs(eq[182] - (1 + 2 * 1e-4 * 0.5)) < 1e-9, eq[182]  # entry day: 08:00, 16:00 only
    assert abs(eq[183] - (eq[182] + 3 * 1e-4 * 0.5)) < 1e-9, eq[183]  # held day: all 3
    assert ev["topups"] == 0 and ev["releases"] == 0
    mv = dict(flat)
    mv["Sc"] = np.full(n, 100.0)
    mv["Sc"][183] = 110.0
    eq2, _ = sleeve(mv, np.ones(n, dtype=bool), 1.0, 0, 0)
    assert abs(eq2[183] - (0.005 * 110 + 0.5 + 2.5e-4)) < 1e-9, eq2[183]  # spot move flows into equity
    u, Pref, H = 0.01, 100.0, 120.0
    Cb = MAINT * u * H - u * (Pref - H)
    assert is_breach(Cb, u, Pref, H) and not is_breach(Cb * 1.0001, u, Pref, H)
    return "pass"


def main():
    st = selftests()
    B, Et = load("BTC"), load("ETH")
    gB, gE = gate_of(B), gate_of(Et)
    res = {"version": "v2: eq marks include perp unrealized PnL on non-action days (v1 at acd3ff5 omitted it)", "selftests": st, "gate_days_on_BTC": int(gB[START:END + 1].sum()),
           "gate_days_on_ETH": int(gE[START:END + 1].sum())}
    for label, bp, delay in [("base", 6, 0), ("stress", 12, 1)]:
        eB, evB = sleeve(B, gB, 1.0, bp, delay)
        c1 = metrics(eB, evB)
        bt, bv = sleeve(B, gB, 0.5, bp, delay)
        et, ev_ = sleeve(Et, gE, 0.5, bp, delay)
        tot = bt + et
        c3 = metrics(tot, dict(
            bA=[], bB=[], entries=bv["entries"] + ev_["entries"],
            rolls=bv["rolls"] + ev_["rolls"], topups=bv["topups"] + ev_["topups"],
            releases=bv["releases"] + ev_["releases"], notional=bv["notional"] + ev_["notional"],
            id_err=max(bv["id_err"], ev_["id_err"]), margin_err=max(bv["margin_err"], ev_["margin_err"]),
            clamp=bv["clamp"] + ev_["clamp"]))
        c3["breach_days_A"] = len(bv["bA"]) + len(ev_["bA"])
        c3["breach_days_B"] = len(bv["bB"]) + len(ev_["bB"])
        c3["breach_days_A_btc_sleeve"] = len(bv["bA"])
        c3["breach_days_A_eth_sleeve"] = len(ev_["bA"])
        c3["breach_days_B_btc_sleeve"] = len(bv["bB"])
        c3["breach_days_B_eth_sleeve"] = len(ev_["bB"])
        c3["eth_sleeve_full_ann"] = ann(et, 181, 1399)
        c3["btc_sleeve_full_ann"] = ann(bt, 181, 1399)
        res[label] = {"C1_BTC": c1, "C3_BTC_ETH": c3}
    fb = {}
    for yr in (2022, 2023):
        sl = slice(731, 1095) if yr == 2022 else slice(1095, 1400)
        fb[str(yr)] = dict(btc_mean_per_settlement=float(B["r"][sl].mean()),
                           btc_mean_daily_sum=float(B["r"][sl].sum(axis=1).mean()),
                           eth_mean_per_settlement=float(Et["r"][sl].mean()))
    res["funding_regime"] = fb
    with open(OUT, "w") as f:
        json.dump(res, f, indent=1, sort_keys=True, default=float)
    print(json.dumps(res, indent=1, sort_keys=True, default=float))


if __name__ == "__main__":
    sys.exit(main())
