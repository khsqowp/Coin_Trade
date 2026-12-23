#!/usr/bin/env python3
"""V10 D2 kill test (amendment A1): catalog 2-base dual thrust long-short, registry row 77.

Stages: parity (reproduce catalog 2-base on 2019..2026-10 with the ORIGINAL app code) and window
(2023-11-01..2026-11-30, 0.10% one-way + actual funding, G1-G4, BTC comparison). Label IN_SAMPLE_KILL_TEST.
Usage: V10_D2.py parity | window
"""
import csv, hashlib, io, json, os, sys, types, time, urllib.request, zipfile
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path("/home/noroot/CODE/Coin_Trade")
sys.path.insert(0, str(REPO))
sys.modules.setdefault("ccxt", types.ModuleType("ccxt"))  # app.new_strategy_screening imports ccxt; not called here
import app.new_strategy_precision as P  # original catalog code, used unchanged for parity
import app.new_strategy_screening as S

TD = Path(os.environ["TRADING_DATA_DIR"])
OUT = TD / "cache" / "v10_20261223" / "D2"
KL = OUT / "klines"
FUND_ZIP = TD / "external" / "crypto" / "binance_um_funding_all" / "zip"
FUND_MAN = TD / "external" / "crypto" / "binance_um_funding_all" / "MANIFEST.csv"
MS = lambda t: int(pd.Timestamp(t, tz="UTC").value // 1_000_000)
FETCH_END = MS("2026-12-01")
PARITY_END = pd.Timestamp("2026-10-13", tz="UTC")  # assumed cut of the 2026-10-13 study run (unknown exactly)
W_START, W_END = pd.Timestamp("2023-11-01", tz="UTC"), pd.Timestamp("2026-11-30", tz="UTC")
PERIODS = [("2023-11-01", "2024-10-31"), ("2024-11-01", "2025-10-31"), ("2025-11-01", "2026-11-30")]
TARGET = {"full_cagr": 53.83, "full_mdd": 34.5, "blind_cagr": 57.68, "blind_mdd": 31.9}
TOL = {"full_cagr": 2.0, "full_mdd": 2.0, "blind_cagr": 3.0}
HOLM = 0.05 / 9
FUND_COLS = ["calc_time", "funding_interval_hours", "last_funding_rate"]
INTERVALS = set()


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(base):
    """Daily USDT-M klines from the public fapi endpoint (ccxt is not installed); cached under trading_data."""
    f = KL / f"{base}.csv"
    if f.exists():
        return pd.read_csv(f, parse_dates=["timestamp"]).set_index("timestamp")
    rows, start = [], MS(S.SINCE)
    while start < FETCH_END:
        url = (f"https://fapi.binance.com/fapi/v1/klines?symbol={base}USDT&interval=1d"
               f"&startTime={start}&endTime={FETCH_END - 1}&limit=1500")
        data = json.load(urllib.request.urlopen(url, timeout=30))
        if not data:
            break
        rows += data
        start = data[-1][0] + 86_400_000
        if len(data) < 1500:
            break
    if not rows:
        return None
    df = pd.DataFrame([r[:6] for r in rows], columns=["open_time", "Open", "High", "Low", "Close", "Volume"])
    df = df.astype({c: float for c in ["Open", "High", "Low", "Close", "Volume"]})
    df.index = pd.to_datetime(df.pop("open_time"), unit="ms", utc=True).rename("timestamp")
    KL.mkdir(parents=True, exist_ok=True)
    df.reset_index().to_csv(f, index=False)
    return df


def load_frames():
    frames, skipped = {}, []
    for base in S.UNIVERSE:
        df = fetch(base)
        if df is None or len(df[["Open", "High", "Low", "Close", "Volume"]].dropna()) < S.MIN_BARS:
            skipped.append(base)
            continue
        frames[base] = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
    return frames, skipped


def load_funding(syms, months):
    """Daily sum of 8h funding rates from the checksum-verified archive (binance_um_funding_all)."""
    man = {Path(r["key"]).name: (r["status"], r["sha256"]) for r in csv.DictReader(open(FUND_MAN, newline=""))}
    out, missing, verified = {}, [], 0
    for s in syms:
        parts = []
        for m in months:
            name = f"{s}USDT-fundingRate-{m}.zip"
            status, want = man.get(name, (None, None))
            path = FUND_ZIP / name
            if status != "OK" or not path.exists():
                missing.append(name)
                continue
            if sha256(path) != want:
                raise ValueError(f"{name} sha256 mismatch")
            verified += 1
            with zipfile.ZipFile(path) as z:
                txt = z.read(z.namelist()[0]).decode("utf-8")
            first = txt.split("\n", 1)[0]
            if first.startswith(FUND_COLS[0]):
                df = pd.read_csv(io.StringIO(txt))
            else:
                df = pd.read_csv(io.StringIO(txt), header=None, names=FUND_COLS[: len(first.split(","))])
            INTERVALS.update(df["funding_interval_hours"].astype(int).unique().tolist())  # every settlement rate counts once
            day = pd.to_datetime(df["calc_time"].astype("int64"), unit="ms", utc=True).dt.floor("D")
            parts.append(df.groupby(day)["last_funding_rate"].sum())
        if parts:
            out[s] = pd.concat(parts).groupby(level=0).sum()
    return out, missing, verified


def arrays(prepped, dates, fund=None):
    A = {}
    for s, df in prepped.items():
        r = df.reindex(dates)
        A[s] = {
            "has": r["Close"].notna().to_numpy(),
            "o": r["Open"].to_numpy(float), "c": r["Close"].to_numpy(float),
            "dr": r["DIRECTION"].fillna(0).to_numpy(int), "sc": r["SCORE"].fillna(0).to_numpy(float),
        }
        if fund is not None:
            A[s]["fr"] = (fund[s].reindex(dates).to_numpy(float) if s in fund else np.full(len(dates), np.nan))
    return A


def sim(A, syms, dates, top_k, hold, fee_pct, with_fund=False):
    """Mirror of app.new_strategy_precision.simulate_market_neutral, plus funding when with_fund."""
    n, fee, per = len(dates), fee_pct / 100, max(1, top_k // 2)
    cash, pos, trades, expo, fund_paid, fund_missing = 1.0, {}, 0, 0, 0.0, 0
    eq = []

    def mtm(i):
        m = cash
        for s, p in pos.items():
            if A[s]["has"][i]:
                m += p["notional"] + p["notional"] * p["dir"] * (A[s]["c"][i] / p["entry"] - 1)
            else:
                m += p["notional"]
        return m

    for i in range(n):
        for s in list(pos):
            p = pos[s]
            if i >= p["exit"] and A[s]["has"][i]:
                ex = A[s]["c"][i]
                if ex > 0:
                    pnl = p["notional"] * p["dir"] * (ex / p["entry"] - 1)
                    cash += p["notional"] + pnl - p["notional"] * fee
                    trades += 1
                del pos[s]
        if with_fund:
            for s, p in pos.items():
                if A[s]["has"][i]:
                    rate = A[s]["fr"][i]
                    if np.isnan(rate):
                        fund_missing += 1
                        rate = 0.0
                    val = p["notional"] * A[s]["c"][i] / p["entry"]
                    cash -= p["dir"] * val * rate
                    fund_paid -= p["dir"] * val * rate
        if i > 0:
            prev = i - 1
            lf = per - sum(1 for p in pos.values() if p["dir"] > 0)
            sf = per - sum(1 for p in pos.values() if p["dir"] < 0)
            cl, cs = [], []
            for s in syms:
                a = A[s]
                if s in pos or not a["has"][prev] or not a["has"][i]:
                    continue
                if a["dr"][prev] > 0:
                    cl.append((s, a["sc"][prev]))
                elif a["dr"][prev] < 0:
                    cs.append((s, a["sc"][prev]))
            cl.sort(key=lambda x: x[1], reverse=True)
            cs.sort(key=lambda x: x[1], reverse=True)
            sel = [(s, 1) for s, _ in cl[: max(0, lf)]] + [(s, -1) for s, _ in cs[: max(0, sf)]]
            if sel:
                notional = mtm(i) / (per * 2)
                exit_i = min(i + hold, n - 1)
                for s, dr in sel:
                    price = A[s]["o"][i]
                    if price <= 0 or cash <= 0:
                        continue
                    req = min(notional, cash)
                    cash -= req
                    cash -= req * fee
                    pos[s] = {"dir": dr, "entry": price, "notional": req, "exit": exit_i}
        m = mtm(i)
        if m <= 0:
            eq.append((dates[i], 0.0))
            break
        eq.append((dates[i], m))
        if pos:
            expo += 1
    equity = pd.Series([v for _, v in eq], index=[t for t, _ in eq])
    return equity, trades, expo, fund_paid, fund_missing


def summary(equity, trades, expo):
    s = P.summarize_equity(equity, trades, expo)
    return {k: float(s[k]) for k in ["cagr", "mdd", "sharpe", "final", "trades"]} | {"yearly": {str(k): float(v) for k, v in s["yearly_returns"].items()}}


def btc_stats(btc, start, end):
    b = btc.loc[start:end]
    years = (b.index[-1] - b.index[0]).days / 365.25
    cagr = ((b["Close"].iloc[-1] / b["Open"].iloc[0]) ** (1 / years) - 1) * 100
    peak = b["Close"].cummax()
    return {"cagr": float(cagr), "mdd": float(((peak - b["Close"]) / peak).max() * 100)}


def stage_parity():
    frames, skipped = load_frames()
    frames = {k: v[v.index < PARITY_END] for k, v in frames.items()}
    btc_close = frames["BTC"]["Close"]
    cand = P.CANDIDATES[5]
    assert cand.no == 2
    var = P.variants_for(cand, btc_close)[0]
    assert var.code == "base", var.code
    prepped = P._prepare(frames, var)
    full = P.simulate_market_neutral(prepped, var.top_k, var.hold_days)
    blind = P.simulate_market_neutral(prepped, var.top_k, var.hold_days, start=P.TEST_START)
    got = {"full_cagr": full["cagr"], "full_mdd": full["mdd"], "blind_cagr": blind["cagr"], "blind_mdd": blind["mdd"]}
    checks = {k: {"target": TARGET[k], "rebuilt": round(got[k], 3), "abs_diff": round(got[k] - TARGET[k], 3),
                  "tol": TOL.get(k), "ok": (abs(got[k] - TARGET[k]) <= TOL[k]) if k in TOL else None}
              for k in TARGET}
    # internal check: the fast copy used for the window must equal the original code with fee 0.05 and no funding
    syms = sorted(prepped)
    dates = sorted(set().union(*(df.index for df in prepped.values())))
    dates = [d for d in dates if d <= PARITY_END]
    A = arrays(prepped, pd.DatetimeIndex(dates))
    eqv, tr, ex, _, _ = sim(A, list(prepped), pd.DatetimeIndex(dates), var.top_k, var.hold_days, 0.05)
    copy_cagr = summary(eqv, tr, ex)["cagr"]
    years = (full["end"] - full["start"]).days / 365.25
    rebuilt_total = float(full["final"])
    stated_total = 21.05  # catalog line 'final 21.05x' for 2-base (strategy_catalog / 신규전략100-정밀검증)
    cagr_total = (1 + TARGET["full_cagr"] / 100) ** years
    rel_stated = rebuilt_total / stated_total - 1
    rel_cagr = rebuilt_total / cagr_total - 1
    gate = {"rule": "V9 prereg: net return over span within 25% relative of reported; correlation n/a (no saved daily series)",
            "years": years, "rebuilt_total_multiple": rebuilt_total, "reported_stated_multiple": stated_total,
            "reported_cagr_multiple": cagr_total, "rel_vs_stated": rel_stated, "rel_vs_cagr": rel_cagr,
            "pass": bool(abs(rel_stated) <= 0.25 and abs(rel_cagr) <= 0.25)}
    ok = gate["pass"] and abs(copy_cagr - full["cagr"]) < 1e-6
    result = {"candidate": "D2 = registry 77 catalog 2-base", "amendment": "A1", "symbols": len(prepped),
              "skipped": skipped, "span": f"{S.SINCE} .. {PARITY_END.date()} (assumed study cut)",
              "checks_info_only": checks, "gate": gate, "fast_copy_cagr": copy_cagr, "original_cagr": full["cagr"],
              "original_btc_stats_note": "not applicable", "pass": bool(ok),
              "btc_full": btc_stats(frames["BTC"], pd.Timestamp(S.SINCE), PARITY_END - pd.Timedelta(days=1))}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "parity.json").write_text(json.dumps(result, indent=2, default=float) + "\n")
    print("PARITY", "PASS" if ok else "FAIL", {k: (c["rebuilt"], c["target"]) for k, c in checks.items()},
          "copy_vs_original", round(copy_cagr - full["cagr"], 9))


def stage_window():
    par = json.loads((OUT / "parity.json").read_text())
    if not par["pass"]:
        print("NOT_EVALUABLE: parity failed; new window not computed")
        sys.exit(3)
    out = OUT / "result.json"
    if out.exists():
        raise SystemExit("result.json exists: window already run once")
    frames, skipped = load_frames()
    btc = frames["BTC"]
    prepped = P._prepare(frames, P.variants_for(P.CANDIDATES[5], btc["Close"])[0])
    syms = sorted(prepped)
    dates_all = sorted(set().union(*(df.index for df in prepped.values())))
    dates = pd.DatetimeIndex([d for d in dates_all if W_START <= d <= W_END])
    months = pd.period_range("2023-11", "2026-11", freq="M").strftime("%Y-%m").tolist()
    fund, fmissing, verified = load_funding(syms, months)
    A = arrays(prepped, dates, fund)
    n = len(dates)
    base_eq, tr, ex, fpaid, fmiss = sim(A, syms, dates, 8, 20, 0.10, with_fund=True)
    base = summary(base_eq, tr, ex)
    # G2: one extra bar of delay (signal used is 2 bars old), same costs
    A_delay = {s: dict(a, dr=np.concatenate([[0], a["dr"][:-1]]), sc=np.concatenate([[0.0], a["sc"][:-1]])) for s, a in A.items()}
    delay_eq, *_ = sim(A_delay, syms, dates, 8, 20, 0.10, with_fund=True)
    delay = summary(delay_eq, 0, 0)
    per = []
    for a, b in PERIODS:
        a, b = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
        e_b = base_eq.loc[:b].iloc[-1]
        prev = base_eq.loc[:a - pd.Timedelta(days=1)]
        e_a = prev.iloc[-1] if len(prev) else 1.0
        per.append(float(e_b / e_a - 1))
    # G3: circular shift of signal and score, 1000 draws, seed fixed before running
    rng = np.random.default_rng(20261223)
    shifts = rng.integers(1, n - 1, size=1000)
    obs = base["cagr"]
    ge = 0
    t0 = time.time()
    for k in shifts:
        As = {s: dict(a, dr=np.roll(a["dr"], int(k)), sc=np.roll(a["sc"], int(k))) for s, a in A.items()}
        eq, *_ = sim(As, syms, dates, 8, 20, 0.10, with_fund=True)
        ge += summary(eq, 0, 0)["cagr"] >= obs
    p = (1 + ge) / 1001
    # BTC comparison on the same window: hold, and 50/50 blend with the sleeve (daily returns)
    bw = btc.loc[W_START:W_END]
    btc_hold = btc_stats(btc, W_START, W_END)
    sleeve_r = base_eq.pct_change().fillna(0)
    btc_r = bw["Close"].pct_change().fillna(0).reindex(base_eq.index).fillna(0)
    blend = 0.5 * sleeve_r + 0.5 * btc_r
    blend_eq = (1 + blend).cumprod()
    blend_stats = summary(blend_eq, 0, 0)
    G1 = base["cagr"] > 0
    G2 = delay["cagr"] > 0
    G4 = sum(r > 0 for r in per) >= 2
    G3 = p < HOLM
    verdict = "FORWARD_ONLY" if (G1 and G2 and G4 and G3) else "REJECT"
    res = {"label": "IN_SAMPLE_KILL_TEST", "candidate": "D2 = registry 77 catalog 2-base", "amendment": "A1",
           "window": f"{W_START.date()}..{W_END.date()} (warm-up from {S.SINCE})", "costs": "0.10% one-way + actual funding",
           "trades": tr, "exposure_pct": ex / n * 100, "base": base, "G1_net_cagr_pct": base["cagr"], "G1": bool(G1),
           "G2_delay_cagr_pct": delay["cagr"], "G2": bool(G2), "periods_return": per, "G4": bool(G4),
           "G3_p_onesided": p, "G3_holm_bound": HOLM, "G3": bool(G3),
           "funding_paid_sum_equity_units": fpaid, "funding_missing_settlements": fmiss,
           "funding_missing_symbol_months": len(fmissing), "funding_verified_files": verified, "funding_intervals_seen_h": sorted(INTERVALS),
           "btc_hold": btc_hold, "half_btc_half_sleeve": blend_stats, "skipped": skipped,
           "verdict": verdict}
    out.write_text(json.dumps(res, indent=2, default=float) + "\n")
    print("WINDOW", verdict, f"cagr={base['cagr']:.2f} mdd={base['mdd']:.2f} delay={delay['cagr']:.2f} p={p:.4f} "
          f"periods={[round(x*100,1) for x in per]} btc={btc_hold['cagr']:.2f}")


if __name__ == "__main__":
    {"parity": stage_parity, "window": stage_window}[sys.argv[1]]()
