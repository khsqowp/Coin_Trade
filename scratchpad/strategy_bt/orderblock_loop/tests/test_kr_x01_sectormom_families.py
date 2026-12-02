from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

import equity_family_train as families
import kr_sectormom_v4_train as sector
import kr_x01_4b_train as x01
from kr_gap_train import EntrySignal, Session
from kr_slot_train import Bar, TRAIN_END_MS


def test_x01_seam_and_end_fail_are_accounted_without_false_cross_price_ratio():
    days = [date(2014, 8, 27), date(2014, 8, 28), date(2014, 8, 29), date(2014, 9, 1)]
    idx = [{"date": d, "open": 1000, "close": 1000} for d in days]
    etf = [{"date": days[1], "open": 20, "close": 20},
           {"date": days[2], "open": 20, "close": 22},
           {"date": days[3], "open": None, "close": 999}]
    spy = {date(2014, 8, 26): 100, date(2014, 8, 27): 101, date(2014, 8, 28): 102}
    result = x01.run_x01(idx, etf, spy, end_ms=TRAIN_END_MS, threshold=.01, hold=2)["strategy"]
    trade, = result["trades"]
    assert trade.status == "END_FAIL"
    assert trade.gross_return == pytest.approx(.10)
    assert trade.exit_cost == pytest.approx(.00745)
    assert sum(pnl for _, pnl in result["daily"]) == pytest.approx(trade.net_return)
    assert result["trade_metrics"].count == 1


def test_x01_latest_earlier_us_date_once_and_reshock_resets_hold():
    days = [date(2018, 1, d) for d in range(3, 10)]
    spy = {date(2018, 1, 1): 100, date(2018, 1, 2): 99, date(2018, 1, 5): 97}
    start, targets = x01.build_targets(days, spy, .01, 2)
    assert start == 0
    assert targets == [False, False, True, False, False, True, True]
    changed = dict(spy, **{})
    changed[date(2018, 1, 8)] = 10
    assert x01.build_targets(days, changed, .01, 2)[1][:6] == targets[:6]


def test_sector_invalid_bond_open_does_not_create_cash_and_reservation_is_not_invested():
    day = date(2018, 1, 2)
    s = sector.SECTORS[0]
    book = sector.Book()
    book.buy(day, sector.BOND, 100, 1)
    book.reset_targets([s], 1, 2)
    book.execute(day, {sector.BOND: None, s: 100})
    assert s not in book.positions
    book.execute(day + timedelta(days=1), {sector.BOND: 100, s: None})
    assert book.buys[s][1] == pytest.approx(.5)
    assert book.cash == pytest.approx(.5)
    book.execute(day + timedelta(days=2), {sector.BOND: 100, s: 100})
    assert s in book.positions
    assert book.cash >= 0


def test_generic_overnight_and_calendar_keep_session_boundaries():
    days = [date(2018, 10, 19), date(2018, 10, 22)]
    korea = ZoneInfo("Asia/Seoul")
    sessions = [Session(d, datetime.combine(d, time(9), korea),
                        datetime.combine(d, time(15, 30), korea)) for d in days]
    panel = {days[0]: {"A": Bar(10, 12)}, days[1]: {"A": Bar(15, 16)}}
    result = families.run_overnight_intraday(sessions, panel, "A", end_ms=TRAIN_END_MS)
    assert result["overnight"]["ledger"][0]["gross_return"] == pytest.approx(.25)
    assert result["intraday"]["ledger"][0]["gross_return"] == pytest.approx(.20)
    event = EntrySignal("A", days[0], sessions[0].opens - timedelta(minutes=1))
    assert families.run_calendar_events(sessions, panel, [event], end_ms=TRAIN_END_MS,
                                        exit_at="next_open").trade_count == 1
