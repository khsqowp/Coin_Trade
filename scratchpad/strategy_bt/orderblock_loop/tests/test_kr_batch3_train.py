"""Synthetic tests for kr_batch3_train (no real data is opened)."""

from datetime import date, timedelta

import pytest

import kr_batch3_train as b3
from kr_volreg_v4_train import Bar

B, S = b3.BUY_COST, b3.SELL_COST


def days(n):
    out, d = [], date(2018, 1, 1)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def series(prices, opens=None):
    ds = days(len(prices))
    opens = opens or prices
    return [Bar(d, opens[i], prices[i], None if i == 0 else prices[i - 1])
            for i, d in enumerate(ds)]


def test_ohlc_gate_drops_symbol_above_one_percent():
    good = [{"open": 1, "high": 2, "low": 1, "close": 2}] * 100
    bad = good[:98] + [{"open": 1, "high": 1, "low": 1, "close": 2}] * 2
    assert b3.ohlc_gate({"A": good, "B": bad}) == ["A"]


def test_levinv_state_table():
    assert b3.levinv_state(95, 90, "INV") == "114800"
    assert b3.levinv_state(95, 90, "LEV_CASH") is None
    assert b3.levinv_state(10, 90, "INV") == "069500"
    assert b3.levinv_state(10, 90, "LEV_INV") == "122630"
    assert b3.levinv_state(50, 90, "LEV_INV") == "069500"


def test_levinv_switch_sells_and_buys_same_open():
    n = 8
    flat = {s: series([100.0] * n) for s in ("069500", "114800", "122630")}
    run = b3.simulate_levinv(days(n), flat, {1: 50.0, 4: 95.0}, 90, "INV")
    assert len(run.trades) == 2 and run.orders == 2 and run.failures == 0
    assert run.trades[0] == pytest.approx((1 - B) * (1 - S) - 1)
    assert run.eval_exits == 1
    assert b3.mean_exposure(run) == pytest.approx((3 * 1 - 3 * 1) / 8)


def test_levinv_blocked_sell_keeps_position_and_does_not_buy():
    n = 12
    s = {k: series([100.0] * n) for k in ("069500", "114800", "122630")}
    s["069500"] = [Bar(b.day, None if 3 <= i <= 7 else b.open, b.close, b.prev_close)
                   for i, b in enumerate(s["069500"])]
    run = b3.simulate_levinv(days(n), s, {1: 50.0, 2: 95.0}, 90, "INV")
    assert run.failures == 1
    assert len(run.trades) == 1                 # only the 069500 evaluation exit


def test_reversal_signal_ranks_losers_highest():
    hist = [(None, {"A": 100, "B": 100}), (None, {"A": 90, "B": 110})]
    sig = b3.reversal_signal(1)(hist)
    assert sig["A"] > sig["B"]
    assert b3.reversal_signal(5)(hist) == {}


def test_kill_reasons_flag_all_failures():
    flat = b3.Run([-.003] * 3, [(d, 0.0) for d in days(400)])
    up = b3.Run([], [(d, 0.001) for d in days(400)])
    reasons = b3.kill_reasons(b3.v4.trade_stats(flat.trades), flat, up)
    assert set(reasons) == {"net_ev<30bp", "pf<1.3", "excess_cagr<=0", "mdd_not_smaller"}


def test_main_requires_run_flag():
    assert b3.main([]) == 2


def test_report_counts_completed_trades_and_flags_no_lev_inv_effect():
    n = 8
    flat = {s: series([100.0] * n) for s in ("069500", "114800", "122630")}
    run = b3.simulate_levinv(days(n), flat, {1: 50.0, 4: 95.0}, 90, "INV")
    bench = b3.Run([], [(d, 0.0) for d in days(n)])
    out = b3.report(run, bench)
    assert out["completed_trades"] == 1
    assert "no_lev_inv_effect" in out["kill"]
    assert len(b3.REV_BASKET) == 17 and "091160" not in b3.REV_BASKET
