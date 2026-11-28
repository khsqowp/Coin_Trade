import unittest
from unittest.mock import patch
from pathlib import Path
import csv
import os

from crypto import Bar, Zone
from search_crypto_r41_bos_departure_distance import (
    AppendUncertainError, EXPECTED_N, ROUND, _append, _configured_data_root,
    _assert_data_paths_contained, _departure_distance, _departure_pass,
    _filter_zones, _trial_with_filter,
    _validate_result,
)
import search_crypto_r41_bos_departure_distance as r41
import search_crypto_r14 as r14
from crypto import FundingEvent


def _bar(index, *, open_=100.0, high=101.0, low=99.0, close=100.5,
         complete=True):
    return Bar(index * 14_400_000, open_, high, low, close, 10.0, complete)


class DepartureDistanceTests(unittest.TestCase):
    def test_long_threshold_is_inclusive(self):
        zone = Zone(0, 0, "long", 98.0, 99.0, 2.0)
        self.assertEqual(_departure_distance(
            zone, [_bar(0, close=102.0, high=103.0)]), 1.5)
        self.assertTrue(_departure_pass(
            zone, [_bar(0, close=102.0, high=103.0)])[0])
        self.assertFalse(_departure_pass(
            zone, [_bar(0, close=101.999, high=103.0)])[0])

    def test_short_is_directionally_symmetric(self):
        zone = Zone(0, 0, "short", 101.0, 102.0, 2.0)
        self.assertEqual(_departure_distance(zone, [
            _bar(0, open_=98.2, high=99.0, low=97.0, close=98.0)]), 1.5)
        self.assertTrue(_departure_pass(zone, [
            _bar(0, open_=98.2, high=99.0, low=97.0, close=98.0)])[0])
        self.assertFalse(_departure_pass(zone, [
            _bar(0, open_=98.2, high=99.0, low=97.0, close=98.001)])[0])

    def test_zone_edge_distance_is_not_bos_body_size(self):
        short_body_zone = Zone(0, 0, "long", 98.0, 99.0, 1.0)
        long_body_zone = Zone(0, 0, "long", 98.0, 100.8, 1.0)
        short_body = _bar(0, open_=101.8, close=101.0, high=102.0,
                          low=100.5)
        long_body = _bar(0, open_=99.0, close=101.0, high=101.2,
                         low=98.8)
        self.assertLess(abs(short_body.close - short_body.open), 1.5)
        self.assertTrue(_departure_pass(short_body_zone, [short_body])[0])
        self.assertGreaterEqual(abs(long_body.close - long_body.open), 1.5)
        self.assertFalse(_departure_pass(long_body_zone, [long_body])[0])

    def test_future_bar_mutation_cannot_change_signal_distance(self):
        zone = Zone(0, 0, "long", 98.0, 99.0, 2.0)
        bars = [_bar(0, close=102.0, high=103.0), _bar(1)]
        baseline = _departure_distance(zone, bars)
        bars[1] = _bar(1, open_=1.0, high=10_000.0, low=0.1, close=9_000.0)
        self.assertEqual(_departure_distance(zone, bars), baseline)

    def test_invalid_atr_bar_or_zone_fails_closed(self):
        bad_zone = Zone(0, 0, "long", 98.0, 99.0, 0.0)
        self.assertIsNone(_departure_distance(bad_zone, [_bar(0)]))
        incomplete = Zone(0, 0, "long", 98.0, 99.0, 1.0)
        self.assertIsNone(_departure_distance(incomplete, [_bar(0, complete=False)]))
        reversed_zone = Zone(0, 0, "long", 100.0, 99.0, 1.0)
        self.assertIsNone(_departure_distance(reversed_zone, [_bar(0)]))

    def test_filter_keeps_only_qualifying_zones_and_reconciles_counts(self):
        bars = [_bar(0, close=102.0, high=103.0), _bar(1, close=100.5)]
        zones = [Zone(0, 0, "long", 98.0, 99.0, 2.0),
                 Zone(1, 0, "long", 98.0, 99.0, 2.0)]
        audit = {}
        kept = _filter_zones(bars, zones, audit)
        self.assertEqual(kept, [zones[0]])
        self.assertEqual(audit["r41_bos_zones_seen"], 2)
        self.assertEqual(audit["r41_zones_accepted"], 1)
        self.assertEqual(audit["r41_zones_rejected"], 1)

    def test_trial_wrapper_restores_r14_global_after_exception(self):
        original = r14.r4_zones
        with patch.object(r14, "_trial", side_effect=lambda _one, _four:
                          r14.r4_zones([], "bos_origin")), \
                patch.object(r14, "r4_zones", side_effect=RuntimeError("synthetic failure")) as patched:
            with self.assertRaisesRegex(RuntimeError, "synthetic failure"):
                _trial_with_filter([], [])
            self.assertIs(r14.r4_zones, patched)
        self.assertIs(r14.r4_zones, original)

    def test_data_root_rejects_symlink_before_resolution(self):
        expected = Path("/Users/user/CODE/Coin_Trade/trading_data")
        original_is_symlink = Path.is_symlink

        def fake_is_symlink(path):
            if path == expected:
                return True
            return original_is_symlink(path)

        with patch.dict(os.environ, {"TRADING_DATA_DIR": str(expected)}), \
                patch.object(Path, "is_symlink", fake_is_symlink):
            with self.assertRaisesRegex(RuntimeError, "must not be a symlink"):
                _configured_data_root()

    def test_data_tree_rejects_symlinked_symbol_parquet(self):
        root = Path("/Users/user/CODE/Coin_Trade/trading_data")
        forbidden = root / "cache/orderblock/bars/1h/BTCUSDT.parquet"
        original_is_symlink = Path.is_symlink

        def fake_is_symlink(path):
            if path == forbidden:
                return True
            return original_is_symlink(path)

        with patch.object(r14, "_expected_symbols", return_value=frozenset({"BTCUSDT"})), \
                patch.object(Path, "is_symlink", fake_is_symlink), \
                patch.object(r41.os, "walk", return_value=iter(())):
            with self.assertRaisesRegex(RuntimeError, "contains a symlink"):
                _assert_data_paths_contained(root)

    def test_result_validator_rejects_inconsistent_m2(self):
        result = {
            "total_trades": 1, "trades": 1, "unscorable_funding_trades": 0,
            "m2_signal_count": 1, "m2_target_hits": 1,
            "r41_bos_zones_seen": 1, "r41_zones_accepted": 1,
            "r41_zones_rejected": 0, "status": "completed", "symbols": 30,
            "m2_nonoverlap_signal_count": 1, "m2_nonoverlap_target_hits": 1,
            "m2_target_first_rate": 1.0,
        }
        _validate_result(result)
        with self.assertRaisesRegex(ValueError, "M2 rate"):
            _validate_result({**result, "m2_target_first_rate": 0.5})

    def test_r14_mapper_simulator_and_costs_receive_only_accepted_zone(self):
        four_hour = [
            Bar(i * r14.ZONE_DURATION_MS, 100, 101, 99, 100.5, 1000)
            for i in range(42)
        ]
        hourly = [
            Bar(i * r14.DURATION_MS, 100, 101, 99, 100.5, 1000)
            for i in range(len(four_hour) * 4)
        ]
        hourly[117] = Bar(117 * r14.DURATION_MS, 99, 99.2, 98.2, 98.8, 1000)
        hourly[118] = Bar(118 * r14.DURATION_MS, 98.9, 99.2, 98.5, 99.0, 1000)
        hourly[119] = Bar(119 * r14.DURATION_MS, 99, 99.2, 98.5, 99.0, 1000)
        hourly[120] = Bar(120 * r14.DURATION_MS, 99, 100, 98.4, 99.8, 1000)
        accepted = Zone(28, 24, "long", 98, 99, 1)
        rejected = Zone(28, 24, "long", 98, 100.0, 2)
        funding = {hourly[119].timestamp: FundingEvent(
            hourly[119].timestamp, 0.001, hourly[119].open)}
        with patch.object(r14, "_expected_symbols", return_value=frozenset({"BTCUSDT"})), \
                patch.object(r14, "MINIMUM_SYMBOLS", 1), \
                patch.object(r14, "r4_zones", return_value=[accepted, rejected]):
            result = r41._trial_with_filter(
                [("BTCUSDT", hourly, funding, 0)],
                [("BTCUSDT", four_hour, {}, 0)],
            )
        self.assertEqual(result["r41_bos_zones_seen"], 2)
        self.assertEqual(result["r41_zones_accepted"], 1)
        self.assertEqual(result["r41_zones_rejected"], 1)
        self.assertEqual(result["zones"], 1)
        self.assertEqual(result["total_trades"], 1)
        self.assertEqual(result["m2_signal_count"], 1)
        self.assertEqual(result["m2_target_hits"], 1)
        self.assertEqual(result["trades"], 1)
        self.assertEqual(result["status"], "completed")  # synthetic minimum patched to one
        self.assertIn("R14 matched first-retest", result["detail"])

    def test_rejected_zone_never_reaches_r14_lifecycle(self):
        four_hour = [_bar(i) for i in range(42)]
        hourly = [Bar(i * r14.DURATION_MS, 110, 111, 109, 110, 1000)
                  for i in range(len(four_hour) * 4)]
        rejected = Zone(28, 24, "long", 98, 100.0, 2)
        with patch.object(r14, "_expected_symbols", return_value=frozenset({"BTCUSDT"})), \
                patch.object(r14, "MINIMUM_SYMBOLS", 1), \
                patch.object(r14, "r4_zones", return_value=[rejected]):
            result = r41._trial_with_filter(
                [("BTCUSDT", hourly, {}, 0)],
                [("BTCUSDT", four_hour, {}, 0)],
            )
        self.assertEqual(result["r41_zones_rejected"], 1)
        self.assertEqual(result["zones"], 0)
        self.assertEqual(result["total_trades"], 0)
        self.assertEqual(result["m2_signal_count"], 0)

    def test_append_serializes_one_row_and_short_write_is_not_retried(self):
        with patch.object(r41.r19, "_assert_no_ledger_writer"), \
                patch.object(r41, "_ledger_rows", return_value=[{}] * (EXPECTED_N - 1)), \
                patch.object(r41.os, "open", return_value=73), \
                patch.object(r41.fcntl, "flock"), patch.object(r41.os, "fsync"), \
                patch.object(r41.os, "close"), patch.object(r41, "uuid") as uuid_mock:
            uuid_mock.uuid4.return_value.hex = "testid"
            with patch.object(r41.os, "write", side_effect=lambda _fd, payload: len(payload)) as writer:
                _append({"status": "completed"}, EXPECTED_N, "grid", "code", {}, "fingerprint")
            payload = writer.call_args.args[1].decode("utf-8")
            row = next(csv.DictReader([",".join(r41.common.FIELDS), payload]))
            self.assertEqual(row["round"], ROUND)
            self.assertEqual(row["trial_id"], "R41-crypto-testid")
            self.assertEqual(writer.call_count, 1)
        with patch.object(r41.r19, "_assert_no_ledger_writer"), \
                patch.object(r41, "_ledger_rows", return_value=[{}] * (EXPECTED_N - 1)), \
                patch.object(r41.os, "open", return_value=73), \
                patch.object(r41.fcntl, "flock"), patch.object(r41.os, "fsync"), \
                patch.object(r41.os, "close"), \
                patch.object(r41.os, "write", return_value=1) as writer:
            with self.assertRaises(AppendUncertainError):
                _append({"status": "completed"}, EXPECTED_N, "grid", "code", {}, "fingerprint")
            self.assertEqual(writer.call_count, 1)

    def test_busy_ledger_flock_fails_before_rows_or_append(self):
        with patch.object(r41.os, "open", return_value=73), \
                patch.object(r41.fcntl, "flock", side_effect=BlockingIOError("locked")), \
                patch.object(r41.os, "close"), \
                patch.object(r41, "_ledger_rows") as read_rows, \
                patch.object(r41.os, "write") as writer:
            with self.assertRaisesRegex(RuntimeError, "lock or pre-append"):
                _append({"status": "completed"}, EXPECTED_N, "grid", "code", {}, "fingerprint")
            read_rows.assert_not_called()
            writer.assert_not_called()


if __name__ == "__main__":
    unittest.main()
