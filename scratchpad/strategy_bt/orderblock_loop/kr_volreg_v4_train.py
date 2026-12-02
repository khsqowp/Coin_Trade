"""KR-VOLREG-V4 arm 4B TRAIN runner (PREREG_KR_VOLREG_V4_20261130.md, D5=4B).

Reference run only: every result is TRAIN_ONLY_NOT_G (KS200 proxy segment,
missing distributions). The runner never opens the original panels, never
reads or writes TRAIN_TRIALS.csv, and never touches data after 2018-10-26.
Ledger rows are written separately by the codex2 runner via ledger_writer_lock.

Real-data execution needs ``--run`` and must only happen after codex3 static
approval of the preregistration and of this file.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
import hashlib
import json
from math import log, sqrt
import os
from pathlib import Path
import statistics
import sys

from etf_train_evaluation import TRAIN_END, TRAIN_END_MS, load_train_panel
from research_paths import (require_trading_data_dir, require_within_repository,
                            require_within_trading_data)

BOUNDARY = date(2014, 8, 28)          # last KS200 session; 069500 from the next one
BUY_COST = 6.5 / 10_000
SELL_COST = 24.5 / 10_000
OPEN_BAND = 0.30
RETRY_SESSIONS = 5
LOOKBACK = 252
GRID = tuple((w, q) for w in (20, 60) for q in (70, 80, 90))
IDS = tuple(f"KR-VOLREG4B-{i:02d}" for i in range(1, len(GRID) + 1))
LABEL = "TRAIN_ONLY_NOT_G"

SPLIT_DIR = Path("cache/orderblock/train_split/2018-10-26")
INPUTS = {
    "etf": (SPLIT_DIR / "kr_design_etf.parquet", 10_200,
            "36d19d1edd090f35243bc46f86e9b1d43c8832a043877324d4ac2fd3645b9ef5"),
    "index": (SPLIT_DIR / "kr_ks200_index.parquet", 2_176,
              "c28c4ac04c9302d44bb58430e844338319559b167924cf1705c0122ec14330fa"),
}
OUTPUT = Path("scratchpad/strategy_bt/orderblock_loop/results/kr_volreg_v4b_train.json")

WINDOWS = {
    "2011-08..09": (date(2011, 8, 1), date(2011, 9, 30)),
    "2011": (date(2011, 1, 1), date(2011, 12, 31)),
    "2018-01-29..10-26": (date(2018, 1, 29), date(2018, 10, 26)),
    "proxy_segment": (date(2010, 1, 1), BOUNDARY),
    "etf_segment": (BOUNDARY.replace(day=29), TRAIN_END),
}


class DataBlocked(Exception):
    """A preregistered data gate failed; the arm is DATA_BLOCKED."""


@dataclass(frozen=True)
class Bar:
    day: date
    open: float | None
    close: float
    prev_close: float | None   # previous close of the SAME instrument


# ---------------------------------------------------------------- calendar

def decision_indices(days, w):
    """Last session of each Mon-Fri week, from index w+252 on, with a next session."""
    first = w + LOOKBACK
    out = []
    for i in range(first, len(days) - 1):
        if days[i].isocalendar()[:2] != days[i + 1].isocalendar()[:2]:
            out.append(i)
    return out


def structural_cap(days, w):
    """Decision weeks // 2 + 1 (initial hold); dates only (V4 s2, addendum E1)."""
    weeks = len(decision_indices(days, w))
    return weeks, weeks // 2 + 1


# ---------------------------------------------------------------- signal

def percentile_series(closes, w):
    """P(t) per V3 4.1: share of the previous 252 RV_w values below RV_w(t)."""
    n = len(closes)
    rets = [None] + [log(closes[i] / closes[i - 1]) for i in range(1, n)]
    rv = [None] * n
    for i in range(w, n):
        rv[i] = statistics.stdev(rets[i - w + 1:i + 1])
    p = [None] * n
    for t in range(w + LOOKBACK, n):
        prior = rv[t - LOOKBACK:t]
        below = sum(1 for x in prior if x < rv[t])
        tied = sum(1 for x in prior if x == rv[t])
        p[t] = 100.0 * (below + 0.5 * tied) / LOOKBACK
    return p


