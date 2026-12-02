from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app import em10_loop as loop, em10_signal as signal, em10_state as store, toss_price


def session(day, *, close_hour=16):
    return signal.Session(day, datetime(day.year, day.month, day.day, 9, 30, tzinfo=signal.ET),
                          datetime(day.year, day.month, day.day, close_hour, tzinfo=signal.ET))


MONTH_END = session(date(2026, 11, 30), close_hour=13)
NEXT = session(date(2026, 12, 1))
AFTER = session(date(2026, 12, 2))


def histories(day):
    days = [day - timedelta(days=offset) for offset in range(400, -1, -1)
            if (day - timedelta(days=offset)).weekday() < 5]
    prices = {ticker: dict.fromkeys(days, 100.0) for ticker in signal.ASSETS}
    for ticker, price in zip(signal.SECTORS, (110, 100, 96, 95, 90, 97)):
        prices[ticker][day] = price
    return prices


def test_252_common_sessions_stable_ranking_and_cash_sleeve():
    prices = histories(MONTH_END.day)
    for series in prices.values():
        days = sorted(series)
        series[days[-254]] = 9.0
    sessions = tuple(sorted(prices['XLE'])[-253:])
    momentum, selected, weights = signal.monthly_signal(MONTH_END.day, prices, sessions)
    assert momentum["XLE"] == pytest.approx(.10)
    assert selected == ["XLE", "XLF"]
    assert weights["XLE"] == weights["SHY"] == .5
    prices["XLE"][MONTH_END.day] = 100
    _, selected, weights = signal.monthly_signal(MONTH_END.day, prices, sessions)
    assert selected == ["XLE", "XLF"]
    assert weights["SHY"] == 1
    prices["XLF"].pop(MONTH_END.day)
    with pytest.raises(ValueError, match="INSUFFICIENT"):
        signal.monthly_signal(MONTH_END.day, prices, sessions)


def test_month_end_waits_for_close_and_restart_executes_once(monkeypatch, tmp_path):
    path = tmp_path / "em10.json"
    monkeypatch.setattr(store, "STATE_PATH", path)
    state = store.load_state()
    prices = histories(MONTH_END.day)
    monkeypatch.setattr(loop, "daily_closes", lambda symbol, *_args, **_kwargs: prices[symbol])
    monkeypatch.setattr(loop, "required_sessions", lambda day: tuple(sorted(prices["XLE"])[-253:]))
    opening = Mock(return_value=100.0)
    monkeypatch.setattr(loop, "opening_price", opening)

    assert not loop.cycle(state, MONTH_END.closes, MONTH_END, NEXT)
    assert loop.cycle(state, MONTH_END.closes + loop.CLOSE_DELAY, MONTH_END, NEXT)
    assert state["pending_target_state"]["execution_date"] == str(NEXT.day)
    opening.assert_not_called()
    store.save_state(state)
    state = store.load_state()
    for key, value in store.LABELS.items():
        assert state[key] == value
    assert not loop.cycle(state, NEXT.opens, NEXT, AFTER)
    assert loop.cycle(state, NEXT.opens + timedelta(minutes=1), NEXT, AFTER)
    store.save_state(state)
    state = store.load_state()
    assert not loop.cycle(state, NEXT.opens + timedelta(minutes=2), NEXT, AFTER)
    assert state["last_rebalance_date"] == str(NEXT.day)
    assert state["pending_target_state"] is None
    assert opening.call_count == 3
    net = 100_000 / (1 + loop.FEE)
    assert state["nav_usd"] == pytest.approx(net)
    assert state["spy_nav"] == pytest.approx(net)
    assert state["cash_usd"] == 0
    assert state["holdings"]["XLE"] * 100 == pytest.approx(net / 2)
    assert sum(row["cost_usd"] for row in state["trade_log"]) == pytest.approx(100_000 - net)


def test_missing_open_preserves_ledger_and_expires_without_late_fill(monkeypatch):
    state = store.new_state()
    state["pending_target_state"] = {
        "signal_date": str(MONTH_END.day), "execution_date": str(NEXT.day),
        "weights": {s: float(s == "SHY") for s in signal.ASSETS},
    }
    before = deepcopy(state)
    opening = Mock(side_effect=RuntimeError("REGULAR_OPEN_UNAVAILABLE"))
    monkeypatch.setattr(loop, "opening_price", opening)
    with pytest.raises(RuntimeError, match="REGULAR_OPEN_UNAVAILABLE"):
        loop.cycle(state, NEXT.opens + timedelta(minutes=1), NEXT, AFTER)
    assert state == before
    assert loop.cycle(state, NEXT.opens + loop.OPEN_WINDOW, NEXT, AFTER)
    assert state["pending_target_state"] is None
    assert state["trade_log"][-1]["code"] == "MISSED_OPEN"
    assert state["cash_usd"] == 100_000
    assert opening.call_count == 1
    assert [loop._delay(n) for n in range(6)] == [30, 60, 120, 240, 300, 300]


