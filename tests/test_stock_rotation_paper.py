from copy import deepcopy
import importlib
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from app import stock_rotation_state, toss_price


@pytest.fixture(params=[("KR", "005930", "000660"), ("US", "AAPL", "MSFT")])
def rotation(request, monkeypatch):
    market, first, second = request.param
    monkeypatch.setenv("ROTATION_MARKET", market)
    monkeypatch.setenv("ROTATION_BUDGET", "1000")
    from app import stock_rotation_loop

    return importlib.reload(stock_rotation_loop), first, second


def test_only_toss_quote_and_candle_requests_make_local_fills(rotation, monkeypatch):
    bot, first, second = rotation
    get = Mock()
    post = Mock(side_effect=AssertionError("unexpected POST"))
    monkeypatch.setattr(toss_price.requests, "get", get)
    monkeypatch.setattr(toss_price.requests, "post", post)
    monkeypatch.setattr(toss_price, "issue_token", lambda: "synthetic")
    saved = []
    monkeypatch.setattr(bot, "save_state", lambda state: saved.append(deepcopy(state)))

    response = Mock(status_code=200)
    response.json.return_value = {"result": [{"symbol": first, "lastPrice": "100"}]}
    get.return_value = response
    state = {"realized_pnl": 0, "entry_cost": {}, "pending_sells": [], "pending_buys": []}
    bot._initialize_paper_ledger(state)
    state.update(pending_buys=[first], target_basket=[first])
    bot.consume_queue(state)
    assert saved[-1]["paper_positions"] == {first: 10}
    assert saved[-1]["paper_cash"] == 0

    response.json.return_value = {"result": [{"symbol": first, "lastPrice": "120"},
                                              {"symbol": second, "lastPrice": "500"}]}
    state.update(pending_sells=[first], pending_buys=[second], target_basket=[second])
    bot.consume_queue(state)
    assert saved[-1]["paper_positions"] == {second: 2}
    assert saved[-1]["paper_cash"] == 200
    assert saved[-1]["realized_pnl"] == 200
    assert saved[-1]["equity"] == 1200
    assert all(call.args[0].endswith("/api/v1/prices") for call in get.call_args_list)
    assert get.call_args_list[0].kwargs["params"]["symbols"] == first

    response.json.return_value = {"result": {"candles": [
        {"timestamp": "2026-11-26T00:00:00Z", "closePrice": "100"}
    ]}}
    assert bot.get_daily_closes(first, "2026-11-25", max_pages=1) == {"2026-11-26": 100}
    assert get.call_args.args[0].endswith("/api/v1/candles")
    assert get.call_args.kwargs["params"]["symbol"] == first
    post.assert_not_called()


def test_missing_quote_does_not_consume_queue_or_mutate_ledger(rotation, monkeypatch):
    bot, first, second = rotation
    state = {"paper_positions": {first: 1}, "paper_cash": 100, "entry_cost": {first: 50},
             "pending_sells": [first], "pending_buys": [second]}
    original = deepcopy(state)
    monkeypatch.setattr(bot, "get_prices", lambda symbols: {first: 100})
    save = Mock()
    monkeypatch.setattr(bot, "save_state", save)
    with pytest.raises(ValueError, match="PRICE_INCOMPLETE"):
        bot.consume_queue(state)
    assert state == original
    save.assert_not_called()


def test_flat_legacy_state_keeps_history_and_does_not_reinitialize(rotation, monkeypatch, tmp_path):
    bot, first, _ = rotation
    filename = tmp_path / "rotation.json"
    monkeypatch.setattr(stock_rotation_state, "STATE_PATH", filename)
    original = {"held_symbols": [], "realized_pnl": -50, "equity_history": [{"ts": "old"}],
                "trade_log": [{"message": "previous"}], "legacy_key": "preserved"}
    filename.write_text(json.dumps(original))
    before = filename.read_bytes()
    state = stock_rotation_state.load_state()
    bot._initialize_paper_ledger(state)
    assert filename.read_bytes() == before
    assert state["paper_cash"] == 950
    assert all(state[key] == value for key, value in original.items())
    state["paper_positions"][first] = 1
    stock_rotation_state.save_state(state)
    reloaded = stock_rotation_state.load_state()
    bot._initialize_paper_ledger(reloaded)
    assert reloaded == state
    original["held_symbols"] = [first]
    with pytest.raises(ValueError, match="LEGACY_STATE_NOT_FLAT"):
        bot._initialize_paper_ledger(original)


def test_backoff_is_capped_and_success_resets_delay(rotation, monkeypatch):
    bot, _, _ = rotation
    monkeypatch.setattr(bot, "LOOP_SLEEP_SECONDS", 3)
    assert [bot._cycle_delay(n) for n in range(1, 9)] == [15, 30, 60, 120, 240, 300, 300, 300]
    assert bot._cycle_delay(0) == 3


def test_paper_entrypoint_has_no_broker_side_effect_imports():
    import ast

    tree = ast.parse(Path("app/stock_rotation_loop.py").read_text())
    imports = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert {module for module in imports if module and module.startswith("app.")} == {
        "app.toss_price", "app.stock_rotation_universe", "app.stock_rotation_state",
        "app.trading_control",
    }


def test_history_skips_unknown_symbol_but_propagates_rate_limits(rotation, monkeypatch):
    bot, first, second = rotation
    monkeypatch.setattr(bot, "_NAMES", {first: first, second: second})
    monkeypatch.setattr(bot.time, "sleep", lambda seconds: None)
    request = Mock(side_effect=[bot.CandleLookupError(404), {"2018-01-01": 1.0}])
    monkeypatch.setattr(bot, "get_daily_closes", request)
    # An unknown constituent counts against the full-universe coverage threshold.
    assert bot._load_closes().empty
    request.side_effect = bot.CandleLookupError(429)
    with pytest.raises(bot.CandleLookupError, match="429"):
        bot._load_closes()
