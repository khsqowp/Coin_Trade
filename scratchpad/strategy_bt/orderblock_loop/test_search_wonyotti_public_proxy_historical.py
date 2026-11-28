import os
import unittest

import pandas as pd

from search_wonyotti_public_proxy_historical import (
    END,
    START,
    STOP_PCT,
    TEST_START,
    add_indicators,
    aggregate_minutes,
    data_root,
    simulate_trades,
    trade_metrics,
    validate_funding_schedule,
    wilder_rsi,
)


def bars_for_simulation(rows):
    frame = pd.DataFrame(rows)
    for column in ("long_signal", "short_signal", "long_exit_signal", "short_exit_signal"):
        if column not in frame:
            frame[column] = False
        else:
            frame[column] = frame[column].fillna(False).astype(bool)
    return frame


class HistoricalProxyTests(unittest.TestCase):
    def test_data_root_fails_closed_on_wrong_environment(self):
        old = os.environ.get("TRADING_DATA_DIR")
        try:
            os.environ["TRADING_DATA_DIR"] = "/tmp/not-canonical"
            with self.assertRaises(RuntimeError):
                data_root()
        finally:
            if old is None:
                os.environ.pop("TRADING_DATA_DIR", None)
            else:
                os.environ["TRADING_DATA_DIR"] = old

    def test_wilder_rsi_up_only_and_down_only(self):
        up = wilder_rsi(pd.Series(range(1, 18)), period=14)
        down = wilder_rsi(pd.Series(range(18, 1, -1)), period=14)
        self.assertEqual(up.iloc[14], 100.0)
        self.assertEqual(down.iloc[14], 0.0)

    def test_wilder_rsi_flat_is_neutral_after_seed(self):
        result = wilder_rsi(pd.Series([10.0] * 18), period=14)
        self.assertEqual(result.iloc[14], 50.0)

    def test_aggregate_requires_complete_minute_interval(self):
        times = pd.date_range(START, periods=60, freq="min")
        frame = pd.DataFrame({
            "open_time": times.as_unit("ms").astype("int64"),
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.5,
        })
        self.assertEqual(len(aggregate_minutes(frame, 1)), 1)
        self.assertEqual(len(aggregate_minutes(frame.iloc[:-1], 1)), 0)

    def test_aggregate_rejects_duplicate_minute(self):
        times = pd.date_range(START, periods=60, freq="min")
        frame = pd.DataFrame({
            "open_time": times.as_unit("ms").astype("int64"),
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.5,
        })
        frame.loc[1, "open_time"] = frame.loc[0, "open_time"]
        with self.assertRaises(ValueError):
            aggregate_minutes(frame, 1)

    def test_indicator_alignment_never_uses_incomplete_future_hour(self):
        h4 = pd.DataFrame({"bar_open": pd.date_range(START, periods=24, freq="4h"),
                           "open": 100.0, "high": 101.0, "low": 99.0,
                           "close": [100.0 + i for i in range(24)]})
        h1 = pd.DataFrame({"bar_open": pd.date_range(START, periods=97, freq="1h"),
                           "open": 100.0, "high": 101.0, "low": 99.0,
                           "close": [100.0 + i for i in range(97)]})
        base = add_indicators(h4, h1)
        changed = h1.copy()
        changed.loc[changed["bar_open"] >= START + pd.Timedelta(hours=40), "close"] = 1_000_000
        future_changed = add_indicators(h4, changed)
        mask = base["close_time"] < START + pd.Timedelta(hours=40)
        pd.testing.assert_series_equal(base.loc[mask, "h1_close"], future_changed.loc[mask, "h1_close"])
        pd.testing.assert_series_equal(base.loc[mask, "h1_ema20"], future_changed.loc[mask, "h1_ema20"])

    def test_future_price_mutation_cannot_change_past_features_or_signals(self):
        h4 = pd.DataFrame({"bar_open": pd.date_range(START, periods=40, freq="4h"),
                           "open": [100.0 + i for i in range(40)],
                           "high": [102.0 + i for i in range(40)],
                           "low": [98.0 + i for i in range(40)],
                           "close": [100.0 + i for i in range(40)]})
        h1 = pd.DataFrame({"bar_open": pd.date_range(START, periods=157, freq="1h"),
                           "open": [100.0 + i for i in range(157)],
                           "high": [102.0 + i for i in range(157)],
                           "low": [98.0 + i for i in range(157)],
                           "close": [100.0 + i for i in range(157)]})
        base = add_indicators(h4, h1)
        cutoff = START + pd.Timedelta(hours=80)
        changed_4h = h4.copy()
        changed_4h.loc[changed_4h["bar_open"] >= cutoff, ["high", "low", "close"]] *= 10
        changed_1h = h1.copy()
        changed_1h.loc[changed_1h["bar_open"] >= cutoff, "close"] *= 10
        future_mutation = add_indicators(changed_4h, changed_1h)
        mask = base["close_time"] <= cutoff
        for column in ("bb_mid", "rsi", "h1_close", "h1_ema20", "long_signal", "short_signal"):
            pd.testing.assert_series_equal(base.loc[mask, column], future_mutation.loc[mask, column])

    def test_long_entry_is_next_open_and_exit_is_next_open(self):
        bars = bars_for_simulation([
            {"bar_open": START, "open": 100, "high": 101, "low": 99, "close": 100, "long_signal": True},
            {"bar_open": START + pd.Timedelta(hours=4), "open": 102, "high": 103, "low": 101, "close": 102},
            {"bar_open": START + pd.Timedelta(hours=8), "open": 108, "high": 110, "low": 107, "close": 109, "long_exit_signal": True},
            {"bar_open": START + pd.Timedelta(hours=12), "open": 111, "high": 112, "low": 110, "close": 111},
        ])
        trades = simulate_trades(bars, [], "BTCUSDT")
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0]["entry"], 102)
        self.assertEqual(trades[0]["exit"], 111)
        self.assertAlmostEqual(trades[0]["net_return"], 111 / 102 - 1 - 0.0012)

    def test_stop_precedes_same_bar_midline_exit(self):
        bars = bars_for_simulation([
            {"bar_open": START, "open": 100, "high": 101, "low": 99, "close": 100, "long_signal": True},
            {"bar_open": START + pd.Timedelta(hours=4), "open": 100, "high": 101, "low": 95, "close": 101, "long_exit_signal": True},
            {"bar_open": START + pd.Timedelta(hours=8), "open": 100, "high": 101, "low": 99, "close": 100},
        ])
        trade = simulate_trades(bars, [], "BTCUSDT")[0]
        self.assertEqual(trade["exit_reason"], "stop")
        self.assertEqual(trade["exit"], 100 * (1 - STOP_PCT))

    def test_gap_through_stop_fills_at_worse_open(self):
        bars = bars_for_simulation([
            {"bar_open": START, "open": 100, "high": 101, "low": 99, "close": 100, "long_signal": True},
            {"bar_open": START + pd.Timedelta(hours=4), "open": 100, "high": 101, "low": 99, "close": 100},
            {"bar_open": START + pd.Timedelta(hours=8), "open": 95, "high": 96, "low": 94, "close": 95},
        ])
        trade = simulate_trades(bars, [], "BTCUSDT")[0]
        self.assertEqual(trade["exit_reason"], "stop_gap")
        self.assertEqual(trade["exit"], 95)

    def test_short_stop_is_symmetric(self):
        bars = bars_for_simulation([
            {"bar_open": START, "open": 100, "high": 101, "low": 99, "close": 100, "short_signal": True},
            {"bar_open": START + pd.Timedelta(hours=4), "open": 100, "high": 105, "low": 99, "close": 100},
        ])
        trade = simulate_trades(bars, [], "ETHUSDT")[0]
        self.assertEqual(trade["exit"], 100 * (1 + STOP_PCT))
        self.assertEqual(trade["exit_reason"], "stop")

    def test_funding_interval_excludes_entry_includes_exit(self):
        bars = bars_for_simulation([
            {"bar_open": START, "open": 100, "high": 101, "low": 99, "close": 100, "long_signal": True},
            {"bar_open": START + pd.Timedelta(hours=4), "open": 100, "high": 101, "low": 99, "close": 100},
            {"bar_open": START + pd.Timedelta(hours=8), "open": 100, "high": 101, "low": 99, "close": 100, "long_exit_signal": True},
            {"bar_open": START + pd.Timedelta(hours=12), "open": 100, "high": 101, "low": 99, "close": 100},
        ])
        entry = START + pd.Timedelta(hours=4)
        exit_time = START + pd.Timedelta(hours=12)
        funding = [(entry, 0.001), (exit_time, 0.002)]
        trade = simulate_trades(bars, funding, "BTCUSDT")[0]
        self.assertEqual(trade["funding_events"], 1)
        self.assertAlmostEqual(trade["funding_return"], -0.002)

    def test_funding_schedule_accepts_small_timestamp_serialization_jitter(self):
        expected = pd.date_range(START, periods=4, freq="8h")
        actual = expected + pd.to_timedelta([0, 2, -1, 3], unit="ms")
        self.assertTrue(validate_funding_schedule(actual, expected, tolerance_ms=10))

    def test_funding_schedule_rejects_missing_duplicate_or_large_jitter(self):
        expected = pd.date_range(START, periods=4, freq="8h")
        self.assertFalse(validate_funding_schedule(expected[:-1], expected))
        duplicate = expected.copy().to_series().reset_index(drop=True)
        duplicate.iloc[1] = duplicate.iloc[0]
        self.assertFalse(validate_funding_schedule(pd.DatetimeIndex(duplicate), expected))
        too_far = expected + pd.to_timedelta([0, 11, 0, 0], unit="ms")
        self.assertFalse(validate_funding_schedule(too_far, expected))

    def test_v2_schedule_tolerance_accepts_observed_jitter_but_not_over_100ms(self):
        expected = pd.date_range(START, periods=4, freq="8h")
        observed = expected + pd.to_timedelta([0, 47, -25, 1], unit="ms")
        over_limit = expected + pd.to_timedelta([0, 101, 0, 0], unit="ms")
        self.assertTrue(validate_funding_schedule(observed, expected, tolerance_ms=100))
        self.assertFalse(validate_funding_schedule(over_limit, expected, tolerance_ms=100))

    def test_one_bar_delay_moves_entry_one_more_bar(self):
        bars = bars_for_simulation([
            {"bar_open": START, "open": 100, "high": 101, "low": 99, "close": 100, "long_signal": True},
            {"bar_open": START + pd.Timedelta(hours=4), "open": 102, "high": 103, "low": 101, "close": 102},
            {"bar_open": START + pd.Timedelta(hours=8), "open": 105, "high": 106, "low": 104, "close": 105},
            {"bar_open": START + pd.Timedelta(hours=12), "open": 110, "high": 111, "low": 109, "close": 110, "long_exit_signal": True},
            {"bar_open": START + pd.Timedelta(hours=16), "open": 111, "high": 112, "low": 110, "close": 111},
        ])
        trade = simulate_trades(bars, [], "BTCUSDT", entry_delay_bars=1)[0]
        self.assertEqual(trade["entry_time"], (START + pd.Timedelta(hours=8)).isoformat())

    def test_test_window_excludes_pre_boundary_signal(self):
        bars = bars_for_simulation([
            {"bar_open": TEST_START - pd.Timedelta(hours=4), "open": 100, "high": 101, "low": 99, "close": 100, "long_signal": True},
            {"bar_open": TEST_START, "open": 100, "high": 101, "low": 99, "close": 100},
            {"bar_open": TEST_START + pd.Timedelta(hours=4), "open": 100, "high": 101, "low": 99, "close": 100},
        ])
        trades = simulate_trades(bars, [], "BTCUSDT", signal_start=TEST_START)
        self.assertEqual(trades, [])

    def test_sample_end_liquidates_open_position_at_last_close(self):
        bars = bars_for_simulation([
            {"bar_open": START, "open": 100, "high": 101, "low": 99, "close": 100, "long_signal": True},
            {"bar_open": START + pd.Timedelta(hours=4), "open": 100, "high": 101, "low": 99, "close": 101},
        ])
        trade = simulate_trades(bars, [], "BTCUSDT")[0]
        self.assertEqual(trade["exit_reason"], "sample_end")
        self.assertEqual(trade["exit"], 101)

    def test_trade_metrics_report_under_sample(self):
        result = trade_metrics([{"net_return": 0.01, "funding_events": 0, "exit_reason": "stop"}])
        self.assertEqual(result["trades"], 1)
        self.assertEqual(result["net_ev_bp"], 100.0)
        self.assertEqual(result["sample_end_exits"], 0)


if __name__ == "__main__":
    unittest.main()
