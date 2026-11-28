import unittest
import csv
import json
from unittest.mock import patch
from pathlib import Path
import tempfile

from crypto import Bar, Setup, Zone
from search_crypto_r43_ob_opposing_zone_barrier import (
    FOUR_HOURS_MS,
    HOUR_MS,
    MAX_BARRIER_BARS,
    SourceZone,
    _SegmentGuard,
    _candidate_overlaps_setup,
    _continuous_window,
    _path_intersects,
    _zone_survives,
)
import search_crypto_r14 as r14
import search_crypto_r43_ob_opposing_zone_barrier as r43
r43._ensure_dependencies()


def _bars_1h(count, *, start=0):
    return [Bar(start + i * HOUR_MS, 100, 101, 99, 100, 10, True)
            for i in range(count)]


def _bars_4h(count, *, start=0):
    return [Bar(start + i * FOUR_HOURS_MS, 100, 101, 99, 100, 10, True)
            for i in range(count)]


def _zone(direction="short", low=104, high=106):
    return Zone(1, 0, direction, low, high, 1.0)


def _setup(direction="long", entry=100, target=110, entry_index=24):
    base = Zone(0, 0, direction, 98, 102, 1.0)
    return Setup(base, entry_index, entry, 97, target)


def _synthetic_trial(barsets_1h, barsets_4h):
    total = 0
    audit_totals = {}
    for _symbol, bars, _funding, _excluded in barsets_1h:
        segments, _ = r14._segments(bars, HOUR_MS)
        mapped, _ = r14._zones_on_confirmation_segments(segments, [])
        for segment, zones in zip(segments, mapped):
            trades, audit = r14._simulate_segment(segment, {}, zones)
            total += len(trades)
            for key, value in audit.items():
                audit_totals[key] = audit_totals.get(key, 0) + value
    return {"total_trades": total, "audit": audit_totals}


