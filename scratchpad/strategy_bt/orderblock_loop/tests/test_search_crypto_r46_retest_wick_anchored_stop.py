import unittest
import io

import fcntl
import os
import subprocess
import tempfile
from unittest.mock import patch
import sys
from pathlib import Path
from types import ModuleType

import search_crypto_r14 as r14
from crypto import Bar, Zone, simulate_trade
from search_crypto_r46_retest_wick_anchored_stop import (
    _assert_preflight_paths, _load_isolated_r14, _nonoverlap_records,
    _acquire_locks, _release_locks, _simulate_r14_capture_segment,
    _simulate_r46_segment, _signal_record,
    make_setup, run_trials,
)


import search_crypto_r46_retest_wick_anchored_stop as r46
r46._code_hash()
r46._load_runtime_dependencies(require_pinned=False)


class R46WickStopTests(unittest.TestCase):
    def test_shared_writer_lease_blocks_legacy_child_process_append(self):
        data_root = Path(os.environ["TRADING_DATA_DIR"]).resolve(strict=True)
        temp_root = data_root / "cache/orderblock/r46_lock_tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        parent_script = """
import os, subprocess, sys
from pathlib import Path
from ledger_writer_lock import open_locked_append
ledger = Path(sys.argv[1])
with open_locked_append(ledger, nonblocking=True) as stream:
    child_script = \"\"\"\nfrom pathlib import Path\nimport os, sys\nfrom ledger_writer_lock import open_locked_append_fd\nfd = open_locked_append_fd(Path(sys.argv[1]), nonblocking=True)\nos.write(fd, b'child-write\\n')\nos.close(fd)\n\"\"\"
    child = subprocess.run([sys.executable, "-B", "-c", child_script, str(ledger)],
                           env=os.environ.copy(), capture_output=True, text=True,
                           check=False, timeout=10)
    if child.returncode == 0:
        raise AssertionError("legacy writer child acquired the shared ledger lock")
    if ledger.read_text(encoding="utf-8") != "header\\n":
        raise AssertionError("blocked child changed the synthetic ledger")
