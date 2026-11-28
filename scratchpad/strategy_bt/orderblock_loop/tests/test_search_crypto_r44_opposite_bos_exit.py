import unittest
import csv
import json
from unittest.mock import patch
from pathlib import Path
import tempfile

from crypto import Bar, FundingEvent, Setup, Zone, simulate_trade
import search_crypto_r14 as r14
from search_crypto_r44_opposite_bos_exit import (
    HOUR_MS,
    simulate_with_opposite_bos,
    run_trials,
)
import search_crypto_r44_opposite_bos_exit as r44
r44._ensure_dependencies()


def _bars():
    result = [Bar(i * HOUR_MS, 100, 101, 99, 100, 10, True)
              for i in range(30)]
    result[1] = Bar(HOUR_MS, 100, 101, 99, 100, 10, True)
    result[4] = Bar(4 * HOUR_MS, 105, 106, 104, 105, 10, True)
    result[5] = Bar(5 * HOUR_MS, 105, 111, 104, 110, 10, True)
    return result


def _setup():
    zone = Zone(0, 0, "long", 95, 100, 1)
    return Setup(zone, 1, 100, 90, 110)


class R44OppositeBosExitTests(unittest.TestCase):
    def test_opposite_bos_exits_at_next_open_before_future_target(self):
        bars = _bars()
        base = simulate_trade(bars, _setup(), funding={}, max_holding_bars=24,
                              bar_duration_ms=HOUR_MS,
                              funding_order_policy="adverse_only")
        self.assertEqual((base.exit_reason, base.exit_index), ("target", 5))
        actual, used = simulate_with_opposite_bos(
            simulate_trade, bars, _setup(), {}, {3}, max_holding_bars=24,
            bar_duration_ms=HOUR_MS, funding_order_policy="adverse_only")
        self.assertEqual(used, "executed")
        self.assertEqual((actual.exit_reason, actual.exit_index), ("time", 4))
        self.assertEqual(actual.exit_price, 105)
        self.assertAlmostEqual(actual.net_return, (105 / 100 - 1) - 0.0012)

    def test_early_exit_price_does_not_become_a_retroactive_target(self):
        bars = _bars()
        bars[2] = Bar(2 * HOUR_MS, 100, 107, 99, 100, 10, True)
        bars[4] = Bar(4 * HOUR_MS, 105, 115, 85, 110, 10, True)
        actual, outcome = simulate_with_opposite_bos(
            simulate_trade, bars, _setup(), {}, {3}, max_holding_bars=24,
            bar_duration_ms=HOUR_MS, funding_order_policy="adverse_only")
        self.assertEqual(outcome, "executed")
        self.assertEqual((actual.exit_reason, actual.exit_index), ("time", 4))
        self.assertEqual(actual.exit_price, 105)
        self.assertAlmostEqual(actual.net_return, (105 / 100 - 1) - 0.0012)

    def test_short_market_exit_uses_next_open_and_signed_funding(self):
        bars = _bars()
        bars[4] = Bar(4 * HOUR_MS, 95, 115, 85, 100, 10, True)
        setup = Setup(Zone(0, 0, "short", 100, 105, 1), 1, 100, 110, 90)
        event = FundingEvent(2 * HOUR_MS, -0.001, 100)
        actual, outcome = simulate_with_opposite_bos(
            simulate_trade, bars, setup, {event.timestamp: event}, {3},
            max_holding_bars=24, bar_duration_ms=HOUR_MS,
            funding_order_policy="adverse_only")
        self.assertEqual(outcome, "executed")
        self.assertEqual((actual.exit_reason, actual.exit_index, actual.exit_price),
                         ("time", 4, 95))
        self.assertAlmostEqual(actual.funding_return, -0.001)
        self.assertAlmostEqual(actual.net_return, 0.05 - 0.001 - 0.0012)

    def test_future_stop_or_target_change_after_exit_does_not_change_signal_exit(self):
        bars = _bars()
        first, used = simulate_with_opposite_bos(
            simulate_trade, bars, _setup(), {}, {3}, max_holding_bars=24,
            bar_duration_ms=HOUR_MS, funding_order_policy="adverse_only")
        changed = list(bars)
        changed[5] = Bar(5 * HOUR_MS, 105, 106, 80, 85, 10, True)
        second, used_after = simulate_with_opposite_bos(
            simulate_trade, changed, _setup(), {}, {3}, max_holding_bars=24,
            bar_duration_ms=HOUR_MS, funding_order_policy="adverse_only")
        self.assertEqual((used, used_after), ("executed", "executed"))
        self.assertEqual((first.exit_index, first.exit_price, first.net_return),
                         (second.exit_index, second.exit_price, second.net_return))

    def test_existing_stop_or_target_on_bos_bar_has_priority(self):
        bars = _bars()
        bars[3] = Bar(3 * HOUR_MS, 100, 111, 99, 110, 10, True)
        actual, used = simulate_with_opposite_bos(
            simulate_trade, bars, _setup(), {}, {3}, max_holding_bars=24,
            bar_duration_ms=HOUR_MS, funding_order_policy="adverse_only")
        self.assertEqual(used, "unchanged")
        self.assertEqual((actual.exit_reason, actual.exit_index), ("target", 3))

    def test_settlement_at_exit_open_uses_adverse_only_funding_rule(self):
        bars = _bars()
        event = FundingEvent(4 * HOUR_MS, 0.001, 105)
        actual, used = simulate_with_opposite_bos(
            simulate_trade, bars, _setup(), {event.timestamp: event}, {3},
            max_holding_bars=24, bar_duration_ms=HOUR_MS,
            funding_order_policy="adverse_only")
        self.assertEqual(used, "executed")
        self.assertEqual(actual.ambiguous_funding_events, 1)
        self.assertAlmostEqual(actual.funding_return, -0.00105)
        self.assertAlmostEqual(actual.net_return, 0.05 - 0.00105 - 0.0012)

    def test_bos_on_max_holding_bar_does_not_create_duplicate_early_exit(self):
        bars = _bars()
        actual, used = simulate_with_opposite_bos(
            simulate_trade, bars, _setup(), {}, {24}, max_holding_bars=24,
            bar_duration_ms=HOUR_MS, funding_order_policy="adverse_only")
        self.assertEqual(used, "unchanged")
        self.assertEqual(actual.exit_reason, "target")

    def test_missing_or_incomplete_next_open_is_censored_not_executed(self):
        bars = _bars()[:4]
        trade, outcome = simulate_with_opposite_bos(
            simulate_trade, bars, _setup(), {}, {3}, max_holding_bars=24,
            bar_duration_ms=HOUR_MS, funding_order_policy="adverse_only")
        self.assertIsNone(trade)
        self.assertEqual(outcome, "censored")

        bars = _bars()[:5]
        bars[4] = Bar(4 * HOUR_MS, 105, 106, 104, 105, 10, False)
        trade, outcome = simulate_with_opposite_bos(
            simulate_trade, bars, _setup(), {}, {3}, max_holding_bars=24,
            bar_duration_ms=HOUR_MS, funding_order_policy="adverse_only")
        self.assertIsNone(trade)
        self.assertEqual(outcome, "censored")

    def test_data_path_symlink_is_rejected_by_r44_guard(self):
        cache_root = r44.REPO / "trading_data/cache"
        with tempfile.TemporaryDirectory(dir=cache_root) as temporary:
            data_root = Path(temporary)
            escaped = data_root / "external/crypto/binance/um_klines_1m/TESTUSDT"
            escaped.parent.mkdir(parents=True)
            escaped.symlink_to("/private/tmp/r44-must-not-open", target_is_directory=True)
            with patch.object(r14, "_expected_symbols", return_value=["TESTUSDT"]):
                with self.assertRaisesRegex(RuntimeError, "symlink"):
                    r44._assert_data_paths_contained(data_root)

    def test_data_path_walk_error_fails_closed(self):
        cache_root = r44.REPO / "trading_data/cache"
        with tempfile.TemporaryDirectory(dir=cache_root) as temporary:
            data_root = Path(temporary)
            (data_root / "cache/orderblock/bars/1h").mkdir(parents=True)

            def fail_walk(_path, *, followlinks, onerror):
                self.assertFalse(followlinks)
                onerror(PermissionError("synthetic traversal failure"))
                return iter(())

            with patch.object(r14, "_expected_symbols", return_value=[]), \
                    patch.object(r44.os, "walk", side_effect=fail_walk):
                with self.assertRaisesRegex(RuntimeError, "cannot verify every input subtree"):
                    r44._assert_data_paths_contained(data_root)

    def test_independent_review_artifact_must_match_exact_hash(self):
        cache_root = r44.REPO / "trading_data/cache"
        reviewed_hash = "a" * 64
        with tempfile.TemporaryDirectory(dir=cache_root) as temporary:
            review = Path(temporary) / "review.md"
            review.write_text(
                "reviewer_type: independent\ndecision: APPROVE\n"
                f"reviewed_source_sha256: {reviewed_hash}\n", encoding="utf-8")
            with patch.object(r44, "REVIEW_PATH", review):
                r44._assert_review_artifact(reviewed_hash)
                with self.assertRaisesRegex(RuntimeError, "exact source hash"):
                    r44._assert_review_artifact("b" * 64)

    def test_ledger_summary_counts_without_returning_rows(self):
        cache_root = r44.REPO / "trading_data/cache"
        with tempfile.TemporaryDirectory(dir=cache_root) as temporary:
            ledger = Path(temporary) / "synthetic.csv"
            with ledger.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=r44.common.FIELDS)
                writer.writeheader()
                writer.writerow({"round": "R43-coin"})
                writer.writerow({"round": "R44-coin"})
            with patch.object(r44.common, "CSV_PATH", ledger):
                self.assertEqual(r44._ledger_summary(), (2, True))

    def test_ledger_summary_rejects_missing_or_extra_cells(self):
        cache_root = r44.REPO / "trading_data/cache"
        fields = list(r44.common.FIELDS)
        round_index = fields.index("round")
        for shape in ("missing", "extra"):
            with self.subTest(shape=shape):
                with tempfile.TemporaryDirectory(dir=cache_root) as temporary:
                    ledger = Path(temporary) / "malformed.csv"
                    values = [""] * len(fields)
                    values[round_index] = "R44-coin"
                    if shape == "missing":
                        values.pop()
                    else:
                        values.append("unexpected")
                    with ledger.open("w", newline="", encoding="utf-8") as stream:
                        writer = csv.writer(stream)
                        writer.writerow(fields)
                        writer.writerow(values)
                    with patch.object(r44.common, "CSV_PATH", ledger):
                        with self.assertRaisesRegex(
                                ValueError, "missing or extra fields"):
                            r44._ledger_summary()

    def test_uncertain_append_is_saved_once_for_reconciliation(self):
        cache_root = r44.REPO / "trading_data/cache"
        with tempfile.TemporaryDirectory(dir=cache_root) as temporary:
            run_dir = Path(temporary)
            failure = r44.LedgerAppendFailure(
                "synthetic partial write", write_attempted=True)
            with patch.object(r44, "_append", side_effect=failure) as append:
                with self.assertRaisesRegex(RuntimeError, "requires reconciliation"):
                    r44._append_or_reconcile(
                        run_dir, "R44-synthetic", {"status": "complete"},
                        "input-fingerprint", "code-hash", {})
            append.assert_called_once()
            recovery = json.loads(
                (run_dir / "R44-synthetic-reconcile.json").read_text(encoding="utf-8"))
            self.assertEqual(recovery["status"], "append_outcome_uncertain")
            self.assertTrue(recovery["ledger_write_attempted"])

    def test_path_guard_runs_before_ledger_resolution_or_lock_creation(self):
        with patch.dict("os.environ", {"R44_REVIEWED_CODE_SHA256": "a" * 64}), \
                patch.object(r44, "_assert_static_paths"), \
                patch.object(r44, "_code_hash", return_value="a" * 64), \
                patch.object(r44, "_assert_review_artifact"), \
                patch.object(r44, "_ensure_dependencies"), \
                patch.object(r44, "_assert_data_paths_contained",
                             side_effect=RuntimeError("synthetic path rejection")), \
                patch.object(r44.os, "open") as open_path:
            with self.assertRaisesRegex(RuntimeError, "synthetic path rejection"):
                r44.run()
            open_path.assert_not_called()

    def test_run_trials_routes_r14_trade_through_causal_early_exit(self):
        bars_1h = [Bar(i * HOUR_MS, 100, 101, 99, 100, 10, True)
                   for i in range(80)]
        bars_1h[1] = Bar(HOUR_MS, 100, 100, 98, 99, 10, True)
        bars_1h[4] = Bar(4 * HOUR_MS, 101.5, 103, 101, 102, 10, True)
        bars_4h = [Bar(-4 * HOUR_MS + i * 4 * HOUR_MS,
                       100, 101, 99, 100, 40, True) for i in range(30)]
        long_4h_zone = Zone(0, 0, "long", 95, 100, 1)
        opposite_1h_bos = Zone(3, 2, "short", 103, 105, 1)
        with patch.object(r14, "_expected_symbols", return_value=frozenset({"X"})), \
                patch.object(r14, "MINIMUM_SYMBOLS", 1), \
                patch.object(r14, "r4_zones", return_value=[long_4h_zone]), \
                patch.object(r44, "r4_zones", return_value=[opposite_1h_bos]):
            result = run_trials([("X", bars_1h, {}, 0)],
                                [("X", bars_4h, {}, 0)])

        self.assertEqual(result["baseline"]["status"], "completed")
        self.assertEqual(result["baseline"]["total_trades"], 1)
        self.assertEqual(result["baseline"]["m2_signal_count"], 1)
        self.assertEqual(result["baseline"]["m2_target_hits"], 1)
        self.assertEqual(result["baseline"]["m2_target_first_rate"], 1.0)
        self.assertEqual(result["filtered"]["status"], "completed")
        self.assertEqual(result["filtered"]["total_trades"], 1)
        self.assertEqual(result["filtered"]["m2_signal_count"], 1)
        self.assertEqual(result["filtered"]["m2_target_hits"], 0)
        self.assertEqual(result["filtered"]["m2_target_first_rate"], 0.0)
        self.assertEqual(result["filtered"]["opposite_bos_early_exits"], 1)

    def test_right_censored_issued_signals_stay_in_full_m2_denominator(self):
        bars_1h = [Bar(i * HOUR_MS, 100, 101, 99, 100, 10, True)
                   for i in range(5)]
        bars_1h[1] = Bar(HOUR_MS, 100, 100, 98, 99, 10, True)
        bars_4h = [Bar(-4 * HOUR_MS + i * 4 * HOUR_MS,
                       100, 101, 99, 100, 40, True) for i in range(30)]
        with patch.object(r14, "_expected_symbols", return_value=frozenset({"X"})), \
                patch.object(r14, "MINIMUM_SYMBOLS", 1), \
                patch.object(r14, "r4_zones",
                             return_value=[Zone(0, 0, "long", 95, 100, 1)]), \
                patch.object(r44, "r4_zones",
                             return_value=[Zone(4, 3, "short", 103, 105, 1)]):
            result = run_trials([("X", bars_1h, {}, 0)],
                                [("X", bars_4h, {}, 0)])

        self.assertEqual(result["baseline"]["right_censored_trades"], 1)
        self.assertEqual(result["baseline"]["m2_signal_count"], 1)
        self.assertEqual(result["baseline"]["m2_target_hits"], 0)
        self.assertEqual(result["baseline"]["m2_target_first_rate"], 0.0)
        self.assertEqual(result["filtered"]["opposite_bos_censored_signals"], 1)
        self.assertEqual(result["filtered"]["m2_signal_count"], 1)
        self.assertEqual(result["filtered"]["m2_target_hits"], 0)
        self.assertEqual(result["filtered"]["m2_target_first_rate"], 0.0)


if __name__ == "__main__":
    unittest.main()
