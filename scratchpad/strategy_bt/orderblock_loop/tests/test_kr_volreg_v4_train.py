"""Synthetic tests for kr_volreg_v4_train (no real data is opened)."""

from datetime import date, timedelta

import pytest

import kr_volreg_v4_train as v

B, S = v.BUY_COST, v.SELL_COST


def weekdays(start, n):
    out, day = [], start
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


def flat_bars(n, price=100.0, start=date(2018, 1, 1)):
    days = weekdays(start, n)
    return [v.Bar(d, price, price, None if i == 0 else price) for i, d in enumerate(days)]


def test_valid_open_uses_only_open_and_previous_close():
    d = date(2018, 1, 2)
    assert not v.valid_open(v.Bar(d, 100, 100, None))
    assert not v.valid_open(v.Bar(d, 131, 50, 100))
    assert not v.valid_open(v.Bar(d, 0, 100, 100))
    assert v.valid_open(v.Bar(d, 130, 1, 100))


def test_splice_hands_over_at_boundary_with_etf_reference_close():
    days = [date(2014, 8, 27), v.BOUNDARY, date(2014, 8, 29), date(2014, 9, 1)]
    index = [{"date": d, "open": 200 + i, "close": 210 + i} for i, d in enumerate(days)]
    etf = [{"date": d, "open": 20 + i, "close": 30 + i} for i, d in enumerate(days[1:])]
    bars, signal = v.splice(index, etf)
    assert [b.open for b in bars] == [200, 201, 21, 22]
    assert bars[1].prev_close == 210            # KS200 previous close
    assert bars[2].prev_close == 30             # 069500 close on 2014-08-28
    assert signal == [210, 211, 212, 213]       # signal stays KS200


def test_splice_blocks_calendar_mismatch():
    index = [{"date": d, "open": 1, "close": 1}
             for d in (v.BOUNDARY, date(2014, 8, 29), date(2014, 9, 1))]
    etf = [{"date": d, "open": 1, "close": 1} for d in (v.BOUNDARY, date(2014, 8, 29))]
    with pytest.raises(v.DataBlocked):
        v.splice(index, etf)


def test_benchmark_enters_first_valid_open_and_evaluation_exits():
    bars = flat_bars(5)
    bars[1] = v.Bar(bars[1].day, 100, 110, 100)
    bars[2] = v.Bar(bars[2].day, 110, 121, 110)
    bars[3] = v.Bar(bars[3].day, 121, 121, 121)
    bars[4] = v.Bar(bars[4].day, 121, 121, 121)
    res = v.simulate(bars)
    assert res.trades == [pytest.approx((1 - B) * 1.21 * (1 - S) - 1)]
    assert res.trade_spans[0][2] is True


def test_sell_signal_fills_next_open_and_reentry_is_new_trade():
    bars = flat_bars(10)
    p = [None] * 10
    p[3], p[6] = 95.0, 10.0
    res = v.simulate(bars, p, decisions=[3, 6], q=80)
    assert [s[:2] for s in res.trade_spans] == [(bars[1].day, bars[4].day),
                                                (bars[7].day, bars[9].day)]
    assert res.trades == [pytest.approx((1 - B) * (1 - S) - 1)] * 2
    assert res.orders == 2


def test_hysteresis_keeps_cash_until_below_q_minus_20():
    bars = flat_bars(10)
    p = [None] * 10
    p[3], p[6] = 95.0, 65.0                    # 65 >= 80 - 20: stay in cash
    res = v.simulate(bars, p, decisions=[3, 6], q=80)
    assert len(res.trades) == 1 and res.orders == 1


def test_five_invalid_opens_is_a_failure_and_position_is_kept():
    bars = flat_bars(12)
    for i in range(4, 9):
        bars[i] = v.Bar(bars[i].day, None, 100, 100)
    p = [None] * 12
    p[3] = 95.0
    res = v.simulate(bars, p, decisions=[3], q=80)
    assert res.failures == 1
    assert len(res.trades) == 1 and res.trade_spans[0][2] is True


def test_reversal_cancels_pending_order():
    bars = flat_bars(10)
    bars[4] = v.Bar(bars[4].day, None, 100, 100)
    p = [None] * 10
    p[3], p[4] = 95.0, 10.0
    res = v.simulate(bars, p, decisions=[3, 4], q=80)
    assert res.failures == 0 and len(res.trades) == 1 and res.trade_spans[0][2] is True


def test_percentile_ties_count_half():
    closes = [100.0 * (1.01 if i % 2 else 1.0) for i in range(300)]
    p = v.percentile_series(closes, 20)
    assert p[20 + 252 - 1] is None
    assert p[20 + 252] == pytest.approx(50.0)


def test_decisions_are_week_ends_after_warmup():
    days = weekdays(date(2018, 1, 1), 20 + 252 + 12)
    idx = v.decision_indices(days, 20)
    assert idx and idx[0] >= 272
    assert all(days[i].weekday() == 4 for i in idx)
    assert v.structural_cap(days, 20) == (len(idx), len(idx) // 2 + 1)


def test_main_refuses_without_run_flag(capsys):
    assert v.main([]) == 2