# ---------------------------------------------------------------- execution

def valid_open(bar):
    """Only the session open and the previous close (no same-day high/low/close)."""
    if bar.open is None or bar.prev_close is None:
        return False
    if not bar.open > 0 or not bar.prev_close > 0:
        return False
    return abs(bar.open / bar.prev_close - 1) <= OPEN_BAND + 1e-12  # float slack at limit


@dataclass
class Result:
    trades: list = field(default_factory=list)       # net trade returns
    trade_spans: list = field(default_factory=list)  # (entry day, exit day, eval_exit)
    daily: list = field(default_factory=list)        # (day, net NAV return)
    orders: int = 0
    failures: int = 0


def simulate(bars, p=None, decisions=(), q=None):
    """Hold from the first valid open; switch at weekly decisions with hysteresis.

    With ``p=None`` this is the buy-and-hold benchmark under the same rules.
    """
    decisions = set(decisions)
    res = Result()
    holding = False
    pending = {"target": True, "tries": 0, "initial": True}
    mult = 1.0
    entry_day = None
    res.daily.append((bars[0].day, 0.0))
    for i in range(1, len(bars)):
        bar = bars[i]
        ret = 1.0
        if pending is not None:
            if valid_open(bar):
                if pending["target"]:
                    # subtractive costs (31bp round trip): mult tracks the GROSS trade return
                    holding, entry_day = True, bar.day
                    mult = bar.close / bar.open
                    ret = mult - BUY_COST
                else:
                    step = bar.open / bar.prev_close
                    mult *= step
                    ret = step - SELL_COST
                    res.trades.append(mult - 1 - BUY_COST - SELL_COST)
                    res.trade_spans.append((entry_day, bar.day, False))
                    holding = False
                pending = None
            else:
                pending["tries"] += 1
                if not pending["initial"] and pending["tries"] >= RETRY_SESSIONS:
                    res.failures += 1
                    pending = None
                if holding:
                    ret = bar.close / bar.prev_close
                    mult *= ret
        elif holding:
            ret = bar.close / bar.prev_close
            mult *= ret
        if i == len(bars) - 1 and holding:      # TRAIN end evaluation exit
            ret -= SELL_COST
            res.trades.append(mult - 1 - BUY_COST - SELL_COST)
            res.trade_spans.append((entry_day, bar.day, True))
            holding = False
        res.daily.append((bar.day, ret - 1))
        if p is not None and i in decisions and i < len(bars) - 1:
            effective = pending["target"] if pending is not None else holding
            if effective and p[i] >= q:
                want = False
            elif not effective and p[i] < q - 20:
                want = True
            else:
                want = effective
            if want != effective:
                if pending is not None:
                    pending = None          # reversal cancels the open order
                else:
                    pending = {"target": want, "tries": 0, "initial": False}
                    res.orders += 1
    return res


# ---------------------------------------------------------------- metrics

def wilson_lower(wins, n, z=1.96):
    if n == 0:
        return 0.0
    phat = wins / n
    den = 1 + z * z / n
    centre = phat + z * z / (2 * n)
    margin = z * sqrt(phat * (1 - phat) / n + z * z / (4 * n * n))
    return (centre - margin) / den


def compound(daily, start, end):
    out = 1.0
    for day, r in daily:
        if start <= day <= end:
            out *= 1 + r
    return out - 1


def max_drawdown(daily):
    nav, peak, worst = 1.0, 1.0, 0.0
    for _, r in daily:
        nav *= 1 + r
        peak = max(peak, nav)
        worst = min(worst, nav / peak - 1)
    return worst


