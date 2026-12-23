"""E10 forward NAV: E7 reader plus the A4 spot-to-perp top-up/release rule (copy of E7_forward_nav.py, E7 not edited).

Spec: PREREG_COIN_L1_A4_20261223.md sections 2, 3, 5, 7 (A4 addendum 1 sleeve self-test). Parameters frozen in F1/F2.
Read-only. Writes only the parity JSON (--parity). Never schedules itself. Never runs a decision read.
Feeds: --parity reads the stored A3 cache 2020-01-01..2023-10-31 only. --dry-run-day reads one tick-archive day dir
(default 2026-12-24) if it exists and prints counts; it computes no NAV (see docs/research/E10_FORWARD_NAV_PORT.md).
"""
import argparse, datetime as dt, glob, importlib.util, json, os, sys

import numpy as np

THETA = 1e-4                           # A4 sec 3 gate threshold, per day
MAINT, TOP, REL = 0.055, 0.60, 1.60    # A4 sec 2 liquidation and trigger levels
START, END, N_HIST = 182, 1399, 1400   # idx 0 = 2020-01-01; E0 at START-1; END = 2023-10-31
EPOCH = dt.date(2020, 1, 1)
T0_MS = 1577836800000                  # 2020-01-01T00:00Z
DATA = os.environ.get("TRADING_DATA_DIR", "/home/noroot/CODE/Coin_Trade/trading_data")
A3_DIR = os.path.join(DATA, "cache", "goal_20261223", "a3")
TICK = os.environ.get("E7_TICK_ARCHIVE", "/mnt/hdd2tb/tick_archive")
E9_PATH = "/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/E9_blind_replication.py"
PARITY_OUT = "/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/E10_parity_result.json"
FWD_DAY1 = dt.date(2026, 12, 24)


def is_decision(day):
    return day.day == 1 and day.month in (1, 4, 7, 10)


