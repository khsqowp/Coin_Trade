from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

import gap_families_train as g
from kr_slot_train import Bar


def us_series(n=30, gap_at=25, gap=0.0, div=0.0, split=0.0, next_open=None):
    rows, day = [], date(2018, 1, 1)
    for i in range(n):
        close = 100 + (i % 2) * 0.5
        open_ = close
        if i == gap_at:
            open_ = rows[-1].close * (1 + gap) - div
        if next_open is not None and i == gap_at + 1:
            open_ = next_open
        rows.append(g.UsRow(day + timedelta(days=i), open_, close, close,
                            div if i == gap_at else 0.0, split if i == gap_at else 0.0))
    return rows


def test_fillable_rules():
    assert g.fillable(100, 100) and g.fillable(107.9, 100)
    assert not g.fillable(108, 100) and not g.fillable(50, 100) and not g.fillable(None, 100)


def test_us_fade_signal_known_at_gap_close_and_enters_next_session():
    rows = {"SPY": us_series(gap=-0.05)}
    sig, unfilled = g.us_signals(rows, mode="fade", z_min=1.0)
    assert unfilled == 0 and len(sig) == 1
    gap_day = rows["SPY"][25].day
    assert sig[0].session == rows["SPY"][26].day
    assert sig[0].known_at == datetime.combine(gap_day, time(16), ZoneInfo("America/New_York"))
    assert sig[0].known_at < g.us_session(sig[0].session).opens
    assert g.us_signals(rows, mode="follow", z_min=1.0)[0] == []


def test_dividend_adjusted_gap_is_not_a_signal():
    rows = {"SPY": us_series(gap=0.0, div=3.0)}
    assert g.us_signals(rows, mode="fade", z_min=1.0)[0] == []


def test_split_day_has_no_signal():
    rows = {"SPY": us_series(gap=-0.5, split=2.0)}
    assert g.us_signals(rows, mode="fade", z_min=1.0)[0] == []


def test_unfillable_entry_day_counted():
    rows = {"SPY": us_series(gap=-0.05, next_open=50.0)}
    sig, unfilled = g.us_signals(rows, mode="fade", z_min=1.0)
    # day-25 gap signal cannot fill at the 50% open of day 26; that open is itself
    # a new gap (day 26) whose day-27 entry is fillable.
    assert unfilled == 1
    assert [s.session for s in sig] == [rows["SPY"][27].day]


def test_future_rows_do_not_change_signal():
    base = us_series(gap=-0.05)
    changed = list(base)
    changed[27] = g.UsRow(changed[27].day, 1.0, 999.0, 999.0, 0.0, 0.0)
    a = g.us_signals({"SPY": base}, mode="fade", z_min=1.0)[0]
    b = g.us_signals({"SPY": changed}, mode="fade", z_min=1.0)[0]
    assert a == b


def kr_fixture():
    kr_days = [date(2018, 2, d) for d in (12, 13, 19, 20)]   # 14-16 KR holiday
    us = [(date(2018, 2, d), v) for d, v in
          ((9, 100.0), (12, 100.0), (13, 99.4), (14, 98.8), (15, 98.9), (16, 98.9), (19, 98.9))]
    bars = {d: {s: Bar(10.0, 10.1) for s in g.KR_BASKET} for d in kr_days}
    return us, kr_days, bars


def test_kr_cumulative_over_holiday_us_days_and_strictly_earlier_dates():
    us, kr_days, bars = kr_fixture()
    sig, _ = g.kr_signals(us, kr_days, bars, mode="fade", k=0.01)
    # KR 02-19 uses US 02-13..02-16 (02-19 same calendar day excluded): 98.9/100 - 1 = -1.1%
    assert {s.session for s in sig} == {date(2018, 2, 19)}
    assert len(sig) == len(g.KR_BASKET)
    for s in sig:
        assert s.known_at < g.kr_session(s.session).opens
        assert s.known_at.date() < s.session


def test_kr_same_calendar_us_day_change_is_ignored():
    us, kr_days, bars = kr_fixture()
    us2 = [(d, (1.0 if d == date(2018, 2, 19) else v)) for d, v in us]
    cut = date(2018, 2, 19)
    a = [x for x in g.kr_signals(us, kr_days, bars, mode="fade", k=0.01)[0] if x.session <= cut]
    b = [x for x in g.kr_signals(us2, kr_days, bars, mode="fade", k=0.01)[0] if x.session <= cut]
    assert a == b and a


def test_cell_costs_and_slot_curve_sum():
    us, kr_days, bars = kr_fixture()
    bars[date(2018, 2, 19)] = {s: Bar(10.0, 10.2) for s in g.KR_BASKET}
    sig, _ = g.kr_signals(us, kr_days, bars, mode="fade", k=0.01)
    sess = [g.kr_session(d) for d in kr_days]
    for exit_at in g.EXITS:
        cell = g.evaluate_cell(sess, bars, kr_days, sig, exit_at=exit_at,
                               buy=g.KR_BUY, sell=g.KR_SELL, slot=1 / len(g.KR_BASKET))
        assert cell["completed_trades"] == len(g.KR_BASKET)
        assert cell["signal_days"] == 1
    cell = g.evaluate_cell(sess, bars, kr_days, sig, exit_at="same_close",
                           buy=g.KR_BUY, sell=g.KR_SELL, slot=1 / len(g.KR_BASKET))
    net = 0.02 - g.KR_BUY - 1.02 * g.KR_SELL
    assert cell["expectancy_bps"] == pytest.approx(net * 10_000)
    assert cell["net_cumulative"] == pytest.approx(net)