def test_only_toss_token_and_market_data_endpoints_and_first_minute(monkeypatch):
    monkeypatch.setattr(toss_price, "_token", None)
    monkeypatch.setattr(toss_price, "_credentials", lambda: ("fake", "fake"))
    token = Mock(status_code=200)
    token.json.return_value = {"access_token": "placeholder", "expires_in": 86400}
    post = Mock(return_value=token)
    monkeypatch.setattr(toss_price.requests, "post", post)
    response = Mock(status_code=200)
    get = Mock(return_value=response)
    monkeypatch.setattr(signal.requests, "get", get)
    response.json.return_value = {"result": {"candles": [
        {"timestamp": NEXT.opens.astimezone(timezone.utc).isoformat(),
         "openPrice": "99", "closePrice": "110", "currency": "USD"},
    ]}}
    assert signal.opening_price("SHY", NEXT) == 99
    assert get.call_args.kwargs["params"]["interval"] == "1m"
    assert get.call_args.kwargs["allow_redirects"] is False
    response.json.return_value = {"result": {"candles": [
        {"timestamp": (NEXT.opens - timedelta(minutes=1)).isoformat(),
         "openPrice": "55", "currency": "USD"},
    ]}}
    with pytest.raises(RuntimeError, match="REGULAR_OPEN_UNAVAILABLE"):
        signal.opening_price("SHY", NEXT)
    assert post.call_count == 1
    assert post.call_args.args[0] == signal.BASE_URL + "/oauth2/token"
    assert all(c.args[0] == signal.BASE_URL + "/api/v1/candles" for c in get.call_args_list)


def test_calendar_uses_next_trading_session_and_accepts_holiday(monkeypatch):
    def row(value):
        return {"date": str(value.day), "regularMarket": {
            "startTime": value.opens.isoformat(), "endTime": value.closes.isoformat()}}
    get = Mock(return_value={"today": row(MONTH_END), "nextBusinessDay": row(NEXT)})
    monkeypatch.setattr(signal, "_get", get)
    assert signal.market_sessions(MONTH_END.day) == (MONTH_END, NEXT)
    get.assert_called_once_with("/api/v1/market-calendar/US", {"date": str(MONTH_END.day)})
    holiday = date(2026, 11, 29)
    get.return_value = {"today": {"date": str(holiday), "regularMarket": None},
                        "nextBusinessDay": row(MONTH_END)}
    assert signal.market_sessions(holiday) == (None, MONTH_END)


def test_toss_adjusted_daily_bootstrap_paginates_and_filters_later_rows(monkeypatch):
    source = histories(MONTH_END.day)["XLE"]
    sorted_days = sorted(source, reverse=True)
    frames = [sorted_days[:200], sorted_days[199:]]
    get = Mock(side_effect=[{
        "candles": [{"timestamp": f"{day}T00:00:00-05:00", "closePrice": source[day],
                     "currency": "USD"} for day in page],
        "nextBefore": "cursor" if i == 0 else None,
    } for i, page in enumerate(frames)])
    monkeypatch.setattr(signal, "_get", get)
    assert signal.daily_closes("XLE", MONTH_END, history=True) == source
    assert get.call_count == 2
    first, second = get.call_args_list
    assert first.args[1]["adjusted"] == "true"
    assert second.args[1]["before"] == "cursor"


def test_switch_cost_is_per_traded_dollar_and_spy_marks_buy_and_hold(monkeypatch):
    state = store.new_state()
    state.update(cash_usd=0.0, spy_shares=1000.0)
    state["holdings"]["XLE"] = 1000.0
    state["pending_target_state"] = {
        "execution_date": str(NEXT.day),
        "weights": {s: float(s == "SHY") for s in signal.ASSETS},
    }
    monkeypatch.setattr(loop, "opening_price", lambda symbol, _: 100.0)
    assert loop.cycle(state, NEXT.opens + timedelta(minutes=1), NEXT, AFTER)
    nav = 100_000 * (1 - loop.FEE) / (1 + loop.FEE)
    assert state["nav_usd"] == pytest.approx(nav)
    assert [row["side"] for row in state["trade_log"]] == ["sell", "buy"]
    assert sum(row["cost_usd"] for row in state["trade_log"]) == pytest.approx(100_000 - nav)
    monkeypatch.setattr(loop, "daily_closes", lambda symbol, *_args, **_kwargs: {
        NEXT.day: 120 if symbol == "SPY" else 101,
    })
    assert loop.cycle(state, NEXT.closes + loop.CLOSE_DELAY, NEXT, AFTER)
    assert state["last_signal_date"] is None
    point, = state["equity_history"]
    assert point["nav"] == pytest.approx(nav * 1.01)
    assert point["spy_nav"] == 120_000


def test_missing_interior_session_for_all_assets_does_not_extend_lookback():
    prices = histories(MONTH_END.day)
    expected = tuple(sorted(prices["XLE"])[-253:])
    for series in prices.values():
        del series[expected[101]]
    assert len(set.intersection(*(set(series) for series in prices.values()))) >= 253
    with pytest.raises(ValueError, match="INSUFFICIENT_COMMON_CLOSES"):
        signal.monthly_signal(MONTH_END.day, prices, expected)


def test_required_calendar_follows_official_previous_sessions_and_caches(monkeypatch):
    days = tuple(sorted(histories(MONTH_END.day)["XLE"])[-253:])
    previous = dict(zip(days[1:], days))

    def row(day):
        value = session(day)
        return {"date": str(day), "regularMarket": {
            "startTime": value.opens.isoformat(), "endTime": value.closes.isoformat()}}

    def lookup(path, params):
        assert path == "/api/v1/market-calendar/US"
        day = date.fromisoformat(params["date"])
        return {"today": row(day), "previousBusinessDay": row(previous[day])}

    monkeypatch.setattr(signal.time, "sleep", lambda _: None)
    get = Mock(side_effect=lookup)
    monkeypatch.setattr(signal, "_get", get)
    signal._previous_session.cache_clear()
    try:
        assert signal.required_sessions(MONTH_END.day) == days
        assert signal.required_sessions(MONTH_END.day) == days
        assert get.call_count == 252
    finally:
        signal._previous_session.cache_clear()
