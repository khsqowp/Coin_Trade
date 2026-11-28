import csv
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import search_crypto_r42_ob_btc_relative_strength as r42
r42._ensure_dependencies()
r14 = r42.r14
common = r42.common
r19 = r42.r19
from crypto import Bar, Zone
from search_crypto_r42_ob_btc_relative_strength import (
    _filter_confirmation_zones, _returns_by_activation,
    _append, _trial_with_filter, _trial_without_reference, _validate_result,
)


HOUR = 3_600_000


def bars_from_closes(closes, *, start=0):
    return [Bar((start + i) * HOUR, close, close + 0.2, close - 0.2,
                close, 10.0, True) for i, close in enumerate(closes)]


class RelativeStrengthTests(unittest.TestCase):
    def test_24_hour_return_uses_25_completed_bars_and_activation_time(self):
        closes = [100.0] * 25
        closes[-1] = 110.0
        observed = _returns_by_activation(bars_from_closes(closes))
        self.assertAlmostEqual(observed[25 * HOUR], 0.1)
        self.assertEqual(len(observed), 1)

    def test_future_price_mutation_does_not_change_prior_feature(self):
        closes = [100.0 + i for i in range(27)]
        before = _returns_by_activation(bars_from_closes(closes))
        changed = bars_from_closes(closes)
        changed[-1] = Bar(changed[-1].timestamp, 10_000, 20_000, 1, 15_000, 10, True)
        after = _returns_by_activation(changed)
        self.assertEqual(before[25 * HOUR], after[25 * HOUR])

    def test_gap_prevents_return_across_discontinuous_bars(self):
        bars = bars_from_closes([100.0] * 13) + bars_from_closes(
            [100.0] * 13, start=14)
        self.assertNotIn(26 * HOUR, _returns_by_activation(bars))

    def test_incomplete_or_nonpositive_endpoint_is_excluded(self):
        incomplete = bars_from_closes([100.0] * 25)
        incomplete[-1] = Bar(incomplete[-1].timestamp, 100, 101, 99, 100, 10, False)
        self.assertFalse(_returns_by_activation(incomplete))
        interior = bars_from_closes([100.0] * 25)
        interior[12] = Bar(interior[12].timestamp, 100, 101, 99, 100, 10, False)
        self.assertFalse(_returns_by_activation(interior))
        nonpositive = bars_from_closes([100.0] * 25)
        nonpositive[0] = Bar(nonpositive[0].timestamp, 0, 1, -1, 0, 10, True)
        self.assertFalse(_returns_by_activation(nonpositive))

    def test_filter_accepts_only_same_direction_positive_excess(self):
        asset = bars_from_closes([100.0] * 24 + [110.0, 110.0])
        btc = bars_from_closes([100.0] * 26)
        mapped = [{25: Zone(25, 0, "long", 90, 95, 1)}]
        with patch.object(r14, "_zones_on_confirmation_segments",
                          return_value=(mapped, 0)):
            audit = {"r42_zones_seen": 0, "r42_accepted": 0,
                     "r42_missing_or_discontinuous": 0,
                     "r42_wrong_or_flat_relative_direction": 0}
            kept, _ = _filter_confirmation_zones([asset], [[]],
                                                   _returns_by_activation(btc), audit)
        self.assertEqual(set(kept[0]), {25})
        self.assertEqual(audit["r42_accepted"], 1)

    def test_short_direction_and_zero_excess_are_not_misclassified(self):
        btc = bars_from_closes([100.0] * 27)
        asset_down = bars_from_closes([100.0] * 24 + [90.0, 90.0, 90.0])
        zones = [{25: Zone(25, 0, "short", 105, 110, 1),
                  26: Zone(26, 0, "long", 90, 95, 1)}]
        with patch.object(r14, "_zones_on_confirmation_segments",
                          return_value=(zones, 0)):
            audit = {"r42_zones_seen": 0, "r42_accepted": 0,
                     "r42_missing_or_discontinuous": 0,
                     "r42_wrong_or_flat_relative_direction": 0}
            kept, _ = _filter_confirmation_zones([asset_down], [[]],
                                                   _returns_by_activation(btc), audit)
        self.assertEqual(set(kept[0]), {25})
        self.assertEqual(audit["r42_wrong_or_flat_relative_direction"], 1)

    def test_missing_reference_is_audited_not_filled(self):
        asset = bars_from_closes([100.0] * 26)
        zone_map = [{25: Zone(25, 0, "long", 90, 95, 1)}]
        with patch.object(r14, "_zones_on_confirmation_segments",
                          return_value=(zone_map, 0)):
            audit = {"r42_zones_seen": 0, "r42_accepted": 0,
                     "r42_missing_or_discontinuous": 0,
                     "r42_wrong_or_flat_relative_direction": 0}
            kept, _ = _filter_confirmation_zones([asset], [[]], {}, audit)
        self.assertFalse(kept[0])
        self.assertEqual(audit["r42_missing_or_discontinuous"], 1)

    def test_r14_lifecycle_and_cost_path_receive_only_aligned_zone(self):
        four_hour = [Bar(i * 4 * HOUR, 100, 101, 99, 100, 1000, True)
                     for i in range(42)]
        btc = [Bar(i * HOUR, 100, 101, 99, 100, 100, True)
               for i in range(168)]
        eth = [Bar(i * HOUR, 100, 101, 99, 100, 100, True)
               for i in range(168)]
        for i in range(92, 116):
            close = 100 + (i - 91) * 5 / 24
            eth[i] = Bar(i * HOUR, close, close + .2, close - .2, close, 100, True)
        for bars in (btc, eth):
            bars[117] = Bar(117 * HOUR, 99, 99.2, 98.2, 98.8, 100, True)
            bars[118] = Bar(118 * HOUR, 99, 100, 98.8, 99.8, 100, True)
        zone = Zone(28, 24, "long", 98, 99, 1)

        with patch.object(r14, "_expected_symbols",
                          return_value=frozenset({"BTCUSDT", "ETHUSDT"})), \
                patch.object(r14, "MINIMUM_SYMBOLS", 1), \
                patch.object(r14, "r4_zones", return_value=[zone]):
            baseline = _trial_without_reference(
                [("BTCUSDT", btc, {}, 0), ("ETHUSDT", eth, {}, 0)],
                [("BTCUSDT", four_hour, {}, 0), ("ETHUSDT", four_hour, {}, 0)],
            )
            result = _trial_with_filter(
                [("BTCUSDT", btc, {}, 0), ("ETHUSDT", eth, {}, 0)],
                [("BTCUSDT", four_hour, {}, 0), ("ETHUSDT", four_hour, {}, 0)],
            )
        self.assertEqual(result["r42_zones_seen"], 1)
        self.assertEqual(result["r42_accepted"], 1)
        self.assertEqual(result["total_trades"], 1)
        self.assertEqual(result["m2_signal_count"], 1)
        self.assertEqual(result["m2_target_hits"], 1)
        self.assertEqual(result["trades"], 1)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(baseline["symbols"], 1)
        self.assertEqual(baseline["total_trades"], 1)

    def test_result_contract_rejects_bad_denominators(self):
        valid = {"total_trades": 1, "trades": 1,
                 "unscorable_funding_trades": 0, "m2_signal_count": 1,
                 "m2_target_hits": 1, "m2_target_first_rate": 1.0,
                 "win_rate": 1.0, "profit_factor": 2.0,
                 "expectancy_bps": 10.0, "cumulative_return": .01,
                 "max_drawdown": 0.0, "annualized_sharpe": 1.0,
                 "m2_wilson_lower_95": .5,
                 "r42_zones_seen": 2, "r42_accepted": 1,
                 "r42_missing_or_discontinuous": 0,
                 "r42_wrong_or_flat_relative_direction": 1}
        _validate_result(valid)
        with self.assertRaisesRegex(ValueError, "counts do not reconcile"):
            _validate_result({**valid, "m2_target_hits": 2})
        with self.assertRaisesRegex(ValueError, "M2"):
            _validate_result({**valid, "m2_target_first_rate": float("nan")})
        with self.assertRaisesRegex(ValueError, "M2"):
            _validate_result({**valid, "m2_target_first_rate": True})
        with self.assertRaisesRegex(ValueError, "missing required metric"):
            _validate_result({**valid, "expectancy_bps": None})

    def test_append_serializes_one_row_and_preserves_failed_attempt(self):
        root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=root) as temp_dir:
            path = Path(temp_dir) / "ledger.csv"
            with path.open("w", newline="", encoding="utf-8") as stream:
                csv.writer(stream).writerow(common.FIELDS)
            with patch.object(common, "CSV_PATH", path), \
                    patch.object(r42, "EXPECTED_N", 1), \
                    patch.object(r42, "_ledger_rows", return_value=[]), \
                    patch.object(r19, "_assert_no_ledger_writer"):
                _append({"status": "failed", "failure_type": "Synthetic"},
                        "f" * 64, "c" * 64, {"source.py": "a" * 64})
            with path.open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 1)
            metric = json.loads(rows[0]["metric"])
            self.assertEqual(metric["filtered"]["failure_type"], "Synthetic")
            self.assertIsNone(metric["baseline"])

    def test_append_refuses_symlinked_ledger_path(self):
        root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=root) as temp_dir:
            target = Path(temp_dir) / "target.csv"
            target.write_text(",".join(common.FIELDS) + "\n", encoding="utf-8")
            link = Path(temp_dir) / "ledger.csv"
            link.symlink_to(target)
            with patch.object(common, "CSV_PATH", link):
                with self.assertRaisesRegex(RuntimeError, "symlinked ledger"):
                    _append({"status": "failed"}, "f" * 64, "c" * 64, {})


if __name__ == "__main__":
    unittest.main()