class A3Feed:
    """Feed adapter for the stored daily cache. Parity only; the history ends at 2023-10-31 and is asserted."""

    def arrays(self, sym):
        z = np.load(os.path.join(A3_DIR, "A3_%sUSDT.npz" % sym))
        assert np.array_equal((z["st_t"] - T0_MS) // (8 * 3600 * 1000), np.arange(3 * N_HIST)), "settlement grid"
        assert EPOCH + dt.timedelta(days=N_HIST - 1) == dt.date(2023, 10, 31), "history end"
        dec = np.array([is_decision(EPOCH + dt.timedelta(days=i)) for i in range(N_HIST)])
        return dict(So=z["S_o"], Sc=z["S_c"], Po=z["P_o"], Ph=z["P_h"], Pc=z["P_c"],
                    r=z["st_r"].reshape(N_HIST, 3), m=z["st_m"].reshape(N_HIST, 3), dec=dec)


def gate_series(r, start=START, end=END):
    """A4 sec 3: trailing 180-day mean of the daily funding sum over [d-180, d-1] > THETA."""
    fs = r.sum(axis=1)
    g = np.zeros(len(fs), dtype=bool)
    for d in range(start, end + 1):
        g[d] = fs[d - 180:d].mean() > THETA
    return g


def breach(C, u, Pref, H):
    """A4 sec 2 liquidation test."""
    return C + u * (Pref - H) <= MAINT * u * H


def run_sleeve(a, gate, E0, bp, delay, start=START, end=END):
    """A4 sec 2-3 sleeve for one leg. delay=0 base, delay=1 stress (decisions and triggers one day late)."""
    c = bp * 1e-4
    eq = np.full(len(a["So"]), np.nan)
    eq[start - 1] = E0
    ev = dict(rolls=0, entries=0, topups=0, releases=0, clamps=0, notional=0.0, id_err=0.0,
              margin_err=0.0, breach_A=[], breach_B=[], actions=[], entry_days=[])
    pos, u, C, Pref, cash = False, 0.0, 0.0, 0.0, E0
    pend_roll = pend_act = None
    for d in range(start, end + 1):
        So, Po = a["So"][d], a["Po"][d]
        if pos:
            C += a["r"][d, 0] * u * a["m"][d, 0]           # 00:00 settlement credited to the old units
        want = None
        if pend_roll is not None:
            want, pend_roll = pend_roll, None
        elif delay == 0 and a["dec"][d]:
            want = bool(gate[d])
        if want is not None:
            if pos:                                        # full close at the open, cost on both legs
                eqn = u * So + C + u * (Pref - Po) - c * u * (So + Po)
                ev["notional"] += u * (So + Po)
                ev["rolls"] += 1
            else:
                eqn = cash
            pos, u, C, pend_act = False, 0.0, 0.0, None
            if want:                                       # reopen at the open, funding after the open
                u = eqn / (So + Po)
                C = u * Po - c * u * (So + Po)
                Pref, pos, cash = Po, True, 0.0
                ev["notional"] += u * (So + Po)
                ev["entries"] += 1
                ev["entry_days"].append(d)
                ev["id_err"] = max(ev["id_err"], abs((u * So + C) - (eqn - c * u * (So + Po))))
            else:
                cash = eqn
        H = a["Ph"][d]
        if pos and breach(C, u, Pref, H):
            ev["breach_A"].append(d)
        if pos:
            C += a["r"][d, 1] * u * a["m"][d, 1] + a["r"][d, 2] * u * a["m"][d, 2]   # 08:00, 16:00 to new units
            if breach(C, u, Pref, H):
                ev["breach_B"].append(d)
            Sc, Pc = a["Sc"][d], a["Pc"][d]
            A = C + u * (Pref - Pc)                        # perp PnL realised into the account
            mg = A / (u * Pc)
            trig = "top" if mg < TOP else ("rel" if mg > REL else None)
            if delay == 0:
                kind = trig
            else:
                kind, pend_act = pend_act, trig
            if kind is not None:
                delta = (u * Pc - A) / (Sc + Pc)           # target margin 1.00
                if delta > u:
                    delta, ev["clamps"] = u, ev["clamps"] + 1
                if delta != 0.0:
                    cost = c * abs(delta) * (Sc + Pc)
                    C_new = A + delta * Sc - cost          # delta > 0 sells spot into the account; < 0 buys spot
                    u_new = u - delta
                    ev["id_err"] = max(ev["id_err"], abs((u * Sc + A) - (u_new * Sc + C_new) - cost))
                    ev["margin_err"] = max(ev["margin_err"], abs(C_new + cost - u_new * Pc))
                    ev["notional"] += abs(delta) * (Sc + Pc)
                    ev["topups" if delta > 0 else "releases"] += 1
                    ev["actions"].append((d, kind))
                    u, C, Pref = u_new, C_new, Pc
            eq[d] = u * Sc + C + u * (Pref - Pc)
        else:
            eq[d] = cash
        if delay == 1 and a["dec"][d]:
            pend_roll = bool(gate[d])
    return eq, ev


def ann(eq, s, e):
    return (eq[e] / eq[s]) ** (365.0 / (e - s)) - 1.0


def _syn(path, rate):
    n = len(path)
    dec = np.zeros(n, dtype=bool)
    dec[10] = True
    return dict(So=path.copy(), Sc=path.copy(), Po=path.copy(), Ph=path.copy(), Pc=path.copy(),
                r=np.full((n, 3), rate), m=np.repeat(path[:, None], 3, axis=1), dec=dec)


def self_test():
    n, s, e = 40, 10, 30
    ones = np.ones(n, dtype=bool)
    flat = np.full(n, 100.0)
    eq, ev = run_sleeve(_syn(flat, 1e-4), ones, 1.0, 0, 0, s, e)          # closed form, fill, funding after open
    assert ev["entry_days"] == [10], ev
    assert abs(eq[10] - (1 + 2e-4 * 0.5)) < 1e-12, eq[10]
    assert abs((eq[11] - eq[10]) - 3e-4 * 0.5) < 1e-12, (eq[11], eq[10])
    path = np.full(n, 100.0)
    path[11], path[12:] = 170.0, 60.0                                     # forces one top-up, then one release
    eq, ev = run_sleeve(_syn(path, 0.0), ones, 1.0, 6, 0, s, e)
    assert ev["actions"] == [(11, "top"), (12, "rel")], ev["actions"]
    assert ev["margin_err"] <= 1e-9 and ev["id_err"] <= 1e-9, (ev["margin_err"], ev["id_err"])
    assert ev["breach_A"] == [] and ev["breach_B"] == [], ev
    u, Pref, H = 0.01, 100.0, 120.0
    Cb = MAINT * u * H - u * (Pref - H)
    assert breach(Cb, u, Pref, H) and not breach(Cb + 1e-6, u, Pref, H)  # liquidation boundary, both sides
    eq, ev = run_sleeve(_syn(flat, 0.0), ones, 1.0, 0, 1, s, e)           # stress: decision at 10 acts at 11
    assert ev["entry_days"] == [11] and eq[10] == 1.0, (ev["entry_days"], eq[10])
    print("E10 self-test OK (synthetic only)")


def load_e9():
    spec = importlib.util.spec_from_file_location("E9_blind_replication", E9_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parity():
    e9 = load_e9()
    feed = A3Feed()
    a10 = {s: feed.arrays(s) for s in ("BTC", "ETH")}
    a9 = {s: e9.load(s) for s in ("BTC", "ETH")}
    for s in a10:
        for k in ("So", "Sc", "Po", "Ph", "Pc", "r", "m"):
            assert np.array_equal(a10[s][k], a9[s][k]), (s, k)     # identical stored inputs
    g10 = {s: gate_series(a10[s]["r"]) for s in a10}
    g9 = {s: e9.gate_of(a9[s]) for s in a9}
    for s in g10:
        assert np.array_equal(g10[s][START:END + 1], g9[s][START:END + 1]), s
    out = {}
    for label, bp, delay in (("base", 6, 0), ("stress", 12, 1)):
        c1_10 = run_sleeve(a10["BTC"], g10["BTC"], 1.0, bp, delay)[0]
        c1_9 = e9.sleeve(a9["BTC"], g9["BTC"], 1.0, bp, delay)[0]
        c3_10 = run_sleeve(a10["BTC"], g10["BTC"], 0.5, bp, delay)[0] + run_sleeve(a10["ETH"], g10["ETH"], 0.5, bp, delay)[0]
        c3_9 = e9.sleeve(a9["BTC"], g9["BTC"], 0.5, bp, delay)[0] + e9.sleeve(a9["ETH"], g9["ETH"], 0.5, bp, delay)[0]
        sl = slice(START - 1, END + 1)
        row = {}
        for name, x, y in (("C1", c1_10, c1_9), ("C3", c3_10, c3_9)):
            rel = float(np.max(np.abs(x[sl] - y[sl]) / np.abs(y[sl])))
            row[name] = dict(max_rel_diff=rel, ann_pct=100 * ann(x, START - 1, END), e9_ann_pct=100 * ann(y, START - 1, END))
            assert rel <= 1e-9, (label, name, rel)
        out[label] = row
    assert abs(out["base"]["C1"]["ann_pct"] - 7.42) < 0.01, out["base"]["C1"]
    assert abs(out["base"]["C3"]["ann_pct"] - 8.09) < 0.01, out["base"]["C3"]
    with open(PARITY_OUT, "w") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
    print(json.dumps(out, indent=1, sort_keys=True))
    print("E10 parity OK (2020-01-01..2023-10-31 only)")


def dry_run(day):
    if day < FWD_DAY1:
        raise SystemExit("refused: %s is before forward day 1 (%s)" % (day, FWD_DAY1))
    d = os.path.join(TICK, "%04d" % day.year, "%02d" % day.month, "%02d" % day.day)
    if not os.path.isdir(d):
        print("dry-run %s: no data yet (%s not present); no NAV computed" % (day, d))
        return
    rows, settle = {}, set()
    for name in ("crypto_perp", "crypto_funding", "crypto_spot"):
        rows[name] = 0
        for path in sorted(glob.glob(os.path.join(d, "*", name + ".jsonl"))):
            with open(path, "r", encoding="utf-8") as fh:
                for line in fh:
                    if not line.strip():
                        continue
                    rows[name] += 1
                    if name == "crypto_funding":
                        r = json.loads(line)
                        t, ev_ts = r.get("next_funding_ts"), r.get("exchange_event_ts")
                        if t is not None and ev_ts is not None and ev_ts < t:
                            settle.add((r["symbol"], t))
    print(json.dumps(dict(day=str(day), rows=rows, settlements=len(settle),
                          nav="not computed: 180-day gate history is not in the forward feed")))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--parity", action="store_true")
    ap.add_argument("--dry-run-day", nargs="?", const=str(FWD_DAY1))
    a = ap.parse_args()
    if not (a.self_test or a.parity or a.dry_run_day is not None):
        ap.error("choose --self-test, --parity or --dry-run-day")
    if a.self_test:
        self_test()
    if a.parity:
        parity()
    if a.dry_run_day is not None:
        dry_run(dt.date.fromisoformat(a.dry_run_day))