class R43BarrierTests(unittest.TestCase):
    def test_keyboard_interrupt_during_ledger_write_is_reconciled_without_retry(self):
        with tempfile.TemporaryDirectory(dir=r43.REPO / "trading_data/cache") as temp:
            root = Path(temp)
            ledger = root / "synthetic-ledger.csv"
            with ledger.open("w", newline="", encoding="utf-8") as stream:
                csv.writer(stream).writerow(r43.common.FIELDS)
            original_write = r43.os.write
            write_calls = []

            def interrupt_first_write(fd, payload):
                write_calls.append((fd, len(payload)))
                if len(write_calls) == 1:
                    raise KeyboardInterrupt()
                return original_write(fd, payload)

            with patch.object(r43, "RECONCILIATION_DIR", root), \
                    patch.object(r43.common, "CSV_PATH", ledger), \
                    patch.object(r43.r19, "_assert_no_ledger_writer"), \
                    patch.object(r43, "EXPECTED_N", 1), \
                    patch.object(r43.os, "write",
                                 side_effect=interrupt_first_write) as write:
                with self.assertRaises(KeyboardInterrupt):
                    r43._append_or_reconcile(
                        "R43-crypto-interrupt", {"status": "completed"},
                        "input-fingerprint", "source-hash", {})

            self.assertEqual(write.call_count, 2)
            artifact = json.loads(
                (root / "R43-crypto-interrupt-reconcile.json").read_text(
                    encoding="utf-8"))
            self.assertEqual(artifact["status"], "append_outcome_uncertain")
            self.assertTrue(artifact["ledger_write_attempted"])

    def test_append_close_failure_preserves_write_attempt_state(self):
        for attempted in (False, True):
            with patch.object(r43.os, "close", side_effect=OSError("synthetic close")):
                with self.assertRaises(r43.LedgerAppendFailure) as caught:
                    r43._close_append_fd(123, attempted)
            self.assertIs(caught.exception.write_attempted, attempted)

    def test_append_failures_persist_recovery_without_retry(self):
        with tempfile.TemporaryDirectory(dir=r43.REPO / "trading_data/cache") as temp:
            recovery_dir = Path(temp)
            with patch.object(r43, "RECONCILIATION_DIR", recovery_dir):
                for attempted, expected_status in (
                        (False, "append_rejected_before_write"),
                        (True, "append_outcome_uncertain")):
                    trial_id = f"R43-crypto-synthetic-{int(attempted)}"
                    result = {"status": "completed", "trade_count": 8}
                    with patch.object(
                            r43, "_append",
                            side_effect=r43.LedgerAppendFailure(
                                "synthetic append failure",
                                write_attempted=attempted)) as append:
                        with self.assertRaisesRegex(RuntimeError, "reconciliation artifact"):
                            r43._append_or_reconcile(
                                trial_id, result, "input-fingerprint",
                                "source-hash", {"runner.py": "file-hash"})

                    self.assertEqual(append.call_count, 1)
                    artifact = json.loads(
                        (recovery_dir / f"{trial_id}-reconcile.json").read_text(
                            encoding="utf-8"))
                    self.assertEqual(artifact["status"], expected_status)
                    self.assertIs(artifact["ledger_write_attempted"], attempted)
                    self.assertEqual(artifact["result"], result)

    def test_review_artifact_must_approve_exact_code_hash(self):
        with tempfile.TemporaryDirectory(dir=r43.REPO / "trading_data/cache") as temp:
            review = Path(temp) / "synthetic-review.md"
            review.write_text(
                "reviewer_type: independent\n"
                "decision: APPROVE\n"
                f"reviewed_source_sha256: {'a' * 64}\n",
                encoding="utf-8",
            )
            with patch.object(r43, "REVIEW_PATH", review):
                r43._assert_review_artifact("a" * 64)
                with self.assertRaisesRegex(RuntimeError, "approved review artifact"):
                    r43._assert_review_artifact("b" * 64)

    def test_ledger_summary_counts_without_retaining_rows(self):
        with tempfile.TemporaryDirectory(dir=r43.REPO / "trading_data/cache") as temp:
            ledger = Path(temp) / "synthetic-ledger.csv"
            with ledger.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=r43.common.FIELDS)
                writer.writeheader()
                writer.writerow({"round": "OTHER"})
                writer.writerow({"round": r43.ROUND})

            with patch.object(r43.common, "CSV_PATH", ledger):
                summary = r43._ledger_summary()

        self.assertEqual(summary, (2, True))

    def test_strict_positive_overlap_and_direction(self):
        self.assertTrue(_path_intersects("long", 100, 110, 104, 106))
        self.assertFalse(_path_intersects("long", 100, 110, 110, 112))
        self.assertFalse(_path_intersects("short", 100, 90, 88, 90))
        self.assertTrue(_candidate_overlaps_setup(
            _setup(), SourceZone(("X", 1, 2), 0, _zone())))
        self.assertFalse(_candidate_overlaps_setup(
            _setup(), SourceZone(("X", 1, 2), 0, _zone("long"))))

    def test_activation_must_precede_entry_and_be_hour_aligned(self):
        src = SourceZone(("X", 1, 2), 5 * HOUR_MS, _zone())
        bars = _bars_1h(30)
        alive, known = _zone_survives(src, 5 * HOUR_MS, bars)
        self.assertFalse(alive)
        self.assertTrue(known)
        unaligned = SourceZone(("X", 1, 2), 5 * HOUR_MS + 1, _zone())
        self.assertEqual(_zone_survives(unaligned, 8 * HOUR_MS, bars), (False, False))

    def test_first_overlap_consumes_zone_and_invalidation_wins(self):
        src = SourceZone(("X", 1, 2), 0, _zone())
        bars = _bars_1h(4)
        bars[1] = Bar(HOUR_MS, 100, 105, 104.5, 104.8, 10, True)
        self.assertEqual(_zone_survives(src, 2 * HOUR_MS, bars), (False, True))
        bars[1] = Bar(HOUR_MS, 100, 106, 103, 104, 10, True)
        self.assertEqual(_zone_survives(src, 2 * HOUR_MS, bars), (False, True))

    def test_expiry_after_24_completed_bars(self):
        src = SourceZone(("X", 1, 2), 0, _zone())
        bars = _bars_1h(MAX_BARRIER_BARS + 2)
        self.assertEqual(_zone_survives(src, MAX_BARRIER_BARS * HOUR_MS, bars),
                         (False, True))

    def test_gap_or_incomplete_bar_makes_state_unknown(self):
        src = SourceZone(("X", 1, 2), 0, _zone())
        bars = _bars_1h(5)
        del bars[2]
        self.assertEqual(_zone_survives(src, 4 * HOUR_MS, bars), (False, False))
        bars = _bars_1h(5)
        bars[2] = Bar(2 * HOUR_MS, 100, 101, 99, 100, 10, False)
        self.assertEqual(_zone_survives(src, 4 * HOUR_MS, bars), (False, False))

    def test_continuous_lookback_fails_closed_for_missing_or_incomplete_bars(self):
        hourly = _bars_1h(26, start=-HOUR_MS)
        four_hour = _bars_4h(8, start=-FOUR_HOURS_MS)
        self.assertTrue(_continuous_window(24 * HOUR_MS, hourly, four_hour))
        self.assertFalse(_continuous_window(24 * HOUR_MS, hourly[2:], four_hour))
        incomplete = list(hourly)
        incomplete[11] = Bar(10 * HOUR_MS, 100, 101, 99, 100, 10, False)
        self.assertFalse(_continuous_window(24 * HOUR_MS, incomplete, four_hour))

    def test_continuous_window_never_requires_unfinished_4h_bar(self):
        entry = 26 * HOUR_MS
        hourly = _bars_1h(30, start=-HOUR_MS)
        four_hour = _bars_4h(10, start=-FOUR_HOURS_MS)
        unfinished = list(four_hour)
        index = next(i for i, bar in enumerate(unfinished)
                     if bar.timestamp == 24 * HOUR_MS)
        unfinished[index] = Bar(24 * HOUR_MS, 100, 101, 99, 100, 10, False)
        self.assertTrue(_continuous_window(entry, hourly, unfinished))
        last_completed = [bar for bar in four_hour
                          if bar.timestamp != 20 * HOUR_MS]
        self.assertFalse(_continuous_window(entry, hourly, last_completed))

    def test_barrier_blocks_but_same_direction_zone_does_not(self):
        hourly = _bars_1h(26, start=-HOUR_MS)
        four_hour = _bars_4h(8, start=-FOUR_HOURS_MS)
        setup = _setup(entry_index=25)
        blocker = SourceZone(("X", 0, 0), 20 * HOUR_MS, _zone())
        guard = _SegmentGuard("X", hourly, four_hour, [blocker])
        self.assertEqual(guard.decide(setup, 24 * HOUR_MS), "barrier_blocked")
        same = SourceZone(("X", 0, 0), 20 * HOUR_MS, _zone("long"))
        guard = _SegmentGuard("X", hourly, four_hour, [same])
        self.assertEqual(guard.decide(setup, 24 * HOUR_MS), "setup")

    def test_future_bar_mutation_does_not_change_past_zone_state(self):
        source = SourceZone(("X", 0, 0), 0, _zone())
        before = _bars_1h(10)
        result_before = _zone_survives(source, 5 * HOUR_MS, before)
        changed = list(before)
        changed[8] = Bar(8 * HOUR_MS, 100, 200, 1, 150, 10, True)
        self.assertEqual(result_before, _zone_survives(source, 5 * HOUR_MS, changed))

    def test_multisegment_filter_uses_next_bar_timestamp_and_consumes_blocked_setup(self):
        segments_1h = [_bars_1h(30), _bars_1h(30, start=100 * HOUR_MS)]
        segments_4h = [_bars_4h(8), _bars_4h(8, start=100 * HOUR_MS)]
        zone = Zone(0, 0, "long", 98, 102, 1.0)
        setup = Setup(zone, 1, 100.0, 97.0, 110.0)
        entry_times = []
        simulation_calls = []

        def fake_make_setup(*_args):
            return setup, "setup"

        def fake_simulate(bars, _funding, _zones):
            simulation_calls.append(True)
            candidate, _reason = r14._make_setup(zone, bars[0], bars[1], 0)
            return ([candidate] if candidate is not None else []), {}

        def fake_decide(_guard, _setup, entry_ms):
            entry_times.append(entry_ms)
            return "barrier_blocked" if entry_ms == 101 * HOUR_MS else "setup"

        with patch.object(r14, "_segments", side_effect=lambda _bars, duration:
                          (segments_1h if duration == HOUR_MS else segments_4h, 0)), \
                patch.object(r14, "_zones_on_confirmation_segments",
                             return_value=([{0: zone}, {0: zone}], 0)), \
                patch.object(r14, "_trial", side_effect=_synthetic_trial), \
                patch.object(r14, "_make_setup", side_effect=fake_make_setup), \
                patch.object(r14, "_simulate_segment", side_effect=fake_simulate), \
                patch.object(r43, "r4_zones", return_value=[]), \
                patch.object(r43.common, "_funding_by_timestamp", return_value={}), \
                patch.object(r43._SegmentGuard, "decide", new=fake_decide):
            result = r43.run_trials(
                [("X", segments_1h[0] + segments_1h[1], {}, 0)],
                [("X", segments_4h[0] + segments_4h[1], {}, 0)],
            )

        self.assertEqual(result["baseline"]["total_trades"], 2)
        self.assertEqual(result["filtered"]["total_trades"], 1)
        self.assertEqual(entry_times, [HOUR_MS, 101 * HOUR_MS])
        self.assertEqual(len(simulation_calls), 4)

    def test_simulator_exception_restores_r14_setup_function(self):
        segments_1h = [_bars_1h(30)]
        segments_4h = [_bars_4h(8)]
        zone = Zone(0, 0, "long", 98, 102, 1.0)
        original = r14._make_setup
        calls = []

        def fake_simulate(*_args):
            calls.append(True)
            if len(calls) == 2:
                raise RuntimeError("synthetic simulator failure")
            return [], {}

        with patch.object(r14, "_segments", side_effect=lambda _bars, duration:
                          (segments_1h if duration == HOUR_MS else segments_4h, 0)), \
                patch.object(r14, "_zones_on_confirmation_segments",
                             return_value=([{0: zone}], 0)), \
                patch.object(r14, "_trial", side_effect=_synthetic_trial), \
                patch.object(r14, "_simulate_segment", side_effect=fake_simulate), \
                patch.object(r43, "r4_zones", return_value=[]), \
                patch.object(r43.common, "_funding_by_timestamp", return_value={}), \
                patch.object(r43._SegmentGuard, "decide",
                             return_value="barrier_blocked"):
            with self.assertRaisesRegex(RuntimeError, "synthetic simulator failure"):
                r43.run_trials(
                    [("X", segments_1h[0], {}, 0)],
                    [("X", segments_4h[0], {}, 0)],
                )

        self.assertIs(r14._make_setup, original)

    def test_real_r14_simulator_executes_baseline_and_consumes_blocked_setup(self):
        bars = _bars_1h(50)
        four_hour = _bars_4h(15)
        zone = Zone(0, 0, "long", 98.0, 101.0, 1.0)
        queued_zone = Zone(1, 0, "long", 98.0, 101.0, 1.0)
        mapped = [{0: zone, 1: queued_zone}]

        baseline, _audit = r14._simulate_segment(bars, {}, mapped[0])
        self.assertEqual(len(baseline), 1)
        self.assertEqual(baseline[0].exit_reason, "time")
        self.assertAlmostEqual(baseline[0].cost_bps, 12.0)
        self.assertEqual(baseline[0].funding_order_policy, "adverse_only")

        def force_block(guard, _setup, _entry_ms):
            guard.blocked += 1
            return "barrier_blocked"

        with patch.object(r14, "_segments", side_effect=lambda _bars, duration:
                          ([bars] if duration == HOUR_MS else [four_hour], 0)), \
                patch.object(r14, "_zones_on_confirmation_segments",
                             return_value=(mapped, 0)), \
                patch.object(r14, "_expected_symbols", return_value=frozenset({"X"})), \
                patch.object(r14, "_trial", side_effect=_synthetic_trial), \
                patch.object(r43, "r4_zones", return_value=[]), \
                patch.object(r43.common, "_funding_by_timestamp", return_value={}), \
                patch.object(r43._SegmentGuard, "decide", new=force_block):
            result = r43.run_trials(
                [("X", bars, {}, 0)], [("X", four_hour, {}, 0)])

        self.assertEqual(result["baseline"]["total_trades"], 1)
        self.assertEqual(result["filtered"]["total_trades"], 0)
        self.assertEqual(result["filtered"]["audit"]["superseding_zones_dropped"], 1)
        self.assertEqual(result["funnel"]["r43_blocked_setups"], 1)

    def test_r43_uses_real_r14_trial_mapper_and_metric_aggregation(self):
        symbol = "SYNTH"
        hourly = _bars_1h(80)
        hourly[25] = Bar(25 * HOUR_MS, 100.1, 100.5, 99.5, 100.3, 10, True)
        hourly[26] = Bar(26 * HOUR_MS, 100.5, 100.7, 100.2, 100.4, 10, True)
        four_hour = _bars_4h(31, start=-FOUR_HOURS_MS)
        r14_zone = Zone(6, 5, "long", 97.0, 100.0, 1.0)
        opposing = Zone(1, 0, "short", 102.0, 104.0, 1.0)

        with patch.object(r14, "_expected_symbols", return_value=frozenset({symbol})), \
             patch.object(r14, "MINIMUM_SYMBOLS", 1), \
             patch.object(r14, "r4_zones", return_value=[r14_zone]), \
             patch.object(r43, "r4_zones", return_value=[opposing]):
            result = r43.run_trials(
                [(symbol, hourly, {}, 0)],
                [(symbol, four_hour, {}, 0)],
            )

        self.assertEqual(result["baseline"]["status"], "completed")
        self.assertEqual(result["filtered"]["status"], "completed")
        self.assertEqual(result["baseline"]["total_trades"], 1)
        self.assertEqual(result["filtered"]["total_trades"], 0)
        self.assertEqual(result["baseline"]["profit_factor"], 0.0)
        self.assertEqual(result["funnel"]["r43_blocked_setups"], 1)

    def test_production_entrypoint_fails_closed_before_loading_data(self):
        with patch.dict(r43.os.environ,
                        {"TRADING_DATA_DIR": "/Users/user/CODE/Coin_Trade/trading_data",
                         "R43_REVIEWED_CODE_SHA256": "0" * 64}):
            with patch.object(r43, "_ensure_dependencies") as ensure:
                with self.assertRaisesRegex(RuntimeError, "independently reviewed exact source hash"):
                    r43.run()
                ensure.assert_not_called()
        with patch.dict(r43.os.environ, {"TRADING_DATA_DIR": "/unapproved"}):
            with self.assertRaisesRegex(RuntimeError, "canonical Coin_Trade data root"):
                r43.run()

    def test_data_tree_symlink_escape_is_rejected(self):
        cache_root = r43.REPO / "trading_data/cache"
        with tempfile.TemporaryDirectory(dir=cache_root) as temporary:
            data_root = Path(temporary)
            escaped_leaf = (data_root / "external/crypto/binance"
                            / "um_klines_1m/TESTUSDT")
            escaped_leaf.parent.mkdir(parents=True)
            escaped_leaf.symlink_to("/private/tmp/r43-must-not-open", target_is_directory=True)
            with patch.object(r43.r41.r14, "_expected_symbols", return_value=["TESTUSDT"]):
                with self.assertRaisesRegex(RuntimeError, "symlink"):
                    r43.r41._assert_data_paths_contained(data_root)


if __name__ == "__main__":
    unittest.main()
