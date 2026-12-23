#!/usr/bin/env python3
"""F10 forward scorer: the five frozen V9 rules as one 0.5 sleeve (1/5 each) on top of 1.0 BTC.

The frozen runners (V9_I37, V9_I06, V9_C28, V9_C12, V8_funding) are imported read-only and never edited.
Their end dates are parameterised by overriding module globals in memory. Nothing is written by the runners.
Each rule's sleeve construction mirrors its own runner (C28 averages NAVs over 5 start offsets, C12 averages
daily returns over 5 offsets, funding-2d averages daily returns over its 2 schedules).
Rule = sleeve weight 0.1 of capital each; portfolio daily return = BTC return + sum(0.1 * rule return).
No orders are placed.

Usage (server):  safe_run --mem 4G .venv/bin/python -X utf8 scratchpad/strategy_bt/harness/forward_score_f10.py [--selfcheck] [--as-of YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import importlib.util
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
TD = Path(os.environ["TRADING_DATA_DIR"])
CACHE = TD / "cache" / "forward"
LOG = CACHE / "selfcheck_f10.log"
OUT = CACHE / "F10.json"
SELF_END = "2026-11-30"
TOL = 0.02                       # 2 percentage points on net return
WEIGHT = 0.5 / 5                 # 1/5 of the 0.5 sleeve per rule
FIRST_EVIDENCE = pd.Timestamp("2026-12-24")
WIN_START = pd.Timestamp("2023-11-01")
SCEN = {"base": (0.0006, 1), "cost_2x": (0.0012, 1)}
RULES = ["I37-05", "I06-05", "C28-06", "C12-08", "funding-2d"]


def ts(x):
    return pd.Timestamp(x, tz="UTC")


def naive(idx):
    idx = pd.DatetimeIndex(idx)
    return idx.tz_convert(None) if idx.tz is not None else idx


def load_mod(name):
    if name not in sys.modules:
        if str(HARNESS) not in sys.path:
            sys.path.insert(0, str(HARNESS))
        spec = importlib.util.spec_from_file_location(name, HARNESS / f"{name}.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return sys.modules[name]


def chk(path):
    if getattr(path, "failed", False):
        raise RuntimeError("engine path failed (liquidation)")


def rets(nav, dates):
    """Daily returns of a NAV aligned to dates, NAV = 1 before the first date."""
    nav = np.asarray(nav, float)
    if len(nav) != len(dates):
        raise RuntimeError(f"nav length {len(nav)} != dates {len(dates)}")
    nf = np.r_[1.0, nav]
    return pd.Series(nf[1:] / nf[:-1] - 1.0, index=dates)


def net(r):
    return float(np.prod(1.0 + np.asarray(r, float)) - 1.0)


# ---- rule adapters: each returns {"base": Series, "cost_2x": Series, "offset_nets": {...}, "btc": Series|None}

def rule_i37(end):
    m = load_mod("V9_I37")
    m.WIN_FINAL = ts(end)
    P = m.build_panel()
    s, f = m.pos(m.WIN_START), m.pos(m.WIN_FINAL)
    sig = m.L.signals_newi37(P["H"][:f], P["L"][:f], P["C"][:f], m.BREAK, m.EXIT_D)
    dates = naive(P["dates"][s:f + 1])
    out = {}
    for k, (fee, lag) in SCEN.items():
        path = m.run_path(P, s, f, fee, lag, sig)
        chk(path)
        out[k] = rets(path.nav, dates)
    out["offset_nets"] = {"base": [net(out["base"])]}
    prev = np.r_[P["O"][s, m.BTC_I], P["C"][s:f + 1, m.BTC_I]]
    out["btc"] = pd.Series(prev[1:] / prev[:-1] - 1.0, index=dates)
    return out


def rule_i06(end):
    m = load_mod("V9_I06")
    final = int(ts(end).value // 1_000_000) + m.DAY          # first day after the window, as frozen
    months = [f"{p.year:04d}-{p.month:02d}" for p in pd.period_range("2020-11", end[:7], freq="M")]
    arc_d = m.Archive(m.ZIP_1D, m.MAN_1D)
    arc_h = m.Archive(m.ZIP_1H, m.MAN_1H)
    arc_f = m.Archive(m.ZIP_FD, m.MAN_FD)
    bars = {s: m.load_daily(arc_d, s, months, final) for s in m.UM}
    marks = {s: m.load_marks(arc_h, s, months, final) for s in m.UM}
    rates = {s: m.load_funding(arc_f, s, months, final) for s in m.UM}
    panel, cfs, _qa = m.build_um(bars, marks, rates, final)
    index = panel[m.UM[0]].index.to_numpy(np.int64)
    dates = naive(pd.to_datetime(index, unit="ms", utc=True))
    opens, highs, lows, closes, qv, settle = m.arrays(panel, cfs, index)
    closes[-1] = opens[-1]
    exits, entries = m.eng.signals_newi06(highs[:-1], lows[:-1], closes[:-1], qv[:-1], m.CAND_VOL, m.CAND_AMI)
    c = int(np.searchsorted(index, m.W_START))
    entries[:c] = False
    out = {}
    for k, (fee, lag) in SCEN.items():
        p = m.eng.simulate_newi06(opens, closes, exits, entries, settle, fee, lag)
        chk(p)
        nav = np.asarray(p.nav, float)
        if abs(nav[c - 1] - 1.0) > 1e-9:
            raise RuntimeError("nav not 1 at warm-up end")
        out[k] = rets(nav[c:], dates[c:])
    out["offset_nets"] = {"base": [net(out["base"])]}
    return out


def rule_c28(end):
    m = load_mod("V9_C28")
    m.WIN_LAST_DAY = int(ts(end).timestamp() * 1000)
    data = m.load_spot(end[:7])
    full = m.window_panel(data)
    s = int(np.searchsorted(full.index_ms, m.WIN_START))
    if full.index_ms[s] != m.WIN_START:
        raise RuntimeError("window start not on grid")
    win = m.slice_panel(full, s)
    dates = naive(win.dates)
    out, navs, per = {}, {k: [] for k in SCEN}, {k: [] for k in SCEN}
    for o in range(m.STEP):
        days_abs = np.arange(s + o, full.n_complete, m.STEP)
        t = m.targets_for(full, days_abs)
        days_w = days_abs - s
        for k in SCEN:
            _, nav = m.run_cell(win, days_w, t, k)
            navs[k].append(nav.to_numpy(float))
            per[k].append(float(nav.iloc[-1] - 1.0))
    for k in SCEN:
        sleeve = np.mean(np.vstack(navs[k]), axis=0)     # frozen C28 averages NAV paths
        out[k] = rets(sleeve, dates)
    out["offset_nets"] = {"base": per["base"]}
    return out


def rule_c12(end):
    m = load_mod("V9_C12")
    m.N = (ts(end) - m.START).days + 1
    m.LAST_DAY = ts(end)
    A = m.build_arrays()
    full = m.window_panel(A)
    sl = m.slice_panel(full, m.S0)
    dates = naive(pd.date_range(WIN_START, periods=len(sl.opens), freq="D"))
    sf_full = full.signal_frame()
    rs = {k: [] for k in SCEN}
    per = {k: [] for k in SCEN}
    for off in range(m.REBAL):
        days_abs = np.arange(m.S0 + off, m.N, m.REBAL, dtype=int)
        days_rel = days_abs - m.S0
        tg = m.RULE.fn(sf_full, days_abs, m.LB, m.DISP)
        for k, (fee, lag) in SCEN.items():
            path = m.sim(sl, days_rel, tg, fee, lag)
            chk(path)
            r = rets(np.asarray(path.nav, float), dates[:len(path.nav)])
            rs[k].append(r.to_numpy())
            per[k].append(net(r))
    out = {k: pd.Series(np.mean(np.vstack(rs[k]), axis=0), index=dates[:len(rs[k][0])]) for k in SCEN}  # frozen C12 averages returns
    out["offset_nets"] = {"base": per["base"]}
    return out


def rule_funding(end):
    m = load_mod("V8_funding")
    D = str(TD)
    z = np.load(D + "/ir1_panel_full_20261206.npz")
    syms = [str(x) for x in z["symbols"]]
    days, names, p = m.load(D, syms, "2023-08-01", end, True)
    b = names.index("BTCUSDT")
    a = days.get_loc(pd.Timestamp("2023-11-01"))
    s, beta, el = m.signal(p, b)
    dates = days[a:]
    out, per = {}, {}
    for k, kw in (("base", {}), ("cost_2x", {"fee": 0.0012})):
        rr = []
        nets = []
        for o in (0, 1):                                     # both schedules (odd/even start), averaged
            nav = np.asarray(m.run(p, s, beta, el, a + o, **kw), float)   # NAV = 1 before its first row
            vals = nav[1:] / nav[:-1] - 1.0
            r = np.zeros(len(dates))
            r[len(dates) - len(vals):] = vals                             # right-aligned to the trading days
            rr.append(r)
            nets.append(float(nav[-1] - 1.0))
            if k == "base" and o == 0:
                out["nav_offset0"] = nav
        out[k] = pd.Series(np.mean(np.vstack(rr), axis=0), index=dates)
        per[k] = nets
    out["offset_nets"] = {"base": per["base"]}
    out["offset0_only_net"] = per["base"][0]
    return out


ADAPTERS = {"I37-05": rule_i37, "I06-05": rule_i06, "C28-06": rule_c28, "C12-08": rule_c12, "funding-2d": rule_funding}


def stored_net(rule):
    if rule == "I37-05":
        return json.loads((TD / "cache/v9_20261223/I37/result.json").read_text())["scenarios"]["base"]["net_return"]
    if rule == "I06-05":
        return json.loads((TD / "cache/v9_20261223/I06/result.json").read_text())["scenarios"]["base"]["net_return"]
    if rule == "C28-06":
        return json.loads((TD / "cache/v9_20261223/C28/result.json").read_text())["G1_base_net_mean"]
    if rule == "C12-08":
        return json.loads((TD / "cache/v9_20261223/C12/result.json").read_text())["avg_net"]["base"]
    return json.loads((TD / "cache/v8_20261223/v8_results.json").read_text())["net"]


def selfcheck():
    res = {}
    for rule, fn in ADAPTERS.items():
        try:
            out = fn(SELF_END)
            mine = float(np.mean(out["offset_nets"]["base"])) if rule in ("C28-06", "C12-08") else out["offset_nets"]["base"][0]
            st = stored_net(rule)
            diff = abs(mine - st)
            ok = diff <= TOL
            res[rule] = {"status": "PASS" if ok else "NOT_IMPLEMENTED", "rebuilt_net": mine, "stored_net": st,
                         "diff_pp": round(100 * diff, 4)}
            if rule == "funding-2d":
                stored_nav = np.load(TD / "cache/v8_20261223/v8_nav.npy")
                nav0 = out["nav_offset0"]
                res[rule]["nav_max_abs_diff_vs_stored"] = float(np.max(np.abs(nav0 - stored_nav))) if len(nav0) == len(stored_nav) else "length mismatch"
        except Exception as e:  # any failure leaves the rule NOT_IMPLEMENTED
            res[rule] = {"status": "NOT_IMPLEMENTED", "error": repr(e)[:300]}
        print(rule, json.dumps(res[rule]), flush=True)
    passed = sum(v["status"] == "PASS" for v in res.values())
    print(f"SELFCHECK {'PASS' if passed == len(RULES) else 'PARTIAL'}: {passed}/{len(RULES)} rules within {TOL*100:.0f} pp of stored V9/V8", flush=True)
    return res


def archive_end():
    """Last month for which the BTC 1d, 1h and funding archive files all exist (the frozen runners' inputs)."""
    ext = TD / "external/crypto"
    months = sorted(Path(z).stem.split("BTCUSDT-1d-")[1] for z in glob.glob(str(ext / "binance_um_klines_1d_all/zip/BTCUSDT-1d-*.zip")))
    for ym in reversed(months):
        if (ext / f"binance_um_v8/1h/BTCUSDT-1h-{ym}.zip").exists() and (ext / f"binance_um_funding_all/zip/BTCUSDT-fundingRate-{ym}.zip").exists():
            return pd.Period(ym).end_time.normalize()
    return None


def forward(as_of, sc):
    last = pd.Timestamp(as_of) - pd.Timedelta(days=1)          # last complete UTC day
    arch = archive_end()
    all_pass = all(sc[r]["status"] == "PASS" for r in RULES)
    doc = {
        "label": "FORWARD", "rule": "F10", "prereg": "docs/research/F10_PREREG_forward_five_rules.md",
        "as_of_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "last_complete_day": str(last.date()), "data_through": None, "first_evidence_day": str(FIRST_EVIDENCE.date()),
        "no_orders": True, "sleeve": {"btc": 1.0, "sleeve_total": 0.5, "per_rule": WEIGHT, "costs_bp_per_side": [6, 12]},
        "archive_end": str(arch.date()) if arch is not None else None,
        "selfcheck": sc, "days_recorded": 0, "rows": [],
    }
    if not all_pass:
        doc["status"] = "NOT_IMPLEMENTED"
        doc["note"] = "one or more rules failed selfcheck; the sleeve cannot be formed; no forward record"
    elif arch is None or last > arch:
        doc["status"] = "EMPTY_RECORD"
        doc["note"] = (f"no complete forward day yet: archive covers through {arch.date() if arch is not None else 'none'}, "
                       f"last complete day is {last.date()}; evidence starts {FIRST_EVIDENCE.date()}, nothing before it counts")
    else:
        outs = {r: ADAPTERS[r](str(last.date())) for r in RULES}
        btc = outs["I37-05"]["btc"]
        rows = []
        for k in ("base", "cost_2x"):
            port = btc + sum(WEIGHT * outs[r][k] for r in RULES)
            outs[f"port_{k}"] = port
        idx = btc.index[btc.index >= FIRST_EVIDENCE]
        doc["days_recorded"] = len(idx)
        doc["data_through"] = str(last.date())
        for d in idx:
            rows.append({"date": str(d.date()), "btc": float(btc[d]), "sleeve_6bp": float(sum(WEIGHT * outs[r]['base'][d] for r in RULES)),
                         "port_6bp": float(outs["port_base"][d]), "port_12bp": float(outs["port_cost_2x"][d])})
        doc["rows"] = rows
        doc["status"] = "RECORDING" if rows else "EMPTY_RECORD"
        if rows:
            b = btc[idx]
            doc["summary"] = {"btc_net": net(b), "port_6bp_net": net(outs["port_base"][idx]), "port_12bp_net": net(outs["port_cost_2x"][idx])}
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selfcheck", action="store_true", help="run selfcheck only")
    ap.add_argument("--as-of", default=dt.datetime.now(dt.timezone.utc).date().isoformat())
    args = ap.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    sc = selfcheck()
    LOG.write_text(json.dumps(sc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.selfcheck:
        return
    doc = forward(args.as_of, sc)
    OUT.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"F10 status={doc['status']} days_recorded={doc['days_recorded']} last_complete={doc['last_complete_day']} archive_end={doc['archive_end']}", flush=True)


if __name__ == "__main__":
    main()
