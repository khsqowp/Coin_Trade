"""TRAIN runner for PREREG_GAP_FAMILIES_V1_20261202.md (US-GAP1, KR-X02).

Signals are formed strictly before the entry open and executed by the codex2
engine ``kr_gap_train.run_kr_gap_train``. Inputs are the fixed derived TRAIN
files only, verified by SHA-256 before decoding. Output is aggregate metrics
JSON under trading_data/cache/orderblock/runs/GAP_V1_<UTC>/ (no row values).
No ledger writes; ledger rows are appended later through the codex2 path.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
import hashlib
import json
from math import erfc, isfinite, sqrt
import os
from pathlib import Path
from statistics import mean, stdev
from zoneinfo import ZoneInfo

from etf_train_evaluation import TRAIN_END_MS, load_train_panel
from kr_gap_train import EntrySignal, Session, run_kr_gap_train
from kr_slot_train import Bar
from metrics import curve_metrics, trade_metrics
from research_paths import require_trading_data_dir, require_within_trading_data

SPLIT_DIR = Path("cache/orderblock/train_split/2018-10-26")
US_FILE = ("us_design_etf.parquet",
           "3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2", 51226)
KR_FILE = ("kr_design_etf.parquet",
           "36d19d1edd090f35243bc46f86e9b1d43c8832a043877324d4ac2fd3645b9ef5", 10200)
US_BASKET = ("DIA", "EEM", "EFA", "GLD", "IEF", "IWM", "LQD", "MDY", "QQQ", "SPY", "TLT")
KR_BASKET = ("069500", "091170", "091180", "102960", "102970", "117460", "117680", "117700")
NY, SEOUL = ZoneInfo("America/New_York"), ZoneInfo("Asia/Seoul")
US_RATE = 0.0015                      # 10bp base + 5bp slippage per side
KR_BUY, KR_SELL = 0.00165, 0.00345    # 6.5/24.5bp base + 10bp slippage per side
MAX_GAP = 0.08                        # |open/prev close - 1| >= 8% -> not filled
SIGMA_DAYS = 20
EXITS = ("same_close", "next_open")
MODES = ("fade", "follow")
US_Z = (1.0, 1.5, 2.0)
KR_K = (0.005, 0.010, 0.015)


@dataclass(frozen=True)
class UsRow:
    day: date
    open: float | None
    close: float | None
    adj_close: float | None
    dividend: float
    split: float


def _finite_pos(value):
    return value is not None and isfinite(value) and value > 0


def fillable(open_price, prev_close) -> bool:
    """Fill feasibility from the fill-day open and the prior close only."""
    if not (_finite_pos(open_price) and _finite_pos(prev_close)):
        return False
    ratio = open_price / prev_close
    return 0.70 <= ratio <= 1.30 and abs(ratio - 1) < MAX_GAP


def us_session(day: date) -> Session:
    return Session(day, datetime.combine(day, time(9, 30), NY), datetime.combine(day, time(16), NY))


def kr_session(day: date) -> Session:
    close = time(15, 30) if day >= date(2016, 8, 1) else time(15)
    return Session(day, datetime.combine(day, time(9), SEOUL), datetime.combine(day, close, SEOUL))


def us_signals(rows: dict[str, list[UsRow]], *, mode: str, z_min: float, delay: int = 0):
    """Gap-day close signal -> entry at the ticker's next session open (+delay)."""
    out, unfilled = [], 0
    for symbol, series in rows.items():
        returns = [None]
        for i in range(1, len(series)):
            a, b = series[i - 1].adj_close, series[i].adj_close
            returns.append(b / a - 1 if _finite_pos(a) and _finite_pos(b) else None)
        for i in range(SIGMA_DAYS + 1, len(series) - 1 - delay):
            row, prev = series[i], series[i - 1]
            if row.split or not (_finite_pos(row.open) and _finite_pos(prev.close)):
                continue
            window = returns[i - SIGMA_DAYS:i]           # up to s-1
            if any(value is None for value in window):
                continue
            sigma = stdev(window)
            if not sigma > 0:
                continue
            z = ((row.open + row.dividend) / prev.close - 1) / sigma
            if not ((mode == "fade" and z <= -z_min) or (mode == "follow" and z >= z_min)):
                continue
            entry = series[i + 1 + delay]
            if not fillable(entry.open, series[i + delay].close):
                unfilled += 1
                continue
            out.append(EntrySignal(symbol, entry.day, datetime.combine(row.day, time(16), NY)))
    return out, unfilled


