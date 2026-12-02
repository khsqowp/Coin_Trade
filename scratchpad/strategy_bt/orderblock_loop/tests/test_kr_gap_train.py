from datetime import date, datetime, time, timedelta
import json
from zoneinfo import ZoneInfo

import pytest

from kr_gap_train import Bar, EntrySignal, Session, run_kr_gap_train
from kr_slot_train import TRAIN_END_MS


def session(day):
    zone = ZoneInfo("Asia/Seoul")
    return Session(day, datetime.combine(day, time(9), zone),
                   datetime.combine(day, time(15, 30), zone))


DAYS = [date(2018, 10, day) for day in (19, 22, 23, 26)]
SESSIONS = [session(day) for day in DAYS]


def entry(index, symbol="A"):
    day = SESSIONS[index]
    return EntrySignal(symbol, day.day, day.opens - timedelta(minutes=1))


def run(panel, entries, exit_at="same_close", **kwargs):
    return run_kr_gap_train(SESSIONS, panel, entries, end_ms=TRAIN_END_MS,
                            exit_at=exit_at, **kwargs)


def test_same_close_net_pf_expectancy_and_strict_json_ledger():
    result = run({DAYS[0]: {"A": Bar(100, 110)}, DAYS[1]: {"A": Bar(100, 92)}},
                 [entry(1), entry(0)])
    win = .10 - .00065 - 1.10 * .00245
    loss = -.08 - .00065 - .92 * .00245
    assert result.trade_count == 2
    assert result.profit_factor == pytest.approx(win / -loss)
    assert result.expectancy_bps == pytest.approx((win + loss) * 5000)
    rows = json.loads(json.dumps(result.ledger_rows(), allow_nan=False))
    assert rows[0]["entry_session"] == rows[0]["exit_session"] == "2018-10-19"
    assert rows[0]["signal_known_at"].endswith("+09:00")
    assert rows[0]["exit_cost"] == pytest.approx(1.10 * .00245)


def test_next_open_skips_weekend_and_does_not_use_either_close():
    first = {DAYS[0]: {"A": Bar(100, 999)}, DAYS[1]: {"A": Bar(110, 1)}}
    second = {DAYS[0]: {"A": Bar(100, None)}, DAYS[1]: {"A": Bar(110, 1000)}}
    options = {"buy_rate": 0.0, "sell_rate": 0.0}
    result = run(first, [entry(0)], "next_open", **options)
    assert result == run(second, [entry(0)], "next_open", **options)
    row, = result.outcomes
    assert (row.exit_session, row.exit_price) == (DAYS[1], 110)
    assert row.net_return == pytest.approx(.10)
    assert result.profit_factor is None and result.profit_factor_status == "no_losses"


def test_missing_exit_blocks_overlapping_reentry_and_is_reported():
    panel = {DAYS[0]: {"A": Bar(100, 101)}, DAYS[1]: {"B": Bar(None, 100)},
             DAYS[2]: {"A": Bar(101, 102)}}
    result = run(panel, [entry(0), entry(1, "B"), entry(2)], "next_open")
    assert [row.status for row in result.outcomes] == [
        "missing_exit", "missing_entry", "overlapping_position"]
    assert result.trade_count == 0
    assert result.expectancy_bps is None
    assert result.profit_factor_status == "undefined"


def test_last_train_entry_is_censored_without_accessing_later_marks():
    result = run({DAYS[-1]: {"A": Bar(100, 110)}}, [entry(3)], "next_open")
    assert result.outcomes[0].status == "end_censored"
    assert result.trade_count == 0


@pytest.mark.parametrize("offset", [timedelta(0), timedelta(minutes=1)])
def test_signal_known_at_or_after_open_is_rejected(offset):
    day = SESSIONS[0]
    with pytest.raises(ValueError, match="strictly before"):
        run({}, [EntrySignal("A", day.day, day.opens + offset)])


def test_post_train_calendar_and_panel_are_rejected_before_execution(monkeypatch):
    import kr_gap_train

    monkeypatch.setattr(kr_gap_train, "_execute", lambda *_: pytest.fail("value execution invoked"))
    after = date(2018, 10, 29)
    with pytest.raises(ValueError, match="within TRAIN"):
        run_kr_gap_train([session(after)], {}, [], end_ms=TRAIN_END_MS, exit_at="same_close")
    with pytest.raises(ValueError, match="TRAIN calendar"):
        run({after: {"A": Bar(1, 2)}}, [entry(0)])
    with pytest.raises(ValueError, match="end_ms"):
        run_kr_gap_train(SESSIONS, {}, [], end_ms=TRAIN_END_MS + 1, exit_at="next_open")


def test_no_price_io_is_needed_for_empty_batch_and_duplicate_is_rejected():
    assert run({}, []).ledger_rows() == []
    with pytest.raises(ValueError, match="duplicate"):
        run({}, [entry(0), entry(0)])