def cagr(daily):
    total = compound(daily, date.min, date.max)
    years = (daily[-1][0] - daily[0][0]).days / 365.25
    return (1 + total) ** (1 / years) - 1


def monthly(daily):
    out = {}
    for day, r in daily:
        key = (day.year, day.month)
        out[key] = out.get(key, 1.0) * (1 + r)
    return {k: v - 1 for k, v in out.items()}


def capture(strategy, bench):
    sm, bm = monthly(strategy), monthly(bench)
    up = [k for k, v in bm.items() if v > 0]
    down = [k for k, v in bm.items() if v < 0]

    def ratio(keys):
        b = statistics.fmean(bm[k] for k in keys)
        return statistics.fmean(sm[k] for k in keys) / b if keys and b else None
    return ratio(up), ratio(down)


def trade_stats(trades):
    n = len(trades)
    wins = [t for t in trades if t > 0]
    losses = [-t for t in trades if t <= 0]
    pf = sum(wins) / sum(losses) if losses and sum(losses) > 0 else None
    avg_w = statistics.fmean(wins) if wins else 0.0
    avg_l = statistics.fmean(losses) if losses else 0.0
    breakeven = avg_l / (avg_w + avg_l) if (avg_w + avg_l) > 0 else None
    return {
        "trades": n,
        "net_ev_bp": statistics.fmean(trades) * 1e4 if n else None,
        "profit_factor": pf,
        "win_rate": len(wins) / n if n else None,
        "wilson_lower": wilson_lower(len(wins), n),
        "breakeven_win_rate": breakeven,
    }


def summarize(strategy, bench, cap):
    up, down = capture(strategy.daily, bench.daily)
    windows = {name: {"strategy": compound(strategy.daily, a, b),
                      "benchmark": compound(bench.daily, a, b)}
               for name, (a, b) in WINDOWS.items()}
    fail_rate = strategy.failures / strategy.orders if strategy.orders else 0.0
    return {
        "label": LABEL,
        "status": "DATA_BLOCKED" if fail_rate > 0.05 else "COMPLETED",
        "structural_cap": cap,
        "freeze_eligible_structure": cap[1] >= 200,
        **trade_stats(strategy.trades),
        # 200-trade count uses completed exits only; TRAIN-end evaluation exits excluded
        "completed_trades": sum(1 for span in strategy.trade_spans if not span[2]),
        "cagr": cagr(strategy.daily),
        "benchmark_cagr": cagr(bench.daily),
        "excess_cagr": cagr(strategy.daily) - cagr(bench.daily),
        "mdd": max_drawdown(strategy.daily),
        "benchmark_mdd": max_drawdown(bench.daily),
        "up_capture": up,
        "down_capture": down,
        "windows": windows,
        "orders": strategy.orders,
        "fill_failures": strategy.failures,
        "fill_failure_rate": fail_rate,
    }


# ---------------------------------------------------------------- data gates

def splice(index_rows, etf_rows):
    """KS200 through BOUNDARY close, 069500 from the next session (V4 section 1)."""
    idx = {r["date"]: r for r in index_rows}
    etf = {r["date"]: r for r in etf_rows}
    if BOUNDARY not in idx or BOUNDARY not in etf:
        raise DataBlocked("boundary session missing")
    after_idx = sorted(d for d in idx if d > BOUNDARY)
    after_etf = sorted(d for d in etf if d > BOUNDARY)
    if after_idx != after_etf:
        raise DataBlocked("KS200 and 069500 calendars differ after the boundary")
    days = sorted(idx)
    bars, signal = [], []
    for k, day in enumerate(days):
        src = idx if day <= BOUNDARY else etf
        if k == 0:
            prev = None
        elif day <= BOUNDARY:
            prev = idx[days[k - 1]]["close"]
        else:
            prev = etf[days[k - 1]]["close"]
        row = src[day]
        bars.append(Bar(day, row["open"], row["close"], prev))
        signal.append(idx[day]["close"])
    return bars, signal


