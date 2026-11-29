from datetime import date
from dataclasses import replace
from pathlib import Path

import pyarrow as pa
import pytest

import kr_slot_train as kr


DAYS = tuple(date.fromisoformat(day) for day in
             ("2018-01-26", "2018-01-29", "2018-01-31", "2018-02-01",
              "2018-02-02", "2018-02-05", "2018-02-06"))
END = kr.TRAIN_END_MS
RULES = kr.Rules(2, "weekly", "retry", "scale", ("B", "A", "C"), True)


def panel():
    return {day: {"A": kr.Bar(100, 100), "B": kr.Bar(100, 100),
                  "C": kr.Bar(100, 100)} for day in DAYS}


def run(bars, signal, *, rules=RULES, cash=1000):
    return kr.simulate_kr_train(DAYS, bars, signal, end_ms=END, rules=rules, initial_cash=cash)


def test_weekly_tie_order_next_open_and_round_trip_cash_cost():
    result = run(panel(), lambda history: {"A": 1, "B": 1} if len(history) == 1 else {})
    buys = result.fills[:2]
    assert [(f.symbol, f.signal_day, f.day, f.shares) for f in buys] == [
        ("B", DAYS[0], DAYS[1], 4), ("A", DAYS[0], DAYS[1], 4)]
    assert result.closed_trades == 2
    assert all(f.net_return == pytest.approx(-.0031) for f in result.fills[2:])
    assert result.cash == pytest.approx(1000 - 800 * .0031)


def test_monthly_uses_last_session_of_month_and_exact_following_open():
    bars = panel()
    bars[DAYS[3]]["A"] = kr.Bar(25, 100)
    result = run(bars, lambda _: {"A": 1}, rules=replace(RULES, frequency="monthly"))
    fill, = result.fills
    assert (fill.signal_day, fill.day, fill.price) == (DAYS[2], DAYS[3], 25)
    assert result.closed_trades == 0
    assert result.pending == ()


@pytest.mark.parametrize(("policy", "expected"), [("retry", 2), ("drop", 0)])
def test_missing_open_delays_or_drops_fill_and_never_uses_close(policy, expected):
    bars = panel()
    bars[DAYS[1]]["A"] = kr.Bar(None, 10)
    result = run(bars, lambda _: {"A": 1}, rules=replace(RULES, failure=policy))
    assert result.failures[0].reason == "open"
    if expected:
        assert result.fills[0].day == DAYS[expected]
    else:
        assert all(fill.signal_day != DAYS[0] for fill in result.fills)


def test_sells_precede_buys_and_failed_sell_cannot_replace_slot():
    bars = panel()
    bars[DAYS[5]]["B"] = kr.Bar(None, 100)
    result = run(bars, lambda history: {"A": 1, "B": 1} if len(history) == 1 else {"C": 1, "A": 1})
    switch = result.fills[2:]
    assert [(f.side, f.symbol, f.day) for f in switch] == [
        ("sell", "B", DAYS[6]), ("buy", "C", DAYS[6])]
    assert result.cash >= 0
    assert result.holdings == ("C", "A")


@pytest.mark.parametrize(("policy", "replacement"), [("scale", True), ("skip", False)])
def test_cash_policy_handles_open_loss_without_borrowing(policy, replacement):
    bars = panel()
    bars[DAYS[5]]["B"] = kr.Bar(10, 10)
    bars[DAYS[5]]["C"] = kr.Bar(50, 50)
    result = run(bars, lambda h: {"A": 1, "B": 1} if len(h) == 1 else {"A": 1, "C": 1},
                 rules=replace(RULES, cash=policy, failure="drop"))
    assert result.cash >= 0
    assert ("C" in result.holdings) == replacement
    if not replacement:
        assert result.failures[-1].reason == "cash"


def test_future_closes_do_not_change_past_signal_or_same_open_fill():
    first = panel()
    second = panel()
    second[DAYS[1]]["A"] = kr.Bar(100, None)
    second[DAYS[5]]["A"] = kr.Bar(44, 10000)
    histories = []

    def signal(history):
        histories.append(history)
        assert all(len(pair) == 2 for pair in history)
        return {symbol: close for symbol, close in history[0][1].items() if symbol != "C"}

    baseline = run(first, signal)
    mutated = run(second, signal)
    assert baseline.fills[:2] == mutated.fills[:2]
    assert histories[0] == histories[2] == ((DAYS[0], {"A": 100, "B": 100, "C": 100}),)


def test_loader_requires_guard_and_passes_end_ms_to_fixed_derived_source(monkeypatch):
    root = Path("/synthetic")
    seen = []
    monkeypatch.setattr(kr, "require_trading_data_dir", lambda value: seen.append("env") or root)
    monkeypatch.setattr(kr, "require_within_trading_data", lambda path: seen.append(path) or path)

    def load(path, *, end_ms):
        assert end_ms == END
        assert path == root / kr.KR_PANEL
        seen.append("read")
        return pa.table({"date": [DAYS[0], DAYS[0]], "code": ["A", "B"],
                         "open": [100, 110], "close": [105, 111]})

    monkeypatch.setattr(kr, "load_train_panel", load)
    with pytest.raises(TypeError):
        kr.load_kr_train(approved_symbols=frozenset({"A"}))
    with pytest.raises(ValueError, match="TRAIN"):
        kr.load_kr_train(end_ms=END + 1, approved_symbols=frozenset({"A"}))
    assert not seen
    assert kr.load_kr_train(end_ms=END, approved_symbols=frozenset({"A"})) == {
        DAYS[0]: {"A": kr.Bar(100, 105)}}
    assert seen == ["env", root / kr.KR_PANEL, "read"]


def test_simulator_rejects_post_train_session_before_signal():
    later = date(2018, 10, 29)
    with pytest.raises(ValueError, match="TRAIN"):
        kr.simulate_kr_train([later], {}, lambda _: pytest.fail("signal called"),
                             end_ms=END, rules=RULES, initial_cash=1000)


def test_open_gap_uses_previous_close_and_accepts_exact_limit():
    bars = panel()
    bars[DAYS[1]]["A"] = kr.Bar(131, 131)
    bars[DAYS[1]]["B"] = kr.Bar(130, None)
    result = run(bars, lambda _: {"A": 1, "B": 1},
                 rules=replace(RULES, max_open_gap=.30, failure="drop"), cash=2000)
    assert result.failures[0].symbol == "A"
    assert result.failures[0].reason == "gap"
    assert (result.fills[0].symbol, result.fills[0].price, result.fills[0].day) == ("B", 130, DAYS[1])


def test_retry_without_supersession_keeps_original_signal_date():
    bars = panel()
    for day in DAYS[1:5]:
        bars[day]["A"] = kr.Bar(None, 100)
    signal = lambda history: {"A": 1} if len(history) == 1 else {"B": 1}
    retained = run(bars, signal, rules=replace(RULES, supersede_pending=False))
    replaced = run(bars, signal)
    assert (retained.fills[0].symbol, retained.fills[0].signal_day) == ("A", DAYS[0])
    assert (replaced.fills[0].symbol, replaced.fills[0].signal_day) == ("B", DAYS[4])
