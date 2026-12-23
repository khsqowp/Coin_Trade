#!/usr/bin/env python3
"""F10 forward scorer: the five frozen V9 rules as one 0.5 sleeve (1/5 each) on top of 1.0 BTC.

The frozen runners (V9_I37, V9_I06, V9_C28, V9_C12, V8_funding) are imported read-only and never edited.
Their window is set per call through their own module globals (start 2026-12-24 for the forward record,
2023-11-01 for selfcheck). Each rule starts flat on the window start: the signal history is read before
it, no position is carried in. Each rule's sleeve construction mirrors its own runner (C28 averages NAVs
over 5 start offsets, C12 averages daily returns over 5 offsets, funding-2d averages daily returns over its
2 schedules). Rule = sleeve weight 0.1 of capital each; portfolio daily return = BTC return + sum(0.1 * rule).

Forward data: the archive has no monthly zip for 2026-12. Days 2026-12-01 .. last complete day come from
public Binance REST (fapi klines 1d/1h, fapi fundingRate, api/v3 klines 1d; no key), are checked for
completeness (exact bar grid, exactly 3 settlements per UTC day), and written as monthly-format zips
under trading_data/cache/forward/f10_data/ with a manifest of sha256 values. The frozen loaders are then
pointed at that folder in-process (module functions wrapped, files untouched). The archive is not modified.

Record: rows are final only through last complete day minus one (the runners' last-row convention closes
the final row at its open, so the final day is provisional). Each row keeps BTC, the 6 bp and 12 bp
sleeves and portfolios and the five rule returns. Summary has net and maximum drawdown per series and the
keep rule of the prereg. A rerun that changes a recorded day, or drops one, refuses to overwrite.
No orders are placed.

Usage (server):  safe_run --mem 4G .venv/bin/python -X utf8 scratchpad/strategy_bt/harness/forward_score_f10.py [--selfcheck] [--as-of YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob as _glob
import hashlib
import importlib.util
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
TD = Path(os.environ["TRADING_DATA_DIR"])
CACHE = TD / "cache" / "forward"
LOG = CACHE / "selfcheck_f10.log"
OUT = CACHE / "F10.json"
FWD_ROOT = CACHE / "f10_data"
FWD_CR = FWD_ROOT / "external" / "crypto"
SELF_END = "2026-11-30"
SELF_START = "2023-11-01"
TOL = 0.02                       # 2 percentage points on net return
WEIGHT = 0.5 / 5                 # 1/5 of the 0.5 sleeve per rule
FIRST_EVIDENCE = pd.Timestamp("2026-12-24")
SCEN = {"base": (0.0006, 1), "cost_2x": (0.0012, 1)}
RULES = ["I37-05", "I06-05", "C28-06", "C12-08", "funding-2d"]
FAPI, SPOT = "https://fapi.binance.com", "https://api.binance.com"
UA = "research-fetch/1.0"
DAY_MS, HOUR_MS = 86_400_000, 3_600_000
FWD_MONTH = "2026-12"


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


def mdd(r):
    nav = np.r_[1.0, np.cumprod(1.0 + np.asarray(r, float))]
    return float((nav / np.maximum.accumulate(nav) - 1.0).min())


# ---- rule adapters: start/end are "YYYY-MM-DD" strings; each returns {"base", "cost_2x", "offset_nets", "btc"?}

def rule_i37(end, start):
    m = load_mod("V9_I37")
    m.WIN_START, m.WIN_FINAL = ts(start), ts(end)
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


def rule_i06(end, start):
    m = load_mod("V9_I06")
    m.W_START = int(ts(start).value // 1_000_000)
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


def rule_c28(end, start):
    m = load_mod("V9_C28")
    m.WIN_START = int(ts(start).timestamp() * 1000)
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


def rule_c12(end, start):
    m = load_mod("V9_C12")
    m.N = (ts(end) - m.START).days + 1
    m.LAST_DAY = ts(end)
    m.S0 = (ts(start) - m.START).days
    m.MONTHS = pd.period_range("2020-11", end[:7], freq="M")
    A = m.build_arrays()
    full = m.window_panel(A)
    sl = m.slice_panel(full, m.S0)
    dates = naive(pd.date_range(ts(start), periods=len(sl.opens), freq="D"))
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


def rule_funding(end, start):
    m = load_mod("V8_funding")
    D = str(TD)
    z = np.load(D + "/ir1_panel_full_20261206.npz")
    syms = [str(x) for x in z["symbols"]]
    days, names, p = m.load(D, syms, "2023-08-01", end, True)
    b = names.index("BTCUSDT")
    a = days.get_loc(pd.Timestamp(start))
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
            out = fn(SELF_END, SELF_START)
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


# ---- forward data: REST, completeness-checked, written as monthly-format archive-style zips ----

def _get(url, params):
    full = url + "?" + urllib.parse.urlencode(params)
    err = None
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(full, headers={"User-Agent": UA}), timeout=30) as r:
                data = json.loads(r.read())
            break
        except Exception as e:
            if getattr(e, "code", None) in (403, 429):  # refusal or rate limit: stop, no retry
                raise RuntimeError(f"HTTP {e.code} from Binance, stopping: {full}")
            err = e
            time.sleep(2 ** attempt)
    else:
        raise RuntimeError(f"fetch failed after retries: {full}: {err}")
    if isinstance(data, dict) and "code" in data and "msg" in data:
        raise RuntimeError(f"Binance error for {full}: {data}")
    time.sleep(0.05)
    return data


def _paged(url, params, t0, t1, step_of, key_of):
    rows, t = [], t0
    while t < t1:
        page = _get(url, {**params, "startTime": t, "endTime": t1 - 1, "limit": 1000})
        rows += page
        if len(page) < 1000:
            break
        t = key_of(page[-1]) + step_of
    return rows


def _write_zip(path: Path, member: str, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(member, text)
    os.replace(tmp, path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_forward(um_syms, spot_syms, first, last):
    """Writes FWD_CR/<dir>/zip/<sym>-<tag>-2026-12.zip and FWD_CR/<dir>/MANIFEST.csv (key,status,sha256).
    Every symbol is checked; all problems are listed together and nothing is written to the manifests if any exists."""
    n = len(pd.date_range(first, last, freq="D"))
    t0 = int(first.value // 10**6)
    t1 = int((last + pd.Timedelta("1D")).value // 10**6)
    manifests = {"binance_um_klines_1d_all": [], "binance_um_v8": [], "binance_um_funding_all": [], "binance_spot_1d_all": []}
    sha_all, problems = {}, []

    def emit(base, sub, fname, key, header, lines):
        text = header + "\n" + "\n".join(lines) + "\n"
        sha = _write_zip(FWD_CR / base / sub / fname, fname[:-4] + ".csv", text)
        manifests[base].append((key, "OK", sha))
        sha_all[key] = sha

    hdr = "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore"
    for s in um_syms:
        try:
            kl = _paged(FAPI + "/fapi/v1/klines", {"symbol": s, "interval": "1d"}, t0, t1, DAY_MS, lambda r: int(r[0]))
            hk = _paged(FAPI + "/fapi/v1/klines", {"symbol": s, "interval": "1h"}, t0, t1, HOUR_MS, lambda r: int(r[0]))
            fu = _get_funding(s, t0, t1)
            _check_grid(s, "um 1d", kl, t0, DAY_MS, n)
            _check_grid(s, "um 1h", hk, t0, HOUR_MS, 24 * n)
            slots = _funding_slots(s, fu, t0, n)
        except (RuntimeError, AssertionError) as e:
            problems.append(str(e))
            continue
        emit("binance_um_klines_1d_all", "zip", f"{s}-1d-{FWD_MONTH}.zip", f"data/futures/um/monthly/klines/{s}/1d/{s}-1d-{FWD_MONTH}.zip",
             hdr, [",".join(str(x) for x in r) for r in kl])
        emit("binance_um_v8", "1h", f"{s}-1h-{FWD_MONTH}.zip", f"data/futures/um/monthly/klines/{s}/1h/{s}-1h-{FWD_MONTH}.zip",
             hdr, [",".join(str(x) for x in r) for r in hk])
        emit("binance_um_funding_all", "zip", f"{s}-fundingRate-{FWD_MONTH}.zip",
             f"data/futures/um/monthly/fundingRate/{s}/{s}-fundingRate-{FWD_MONTH}.zip", "calc_time,funding_interval_hours,last_funding_rate",
             [f"{w},8,{v!r}" for w, v in slots])
    for s in spot_syms:
        try:
            kl = _paged(SPOT + "/api/v3/klines", {"symbol": s, "interval": "1d"}, t0, t1, DAY_MS, lambda r: int(r[0]))
            _check_grid(s, "spot 1d", kl, t0, DAY_MS, n)
        except RuntimeError as e:
            problems.append(str(e))
            continue
        emit("binance_spot_1d_all", "zip", f"{s}-1d-{FWD_MONTH}.zip", f"data/spot/monthly/klines/{s}/1d/{s}-1d-{FWD_MONTH}.zip", hdr,
             [",".join(str(x) for x in r) for r in kl])
    if problems:
        raise RuntimeError(f"{len(problems)} symbol(s) with data-shape problems, all listed: " + " | ".join(problems))
    for base, rows in manifests.items():
        p = FWD_CR / base / "MANIFEST.csv"
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name("MANIFEST.csv.tmp")
        tmp.write_text("key,status,sha256\n" + "".join(f"{k},{st},{h}\n" for k, st, h in rows))
        os.replace(tmp, p)
    return sha_all


def _funding_slots(sym, rows, t0, n):
    """A4: every actual settlement is summed into the 8h slot (00/08/16 UTC) that closes it. Total is asserted unchanged."""
    H8 = 8 * HOUR_MS
    slots = {}
    for r in rows:
        t = int(r["fundingTime"])
        slots.setdefault(t - t % H8, []).append(float(r["fundingRate"]))
    want = [t0 + i * H8 for i in range(3 * n)]
    missing = [w for w in want if w not in slots]
    extra = sorted(set(slots) - set(want))
    if missing or extra:
        raise RuntimeError(f"{sym} funding: {len(missing)} empty 8h slot(s) (first {missing[:1]}), {len(extra)} outside window")
    out = [(w, sum(slots[w])) for w in want]
    total_raw = sum(float(r["fundingRate"]) for r in rows)
    assert abs(sum(v for _, v in out) - total_raw) < 1e-12, f"{sym} funding total changed by aggregation"
    return out


def _get_funding(sym, t0, t1):
    rows, t = [], t0
    while t < t1:
        page = _get(FAPI + "/fapi/v1/fundingRate", {"symbol": sym, "startTime": t, "endTime": t1 - 1, "limit": 1000})
        rows += page
        if len(page) < 1000:
            break
        t = int(page[-1]["fundingTime"]) + 1
    return rows


def _check_grid(sym, what, rows, t0, step, count):
    t = [int(r[0]) for r in rows]
    want = [t0 + i * step for i in range(count)]
    if t != want:
        raise RuntimeError(f"{sym} {what}: incomplete or off-grid bars ({len(t)} rows, expected {count}), refusing")


def _check_funding(sym, rows, first, n):
    ts_ = [int(r["fundingTime"]) for r in rows]
    if len(ts_) != 3 * n or len(set(ts_)) != len(ts_):
        raise RuntimeError(f"{sym} funding: {len(ts_)} settlements, expected {3 * n}, refusing")
    hours = sorted({(t // HOUR_MS) % 24 for t in ts_})
    if hours != [0, 8, 16]:
        raise RuntimeError(f"{sym} funding: settlement hours {hours}, expected [0, 8, 16], refusing")


def _no_bars_since(sym, day):
    """True when the symbol has no daily bar at or after `day` (Binance rejects delisted symbols: -1121 / 400)."""
    t = int(pd.Timestamp(day).value // 10**6)
    try:
        return len(_get(FAPI + "/fapi/v1/klines", {"symbol": sym, "interval": "1d", "startTime": t, "limit": 1})) == 0
    except RuntimeError as e:
        if "400" in str(e) or "1121" in str(e):
            return True
        raise


def install_patches():
    """Points the frozen loaders at FWD_CR for forward months; archive reads are unchanged."""
    I37, I06, C12, C28, V8 = (load_mod(x) for x in ("V9_I37", "V9_I06", "V9_C12", "V9_C28", "V8_funding"))
    fwd_sha = {}
    for mf in FWD_CR.glob("*/MANIFEST.csv"):
        for line in mf.read_text().splitlines()[1:]:
            k, st, h = line.split(",")
            fwd_sha[k] = h
    # F37: monthly frames = archive files plus forward files of the same folder
    orig_mon = I37._monthly

    def mon(folder, pattern):
        ff = sorted((FWD_CR / folder).glob(pattern)) if (FWD_CR / folder).is_dir() else []
        if not ff:
            return orig_mon(folder, pattern)
        base = sorted((I37.EXT / folder).glob(pattern))
        return __import__("pandas").concat([I37._zip_frame(p) for p in base + ff], ignore_index=True)
    I37._monthly = mon
    # I06: archive manifest first, forward manifest for forward names
    OrigArc = I06.Archive

    class UnionArchive:
        def __init__(self, zip_dir, manifest):
            self.main = OrigArc(zip_dir, manifest)
            self.fwd = OrigArc(FWD_CR / Path(zip_dir).relative_to(TD / "external/crypto"),
                               FWD_CR / Path(manifest).relative_to(TD / "external/crypto"))

        def read(self, name):
            return self.fwd.read(name) if name in self.fwd.man else self.main.read(name)
    I06.Archive = UnionArchive
    # C12: forward zips read with the forward manifest
    orig_rz = C12._read_zip

    def rz(path, key, sha_map, names):
        rel = Path(path).relative_to(TD / "external/crypto")
        fp = FWD_CR / rel
        if key in fwd_sha and fp.is_file():
            return orig_rz(fp, key, fwd_sha, names)
        return orig_rz(path, key, sha_map, names)
    C12._read_zip = rz
    # C28: spot forward month from the forward folder, sha checked, guard applied
    orig_arch = C28._archive

    def arch(sym, ym):
        key = f"data/spot/monthly/klines/{sym}/1d/{sym}-1d-{ym}.zip"
        fp = FWD_CR / "binance_spot_1d_all" / "zip" / f"{sym}-1d-{ym}.zip"
        if key in fwd_sha and fp.is_file():
            path = C28.require_within_trading_data(fp)
            if hashlib.sha256(path.read_bytes()).hexdigest() != fwd_sha[key]:
                raise ValueError(f"sha256 mismatch: {path}")
            return path
        return orig_arch(sym, ym)
    C28._archive = arch
    # V8: glob also sees the forward folder (its own glob calls only)
    class _Glob:
        @staticmethod
        def glob(pat):
            out = _glob.glob(pat)
            pre = f"{TD}/external/crypto"
            if pat.startswith(pre):
                out += _glob.glob(pat.replace(pre, str(FWD_CR), 1))
            return out
    V8.glob = _Glob
    # V8 files() sorts full paths, and the forward folder (cache/...) sorts before external/...: funding
    # settlements came out of time order and the hourly reindex failed. Sort by file name (month) instead.
    orig_files = V8.files

    def _files(D, sub, extra, s, tag):
        return sorted(orig_files(D, sub, extra, s, tag), key=lambda p: (os.path.basename(p), p))
    V8.files = _files


def nav_rows(dates, mapping):
    return {k: pd.Series(v, index=dates) for k, v in mapping.items()}


def forward(as_of, sc):
    last = pd.Timestamp(as_of) - pd.Timedelta(days=1)          # last complete UTC day
    rec_end = last - pd.Timedelta(days=1)                        # final row is provisional (runner convention)
    doc = {
        "label": "FORWARD", "rule": "F10", "prereg": "docs/research/F10_PREREG_forward_five_rules.md",
        "as_of_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "last_complete_day": str(last.date()), "final_through": str(rec_end.date()),
        "first_evidence_day": str(FIRST_EVIDENCE.date()), "no_orders": True,
        "sleeve": {"btc": 1.0, "sleeve_total": 0.5, "per_rule": WEIGHT, "costs_bp_per_side": [6, 12]},
        "start_flat": True, "selfcheck": sc, "rows": [], "days_recorded": 0,
    }
    if not all(sc[r]["status"] == "PASS" for r in RULES):
        doc["status"] = "NOT_IMPLEMENTED"
        doc["note"] = "one or more rules failed selfcheck; the sleeve cannot be formed; no forward record"
        return doc
    if rec_end < FIRST_EVIDENCE:                                 # runners crash on an empty window
        doc["status"] = "EMPTY_RECORD"
        doc["note"] = "no final forward day yet"
        return doc
    # the five frozen runners' symbol lists; A3: every symbol whose exchange status is not TRADING is absent,
    # taken once for the whole universe and frozen at the first write
    I37, I06, C12, c28 = (load_mod(x) for x in ("V9_I37", "V9_I06", "V9_C12", "V9_C28"))
    v8 = [str(x) for x in np.load(TD / "ir1_panel_full_20261206.npz")["symbols"]]
    rule_syms = {"I37-05": [str(x) for x in I37.SYMS], "I06-05": [str(x) for x in I06.UM], "C12-08": [str(x) for x in C12.UM_SYMBOLS],
                 "funding-2d": v8, "C28-06": [str(x) for x in c28.SYMS]}
    um = sorted(set().union(*(set(rule_syms[r]) for r in ("I37-05", "I06-05", "C12-08", "funding-2d"))))
    spot = sorted(set(rule_syms["C28-06"]))
    frozen_path = CACHE / "F10_absent_frozen.json"
    if frozen_path.exists():
        fz = json.loads(frozen_path.read_text())
        absent_um, absent_spot = set(fz["absent_um"]), set(fz["absent_spot"])
    else:
        fl = {x["symbol"]: x["status"] for x in _get(FAPI + "/fapi/v1/exchangeInfo", {})["symbols"]}
        sl = {x["symbol"]: x["status"] for x in _get(SPOT + "/api/v3/exchangeInfo", {})["symbols"]}
        absent_um = sorted(x for x in um if fl.get(x) != "TRADING")
        absent_spot = sorted(x for x in spot if sl.get(x) != "TRADING")
        frozen_path.write_text(json.dumps({"taken": str(last.date()), "absent_um": absent_um, "absent_spot": absent_spot}, indent=1))
    excluded = sorted(absent_um)
    excluded_per_rule = {r: len(set(v) & (set(absent_spot) if r == "C28-06" else set(absent_um))) for r, v in rule_syms.items()}
    um = [x for x in um if x not in absent_um]
    spot = [x for x in spot if x not in absent_spot]
    fwd_keys = build_forward(um, spot, pd.Timestamp(f"{FWD_MONTH}-01"), last)
    doc["forward_data"] = {"um_symbols": len(um), "untradable_excluded": excluded, "absent_spot": sorted(absent_spot), "excluded_per_rule": excluded_per_rule, "spot_symbols": len(spot), "files": len(fwd_keys),
                           "through": str(last.date()), "source": "Binance REST (fapi/api v3, no key), completeness checked"}
    install_patches()
    outs = {r: ADAPTERS[r](str(last.date()), str(FIRST_EVIDENCE.date())) for r in RULES}
    btc = outs["I37-05"]["btc"]
    idx = btc.index[(btc.index >= FIRST_EVIDENCE) & (btc.index <= rec_end)]
    doc["days_recorded"] = len(idx)
    if len(idx) == 0:
        doc["status"] = "EMPTY_RECORD"
        doc["note"] = f"no final forward day yet: rows are final through {rec_end.date()}; evidence starts {FIRST_EVIDENCE.date()}"
        return doc
    R = {k: {r: outs[r][k].reindex(idx) for r in RULES} for k in SCEN}
    for k in SCEN:
        for r in RULES:
            if R[k][r].isna().any():
                raise RuntimeError(f"{r} {k}: no value for a recorded day")
    b = btc.reindex(idx)
    if b.isna().any():
        raise RuntimeError("btc: no value for a recorded day")
    sleeve = {k: sum(WEIGHT * R[k][r] for r in RULES) for k in SCEN}
    port = {k: b + sleeve[k] for k in SCEN}
    rows = []
    for d in idx:
        rows.append({"date": str(d.date()), "btc": float(b[d]), "sleeve_6bp": float(sleeve["base"][d]),
                     "port_6bp": float(port["base"][d]), "port_12bp": float(port["cost_2x"][d]),
                     "rules_6bp": {r: float(R["base"][r][d]) for r in RULES},
                     "rules_12bp": {r: float(R["cost_2x"][r][d]) for r in RULES}})
    summ = {"btc": {"net": net(b), "mdd": mdd(b)}, "port_6bp": {"net": net(port["base"]), "mdd": mdd(port["base"])},
            "port_12bp": {"net": net(port["cost_2x"]), "mdd": mdd(port["cost_2x"])}}
    beats = summ["port_12bp"]["net"] > summ["btc"]["net"]
    no_larger_mdd = summ["port_12bp"]["mdd"] >= summ["btc"]["mdd"]
    summ["keep_rule"] = {"text": "BTC plus sleeve beats BTC alone at 12 bp with no larger maximum drawdown",
                         "beats_btc_12bp": bool(beats), "mdd_not_larger_12bp": bool(no_larger_mdd),
                         "met_so_far": bool(beats and no_larger_mdd), "one_year_cannot_establish_significance": True}
    doc["rows"] = rows
    doc["summary"] = summ
    doc["status"] = "RECORDING"
    return doc


def guard_write(doc):
    """Refuse (keep the old file) if a recorded day is dropped or changed by the new computation."""
    if OUT.exists():
        old = json.loads(OUT.read_text())
        od = {r["date"]: r for r in old.get("rows", [])}
        nd = {r["date"]: r for r in doc.get("rows", [])}
        gone = sorted(set(od) - set(nd))
        if gone:
            raise RuntimeError(f"F10: new record drops recorded day {gone[0]} ({len(gone)}); old file kept")
        changed = [d for d in sorted(od) if od[d] != nd[d]]
        if changed:
            raise RuntimeError(f"F10: recorded day {changed[0]} differs from the previous record ({len(changed)} day(s)); old file kept")
    tmp = OUT.with_name(OUT.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, OUT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selfcheck", action="store_true", help="run selfcheck only")
    ap.add_argument("--as-of", default=dt.datetime.now(dt.timezone.utc).date().isoformat())
    args = ap.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    sc = selfcheck()
    LOG.write_text(json.dumps(sc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.selfcheck:
        sys.exit(0 if all(sc[r]["status"] == "PASS" for r in RULES) else 1)
    try:
        doc = forward(args.as_of, sc)
        guard_write(doc)
    except RuntimeError as e:
        print(f"REFUSED: {e}", flush=True)
        sys.exit(1)
    print(f"F10 status={doc['status']} days_recorded={doc.get('days_recorded')} final_through={doc.get('final_through')} "
          f"summary={doc.get('summary', {}).get('keep_rule')}", flush=True)


if __name__ == "__main__":
    main()