"""
        with tempfile.TemporaryDirectory(dir=temp_root) as folder:
            ledger = Path(folder) / "TRAIN_TRIALS.csv"
            ledger.write_text("header\n", encoding="utf-8")
            env = os.environ.copy()
            env["TRADING_DATA_DIR"] = str(data_root)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["PYTHONPATH"] = os.pathsep.join((str(r46.HERE), str(r46.HERE / "tests")))
            result = subprocess.run(
                [sys.executable, "-B", "-c", parent_script, str(ledger)],
                env=env, capture_output=True, text=True, check=False, timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_ledger_summary_rejects_duplicate_trial_ids(self):
        fields = list(r14.common.FIELDS)
        rows = [fields]
        for _ in range(2):
            row = [""] * len(fields)
            row[fields.index("trial_id")] = "SYNTHETIC-DUPLICATE"
            row[fields.index("round")] = "SYNTHETIC"
            rows.append(row)
        stream = io.StringIO()
        writer = r46.csv.writer(stream)
        writer.writerows(rows)
        stream.seek(0)
        with self.assertRaisesRegex(ValueError, "duplicate trial_id"):
            r46._ledger_summary(stream)

    def test_ledger_summary_rejects_missing_trial_id(self):
        fields = list(r14.common.FIELDS)
        row = [""] * len(fields)
        row[fields.index("round")] = "SYNTHETIC"
        stream = io.StringIO()
        writer = r46.csv.writer(stream)
        writer.writerow(fields)
        writer.writerow(row)
        stream.seek(0)
        with self.assertRaisesRegex(ValueError, "missing or duplicate trial_id"):
            r46._ledger_summary(stream)

    def test_lock_and_path_helpers_are_hash_pinned_project_modules(self):
        self.assertIn("ledger_writer_lock.py", r46.CODE_FILES)
        self.assertIn("research_paths.py", r46.CODE_FILES)
        self.assertIn("ledger_writer_lock", r46._PROJECT_MODULES)
        self.assertIn("research_paths", r46._PROJECT_MODULES)

    def test_hash_pinned_loader_rejects_source_changed_after_review(self):
        from pathlib import Path
        from search_crypto_r46_retest_wick_anchored_stop import _HashPinnedSourceLoader

        path = r46.HERE / "trial_ledger_compaction.py"
        fake = ModuleType("r46_hash_guard_test")
        fake.__file__ = str(path)
        with patch.dict(r46._CODE_FILE_HASHES, {path.name: "0" * 64}):
            loader = _HashPinnedSourceLoader(fake.__name__, path)
            with self.assertRaisesRegex(RuntimeError, "source changed"):
                loader.exec_module(fake)

    def test_project_origin_guard_rejects_normal_unpinned_imports(self):
        with patch.dict(sys.modules, {"search_crypto_r14": r14}):
            with self.assertRaisesRegex(RuntimeError, "un-pinned|unpinned"):
                r46._assert_project_module_origins()

    def test_shared_sentinels_block_legacy_writers_and_directory_flock_blocks_r46(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        temp_root = r46.DATA_ROOT / "cache/orderblock/r46_lock_tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=temp_root) as folder:
            run_dir = Path(folder)
            first = _acquire_locks(run_dir)
            try:
                for name in (".cointrade_train_trials.lock", ".ob_attrition_train_trials.lock"):
                    lock_path = run_dir / name
                    self.assertTrue(lock_path.is_file())
                    with self.assertRaises(FileExistsError):
                        os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    competitor_fd = os.open(lock_path, os.O_RDONLY)
                    try:
                        with self.assertRaises(BlockingIOError):
                            fcntl.flock(competitor_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    finally:
                        os.close(competitor_fd)
                with self.assertRaises(BlockingIOError):
                    _acquire_locks(run_dir)
            finally:
                _release_locks(first)
            self.assertFalse((run_dir / ".cointrade_train_trials.lock").exists())
            self.assertFalse((run_dir / ".ob_attrition_train_trials.lock").exists())
            second = _acquire_locks(run_dir)
            _release_locks(second)

    def test_long_stop_and_target_use_confirmation_low_and_atr_buffer(self):
        zone = Zone(0, 0, "long", 95.0, 105.0, 2.0)
        confirmation = Bar(1, 100, 104, 98, 103, 1)
        next_bar = Bar(2, 102, 105, 101, 104, 1)
        setup, reason = make_setup(zone, confirmation, next_bar, 1)
        self.assertEqual(reason, "setup")
        self.assertEqual(setup.entry_index, 2)
        self.assertEqual(setup.entry_price, 102)
        self.assertAlmostEqual(setup.stop, 97.8)
        self.assertAlmostEqual(setup.target, 104.1)

    def test_short_stop_and_target_use_confirmation_high_and_atr_buffer(self):
        zone = Zone(0, 0, "short", 95.0, 105.0, 2.0)
        confirmation = Bar(1, 100, 102, 96, 97, 1)
        next_bar = Bar(2, 98, 99, 96, 97, 1)
        setup, reason = make_setup(zone, confirmation, next_bar, 1)
        self.assertEqual(reason, "setup")
        self.assertAlmostEqual(setup.stop, 102.2)
        self.assertAlmostEqual(setup.target, 95.9)

    def test_entry_at_stop_is_cancelled_as_m2_miss_reason(self):
        zone = Zone(0, 0, "long", 95.0, 105.0, 2.0)
        confirmation = Bar(1, 100, 104, 98, 103, 1)
        next_bar = Bar(2, 97.8, 99, 97, 98, 1)
        setup, reason = make_setup(zone, confirmation, next_bar, 1)
        self.assertIsNone(setup)
        self.assertEqual(reason, "entry_stop_or_nonpositive_risk")

    def test_entry_gapped_past_zone_keeps_frozen_r14_rejection(self):
        long_zone = Zone(0, 0, "long", 95.0, 105.0, 2.0)
        short_zone = Zone(0, 0, "short", 95.0, 105.0, 2.0)
        confirmation_long = Bar(1, 100, 104, 98, 103, 1)
        confirmation_short = Bar(1, 100, 102, 96, 97, 1)
        gap_down = Bar(2, 94, 96, 93, 95, 1)
        gap_up = Bar(2, 106, 107, 104, 105, 1)
        self.assertEqual(
            make_setup(long_zone, confirmation_long, gap_down, 1)[1],
            "entry_gapped_past_zone",
        )
        self.assertEqual(
            make_setup(short_zone, confirmation_short, gap_up, 1)[1],
            "entry_gapped_past_zone",
        )

    def test_confirmation_failures_remain_no_signal(self):
        zone = Zone(0, 0, "long", 95.0, 105.0, 2.0)
        invalidated = Bar(1, 100, 104, 94, 103, 1)
        midpoint_failed = Bar(1, 100, 102, 98, 99, 1)
        next_bar = Bar(2, 101, 102, 100, 101, 1)
        self.assertEqual(make_setup(zone, invalidated, next_bar, 1)[1], "invalidated")
        self.assertEqual(make_setup(zone, midpoint_failed, next_bar, 1)[1], "midpoint_failed")

    def test_nonpositive_atr_and_incomplete_confirmation_fail_closed(self):
        zone = Zone(0, 0, "long", 95.0, 105.0, 2.0)
        confirmation = Bar(1, 100, 104, 98, 103, 1)
        next_bar = Bar(2, 102, 105, 101, 104, 1)
        with self.assertRaisesRegex(ValueError, "invalid R46"):
            make_setup(Zone(0, 0, "long", 95.0, 105.0, 0.0),
                       confirmation, next_bar, 1)
        incomplete = Bar(1, 100, 104, 98, 103, 1, False)
        with self.assertRaisesRegex(ValueError, "invalid R46"):
            make_setup(zone, incomplete, next_bar, 1)

    def test_nonpositive_short_target_fails_closed(self):
        zone = Zone(0, 0, "short", 95.0, 105.0, 1000.0)
        confirmation = Bar(1, 100, 102, 96, 97, 1)
        next_bar = Bar(2, 1, 2, 0.5, 1, 1)
        with self.assertRaisesRegex(ValueError, "invalid R46 target"):
            make_setup(zone, confirmation, next_bar, 1)

    def test_same_bar_stop_and_target_is_scored_stop_first(self):
        zone = Zone(0, 0, "long", 95.0, 105.0, 2.0)
        confirmation = Bar(0, 100, 104, 98, 103, 1)
        entry = Bar(3_600_000, 102, 104.2, 97.7, 103, 1)
        setup, reason = make_setup(zone, confirmation, entry, 0)
        self.assertEqual(reason, "setup")
        trade = simulate_trade(
            [confirmation, entry, Bar(7_200_000, 103, 103, 102, 102.5, 1)],
            setup, funding={}, max_holding_bars=24,
            bar_duration_ms=3_600_000, funding_order_policy="adverse_only",
        )
        self.assertIsNotNone(trade)
        self.assertEqual(trade.exit_reason, "stop")

    def test_future_bars_are_not_accepted_by_setup_interface(self):
        import inspect
        self.assertEqual(
            list(inspect.signature(make_setup).parameters),
            ["zone", "confirmation_bar", "next_bar", "confirmation_index"],
        )

    def test_nonoverlap_keeps_first_fixed_horizon_signal_including_cancel(self):
        records = [
            {"event_id": ("T", 1), "symbol": "T", "event_start_time": 100,
             "event_end_time": 124, "status": "entry_cancelled",
             "r46_target_first": False},
            {"event_id": ("T", 2), "symbol": "T", "event_start_time": 110,
             "event_end_time": 134, "status": "completed",
             "r46_target_first": True},
            {"event_id": ("U", 1), "symbol": "U", "event_start_time": 110,
             "event_end_time": 134, "status": "completed",
             "r46_target_first": True},
        ]
        selected = _nonoverlap_records(records)
        self.assertEqual({record["event_id"] for record in selected},
                         {("T", 1), ("U", 1)})
        self.assertEqual(sum(record["r46_target_first"] for record in selected), 1)

    def test_real_r14_lifecycle_is_preserved_with_cancel_and_preentry_censor(self):
        hour = r14.DURATION_MS
        bars = [Bar(i * hour, 100, 101, 99, 100, 10) for i in range(7)]
        bars[1] = Bar(hour, 100, 104, 98, 102, 10)
        bars[2] = Bar(2 * hour, 97.8, 98.5, 97, 98, 10)
        bars[3] = Bar(3 * hour, 98, 100, 97.5, 99, 10)
        bars[4] = Bar(5 * hour, 100, 101, 99, 100, 10)
        bars[5] = Bar(6 * hour, 100, 101, 99, 100, 10)
        bars[6] = Bar(7 * hour, 100, 104, 98, 102, 10)
        first_zone = Zone(0, 0, "long", 95, 105, 1)
        censored_zone = Zone(5, 0, "long", 95, 105, 1)
        maps = [{0: first_zone}, {1: censored_zone}]
        bars_1h = [("TEST", bars, {}, 0)]
        bars_4h = [("TEST", [Bar(0, 100, 101, 99, 100, 1)], {}, 0)]
        with patch.object(r14, "_expected_symbols", return_value=frozenset({"TEST"})), \
                patch.object(r14, "_zones_on_confirmation_segments",
                             return_value=(maps, 0)), \
                patch.object(r14, "MINIMUM_SYMBOLS", 1), \
                patch("search_crypto_r46_retest_wick_anchored_stop._load_isolated_r14",
                      return_value=r14):
            expected_baseline = r14._trial(bars_1h, bars_4h)
            results = run_trials(bars_1h, bars_4h)
        self.assertEqual(results["baseline"], expected_baseline)
        baseline = results["baseline"]
        candidate = results["candidate"]
        self.assertEqual(baseline["first_touches"], candidate["first_touches"])
        self.assertEqual(baseline["first_touches"], 2)
        self.assertEqual(candidate["entry_stop_or_nonpositive_risk"], 1)
        self.assertEqual(candidate["pre_entry_censored_signals"], 1)
        self.assertEqual(candidate["m2_signal_count"], 2)
        self.assertEqual(candidate["m2_target_hits"], 0)
        self.assertEqual(candidate["paired_r14_same_confirmation"]["m2_signal_count"], 2)
        paired = candidate["paired_r14_same_confirmation"]
        self.assertEqual(paired["m2_signal_count"], 2)
        self.assertEqual(paired["r46_target_hits"], 0)
        self.assertEqual(paired["r14_target_hits"], 1)
        self.assertAlmostEqual(
            paired["r14_target_first_rate"], 0.5)
        self.assertEqual(candidate["m2_nonoverlap_signal_count"], 1)
        self.assertEqual(candidate["m2_nonoverlap_target_hits"], 0)

    def test_production_r14_copy_has_independent_simulator_namespace(self):
        isolated = _load_isolated_r14()
        self.assertIsNot(isolated, r14)
        self.assertIsNot(isolated._simulate_segment, r14._simulate_segment)

    def test_r14_capture_matches_frozen_expiry_and_superseding_lifecycle(self):
        hour = r14.DURATION_MS
        bars = [Bar(i * hour, 100, 101, 99, 100, 1) for i in range(30)]
        bars[26] = Bar(26 * hour, 100, 104, 98, 103, 1)
        bars[28] = Bar(28 * hour, 102, 106, 101, 105, 1)
        zones = {
            0: Zone(0, 0, "long", 90, 95, 1),
            25: Zone(25, 1, "long", 95, 105, 1),
        }
        frozen = _load_isolated_r14()
        expected = frozen._simulate_segment(bars, {}, zones)
        actual_records = []
        actual = _simulate_r14_capture_segment(
            bars, {}, zones, actual_records, "TEST", frozen)
        self.assertEqual(actual, expected)
        self.assertEqual(actual[1]["expired_zones"], 1)
        self.assertEqual(actual[1]["superseding_zones_dropped"], 1)
        self.assertEqual(len(actual_records), 1)

    def test_r14_and_r46_match_zone_gap_reject_and_following_zone_lifecycle(self):
        hour = r14.DURATION_MS
        bars = [Bar(i * hour, 100, 101, 99, 100, 1) for i in range(9)]
        bars[1] = Bar(hour, 100, 104, 98, 103, 1)
        bars[2] = Bar(2 * hour, 94, 96, 93, 95, 1)
        bars[4] = Bar(4 * hour, 100, 104, 98, 103, 1)
        zones = {
            0: Zone(0, 0, "long", 95, 105, 2),
            3: Zone(3, 1, "long", 95, 105, 2),
        }
        frozen = _load_isolated_r14()
        baseline_records, candidate_records = [], []
        baseline_trades, baseline_audit = _simulate_r14_capture_segment(
            bars, {}, zones, baseline_records, "TEST", frozen)
        candidate_trades, candidate_audit = _simulate_r46_segment(
            bars, {}, zones, candidate_records, "TEST")
        self.assertEqual(baseline_audit["first_touches"],
                         candidate_audit["first_touches"])
        self.assertEqual(baseline_audit["first_touches"], 2)
        self.assertEqual([r["event_id"] for r in baseline_records],
                         [r["event_id"] for r in candidate_records])
        self.assertEqual(candidate_records[0]["status"], "entry_gapped_past_zone")
        self.assertEqual(candidate_records[0]["r46_target_first"], False)
        self.assertEqual(len(baseline_trades), len(candidate_trades))

    def test_r14_capture_matches_position_occupancy_and_skipped_zones(self):
        hour = r14.DURATION_MS
        bars = [Bar(i * hour, 100, 101, 99, 100, 1) for i in range(9)]
        bars[1] = Bar(hour, 100, 104, 98, 103, 1)
        bars[2] = Bar(2 * hour, 100, 102, 98, 100, 1)
        bars[3] = Bar(3 * hour, 100, 102, 98, 100, 1)
        bars[4] = Bar(4 * hour, 100, 104, 98, 103, 1)
        bars[5] = Bar(5 * hour, 100, 104, 98, 103, 1)
        bars[6] = Bar(6 * hour, 100, 102, 98, 100, 1)
        bars[7] = Bar(7 * hour, 100, 104, 98, 103, 1)
        zones = {
            0: Zone(0, 0, "long", 95, 105, 2),
            2: Zone(2, 1, "short", 105, 110, 2),
            3: Zone(3, 2, "short", 105, 110, 2),
            4: Zone(4, 3, "long", 95, 105, 2),
        }
        frozen = _load_isolated_r14()
        expected = frozen._simulate_segment(bars, {}, zones)
        records = []
        actual = _simulate_r14_capture_segment(
            bars, {}, zones, records, "TEST", frozen)
        self.assertEqual(actual, expected)
        self.assertEqual(len(actual[0]), 2)
        self.assertEqual(len(records), 2)
        self.assertEqual([record["event_id"][2] for record in records], [0, 4])

    def test_r14_capture_ignores_unconfirmed_right_edge_touch(self):
        hour = r14.DURATION_MS
        bars = [Bar(i * hour, 100, 101, 99, 100, 1) for i in range(3)]
        bars[2] = Bar(2 * hour, 100, 102, 98, 99, 1)
        zones = {1: Zone(1, 0, "long", 95, 105, 2)}
        frozen = _load_isolated_r14()
        expected = frozen._simulate_segment(bars, {}, zones)
        records = []
        actual = _simulate_r14_capture_segment(
            bars, {}, zones, records, "TEST", frozen)
        candidate_records = []
        candidate_trades, candidate_audit = _simulate_r46_segment(
            bars, {}, zones, candidate_records, "TEST")
        self.assertEqual(actual, expected)
        self.assertEqual(actual[1]["right_censored_setups"], 1)
        self.assertEqual(records, [])
        self.assertEqual(candidate_audit, expected[1])
        self.assertEqual(candidate_trades, [])
        self.assertEqual(candidate_records, [])

    def test_preflight_proves_data_containment_before_ledger_path(self):
        import search_crypto_r46_retest_wick_anchored_stop as r46
        order = []
        with patch.object(r46, "_assert_static_paths",
                          side_effect=lambda: order.append("static")), \
                patch.object(r46, "_assert_data_paths_contained",
                             side_effect=lambda: order.append("data")), \
                patch.object(r46, "_assert_ledger_path",
                             side_effect=lambda: order.append("ledger")):
            _assert_preflight_paths()
        self.assertEqual(order, ["static", "data", "ledger"])

    def test_right_edge_nonoverlap_window_keeps_full_24_bar_horizon(self):
        zone = Zone(0, 0, "long", 95, 105, 2)
        bars = [Bar(i * r14.DURATION_MS, 100, 102, 98, 101, 1)
                for i in range(4)]
        record = _signal_record(
            bars, zone, 3, None, None, None, "pre_entry_censored", "TEST")
        self.assertEqual(record["event_start_time"], 4 * r14.DURATION_MS)
        self.assertEqual(record["event_end_time"], 28 * r14.DURATION_MS)

    def test_future_mutation_changes_outcome_not_confirmation_identity(self):
        hour = r14.DURATION_MS
        zone = Zone(0, 0, "long", 95.0, 105.0, 2.0)
        prefix = [
            Bar(0, 100, 101, 99, 100, 1),
            Bar(hour, 100, 104, 98, 103, 1),
            Bar(2 * hour, 102, 103, 98, 102, 1),
        ]
        target_future = Bar(3 * hour, 102, 105, 100, 104, 1)
        stop_future = Bar(3 * hour, 102, 103, 97, 98, 1)
        target_records, stop_records = [], []
        _simulate_r46_segment(prefix + [target_future], {}, {0: zone},
                              target_records, "TEST")
        _simulate_r46_segment(prefix + [stop_future], {}, {0: zone},
                              stop_records, "TEST")
        self.assertEqual(target_records[0]["event_id"], stop_records[0]["event_id"])
        self.assertTrue(target_records[0]["r46_target_first"])
        self.assertFalse(stop_records[0]["r46_target_first"])


if __name__ == "__main__":
    unittest.main()
