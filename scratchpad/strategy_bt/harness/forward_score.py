#!/usr/bin/env python3
"""Forward record of F4, F9 and F11 (preregs in docs/research/F4_PREREG_forward_btc_gate4.md,
F9_PREREG_forward_funding2d.md, F11_PREREG_forward_btc_short_alts.md). Run by hand; no scheduler.

  forward_score.py [--rules f4,f9,f11]          live: record 2026-12-24 .. last complete day
                                                 -> trading_data/cache/forward/{rule}.json
  forward_score.py --selfcheck [--rules ...]    reproduce each study on its own window (stdout;
                                                 exit 1 if any check misses its tolerance)

Data: public Binance REST only (fapi / api/v3 klines, fapi fundingRate), generic User-Agent.
Responses are cached under trading_data/external/crypto/binance_forward/rest/ (key = URL + UTC date).
--selfcheck reads the study archives already on disk and the study panels; it fetches nothing.
Days before 2026-12-24 are warm-up only and never appear in a record.
"""
import argparse, ast, glob, hashlib, json, os, sys, time, urllib.parse, urllib.request, zipfile
from pathlib import Path
import numpy as np, pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V8_funding as V8  # frozen F9 signal and engine (read only)

TD = Path(os.environ["TRADING_DATA_DIR"])
CR = TD / "external/crypto"
CACHE = CR / "binance_forward"
OUT = TD / "cache/forward"
FWD_START = pd.Timestamp("2026-12-24")
LIVE_WARM = pd.Timestamp("2026-06-01")  # warm-up only: F4 needs about 200 closes, F9 about 30 days, F11 90 bars
FAPI, SPOT = "https://fapi.binance.com", "https://api.binance.com"
UA = "research-fetch/1.0"
PREREG = {"f4": "docs/research/F4_PREREG_forward_btc_gate4.md",
          "f9": "docs/research/F9_PREREG_forward_funding2d.md",
          "f11": "docs/research/F11_PREREG_forward_btc_short_alts.md"}
DAY_MS, HOUR_MS = 86_400_000, 3_600_000
FEE, MMR, TOP, MIN_BARS, W_LONG, W_SHORT = 0.001, 0.05, 30, 90, 1.0, 0.5
# forward path only: non-crypto contracts the V11 static list misses (BZUSDT = Brent, TRADIFI_PERPETUAL).
# The live universe already keeps contractType PERPETUAL only; selfcheck keeps the study list unchanged.
FWD_EXTRA_EXCL = frozenset({"BZ"})
F11_START, F11_END, F11_PRE, F11_END_EXCL = pd.Timestamp("2020-04-01"), pd.Timestamp("2026-11-30"), pd.Timestamp("2019-09-01"), pd.Timestamp("2026-12-01")
SYMS = [str(s) for s in np.load(TD / "ir1_panel_full_20261206.npz")["symbols"]]
RESULTS = []  # (name, ok) for --selfcheck