def kr_signals(spy: list[tuple[date, float | None]], kr_days: list[date],
               bars: dict[date, dict[str, Bar]], *, mode: str, k: float, delay: int = 0):
    """SPY cumulative return over new US days before each KR session -> KR open entry."""
    out, unfilled = [], 0
    us_days = [day for day, _ in spy]
    adj = dict(spy)
    pointer, last_u = 0, None
    for index, day in enumerate(kr_days):
        while pointer < len(us_days) and us_days[pointer] < day:
            pointer += 1
        current = us_days[pointer - 1] if pointer else None
        previous_u, last_u = last_u, current
        if index == 0 or current is None or previous_u is None or current == previous_u:
            continue
        a, b = adj.get(previous_u), adj.get(current)
        if not (_finite_pos(a) and _finite_pos(b)):
            continue
        cumulative = b / a - 1
        if not ((mode == "fade" and cumulative <= -k) or (mode == "follow" and cumulative >= k)):
            continue
        target = index + delay
        if target >= len(kr_days):
            continue
        entry_day, prior_day = kr_days[target], kr_days[target - 1]
        known = datetime.combine(current, time(16), NY)
        for symbol in KR_BASKET:
            bar, prior = bars.get(entry_day, {}).get(symbol), bars.get(prior_day, {}).get(symbol)
            if bar is None or prior is None:
                continue
            if not fillable(bar.open, prior.close):
                unfilled += 1
                continue
            out.append(EntrySignal(symbol, entry_day, known))
    return out, unfilled


def daily_curve(result, panel, days: list[date], slot: float) -> list[float]:
    """Fixed-slot simple PnL; next_open trades are split at the entry-day close."""
    pnl = dict.fromkeys(days, 0.0)
    for trade in result.outcomes:
        if trade.status != "completed":
            continue
        entry_day = trade.signal.session
        if trade.exit_session == entry_day:
            pnl[entry_day] += slot * trade.net_return
            continue
        close = panel[entry_day][trade.signal.symbol].close
        if not _finite_pos(close):
            pnl[trade.exit_session] += slot * trade.net_return
            continue
        first = close / trade.entry_price - 1 - trade.entry_cost
        pnl[entry_day] += slot * first
        pnl[trade.exit_session] += slot * (trade.net_return - first)
    return [pnl[day] for day in days]


def cluster_stats(result):
    """Signal-day clusters: count and one-sided normal p for mean cluster return > 0."""
    clusters: dict[date, list[float]] = {}
    for trade in result.outcomes:
        if trade.status == "completed":
            clusters.setdefault(trade.signal.session, []).append(trade.net_return)
    means = [mean(values) for values in clusters.values()]
    p = None
    if len(means) >= 2 and stdev(means) > 0:
        t = mean(means) / (stdev(means) / sqrt(len(means)))
        p = 0.5 * erfc(t / sqrt(2))
    return len(means), p


def evaluate_cell(sessions, panel, days, signals, *, exit_at, buy, sell, slot):
    result = run_kr_gap_train(sessions, panel, signals, end_ms=TRAIN_END_MS, exit_at=exit_at,
                              buy_rate=buy, sell_rate=sell)
    nets = [t.net_return for t in result.outcomes if t.net_return is not None]
    tm = trade_metrics(nets)
    curve = curve_metrics(daily_curve(result, panel, days, slot), 252)
    clusters, p = cluster_stats(result)
    statuses = {}
    for trade in result.outcomes:
        statuses[trade.status] = statuses.get(trade.status, 0) + 1
    return {
        "completed_trades": tm.count, "signal_days": clusters, "cluster_p_one_sided": p,
        "profit_factor": result.profit_factor, "pf_status": result.profit_factor_status,
        "expectancy_bps": tm.expectancy_bps, "win_rate": tm.win_rate,
        "wilson_lower_95": tm.wilson_lower_95, "breakeven_win_rate": tm.breakeven_win_rate,
        "net_cumulative": curve.cumulative_return, "max_drawdown": curve.max_drawdown,
        "sharpe": curve.annualized_sharpe, "statuses": statuses,
    }


def _verify(root: Path, spec) -> Path:
    name, digest, rows = spec
    path = require_within_trading_data(root / SPLIT_DIR / name)
    sha = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            sha.update(chunk)
    if sha.hexdigest() != digest:
        raise RuntimeError(f"{name}: SHA-256 mismatch; stopped before decoding")
    import pyarrow.parquet as pq
    if pq.ParquetFile(path).metadata.num_rows != rows:
        raise RuntimeError(f"{name}: row count mismatch")
    return path


def _day(value):
    return value.date() if isinstance(value, datetime) else value


