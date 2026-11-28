import fcntl
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import search_crypto_r39_cross_sectional_ob_breadth as r39
import search_crypto_r14 as r14
import search_crypto as common
from crypto import Bar, Zone
from search_crypto_r39_cross_sectional_ob_breadth import (
    HOUR_MS,
    _breadth_at,
    _cluster_stats,
    _collect_r14_trades,
    _durable_append,
    _validate_result_contract,
    _wilson_interval,
)


class CrossSectionalBreadthTests(unittest.TestCase):
    def _temporary_data_dir(self):
        data_root = Path(os.environ["TRADING_DATA_DIR"]).resolve(strict=True)
        test_root = data_root / "cache/orderblock/r39_ledger_tests"
        test_root.mkdir(parents=True, exist_ok=True)
        return tempfile.TemporaryDirectory(dir=test_root)

    def test_counts_unique_peers_once_and_excludes_target(self):
        t = 20 * HOUR_MS
        window = {t - i * HOUR_MS for i in range(4)}
        closes = {"target": set(window), "p1": set(window), "p2": set(window),
                  "p3": set(window)}
        signals = {("target", t, "long"), ("p1", t, "long"),
                   ("p1", t - HOUR_MS, "long"), ("p2", t - HOUR_MS, "short")}
        got = _breadth_at("target", "long", t, closes, signals, minimum=3)
        self.assertEqual((got["eligible"], got["aligned"]), (3, 1))
        self.assertTrue(got["passed"])

    def test_exact_one_third_boundary_uses_integer_comparison(self):
        t = 100 * HOUR_MS
        window = {t - i * HOUR_MS for i in range(4)}
        closes = {f"p{i}": set(window) for i in range(21)}
        signals = {(f"p{i}", t - 2 * HOUR_MS, "short") for i in range(7)}
        got = _breadth_at("target", "short", t, closes, signals, minimum=20)
        self.assertEqual(got["eligible"], 21)
        self.assertEqual(got["aligned"], 7)
        self.assertTrue(got["passed"])

    def test_one_below_threshold_rejects(self):
        t = 101 * HOUR_MS
        window = {t - i * HOUR_MS for i in range(4)}
        closes = {f"p{i}": set(window) for i in range(21)}
        signals = {(f"p{i}", t, "long") for i in range(6)}
        self.assertFalse(_breadth_at("target", "long", t, closes, signals,
                                     minimum=20)["passed"])

    def test_nineteen_eligible_is_unscorable_not_rejected(self):
        t = 40 * HOUR_MS
        window = {t - i * HOUR_MS for i in range(4)}
        closes = {f"p{i}": set(window) for i in range(19)}
        got = _breadth_at("target", "long", t, closes, set(), minimum=20)
        self.assertEqual(got["status"], "unscorable")
        self.assertFalse(got["passed"])

    def test_missing_hour_makes_peer_ineligible(self):
        t = 41 * HOUR_MS
        window = {t - i * HOUR_MS for i in range(4)}
        closes = {f"p{i}": set(window) for i in range(20)}
        closes["p0"].remove(t - 2 * HOUR_MS)
        got = _breadth_at("target", "long", t, closes, set(), minimum=20)
        self.assertEqual(got["eligible"], 19)
        self.assertEqual(got["status"], "unscorable")

    def test_only_signals_inside_window_and_same_direction_count(self):
        t = 42 * HOUR_MS
        window = {t - i * HOUR_MS for i in range(4)}
        closes = {f"p{i}": set(window) for i in range(20)}
        signals = {(f"p{i}", t + HOUR_MS, "long") for i in range(7)}
        signals |= {(f"p{i}", t - 4 * HOUR_MS, "long") for i in range(5)}
        signals |= {(f"p{i}", t, "short") for i in range(4)}
        got = _breadth_at("target", "long", t, closes, signals, minimum=20)
        self.assertEqual(got["aligned"], 0)
        self.assertFalse(got["passed"])

    def test_future_mutation_cannot_change_breadth(self):
        t = 43 * HOUR_MS
        window = {t - i * HOUR_MS for i in range(4)}
        closes = {f"p{i}": set(window) for i in range(20)}
        before = _breadth_at("target", "short", t, closes, set(), minimum=20)
        future = {(f"p{i}", t + HOUR_MS, "short") for i in range(20)}
        after = _breadth_at("target", "short", t, closes, future, minimum=20)
        self.assertEqual(before, after)

    def test_result_contract_requires_disjoint_reconciled_groups(self):
        def summary(count, hits=0):
            return {"total_trades": count, "scoreable_trades": count,
                    "funding_unscorable_trades": 0, "m2_target_hits": hits,
                    "m2_signal_count": count}
        result = {"valid_r14_setup_signals": 3,
                  "accepted_setup_signal_count": 1,
                  "rejected_setup_signal_count": 1,
                  "peer_unscorable_setup_signal_count": 1,
                  "completed_r14_trades": 3, "accepted_trade_count": 1,
                  "rejected_trade_count": 1, "peer_unscorable_trade_count": 1,
                  "r14_confirmations": 3,
                  "baseline_r14": summary(3, 2), "breadth_accepted": summary(1, 1),
                  "breadth_rejected": summary(1, 1), "peer_unscorable": summary(1)}
        _validate_result_contract(result)
        result["rejected_setup_signal_count"] = 2
        with self.assertRaises(ValueError):
            _validate_result_contract(result)

    def test_descriptive_wilson_interval_handles_empty_and_boundary_samples(self):
        self.assertEqual(_wilson_interval(0, 0), (None, None))
        low, high = _wilson_interval(10, 10)
        self.assertLess(low, 1.0)
        self.assertLessEqual(high, 1.0)

    def test_cluster_summary_reports_simultaneous_symbol_events(self):
        t = 45 * HOUR_MS
        got = _cluster_stats({("A", t, "long"), ("B", t, "short"),
                              ("A", t + HOUR_MS, "short")})
        self.assertEqual(got["unique_utc_timestamps"], 2)
        self.assertEqual(got["max_signals_same_timestamp"], 2)
        self.assertEqual(got["unique_symbols"], 2)

    def test_r14_confirmation_is_timestamped_at_next_bar_open(self):
        bars = [SimpleNamespace(timestamp=i * HOUR_MS, complete=True,
                                open=102.0, high=104.0, low=101.0, close=103.0)
                for i in range(4)]
        bars4 = [SimpleNamespace(timestamp=i * r14.ZONE_DURATION_MS, complete=True,
                                 open=95.0, high=105.0, low=90.0, close=100.0)
                 for i in range(2)]
        zone = r14.Zone(0, 0, "long", 90.0, 100.0, 10.0)

        def fake_simulate(segment, funding, zones_by_index):
            setup, why = r14._make_setup(zone, segment[1], segment[2], 1)
            self.assertEqual(why, "setup")
            trade = SimpleNamespace(setup=setup, exit_index=2,
                                    exit_reason="target", net_return=0.01)
            return [trade], {name: 0 for name in (
                "zones", "first_touches", "midpoint_failures", "invalidated_zones",
                "expired_zones", "invalid_setups", "right_censored_setups",
                "superseding_zones_dropped", "funding_unscorable_trades")}

        with (patch.object(r14, "_segments", side_effect=lambda data, duration:
                           ([data], 0)),
              patch.object(r14, "_zones_on_confirmation_segments",
                           return_value=([{0: zone}], 0)),
              patch.object(r14, "_simulate_segment", side_effect=fake_simulate),
              patch.object(common, "_funding_by_timestamp", return_value={})):
            closes, confirmations, rows, _ = _collect_r14_trades(
                [("A", bars, {}, 0)], [("A", bars4, {}, 0)])
        self.assertIn(("A", 2 * HOUR_MS, "long"), confirmations)
        self.assertEqual(rows[0]["t"], 2 * HOUR_MS)
        self.assertIn(2 * HOUR_MS, closes["A"])

    def test_synthetic_bos_mapping_and_real_r14_simulator_emit_same_entry_time(self):
        bars = []
        for i in range(9):
            open_price, high, low, close = 102.0, 104.0, 101.0, 103.0
            if i == 5:
                low, close = 99.0, 101.0
            if i == 7:
                high = 109.0
            bars.append(Bar(i * HOUR_MS, open_price, high, low, close, 1.0))
        bars4 = [Bar(i * r14.ZONE_DURATION_MS, 95.0, 105.0, 90.0, 100.0, 1.0)
                 for i in range(3)]
        zone = Zone(0, 0, "long", 90.0, 100.0, 10.0)
        with (patch.object(r14, "r4_zones", return_value=[zone]),
              patch.object(common, "_funding_by_timestamp", return_value={})):
            close_times, confirmations, rows, audit = _collect_r14_trades(
                [("A", bars, {}, 0)], [("A", bars4, {}, 0)])
        key = ("A", 6 * HOUR_MS, "long")
        self.assertIn(key, confirmations)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["key"], key)
        self.assertEqual(rows[0]["trade"].exit_reason, "target")
        self.assertIn(key[1], close_times["A"])
        self.assertEqual(audit["first_touches"], 1)

    def test_zero_completed_trades_preserves_setup_and_censor_diagnostic(self):
        t = 8 * HOUR_MS
        window = {t - i * HOUR_MS for i in range(4)}
        symbols = ["A", *(f"P{i}" for i in range(29))]
        close_times = {symbol: set(window) for symbol in symbols}
        confirmation = ("A", t, "long")
        audit = {"right_censored_setups": 1}
        dummy = Bar(0, 100, 101, 99, 100, 1)
        with patch.object(r39, "_collect_r14_trades",
                          return_value=(close_times, {confirmation}, [], audit)):
            result = r39._trial([(symbol, [dummy], {}, 0) for symbol in symbols],
                                [(symbol, [dummy], {}, 0) for symbol in symbols])
        self.assertEqual(result["status"], "unscorable")
        self.assertEqual(result["symbols"], 30)
        self.assertEqual(result["valid_r14_setup_signals"], 1)
        self.assertEqual(result["completed_r14_trades"], 0)
        self.assertEqual(result["rejected_setup_signal_count"], 1)
        self.assertEqual(result["audit"]["right_censored_setups"], 1)

    def test_durable_append_uses_exclusive_file_lock(self):
        with self._temporary_data_dir() as directory:
            path = Path(directory) / "ledger.csv"
            path.write_bytes(b"")
            _durable_append(path, b"row\n")
            self.assertEqual(path.read_bytes(), b"row\n")
            lock_fd = os.open(path, os.O_WRONLY | os.O_APPEND)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaises(r39.AppendUncertainError):
                    _durable_append(path, b"second\n")
            finally:
                os.close(lock_fd)

    def test_short_durable_append_is_marked_uncertain(self):
        with self._temporary_data_dir() as directory:
            path = Path(directory) / "ledger.csv"
            path.write_bytes(b"")
            with patch.object(r39.os, "write", return_value=1):
                with self.assertRaises(r39.AppendUncertainError):
                    _durable_append(path, b"row\n")

    def test_durable_append_rechecks_denominator_under_lock(self):
        with self._temporary_data_dir() as directory:
            path = Path(directory) / "ledger.csv"
            path.write_text(",".join(common.FIELDS) + "\n", encoding="utf-8")
            _durable_append(path, b"row\n", expected_rows=0, expected_round="R39")
            content = path.read_text(encoding="utf-8")
            with self.assertRaises(r39.AppendUncertainError):
                _durable_append(path, b"stale\n", expected_rows=0, expected_round="R39")
            self.assertEqual(path.read_text(encoding="utf-8"), content)


if __name__ == "__main__":
    unittest.main()