def quality_gates(index_rows, etf_rows):
    """V3 section 3 gates on aggregates only; raise DataBlocked on failure."""
    for name, rows in (("KS200", index_rows), ("069500", etf_rows)):
        if any(r["close"] is None or not r["close"] > 0 for r in rows):
            raise DataBlocked(f"{name} non-positive close")
        bad = sum(1 for r in rows if None in (r["open"], r["high"], r["low"]) or not
                  (r["low"] <= min(r["open"], r["close"]) <= max(r["open"], r["close"]) <= r["high"]))
        if bad / len(rows) > 0.01:
            raise DataBlocked(f"{name} OHLC violations above 1%")
    ordered = sorted(index_rows, key=lambda r: r["date"])
    flat = sum(1 for a, b in zip(ordered, ordered[1:]) if b["open"] == a["close"])
    if flat / (len(ordered) - 1) > 0.10:
        raise DataBlocked("KS200 open equals previous close on more than 10% of days")
    idx = {r["date"]: r["close"] for r in index_rows}
    etf = {r["date"]: r["close"] for r in etf_rows}
    days = sorted(d for d in etf if d >= BOUNDARY and d in idx)
    ri = [idx[b] / idx[a] - 1 for a, b in zip(days, days[1:])]
    re = [etf[b] / etf[a] - 1 for a, b in zip(days, days[1:])]
    corr = statistics.correlation(ri, re)
    years = len(ri) / 252
    gap = ((idx[days[-1]] / idx[days[0]]) ** (1 / years)
           - (etf[days[-1]] / etf[days[0]]) ** (1 / years))
    if corr < 0.98 or abs(gap) > 0.02:
        raise DataBlocked("proxy concordance gate failed")
    return {"proxy_corr": corr, "proxy_annual_gap": gap, "ks200_flat_open_share":
            flat / (len(ordered) - 1)}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_inputs():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    rows = {}
    for key, (rel, count, digest) in INPUTS.items():
        path = require_within_trading_data(root / rel)
        if sha256(path) != digest:
            raise DataBlocked(f"{key} sha256 mismatch")
        table = load_train_panel(path, end_ms=TRAIN_END_MS)
        if table.num_rows != count:
            raise DataBlocked(f"{key} row count mismatch")
        rows[key] = table.to_pylist()
    for key in rows:
        for r in rows[key]:
            if isinstance(r["date"], datetime):
                r["date"] = r["date"].date()
            if type(r["date"]) is not date or r["date"] > TRAIN_END:
                raise DataBlocked("date after TRAIN cutoff")
    etf = [r for r in rows["etf"] if r["code"] == "069500"]
    index = [r for r in rows["index"] if r["code"] == "KS200"]
    return index, etf


def main(argv):
    if argv != ["--run"]:
        print("usage: kr_volreg_v4_train.py --run  (only after codex3 approval)")
        return 2
    out = require_within_repository(OUTPUT)
    index, etf = load_inputs()
    days = sorted(r["date"] for r in index)
    caps = {w: structural_cap(days, w) for w in (20, 60)}
    print(json.dumps({"structural_caps": {w: {"decision_weeks": c[0], "trade_cap": c[1]}
                                          for w, c in caps.items()}}))
    report = {"prereg": "PREREG_KR_VOLREG_V4_20261130.md", "arm": "4B", "label": LABEL}
    try:
        report["gates"] = quality_gates(index, etf)
        bars, signal = splice(index, etf)
    except DataBlocked as exc:
        report["status"] = "DATA_BLOCKED"
        report["reason"] = str(exc)
    else:
        bench = simulate(bars)
        report["settings"] = {}
        for setting_id, (w, q) in zip(IDS, GRID):
            p = percentile_series(signal, w)
            run = simulate(bars, p, decision_indices([b.day for b in bars], w), q)
            report["settings"][setting_id] = {"w": w, "q": q,
                                              **summarize(run, bench, caps[w])}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