def load_inputs(root: Path):
    us_path, kr_path = _verify(root, US_FILE), _verify(root, KR_FILE)
    us = load_train_panel(us_path, end_ms=TRAIN_END_MS).to_pylist()
    kr = load_train_panel(kr_path, end_ms=TRAIN_END_MS).to_pylist()
    us_rows: dict[str, list[UsRow]] = {}
    for r in us:
        if r["ticker"] in US_BASKET:
            us_rows.setdefault(r["ticker"], []).append(UsRow(
                _day(r["date"]), r["open"], r["close"], r["adj_close"],
                r["dividends"] or 0.0, r["stock_splits"] or 0.0))
    for series in us_rows.values():
        series.sort(key=lambda row: row.day)
    kr_bars: dict[date, dict[str, Bar]] = {}
    for r in kr:
        if r["code"] in KR_BASKET:
            kr_bars.setdefault(_day(r["date"]), {})[r["code"]] = Bar(r["open"], r["close"])
    if set(us_rows) != set(US_BASKET) or {c for b in kr_bars.values() for c in b} != set(KR_BASKET):
        raise RuntimeError("basket symbol missing from derived input")
    return us_rows, kr_bars


def us_panel(us_rows):
    panel: dict[date, dict[str, Bar]] = {}
    for symbol, series in us_rows.items():
        for row in series:
            panel.setdefault(row.day, {})[symbol] = Bar(row.open, row.close)
    return panel


def run_all(us_rows, kr_bars):
    cells = {}
    upanel = us_panel(us_rows)
    udays = sorted(upanel)
    usess = [us_session(day) for day in udays]
    for mi, mode in enumerate(MODES):
        for zi, z_min in enumerate(US_Z):
            for ei, exit_at in enumerate(EXITS):
                cid = f"US-GAP1-{mi * 6 + zi * 2 + ei + 1:02d}"
                sig, unfilled = us_signals(us_rows, mode=mode, z_min=z_min)
                base = evaluate_cell(usess, upanel, udays, sig, exit_at=exit_at,
                                     buy=US_RATE, sell=US_RATE, slot=1 / len(US_BASKET))
                cost2 = evaluate_cell(usess, upanel, udays, sig, exit_at=exit_at,
                                      buy=2 * US_RATE, sell=2 * US_RATE, slot=1 / len(US_BASKET))
                dsig, _ = us_signals(us_rows, mode=mode, z_min=z_min, delay=1)
                delay = evaluate_cell(usess, upanel, udays, dsig, exit_at=exit_at,
                                      buy=US_RATE, sell=US_RATE, slot=1 / len(US_BASKET))
                cells[cid] = {"mode": mode, "z": z_min, "exit": exit_at, "unfilled": unfilled,
                              "base": base, "cost_x2": cost2, "delay_1": delay}
    spy = [(row.day, row.adj_close) for row in us_rows["SPY"]]
    kdays = sorted(kr_bars)
    ksess = [kr_session(day) for day in kdays]
    for mi, mode in enumerate(MODES):
        for ki, k in enumerate(KR_K):
            for ei, exit_at in enumerate(EXITS):
                cid = f"KR-X02-{mi * 6 + ki * 2 + ei + 1:02d}"
                sig, unfilled = kr_signals(spy, kdays, kr_bars, mode=mode, k=k)
                base = evaluate_cell(ksess, kr_bars, kdays, sig, exit_at=exit_at,
                                     buy=KR_BUY, sell=KR_SELL, slot=1 / len(KR_BASKET))
                cost2 = evaluate_cell(ksess, kr_bars, kdays, sig, exit_at=exit_at,
                                      buy=2 * KR_BUY, sell=2 * KR_SELL, slot=1 / len(KR_BASKET))
                dsig, _ = kr_signals(spy, kdays, kr_bars, mode=mode, k=k, delay=1)
                delay = evaluate_cell(ksess, kr_bars, kdays, dsig, exit_at=exit_at,
                                      buy=KR_BUY, sell=KR_SELL, slot=1 / len(KR_BASKET))
                cells[cid] = {"mode": mode, "k": k, "exit": exit_at, "unfilled": unfilled,
                              "base": base, "cost_x2": cost2, "delay_1": delay}
    return cells


def main():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    us_rows, kr_bars = load_inputs(root)
    cells = run_all(us_rows, kr_bars)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = require_within_trading_data(root / "cache/orderblock/runs" / f"GAP_V1_{stamp}")
    out_dir.mkdir(parents=False, exist_ok=False)
    code_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    payload = {"prereg": "PREREG_GAP_FAMILIES_V1_20261202.md", "runner_sha256": code_sha,
               "inputs": {US_FILE[0]: US_FILE[1], KR_FILE[0]: KR_FILE[1]}, "cells": cells}
    (out_dir / "results.json").write_text(json.dumps(payload, indent=1, allow_nan=False))
    print(out_dir)


if __name__ == "__main__":
    main()
