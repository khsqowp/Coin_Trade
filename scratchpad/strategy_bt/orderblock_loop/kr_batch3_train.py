"""KR batch 3 TRAIN runner (PREREG_KR_BATCH3_20261202.md): F2 KR-LEVINV, F3 KR-REV17 (F1 withdrawn).

All results are TRAIN_ONLY_NOT_G. No ledger access; no original panels; no data
after 2018-10-26. Real-data execution needs ``--run`` and codex3 approval, plus
the 25-code derived panel from the codex2 split tool.
"""

from dataclasses import dataclass
from datetime import date
import json
import sys

import kr_volreg_v4_train as v4
from kr_volreg_v4_train import BUY_COST, SELL_COST, RETRY_SESSIONS, Bar, valid_open

LABEL = "TRAIN_ONLY_NOT_G"
ETF_START = date(2014, 8, 29)

# F3 fixed 17: BATCH2 U1-U5 list minus 091160 (codex1 OHLC defect). Any other
# OHLC failure blocks F3 entirely (no silent drop).
REV_BASKET = ("091170", "091180", "102960", "102970", "117460", "117680",
              "117700", "139230", "139260", "139270", "139280", "139290", "140700",
              "140710", "143860", "150460", "157490")
REV_GRID = tuple((lb, k) for lb in (5, 10, 20) for k in (3, 5))
REV_IDS = tuple(f"KR-REV17-{i:02d}" for i in range(1, 7))

LEVINV_MODES = ("INV", "LEV_INV", "LEV_CASH")
LEVINV_GRID = tuple((q, m) for q in (80, 90) for m in LEVINV_MODES)
LEVINV_IDS = tuple(f"KR-LEVINV-{i:02d}" for i in range(1, 7))
EXPOSURE = {"069500": 1.0, "122630": 2.0, "114800": -1.0, None: 0.0}


# ---------------------------------------------------------------- shared

def ohlc_gate(rows_by_symbol, limit=0.01):
    """Return symbols whose OHLC violation share is at most ``limit`` (V3 section 3)."""
    keep = []
    for symbol, rows in rows_by_symbol.items():
        bad = sum(1 for r in rows if None in (r["open"], r["high"], r["low"], r["close"]) or
                  not r["low"] <= min(r["open"], r["close"]) <= max(r["open"], r["close"]) <= r["high"])
        if rows and bad / len(rows) <= limit:
            keep.append(symbol)
    return sorted(keep)


@dataclass
class Run:
    trades: list
    daily: list
    orders: int = 0
    failures: int = 0
    eval_exits: int = 0
    exposure_days: list = None   # held symbol per session (F2)


def mean_exposure(run):
    return sum(EXPOSURE[s] for s in run.exposure_days) / len(run.exposure_days)


def exposure_matched(bench_daily, beta):
    """Constant beta x 069500 daily return, cash rest, no cost (interpretation only)."""
    return [(d, beta * r) for d, r in bench_daily]


# ---------------------------------------------------------------- F2 LEVINV

def levinv_state(p, q, mode):
    if p >= q:
        return None if mode == "LEV_CASH" else "114800"
    if p < 30 and mode != "INV":
        return "122630"
    return "069500"


def simulate_levinv(days, series, decisions, q, mode):
    """``series[symbol][i]`` is a Bar for ``days[i]``; ``decisions`` maps index -> P."""
    trades, daily, held_days = [], [(days[0], 0.0)], [None]
    held, mult, evals = None, 1.0, 0
    target, tries, orders, failures, pending = None, 0, 0, 0, False
    for i in range(1, len(days)):
        ret, accounted = 1.0, False
        if pending:
            if held is not None and held != target:
                bar = series[held][i]
                if valid_open(bar):
                    step = bar.open / bar.prev_close * (1 - SELL_COST)
                    ret *= step
                    mult *= step
                    trades.append(mult - 1)
                    held = None
                else:
                    step = bar.close / bar.prev_close
                    ret *= step
                    mult *= step
                    accounted = True
            if held is None:
                if target is None:
                    pending = False
                else:
                    bar = series[target][i]
                    if valid_open(bar):
                        held, mult = target, (1 - BUY_COST) * bar.close / bar.open
                        ret *= mult
                        accounted, pending = True, False
            if pending:
                tries += 1
                if tries >= RETRY_SESSIONS:
                    failures += 1
                    pending = False
        if held is not None and not accounted:
            step = series[held][i].close / series[held][i].prev_close
            ret *= step
            mult *= step
        held_days.append(held)
        if i == len(days) - 1 and held is not None:
            ret *= 1 - SELL_COST
            mult *= 1 - SELL_COST
            trades.append(mult - 1)
            evals += 1
            held = None
        daily.append((days[i], ret - 1))
        if i in decisions and i < len(days) - 1:
            want = levinv_state(decisions[i], q, mode)
            if want != held:
                if not pending or want != target:
                    orders += 1
                    tries = 0
                target, pending = want, True
            else:
                pending = False
    return Run(trades, daily, orders, failures, evals, held_days)


# ---------------------------------------------------------------- F3 REV17

def reversal_signal(lookback):
    """Score = -(close_t / close_{t-L} - 1) for symbols with both closes known."""
    def signal(history):
        if len(history) <= lookback:
            return {}
        now, then = history[-1][1], history[-1 - lookback][1]
        return {s: -(now[s] / then[s] - 1) for s in now if s in then}
    return signal


# ---------------------------------------------------------------- report

def report(run, bench, *, completed_trades=None):
    stats = v4.trade_stats(run.trades)
    rate = run.failures / run.orders if run.orders else 0.0
    out = {"label": LABEL, "status": "DATA_BLOCKED" if rate > 0.05 else "COMPLETED",
           **stats,
           "completed_trades": (completed_trades if completed_trades is not None
                                else len(run.trades) - run.eval_exits),
           "excess_cagr": v4.cagr(run.daily) - v4.cagr(bench.daily),
           "mdd": v4.max_drawdown(run.daily), "benchmark_mdd": v4.max_drawdown(bench.daily),
           "kill": kill_reasons(stats, run, bench)}
    if run.exposure_days is not None:
        beta = mean_exposure(run)
        matched = exposure_matched(bench.daily, beta)
        out["mean_exposure"] = beta
        out["matched_cagr"] = v4.cagr(matched)
        out["matched_mdd"] = v4.max_drawdown(matched)
        if not (v4.cagr(run.daily) > out["matched_cagr"]
                and v4.max_drawdown(run.daily) > out["matched_mdd"]):
            out["kill"].append("no_lev_inv_effect")
    return out


def kill_reasons(stats, run, bench):
    """Family discard criteria fixed in the preregistration (all must pass)."""
    out = []
    if stats["net_ev_bp"] is None or stats["net_ev_bp"] < 30:
        out.append("net_ev<30bp")
    if stats["profit_factor"] is None or stats["profit_factor"] < 1.3:
        out.append("pf<1.3")
    if v4.cagr(run.daily) - v4.cagr(bench.daily) <= 0:
        out.append("excess_cagr<=0")
    if not v4.max_drawdown(run.daily) > v4.max_drawdown(bench.daily):
        out.append("mdd_not_smaller")
    return out


def main(argv):
    if argv != ["--run"]:
        print("usage: kr_batch3_train.py --run  (after codex3 approval and the 25-code split)")
        return 2
    print(json.dumps({"status": "BLOCKED", "reason": "25-code derived panel not published"}))
    return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