# ---------- data access (public REST, cached) ----------
def get(url, params):
    full = url + "?" + urllib.parse.urlencode(params)
    today = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d")
    path = CACHE / "rest" / (hashlib.sha1((full + today).encode()).hexdigest() + ".json")
    if path.exists():
        return json.loads(path.read_text())
    err = None
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(full, headers={"User-Agent": UA}), timeout=30) as r:
                data = json.loads(r.read())
            break
        except Exception as e:  # transient network error or rate limit: back off and retry
            err = e
            time.sleep(2 ** attempt)
    else:
        raise RuntimeError(f"fetch failed after retries: {full}: {err}")
    if isinstance(data, dict) and "code" in data and "msg" in data:  # Binance error body
        raise RuntimeError(f"Binance error for {full}: {data}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    time.sleep(0.05)
    return data


def klines(base, path, symbol, interval, start):
    """Complete bars only (close time already passed). Index: naive UTC open time (normalized for 1d)."""
    step = DAY_MS if interval == "1d" else HOUR_MS
    t, rows, now = int(start.value // 10**6), [], int(time.time() * 1000)
    while True:
        page = get(base + path, {"symbol": symbol, "interval": interval, "startTime": t, "limit": 1000})
        rows += page
        if len(page) < 1000:
            break
        t = page[-1][0] + step
    raw = pd.DataFrame(rows, columns=range(12))
    raw = raw.iloc[:, [0, 1, 2, 3, 4, 6, 7]]
    raw.columns = ["t", "open", "high", "low", "close", "close_time", "qv"]
    raw = raw.astype({"t": "int64", "open": float, "high": float, "low": float, "close": float, "close_time": "int64", "qv": float})
    raw = raw[raw.close_time < now]
    raw.index = pd.DatetimeIndex(pd.to_datetime(raw["t"].to_numpy(), unit="ms"))
    if interval == "1d":
        raw.index = raw.index.normalize()
    return raw


def funding(symbol, start):
    t, rows = int(start.value // 10**6), []
    while True:
        page = get(FAPI + "/fapi/v1/fundingRate", {"symbol": symbol, "startTime": t, "limit": 1000})
        rows += page
        if len(page) < 1000:
            break
        t = int(page[-1]["fundingTime"]) + 1
    return pd.DataFrame({"t": [int(r["fundingTime"]) for r in rows], "r": [float(r["fundingRate"]) for r in rows]})


def fund_daily(symbol):
    f = funding(symbol, LIVE_WARM)
    if f.empty:
        return None
    day = pd.to_datetime(f["t"].to_numpy() // DAY_MS, unit="D")
    return f.groupby(day)["r"].agg(["sum", "count"])


def fapi_symbols():
    info = get(FAPI + "/fapi/v1/exchangeInfo", {})
    return {s["symbol"] for s in info["symbols"]}


def listed_usdt_perps():
    info = get(FAPI + "/fapi/v1/exchangeInfo", {})
    return sorted(s["symbol"] for s in info["symbols"]
                  if s.get("contractType") == "PERPETUAL" and s.get("quoteAsset") == "USDT" and s.get("status") == "TRADING")


def last_complete_day():
    return pd.Timestamp.now(tz="UTC").tz_localize(None).normalize() - pd.Timedelta("1D")


# ---------- F4: BTC/cash by four daily signals (XS6_gate4 formulas, 20 bp in the record) ----------
def f4_record(close, cost):
    p = close.to_numpy(float)
    T = len(p)
    sig = np.zeros((4, T), bool)
    for k, n in enumerate((50, 100, 200)):
        sig[k] = p > pd.Series(p).rolling(n).mean().to_numpy()  # NaN before n closes compares False
    sig[3, 30:] = p[30:] > p[:-30]
    w = sig.mean(0)
    r = np.r_[0.0, p[1:] / p[:-1] - 1]
    held = np.r_[0.0, 0.0, w[:-2]]  # weight from close t-2 earns the return of day t
    dturn = np.abs(np.diff(np.r_[0.0, held]))
    return (1 + held * r) * (1 - cost * dturn) - 1, held, r


def f4_frame(close, last, cost):
    net, held, r = f4_record(close, cost)
    win = (close.index >= FWD_START) & (close.index <= last)
    return pd.DataFrame({"ret": net[win], "btc_ret": r[win], "weight": held[win]}, index=close.index[win])


def m1_btc():
    z = np.load(TD / "cache/m5_holdout_20261223/m1_panel.npz")
    names = [str(a) for a in z["assets"]]
    days = pd.DatetimeIndex(pd.to_datetime(np.arange(z["c"].shape[0]) + int(z["day0"]), unit="D"))
    return pd.Series(z["c"][:, names.index("BTC#0")].astype(float), index=days)


# ---------- F9: funding-2d (frozen V8_funding.signal / run), both schedules, half capital each ----------
def assemble_v8(days, names, kl, fu, hr):
    """Panel as V8_funding.load(hourly=True) builds it, from live frames: kl open/close/volume(quote),
    fu t/r funding records, hr hourly open indexed by hour number."""
    P = {k: [] for k in ("open", "close", "volume", "rate", "mid_rate", "day_rate", "mid_cash", "day_cash", "delist")}
    for s in names:
        k = kl[s][kl[s].volume > 0].reindex(days)
        f = fu[s]
        t, r = f["t"].to_numpy("int64"), f["r"].to_numpy(float)
        day = pd.to_datetime(t // DAY_MS, unit="D").values
        mid = (t % DAY_MS) < 60_000

        def by_day(x, m=None):
            return pd.Series(x if m is None else np.where(m, x, 0.0)).groupby(day).sum().reindex(days)

        h = hr[s]
        h = h[~h.index.duplicated()].sort_index()
        px = (h.reindex(t // HOUR_MS, method="ffill", limit=24) if len(h) else pd.Series(np.nan, index=t // HOUR_MS)).to_numpy(float)
        cash = r * px
        last = k.close.last_valid_index()
        dl = np.zeros(len(days))
        if last is not None and last < days[-1] - pd.Timedelta(days=2):
            dl[days.get_loc(last)] = 1
        cols = {"open": k.open, "close": k.close, "volume": k.volume, "rate": by_day(r), "mid_rate": by_day(r, mid).fillna(0),
                "day_rate": by_day(r, ~mid).fillna(0), "mid_cash": by_day(cash, mid).fillna(0),
                "day_cash": by_day(cash, ~mid).fillna(0), "delist": dl}
        for key, v in cols.items():
            P[key].append(np.asarray(v, float))
    return {key: np.column_stack(v) for key, v in P.items()}


def f9_core(p, names, days, first):
    """Rows first.. of days. Adds a guard row so the engine's forced exit on its last day lands on the guard."""
    cols = ["ret", "ret_12bp", "sched0", "sched0_12bp"]
    T = len(days)
    if first >= T:
        return pd.DataFrame(columns=cols, index=pd.DatetimeIndex([]))
    ext = {k: np.vstack([v, np.full((1, v.shape[1]), np.nan)]) for k, v in p.items()}
    ext["delist"][-1] = 0.0
    s, beta, el = V8.signal(ext, names.index("BTCUSDT"))
    out = {}
    for suffix, cost in (("", 0.0006), ("_12bp", 0.0012)):
        nav0 = V8.run(ext, s, beta, el, first, fee=cost)
        nav1 = V8.run(ext, s, beta, el, first + 1, fee=cost)
        r0 = (nav0[1:] / nav0[:-1] - 1)[:-1]
        r1 = np.r_[0.0, nav1[1:] / nav1[:-1] - 1][:-1]  # second schedule starts one row later, cash until then
        out["sched0" + suffix] = r0
        out["ret" + suffix] = 0.5 * r0 + 0.5 * r1
    return pd.DataFrame(out, index=days[first:])[cols]


# ---------- F11: long BTC 1.0, short 30 liquid alts 0.5 (port of F11_history.py loop) ----------
def f11_exclusions():
    src = (HARNESS / "V11_pit.py").read_text(encoding="utf-8")
    ns = {"set": set}
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in {"EXCL_INDEX", "EXCL_STABLE_FX", "EXCL_NONCRYPTO"} for t in node.targets):
            exec(compile(ast.Module([node], []), "v11_excl", "exec"), ns)
    return ns["EXCL_INDEX"] | ns["EXCL_STABLE_FX"] | ns["EXCL_NONCRYPTO"]


def f11_sim(bars, fund_of, start, end, pre, extra_excl=frozenset()):
    """bars: base -> DataFrame(Open, High, Low, Close, QV) daily. Returns None when the window is empty."""
    if start > end:
        return None
    seg = {}
    for base, df in bars.items():
        c = df["Close"].to_numpy(float)
        n = len(c)
        gdays = np.zeros(n)
        gdays[1:] = (df.index[1:] - df.index[:-1]) / pd.Timedelta("1D")
        gap = gdays > 14
        with np.errstate(divide="ignore", invalid="ignore"):
            lr = np.log10(c[1:] / c[:-1])
        k = np.round(lr)
        brk = np.zeros(n, bool)
        brk[1:] = (np.abs(k) >= 2) & (np.abs(k) <= 6) & (np.abs(lr - k) < 0.015) & np.isfinite(lr) & ~gap[1:]
        cut = np.cumsum(gap | brk)
        for s in np.unique(cut):
            part = df[cut == s][["Open", "High", "Low", "Close", "QV"]]
            part = part.reindex(pd.date_range(part.index[0], part.index[-1], freq="D"))
            cl = part["Close"].ffill()
            for col in ("Open", "High", "Low"):
                part[col] = part[col].fillna(cl)
            part["Close"] = cl
            part["QV"] = part["QV"].fillna(0.0)
            seg[base if s == 0 else f"{base}#{s}"] = part
    keys = sorted(seg)
    stable = {k for k, f in seg.items() if len(f) >= 90 and ((f["Close"] > 0.9) & (f["Close"] < 1.1)).mean() > 0.95
              and f["Close"].pct_change().std() < 0.01}
    dall = pd.date_range(pre, end, freq="D")
    wide = lambda col: pd.DataFrame({k: seg[k][col].reindex(dall) for k in keys}, index=dall)
    OP, HI, LO, CL, QV = (wide(c) for c in ("Open", "High", "Low", "Close", "QV"))
    HAS = CL.notna()
    CNT = HAS.cumsum()
    base_of = lambda k: k.split("#")[0]
    rebal = set(pd.date_range(start, end, freq="MS")) | {start}  # window start is an entry day
    EXCL = f11_exclusions()

    def universe(d):
        prev = d - pd.Timedelta("1D")
        med = QV.loc[d - pd.Timedelta("30D"): prev].median()
        ok = HAS.loc[d] & (CNT.loc[prev] >= MIN_BARS) & med.notna()
        cand = [k for k in med.index[ok.to_numpy()] if k != "BTC" and base_of(k) not in EXCL and base_of(k) not in extra_excl and k not in stable]
        return list(med[cand].sort_values(ascending=False).index[:TOP])

    FUND = {}

    def fund(b):
        if b not in FUND:
            g = fund_of(b)
            FUND[b] = None if g is None else g.reindex(dall)
        return FUND[b]

    sim_days = [d for d in dall if start <= d <= end]
    held, cash = {}, 1.0
    fees = fund_paid = 0.0
    trades = fund_missing = 0
    liq_lo, liq_hi, min_ratio = [], [], (np.inf, None)
    eq_rows, gross_rows = [], []
    for d in sim_days:
        for k in list(held):  # instrument with no bar today: closed at its last close
            if not HAS.at[d, k]:
                p = float(CL.loc[: d - pd.Timedelta("1D"), k].dropna().iloc[-1])
                q = held.pop(k)
                cash += q * p - FEE * abs(q) * p
                fees += FEE * abs(q) * p
        if d in rebal:
            Eo = cash + sum(q * OP.at[d, k] for k, q in held.items())
            picks = universe(d)
            tgt = {"BTC": W_LONG * Eo / OP.at[d, "BTC"]}
            for k in picks:
                tgt[k] = -W_SHORT * Eo / len(picks) / OP.at[d, k]
            for k in set(held) | set(tgt):
                dq = tgt.get(k, 0.0) - held.get(k, 0.0)
                if dq:
                    p = OP.at[d, k]
                    f = FEE * abs(dq) * p
                    cash -= dq * p
                    cash -= f
                    fees += f
                    trades += 1
            held = {k: v for k, v in tgt.items() if v}
        for k, q in held.items():  # funding on the open-price notional
            g = fund(base_of(k))
            n = g.at[d, "count"] if g is not None else np.nan
            if not (n > 0):
                fund_missing += 1
                continue
            pay = q * OP.at[d, k] * g.at[d, "sum"]
            cash -= pay
            fund_paid += pay
        adv_lo, mm_lo, adv_hi, mm_hi = cash, 0.0, cash, 0.0
        for k, q in held.items():
            if q > 0:
                pl, pc = q * LO.at[d, k], q * CL.at[d, k]
                adv_lo += pl; mm_lo += MMR * abs(pl); adv_hi += pc; mm_hi += MMR * abs(pc)
            else:
                ph = q * HI.at[d, k]
                adv_lo += ph; mm_lo += MMR * abs(ph); adv_hi += ph; mm_hi += MMR * abs(ph)
        if mm_lo > 0 and adv_lo / mm_lo < min_ratio[0]:
            min_ratio = (adv_lo / mm_lo, d)
        if mm_lo > 0 and adv_lo <= mm_lo:
            liq_lo.append(d)
        if mm_hi > 0 and adv_hi <= mm_hi:
            liq_hi.append(d)
        eq = cash + sum(q * CL.at[d, k] for k, q in held.items())
        eq_rows.append(float(eq))
        gross_rows.append(float(sum(abs(q * CL.at[d, k]) for k, q in held.items()) / eq))
    idx = pd.DatetimeIndex(sim_days)
    return {"start": start, "eq": pd.Series(eq_rows, index=idx), "gross": pd.Series(gross_rows, index=idx),
            "btc_close": CL["BTC"].reindex(idx), "btc_open": OP.at[start, "BTC"], "trades": trades, "fees": fees,
            "fund_paid": fund_paid, "fund_missing": fund_missing, "liq_lo": liq_lo, "liq_hi": liq_hi, "min_ratio": min_ratio}


def f11_frame(res):
    if res is None:
        return pd.DataFrame(columns=["ret", "btc_ret", "gross"], index=pd.DatetimeIndex([]))
    vals = np.r_[1.0, res["eq"].to_numpy()]
    bc = res["btc_close"].to_numpy()
    prev = np.r_[res["btc_open"], bc[:-1]]
    return pd.DataFrame({"ret": vals[1:] / vals[:-1] - 1, "btc_ret": bc / prev - 1, "gross": res["gross"].to_numpy()}, index=res["eq"].index)


def f11_study_stats(res):
    """Same conventions as F11_history.py (the study's start-of-window values are de-duplicated)."""
    start = res["start"]
    dedup = lambda s: s[~s.index.duplicated(keep="last")]
    S = dedup(pd.concat([pd.Series([1.0], index=[start]), res["eq"]]))
    B = dedup(pd.concat([pd.Series([1.0], index=[start]), res["btc_close"] / res["btc_open"]]))

    def stats(s):
        yrs = (s.index[-1] - s.index[0]).days / 365.25
        return {"cagr": float((s.iloc[-1] / s.iloc[0]) ** (1 / yrs) - 1), "mdd": float((s / s.cummax() - 1).min()), "end": float(s.iloc[-1])}

    def yearly(s):
        out = {}
        for y, g in s.groupby(s.index.year):
            prior = s[s.index < pd.Timestamp(f"{y}-01-01")]
            base = float(prior.iloc[-1]) if len(prior) else float(s.iloc[0])
            path = np.r_[base, g.to_numpy(float)]
            out[int(y)] = {"ret": float(path[-1] / base - 1), "mdd": float((path / np.maximum.accumulate(path) - 1).min())}
        return out

    return {"total": {"strategy": stats(S), "btc_hold": stats(B)},
            "per_year": {y: {"strategy": v, "btc_hold": yearly(B)[y]} for y, v in yearly(S).items()},
            "costs": {"trades": res["trades"], "fees_total": float(res["fees"]), "funding_paid_total": float(res["fund_paid"])}}


def f11_archive():
    """Study archive loaders (F11_history.py sections 1 and 3), for --selfcheck only."""
    UM_ZIP = CR / "binance_um_klines_1d_all/zip"
    DL = CR / "binance_delisted/data/futures/um/monthly"
    FUND_UM = CR / "binance_um_funding_all/zip"

    def parse_zip(path):
        with zipfile.ZipFile(path) as z:
            raw = pd.read_csv(z.open(z.namelist()[0]), header=None, usecols=[0, 1, 2, 3, 4, 5, 7])
        t = pd.to_numeric(raw[0], errors="coerce")
        raw = raw.loc[t.notna()]
        ts = t.loc[t.notna()].astype("int64").to_numpy()
        ts = np.where(ts > 10**14, ts // 1000, ts)
        return pd.DataFrame({"Open": raw[1].astype(float).to_numpy(), "High": raw[2].astype(float).to_numpy(),
                             "Low": raw[3].astype(float).to_numpy(), "Close": raw[4].astype(float).to_numpy(),
                             "QV": raw[7].astype(float).to_numpy()}, index=pd.to_datetime(ts, unit="ms"))

    files = {}
    for root in [UM_ZIP, DL / "klines"]:
        for p in root.rglob("*-1d-*.zip"):
            files.setdefault(p.name.split("-1d-")[0], []).append(p)
    bars = {}
    for sym, paths in sorted(files.items()):
        if not sym.endswith("USDT"):
            continue
        df = pd.concat([parse_zip(p) for p in sorted(paths)])
        df = df[~df.index.duplicated(keep="first")].sort_index()
        df = df[(df.index < F11_END_EXCL) & (df.index >= F11_PRE)]
        if len(df):
            bars[sym[:-4]] = df

    def fund_of(base):
        paths = glob.glob(str(FUND_UM / f"{base}USDT-fundingRate-*.zip")) + glob.glob(str(DL / "fundingRate" / f"{base}USDT" / f"{base}USDT-fundingRate-*.zip"))
        parts = []
        for z in paths:
            with zipfile.ZipFile(z) as zf:
                raw = pd.read_csv(zf.open(zf.namelist()[0]))
            parts.append(raw[["calc_time", "last_funding_rate"]])
        if not parts:
            return None
        f = pd.concat(parts).drop_duplicates("calc_time")
        day = pd.to_datetime(f["calc_time"].astype("int64").to_numpy(), unit="ms").normalize()
        return f.groupby(day)["last_funding_rate"].agg(["sum", "count"])

    return bars, fund_of


# ---------- output ----------
def write_record(rule, df, last, extra):
    n = len(df)
    if n:
        status = f"OK: {n} complete forward day(s), {df.index[0].date()} .. {df.index[-1].date()}"
    else:
        status = f"EMPTY: no complete forward day yet; window starts {FWD_START.date()}, last complete day {last.date()}"
    rec = {"rule": rule.upper(), "prereg": PREREG[rule], "window_start": str(FWD_START.date()),
           "last_complete_day": str(last.date()), "days": n, "status": status,
           "cumulative": {c: float(np.prod(1 + df[c].to_numpy()) - 1) for c in df.columns} if n else {},
           "daily": [{"date": str(d.date()), **{c: float(v) for c, v in zip(df.columns, row)}}
                     for d, row in zip(df.index, df.to_numpy())], **extra}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{rule}.json").write_text(json.dumps(rec, indent=1))
    print(f"{rule.upper()}: {status} -> {OUT / (rule + '.json')}", flush=True)


def check(name, got, want, tol):
    d = float(np.max(np.abs(np.asarray(got, float) - np.asarray(want, float)))) if len(np.atleast_1d(got)) else float("nan")
    ok = bool(d <= tol)
    RESULTS.append((name, ok))
    print(f"  {name:<52} max|diff| {d:.3e}  tol {tol:.0e}  {'PASS' if ok else 'FAIL'}", flush=True)


# ---------- modes ----------
def run_live(rules):
    last = last_complete_day()
    bchk = klines(SPOT, "/api/v3/klines", "BTCUSDT", "1d", LIVE_WARM)
    if len(bchk) == 0 or bchk.index[-1] != last:
        raise RuntimeError(f"BTC spot last complete bar is {bchk.index[-1] if len(bchk) else None}, expected {last.date()}")
    print(f"verified: BTCUSDT spot last complete bar {last.date()} (close time passed); last complete day = {last.date()}", flush=True)
    if "f4" in rules:
        k = klines(SPOT, "/api/v3/klines", "BTCUSDT", "1d", LIVE_WARM)
        df = f4_frame(k.close, last, 0.002)
        write_record("f4", df[["ret", "btc_ret"]], last, {"cost_bp_per_unit_traded": 20, "source": "spot daily closes"})
    if "f9" in rules:
        days = pd.date_range(LIVE_WARM, last)
        kl, fu, hr = {}, {}, {}
        live = fapi_symbols()
        gone = [s for s in SYMS if s not in live]  # V8 names no longer on fapi: no bars, never eligible (no volume)
        print(f"F9: {len(SYMS) - len(gone)} of {len(SYMS)} symbols listed on fapi; absent: {gone}", flush=True)
        for s in SYMS:
            if s in gone:
                kl[s] = pd.DataFrame({"open": [], "close": [], "volume": []}, dtype=float, index=pd.DatetimeIndex([]))
                fu[s] = pd.DataFrame({"t": [], "r": []})
                hr[s] = pd.Series([], dtype=float)
                continue
            d1 = klines(FAPI, "/fapi/v1/klines", s, "1d", LIVE_WARM)
            kl[s] = pd.DataFrame({"open": d1.open, "close": d1.close, "volume": d1.qv})
            fu[s] = funding(s, LIVE_WARM)
            h = klines(FAPI, "/fapi/v1/klines", s, "1h", LIVE_WARM)
            hr[s] = pd.Series(h.open.to_numpy(), index=h["t"].to_numpy() // HOUR_MS)
        p = assemble_v8(days, SYMS, kl, fu, hr)
        first = days.get_loc(FWD_START) if FWD_START in days else len(days)
        df = f9_core(p, SYMS, days, first)
        write_record("f9", df[["ret", "ret_12bp"]], last, {"cost_bp": [6, 12], "schedules": "two every-second-day schedules, half capital each", "symbols": len(SYMS)})
    if "f11" in rules:
        bars = {}
        for sym in listed_usdt_perps():
            k = klines(FAPI, "/fapi/v1/klines", sym, "1d", LIVE_WARM)
            if len(k):
                bars[sym[:-4]] = pd.DataFrame({"Open": k.open, "High": k.high, "Low": k.low, "Close": k.close, "QV": k.qv})
        res = f11_sim(bars, lambda b: fund_daily(b + "USDT"), FWD_START, last, LIVE_WARM, extra_excl=FWD_EXTRA_EXCL)
        df = f11_frame(res)
        ex = {"rebalance": "entry at window start open, then first day of each month", "universe": "top 30 by 30-day median quote volume",
              "liquidation_monitor": {"cross_5pct_mm_days": len(res["liq_lo"]) if res else 0}}
        write_record("f11", df, last, ex)


def selfcheck(rules):
    if "f4" in rules:
        print("F4 (study window 2023-11-01..2026-11-30, study panel m1_panel.npz):", flush=True)
        m = m1_btc()
        csv10 = pd.read_csv(TD / "cache/mix_20261223/f4.csv", index_col=0, parse_dates=True).iloc[:, 0]
        csv20 = pd.read_csv(TD / "cache/mix_20261223/f4_native20bp.csv", index_col=0, parse_dates=True).iloc[:, 0]
        w = pd.read_csv(TD / "cache/mix_20261223/f4_mean_weight.csv", index_col=0, parse_dates=True).iloc[:, 0]
        n10, held, _ = f4_record(m, 0.001)
        n20, _, _ = f4_record(m, 0.002)
        ix = pd.Series(n10, index=m.index).loc[csv10.index]
        check("F4 daily return, 10 bp (f4.csv)", ix.to_numpy(), csv10.to_numpy(), 1e-9)
        check("F4 daily return, 20 bp (f4_native20bp.csv)", pd.Series(n20, index=m.index).loc[csv20.index].to_numpy(), csv20.to_numpy(), 1e-9)
        check("F4 weight (f4_mean_weight.csv)", pd.Series(held, index=m.index).loc[w.index].to_numpy(), w.to_numpy(), 1e-9)
    if "f9" in rules:
        print("F9 (study window 2023-11-01..2026-11-30, V8_result, v8_nav.npy):", flush=True)
        days, names, p = V8.load(str(TD), SYMS, "2023-08-01", "2026-11-30", True)
        first = days.get_loc(pd.Timestamp("2023-11-01"))
        df = f9_core(p, names, days, first)
        saved = np.load(TD / "cache/v8_20261223/v8_nav.npy")
        res = json.loads((TD / "cache/v8_20261223/v8_results.json").read_text())
        sv = saved[1:] / saved[:-1] - 1
        check("F9 schedule-0 daily return, 6 bp (v8_nav.npy, all but last day)", df["sched0"].to_numpy()[:-1], sv[:-1], 1e-9)
        nav = np.cumprod(1 + df["sched0"].to_numpy())
        check("F9 schedule-0 net 6 bp (v8_results net, tol 2e-3)", [nav[-1] - 1], [res["net"]], 2e-3)
        check("F9 schedule-0 net 12 bp (v8_results net_12bp, tol 2e-3)", [np.prod(1 + df["sched0_12bp"].to_numpy()) - 1], [res["net_12bp"]], 2e-3)
        check("F9 schedule-0 max drawdown (tol 2e-3)", [float(np.max(1 - nav / np.maximum.accumulate(nav)))], [res["mdd"]], 2e-3)
        s0 = df["sched0"]
        for key, a, b in (("y1", "2023-11-01", "2024-10-31"), ("y2", "2024-11-01", "2025-10-31"), ("y3", "2025-11-01", "2026-11-30")):
            check(f"F9 period {key} net (tol 2e-3)", [(1 + s0[a:b]).prod() - 1], [res["periods"][key]], 2e-3)
    if "f11" in rules:
        print("F11 (study window 2020-04-01..2026-11-30, F11_history.py, history.json):", flush=True)
        bars, fund_of = f11_archive()
        res = f11_sim(bars, fund_of, F11_START, F11_END, F11_PRE)
        got = f11_study_stats(res)
        want = json.loads((TD / "cache/f11_20261223/history.json").read_text())
        for side in ("strategy", "btc_hold"):
            for m in ("cagr", "mdd", "end"):
                check(f"F11 total {side} {m}", [got["total"][side][m]], [want["total"][side][m]], 1e-9)
        for y, v in want["per_year"].items():
            check(f"F11 {y} strategy ret, mdd", [got["per_year"][int(y)]["strategy"]["ret"], got["per_year"][int(y)]["strategy"]["mdd"]],
                  [v["strategy"]["ret"], v["strategy"]["mdd"]], 1e-9)
            check(f"F11 {y} btc_hold ret, mdd", [got["per_year"][int(y)]["btc_hold"]["ret"], got["per_year"][int(y)]["btc_hold"]["mdd"]],
                  [v["btc_hold"]["ret"], v["btc_hold"]["mdd"]], 1e-9)
        check("F11 trades", [got["costs"]["trades"]], [want["costs"]["trades"]], 0)
        check("F11 fees_total", [got["costs"]["fees_total"]], [want["costs"]["fees_total"]], 1e-9)
        check("F11 funding_paid_total", [got["costs"]["funding_paid_total"]], [want["costs"]["funding_paid_total"]], 1e-9)
    bad = [n for n, ok in RESULTS if not ok]
    print(f"SELFCHECK {'PASS' if not bad else 'FAIL'}: {len(RESULTS) - len(bad)}/{len(RESULTS)} checks within tolerance", flush=True)
    return not bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selfcheck", action="store_true")
    ap.add_argument("--rules", default="f4,f9,f11")
    a = ap.parse_args()
    rules = [r.strip().lower() for r in a.rules.split(",") if r.strip()]
    if a.selfcheck:
        sys.exit(0 if selfcheck(rules) else 1)
    run_live(rules)


if __name__ == "__main__":
    main()
