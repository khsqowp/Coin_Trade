import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import search_crypto_r40_ob_shallow_first_retest as r40
import search_crypto_r14 as r14
from crypto import Bar, FundingEvent, Setup, Zone, simulate_trade


HOUR = r14.DURATION_MS
START = 4 * HOUR


def bars_for(depth_low=10.5):
    values = []
    for i in range(9):
        price = 12.0
        values.append(Bar(START + i * HOUR, price, price, price, price, 1.0))
    values[5] = Bar(START + 5 * HOUR, 11.0, 11.5, depth_low, 10.6, 1.0)
    values[6] = Bar(START + 6 * HOUR, 10.8, 11.0, 10.7, 10.9, 1.0)
    values[7] = Bar(START + 7 * HOUR, 10.9, 12.0, 10.8, 11.8, 1.0)
    return values


class ShallowRetestTests(unittest.TestCase):
    def test_long_depth_boundaries_and_outside(self):
        zone = Zone(4, 0, "long", 9.0, 11.0, 1.0)
        self.assertEqual(r40._depth(zone, Bar(0, 11, 11, 11, 11, 1)), 0.0)
        self.assertEqual(r40._depth(zone, Bar(0, 11, 11.5, 10.5, 11, 1)), 0.25)
        self.assertGreater(r40._depth(zone, Bar(0, 11, 11.5, 10.499, 11, 1)), 0.25)
        self.assertLess(r40._depth(zone, Bar(0, 11.1, 11.1, 11.1, 11.1, 1)), 0.0)

    def test_short_depth_boundaries_and_outside(self):
        zone = Zone(4, 0, "short", 9.0, 11.0, 1.0)
        self.assertEqual(r40._depth(zone, Bar(0, 9, 9, 9, 9, 1)), 0.0)
        self.assertEqual(r40._depth(zone, Bar(0, 9, 9.5, 9, 9.2, 1)), 0.25)
        self.assertGreater(r40._depth(zone, Bar(0, 9, 9.501, 9, 9.2, 1)), 0.25)
        self.assertLess(r40._depth(zone, Bar(0, 8.9, 8.9, 8.8, 8.85, 1)), 0.0)

    def test_invalid_width_direction_and_nonfinite_inputs_fail_closed(self):
        zero_width = Zone(4, 0, "long", 9.0, 9.0, 1.0)
        bad_zone = Zone(4, 0, "long", float("nan"), 11.0, 1.0)
        bad_direction = Zone(4, 0, "up", 9.0, 11.0, 1.0)
        bad_bar = Bar(0, 10, 9, 11, 10, 1)
        open_bar = Bar(0, 10, 11, 9, 10, 1, complete=False)
        self.assertIsNone(r40._depth(zero_width, Bar(0, 9, 9, 9, 9, 1)))
        self.assertIsNone(r40._depth(bad_zone, Bar(0, 10, 10, 10, 10, 1)))
        self.assertIsNone(r40._depth(bad_direction, Bar(0, 10, 10, 10, 10, 1)))
        self.assertIsNone(r40._depth(Zone(4, 0, "long", 9, 11, 1), bad_bar))
        self.assertIsNone(r40._depth(Zone(4, 0, "long", 9, 11, 1), open_bar))

    def test_nonfinite_width_fails_closed(self):
        zone = Zone(4, 0, "long", -1e308, 1e308, 1.0)
        self.assertIsNone(r40._depth(zone, Bar(0, 0, 0, 0, 0, 1)))

    def test_depth_uses_first_overlap_confirmation_bar_only(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        bars = bars_for(depth_low=10.5)
        barsets_1h = [("SYNTH", bars, {}, 0)]
        barsets_4h = [("SYNTH", [Bar(0, 10, 11, 9, 10, 1)], {}, 0)]
        with patch.object(r14, "r4_zones", return_value=[zone]):
            rows, depths, _audit, _gaps, _unaligned = r40._collect_matched_trades(
                barsets_1h, barsets_4h)
        key = ("SYNTH", START + 6 * HOUR, "long")
        self.assertEqual(depths[key], 0.25)
        self.assertEqual(rows[0]["depth"], 0.25)
        later_mutated = list(bars)
        later_mutated[6] = Bar(START + 6 * HOUR, 10.8, 11.0, 9.5, 10.9, 1.0)
        with patch.object(r14, "r4_zones", return_value=[zone]):
            _rows, changed_depths, *_ = r40._collect_matched_trades(
                [("SYNTH", later_mutated, {}, 0)], barsets_4h)
        self.assertEqual(changed_depths[key], depths[key])

    def test_runner_preserves_real_r14_next_open_stop_target_and_cost_path(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        bars = bars_for(depth_low=10.5)
        barsets_1h = [("SYNTH", bars, {}, 0)]
        barsets_4h = [("SYNTH", [Bar(0, 10, 11, 9, 10, 1)], {}, 0)]
        with patch.object(r14, "r4_zones", return_value=[zone]):
            rows, _depths, _audit, _gaps, _unaligned = r40._collect_matched_trades(
                barsets_1h, barsets_4h)
        self.assertEqual(len(rows), 1)
        trade = rows[0]["trade"]
        self.assertEqual(trade.setup.entry_index, 6)
        self.assertEqual(trade.exit_reason, "target")
        self.assertAlmostEqual(trade.cost_bps, 12.0, places=10)
        metrics = r40._summarize(rows, ["SYNTH"], 0, 0)
        self.assertIsNone(metrics["profit_factor"])
        self.assertTrue(metrics["profit_factor_infinite_no_losses"])

    def test_r40_collect_passes_funding_settlements_into_r14_trade(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        bars = bars_for(depth_low=10.5)
        event = FundingEvent(START + 6 * HOUR + HOUR // 2, 0.01, 10.9)
        barsets_1h = [("SYNTH", bars, {event.timestamp: event}, 0)]
        barsets_4h = [("SYNTH", [Bar(0, 10, 11, 9, 10, 1)], {}, 0)]
        with patch.object(r14, "r4_zones", return_value=[zone]):
            rows, *_ = r40._collect_matched_trades(barsets_1h, barsets_4h)
        self.assertEqual(len(rows), 1)
        self.assertIsNotNone(rows[0]["trade"].funding_return)
        self.assertLess(rows[0]["trade"].funding_return, 0)

    def test_r14_gap_through_distal_invalidates_before_first_touch(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        bars = [Bar(i * HOUR, 12, 12, 12, 12, 1) for i in range(4)]
        bars[1] = Bar(HOUR, 8.8, 9.0, 8.5, 8.7, 1)
        _trades, audit = r14._simulate_segment(bars, {}, {0: zone})
        self.assertEqual(audit["invalidated_zones"], 1)
        self.assertEqual(audit["first_touches"], 0)

    def test_r14_rejected_first_touch_zone_is_not_reused(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        bars = [Bar(i * HOUR, 12, 12, 12, 12, 1) for i in range(7)]
        bars[2] = Bar(2 * HOUR, 10.5, 10.8, 10.2, 9.9, 1)
        bars[4] = Bar(4 * HOUR, 10.5, 10.8, 10.2, 10.7, 1)
        trades, audit = r14._simulate_segment(bars, {}, {0: zone})
        self.assertEqual(audit["first_touches"], 1)
        self.assertEqual(audit["midpoint_failures"], 1)
        self.assertEqual(trades, [])

    def test_summary_separates_funding_and_daily_path_unscorable(self):
        from dataclasses import replace
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        bars = bars_for()
        trade = simulate_trade(
            bars, Setup(zone, 6, 10.8, 9.0, 11.7), funding={},
            max_holding_bars=24, bar_duration_ms=HOUR,
            funding_order_policy="adverse_only")
        row = {"trade": trade, "bars": bars, "funding": {}, "symbol": "SYNTH",
               "key": ("SYNTH", START, "long"), "depth": 0.1}
        with patch.object(r14, "trade_daily_pnl", return_value=None):
            metrics = r40._summarize([row], ["SYNTH"], 4, 4)
        self.assertEqual(metrics["funding_unscorable"], 0)
        self.assertEqual(metrics["pnl_path_unscorable"], 1)
        row["trade"] = replace(trade, net_return=None)
        metrics = r40._summarize([row], ["SYNTH"], 4, 4)
        self.assertEqual(metrics["funding_unscorable"], 1)
        self.assertEqual(metrics["pnl_path_unscorable"], 0)

    def test_matched_return_delta_is_labeled_as_accounting_identity(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        barsets_1h = [(f"SYNTH{i}", bars_for(), {}, 0) for i in range(30)]
        barsets_4h = [(f"SYNTH{i}", [Bar(0, 10, 11, 9, 10, 1)], {}, 0)
                      for i in range(30)]
        with patch.object(r14, "r4_zones", return_value=[zone]):
            result = r40._trial(barsets_1h, barsets_4h)
        self.assertEqual(result["trade_group_counts"]["accepted"], 30)
        self.assertEqual(result["matched_id_return_delta_bps"], 0.0)
        self.assertIn("accounting identity", result["detail"])

    def test_r14_setup_rejects_gap_past_zone_and_distal_invalidation(self):
        zone = Zone(4, 0, "long", 9.0, 11.0, 1.0)
        confirmation = Bar(5 * HOUR, 11, 11.5, 10.5, 10.6, 1)
        gapped = Bar(6 * HOUR, 8.8, 9.0, 8.5, 8.7, 1)
        setup, reason = r14._make_setup(zone, confirmation, gapped, 5)
        self.assertIsNone(setup)
        self.assertEqual(reason, "entry_gapped_past_zone")
        invalidated = Bar(5 * HOUR, 9.5, 10.5, 8.9, 10.2, 1)
        setup, reason = r14._make_setup(zone, invalidated, gapped, 5)
        self.assertIsNone(setup)
        self.assertEqual(reason, "invalidated")

    def test_r14_simulator_keeps_stop_first_cost_and_adverse_funding(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        bars = [
            Bar(0, 10, 10.1, 9.9, 10, 1),
            Bar(HOUR, 10, 10.1, 9.9, 10, 1),
            Bar(2 * HOUR, 10, 11, 8.8, 10, 1),
        ]
        event = FundingEvent(HOUR + HOUR // 2, 0.001, 10.0)
        trade = simulate_trade(
            bars, Setup(zone, 1, 10.0, 9.0, 10.5), funding={event.timestamp: event},
            max_holding_bars=24, bar_duration_ms=HOUR,
            funding_order_policy="adverse_only")
        self.assertEqual(trade.exit_reason, "stop")
        self.assertAlmostEqual(trade.cost_bps, 12.0, places=10)
        self.assertLess(trade.funding_return, 0)

    def test_trial_reconciles_accepted_rejected_and_paired_ids(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        one_hour = bars_for(depth_low=10.5)
        barsets_1h = [(f"S{i}", one_hour, {}, 0) for i in range(30)]
        barsets_4h = [(f"S{i}", [Bar(0, 10, 11, 9, 10, 1)], {}, 0)
                      for i in range(30)]
        with patch.object(r14, "r4_zones", return_value=[zone]):
            result = r40._trial(barsets_1h, barsets_4h)
        self.assertTrue(result["setup_groups_reconcile"])
        self.assertTrue(result["trade_groups_reconcile"])
        self.assertTrue(result["first_touch_outcomes"]["reconciles"])
        self.assertEqual(result["setup_group_counts"]["accepted"], 30)
        self.assertEqual(result["trade_group_counts"]["accepted"], 30)
        self.assertEqual(result["paired_accepted_id_coverage"], 1.0)

    def test_trial_keeps_deep_first_retests_as_rejected_matched_events(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        one_hour = bars_for(depth_low=10.4)
        barsets_1h = [(f"S{i}", one_hour, {}, 0) for i in range(30)]
        barsets_4h = [(f"S{i}", [Bar(0, 10, 11, 9, 10, 1)], {}, 0)
                      for i in range(30)]
        with patch.object(r14, "r4_zones", return_value=[zone]):
            result = r40._trial(barsets_1h, barsets_4h)
        self.assertEqual(result["setup_group_counts"]["rejected"], 30)
        self.assertEqual(result["trade_group_counts"]["rejected"], 30)
        self.assertEqual(result["paired_accepted_trade_count"], 0)
        self.assertTrue(result["setup_groups_reconcile"])
        self.assertTrue(result["trade_groups_reconcile"])
        self.assertTrue(result["first_touch_outcomes"]["reconciles"])

    def test_first_touch_without_next_bar_is_censored_and_unscorable(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        one_hour = bars_for(depth_low=10.5)[:6]
        barsets_1h = [(f"S{i}", one_hour, {}, 0) for i in range(30)]
        barsets_4h = [(f"S{i}", [Bar(0, 10, 11, 9, 10, 1)], {}, 0)
                      for i in range(30)]
        with patch.object(r14, "r4_zones", return_value=[zone]):
            result = r40._trial(barsets_1h, barsets_4h)
        self.assertEqual(result["status"], "unscorable")
        self.assertEqual(result["setup_group_counts"]["censored_before_setup"], 30)
        self.assertEqual(result["right_censored_setups"], 30)
        self.assertEqual(result["r14_audit"]["r40_censored_before_setup"], 30)
        self.assertEqual(result["r14_audit"]["r40_setup_attempts"], 0)
        self.assertEqual(result["r14_setup_population_count"], 30)
        self.assertTrue(result["first_touch_outcomes"]["reconciles"])

    def test_valid_setup_that_exits_beyond_available_bars_keeps_depth_and_censor_state(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        one_hour = bars_for(depth_low=10.5)[:7]
        barsets_1h = [(f"S{i}", one_hour, {}, 0) for i in range(30)]
        barsets_4h = [(f"S{i}", [Bar(0, 10, 11, 9, 10, 1)], {}, 0)
                      for i in range(30)]
        with patch.object(r14, "r4_zones", return_value=[zone]):
            result = r40._trial(barsets_1h, barsets_4h)
        self.assertEqual(result["setup_group_counts"]["accepted"], 30)
        self.assertEqual(result["execution_state_counts"]["censored_after_valid_setup"], 30)
        self.assertEqual(result["r14_audit"]["r40_censored_before_setup"], 0)
        self.assertEqual(result["r14_audit"]["r40_setup_created"], 30)
        self.assertEqual(result["trade_group_counts"]["accepted"], 0)
        self.assertTrue(result["setup_groups_reconcile"])

    def test_inconsistent_r14_right_censor_audit_fails_closed(self):
        zone = Zone(0, 0, "long", 9.0, 11.0, 1.0)
        one_hour = bars_for(depth_low=10.5)
        barsets_1h = [(f"S{i}", one_hour, {}, 0) for i in range(30)]
        barsets_4h = [(f"S{i}", [Bar(0, 10, 11, 9, 10, 1)], {}, 0)
                      for i in range(30)]
        original = r14._simulate_segment
        def inconsistent(*args, **kwargs):
            trades, audit = original(*args, **kwargs)
            audit["right_censored_setups"] += 1
            return trades, audit
        with patch.object(r14, "r4_zones", return_value=[zone]), \
                patch.object(r14, "_simulate_segment", side_effect=inconsistent):
            with self.assertRaisesRegex(ValueError, "independent setup/censor audit"):
                r40._trial(barsets_1h, barsets_4h)

    def _temporary_ledger(self):
        data_root = Path(os.environ["TRADING_DATA_DIR"]).resolve(strict=True)
        test_root = data_root / "cache/orderblock/r40_ledger_tests"
        test_root.mkdir(parents=True, exist_ok=True)
        return tempfile.TemporaryDirectory(dir=test_root)

    def test_ledger_lock_conflict_is_uncertain_and_never_retried(self):
        import fcntl

        with self._temporary_ledger() as directory:
            path = Path(directory) / "ledger.csv"
            path.write_text(",".join(r40.common.FIELDS) + "\n", encoding="utf-8")
            lock_fd = os.open(path, os.O_RDWR)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with patch.object(r40.common, "CSV_PATH", path), \
                        patch.object(r40.r19, "_assert_no_ledger_writer"):
                    with self.assertRaises(r40.AppendUncertainError):
                        r40._append({}, 1, "grid", "code", {}, "fingerprint")
            finally:
                os.close(lock_fd)
            self.assertEqual(path.read_text(encoding="utf-8"),
                             ",".join(r40.common.FIELDS) + "\n")

    def test_append_refuses_stale_denominator_without_writing(self):
        with self._temporary_ledger() as directory:
            path = Path(directory) / "ledger.csv"
            path.write_text(",".join(r40.common.FIELDS) + "\n", encoding="utf-8")
            with patch.object(r40.r19, "_assert_no_ledger_writer"), \
                    patch.object(r40.common, "CSV_PATH", path):
                r40._append({}, 1, "grid", "code", {}, "fingerprint")
                content = path.read_text(encoding="utf-8")
                with self.assertRaises(r40.AppendUncertainError):
                    r40._append({}, 1, "grid", "code", {}, "fingerprint")
            self.assertEqual(path.read_text(encoding="utf-8"), content)

    def test_missing_hour_splits_segments_and_does_not_bridge_touch(self):
        bars = bars_for()
        split = bars[:5] + bars[6:]
        segments, gap_count = r14._segments(split, HOUR)
        self.assertEqual(len(segments), 2)
        self.assertEqual(gap_count, 1)
        duplicated = list(bars)
        duplicated[2] = Bar(duplicated[1].timestamp, 12, 12, 12, 12, 1)
        with self.assertRaises(ValueError):
            r14._segments(duplicated, HOUR)

    def test_data_root_rejects_missing_or_wrong_environment(self):
        old = os.environ.get("TRADING_DATA_DIR")
        try:
            os.environ.pop("TRADING_DATA_DIR", None)
            with self.assertRaises(RuntimeError):
                r40._configured_data_root()
            os.environ["TRADING_DATA_DIR"] = "/not-used"
            with self.assertRaises(RuntimeError):
                r40._configured_data_root()
            os.environ["TRADING_DATA_DIR"] = "/Users/user/CODE/Coin_Trade/trading_data"
            self.assertEqual(str(r40._configured_data_root()),
                             "/Users/user/CODE/Coin_Trade/trading_data")
            os.environ.pop("R40_REVIEWED_CODE_SHA256", None)
            with self.assertRaises(RuntimeError):
                r40._assert_reviewed_code_hash()
            with patch.dict(os.environ, {"R40_REVIEWED_CODE_SHA256": r40._code_hash()}):
                r40._assert_reviewed_code_hash()
            with patch.dict(os.environ, {"R40_REVIEWED_CODE_SHA256": "0" * 64}):
                with self.assertRaises(RuntimeError):
                    r40._assert_reviewed_code_hash()
        finally:
            if old is None:
                os.environ.pop("TRADING_DATA_DIR", None)
            else:
                os.environ["TRADING_DATA_DIR"] = old

    def test_preflight_uses_read_only_r29_split_manifest_guard(self):
        with patch.dict(os.environ, {"R40_REVIEWED_CODE_SHA256": r40._code_hash()}), \
                patch.object(r40.r19, "_assert_no_ledger_writer"), \
                patch.object(r40, "_ledger_rows", return_value=[{}] * r40.EXPECTED_ROWS), \
                patch.object(r40.shutil, "disk_usage",
                             return_value=SimpleNamespace(free=r40.MIN_FREE_BYTES)), \
                patch.object(r40.r29, "_split_cache_state",
                             return_value=(r40.EXPECTED_SPLIT_SHA, 123)), \
                patch.object(r40, "_metadata_usable", return_value={f"S{i}" for i in range(30)}) as metadata:
            rows, split, _mtime, symbols = r40._preflight(
                r40.Path("/Users/user/CODE/Coin_Trade/trading_data"))
        self.assertEqual(rows, r40.EXPECTED_ROWS)
        self.assertEqual(split, r40.EXPECTED_SPLIT_SHA)
        self.assertEqual(len(symbols), 30)
        metadata.assert_called_once()


if __name__ == "__main__":
    unittest.main()
