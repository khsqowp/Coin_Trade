from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pyarrow as pa
import pyarrow.dataset as ds
import pytest

import etf_train_evaluation as etf


DAYS = (date(2017, 12, 29), date(2018, 1, 2), date(2018, 7, 2), date(2018, 7, 3))


@pytest.mark.parametrize(("market", "cost"), [("US", .002), ("KR", .0031)])
def test_costs_drawdowns_and_threshold_spells(market, cost):
    result = etf.evaluate(DAYS, [.10, -.04, -.03, .02],
                          [.10, -.10, -.15, .30], [1, 0, 0, 0], market=market)
    net = (1.10 - cost) * .96 * .97 * 1.02 - 1
    benchmark = 1.10 * .90 * .85 * 1.30 - 1
    assert result["strategy"] == pytest.approx(net)
    assert result["excess"] == pytest.approx(net - benchmark)
    assert result["max_drawdown"]["strategy"] == pytest.approx(.96 * .97 - 1)
    assert result["max_drawdown"]["benchmark"] == pytest.approx(.90 * .85 - 1)
    mild, deep = (result["benchmark_declines"][t][0] for t in (-.10, -.20))
    assert (mild["start"], mild["end"]) == (DAYS[1], DAYS[2])
    assert (deep["start"], deep["end"]) == (DAYS[2], DAYS[2])
    assert mild["strategy"] == pytest.approx(.96 * .97 - 1)
    assert deep["benchmark"] == pytest.approx(-.15)


def test_year_half_year_and_profit_concentration():
    result = etf.evaluate(DAYS, [.20, -.10, .05, 0], [0] * 4, [0] * 4, market="US")
    assert result["annual"][2018]["excess"] == pytest.approx(.90 * 1.05 - 1)
    assert result["half_year"][(2018, 2)]["strategy"] == pytest.approx(.05)
    assert result["profit_concentration"]["largest_year_share"] == pytest.approx(.20 / .134)
    loss = etf.evaluate(DAYS, [-.01] * 4, [0] * 4, [0] * 4, market="KR")
    assert loss["profit_concentration"]["largest_year_share"] is None


def test_future_closes_and_returns_do_not_change_signal_or_past_evaluation():
    original = [100, 95, 105, 110]
    changed = [100, 95, 999, 1]

    def signal_and_score(closes):
        observed = etf.signal_history(DAYS, closes, signal_day=DAYS[1])
        signal = observed[-1] < observed[0]
        score = etf.evaluate(DAYS[:2], [0, observed[1] / observed[0] - 1],
                             [0, -.07], [0, 0], market="US")
        return signal, score

    assert signal_and_score(original) == signal_and_score(changed)
    assert signal_and_score(original)[0] is True


@pytest.mark.parametrize("date_type", [pa.date32(), pa.timestamp("ms", tz="UTC")])
def test_train_filter_is_applied_at_arrow_scan(date_type):
    root = Path("/home/noroot/CODE/Coin_Trade/trading_data")
    path = root / "synthetic-panel.parquet"
    days = [date(2018, 10, 25), etf.TRAIN_END, date(2018, 10, 27)]
    values = ([datetime(d.year, d.month, d.day, tzinfo=timezone.utc) for d in days]
              if pa.types.is_timestamp(date_type) else days)
    dataset = ds.dataset(pa.table({"date": pa.array(values, type=date_type), "close": [1, 2, 3]}))
    with patch.object(etf, "require_trading_data_dir", return_value=root) as guard, \
         patch.object(etf, "require_within_trading_data", return_value=path) as containment, \
         patch.object(Path, "is_file", return_value=True), \
         patch.object(ds, "dataset", return_value=dataset):
        result = etf.load_train_panel(path, end_ms=etf.TRAIN_END_MS)
    guard.assert_called_once()
    containment.assert_called_once_with(path)
    assert result["close"].to_pylist() == [1, 2]


def test_late_or_missing_cutoff_and_wrong_environment_reject_before_scan(monkeypatch):
    path = Path("/unopened.parquet")
    monkeypatch.delenv("TRADING_DATA_DIR", raising=False)
    with patch.object(ds, "dataset") as scan:
        with pytest.raises(TypeError):
            etf.load_train_panel(path)
        with pytest.raises(ValueError, match="TRAIN cutoff"):
            etf.load_train_panel(path, end_ms=etf.TRAIN_END_MS + 1)
        with pytest.raises(RuntimeError, match="TRADING_DATA_DIR"):
            etf.load_train_panel(path, end_ms=etf.TRAIN_END_MS)
    scan.assert_not_called()


def test_wrong_dates_and_return_inputs_rejected():
    with pytest.raises(ValueError, match="strictly increasing"):
        etf.signal_history([DAYS[1], DAYS[1]], [1, 2], signal_day=DAYS[1])
    with pytest.raises(ValueError, match="turnover"):
        etf.evaluate(DAYS[:1], [0], [0], [-1], market="US")
    with pytest.raises(ValueError, match="greater than"):
        etf.evaluate(DAYS[:1], [-1], [0], [0], market="US")
