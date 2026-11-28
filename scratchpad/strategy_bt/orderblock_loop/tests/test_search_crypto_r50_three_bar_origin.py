"""Synthetic-only tests for R50's bounded data and order-block rules."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

import search_crypto_r50_three_bar_origin as r50
from crypto import Bar, FundingEvent, Setup, Trade, Zone


def _bar(ts: int, open_: float = 10.0, high: float = 10.3,
         low: float = 9.7, close: float = 10.0, volume: float = 1.0) -> Bar:
    return Bar(ts, open_, high, low, close, volume, True)


def _simulation_bars(count: int, *, both_barriers: bool = False) -> list[Bar]:
    bars = [_bar(i * r50.HOUR_MS) for i in range(count)]
    bars[1] = _bar(r50.HOUR_MS, 10.0, 10.6, 9.2, 10.6)
    if count > 2:
        bars[2] = _bar(2 * r50.HOUR_MS, 10.0, 10.2, 9.8, 10.0)
    if both_barriers and count > 3:
        bars[3] = _bar(3 * r50.HOUR_MS, 10.0, 10.7, 8.7, 10.0)
    return bars


class R50SyntheticTests(unittest.TestCase):
    def test_repository_root_is_coin_trade_checkout(self) -> None:
        self.assertEqual(r50.REPO, Path(__file__).resolve().parents[4])

    def test_fixed_months_end_at_cutoff_month(self) -> None:
        self.assertEqual(len(r50.MONTHS), 53)
        self.assertEqual(r50.MONTHS[0], "2022-01")
        self.assertEqual(r50.MONTHS[-1], "2026-05")
        paths = r50._month_paths("um_klines_1m", "BTCUSDT")
        self.assertEqual(len(paths), 53)
        self.assertTrue(paths[-1].endswith("/2026-05.parquet"))
        self.assertTrue(all("2026-06" not in path for path in paths))


    def test_minute_aggregation_requires_exact_consecutive_rows(self) -> None:
        start = r50.DATA_START_MS
        frame = pd.DataFrame({
            "open_time": list(range(start, start + r50.HOUR_MS, r50.MINUTE_MS)),
            "open": [10.0] * 60, "high": [11.0] * 60, "low": [9.0] * 60,
            "close": [10.5] * 60, "volume": [2.0] * 60,
        })
        bars, incomplete, gaps = r50._aggregate_minutes(frame, r50.HOUR_MS)
        self.assertEqual(len(bars), 1)
        self.assertEqual((bars[0].open, bars[0].high, bars[0].low,
                          bars[0].close, bars[0].volume),
                         (10.0, 11.0, 9.0, 10.5, 120.0))
        self.assertEqual(incomplete, 0)
        self.assertEqual(gaps, 0)
        missing = frame.drop(index=15).reset_index(drop=True)
        bars, incomplete, _ = r50._aggregate_minutes(missing, r50.HOUR_MS)
        self.assertEqual(bars, [])
        self.assertEqual(incomplete, 1)

    def test_monthly_symbol_reader_uses_manifest_key_and_bounded_rows(self) -> None:
        start = r50.DATA_START_MS
        frame = pd.DataFrame({
            "open_time": list(range(start, start + r50.HOUR_MS, r50.MINUTE_MS)),
            "open": [10.0] * 60, "high": [10.5] * 60, "low": [9.5] * 60,
            "close": [10.1] * 60, "volume": [1.0] * 60,
        })
        rel = "binance/um_klines_1m/BTCUSDT/2022-01.parquet"
        with patch.object(r50, "MONTHS", ("2022-01",)), \
             patch.object(r50, "require_within_trading_data", side_effect=lambda p: Path(p)), \
             patch.object(r50.pd, "read_parquet", return_value=frame.copy()) as read:
            one, four, fallback, stats = r50._read_symbol_bars(
                Path("/repo/trading_data"), "BTCUSDT", {rel: {"rows": "60"}}, set())
        self.assertEqual(read.call_count, 1)
        self.assertEqual(len(one), 1)
        self.assertEqual(len(four), 0)
        self.assertEqual(fallback, {})
        self.assertEqual(stats["price_rows"], 60)
        self.assertEqual(read.call_args.kwargs["filters"][1],
                         ("open_time", "<", r50.CUTOFF_MS))

    def test_funding_reader_selects_only_frozen_month_and_cutoff(self) -> None:
        frame = pd.DataFrame({
            "calc_time": [r50.CUTOFF_MS - r50.HOUR_MS],
            "last_funding_rate": [0.001], "funding_interval_hours": [8],
        })
        rel = "binance/um_fundingRate/BTCUSDT/2026-05.parquet"
        with patch.object(r50, "MONTHS", ("2026-05",)), \
             patch.object(r50, "require_within_trading_data", side_effect=lambda p: Path(p)), \
             patch.object(r50.pd, "read_parquet", return_value=frame) as read:
            rows = r50._read_funding(Path("/repo/trading_data"), "BTCUSDT",
                                     {rel: {"rows": "2"}})
        self.assertEqual(rows, [(r50.CUTOFF_MS - r50.HOUR_MS, 0.001, 8)])
        self.assertTrue(str(read.call_args.args[0]).endswith("/2026-05.parquet"))
        self.assertEqual(read.call_args.kwargs["filters"],
                         [("calc_time", "<", r50.CUTOFF_MS)])

        rogue = frame.copy()
        rogue.loc[0, "calc_time"] = r50.CUTOFF_MS
        with patch.object(r50, "MONTHS", ("2026-05",)), \
             patch.object(r50, "require_within_trading_data", side_effect=lambda p: Path(p)), \
             patch.object(r50.pd, "read_parquet", return_value=rogue):
            with self.assertRaisesRegex(ValueError, "cutoff-or-later"):
                r50._read_funding(Path("/repo/trading_data"), "BTCUSDT",
                                  {rel: {"rows": "2"}})

    def test_mark_reader_uses_prior_minute_and_fallback_is_labeled(self) -> None:
        settlement = r50.CUTOFF_MS - r50.HOUR_MS
        prior_minute = settlement - r50.MINUTE_MS

        class FakeTable:
            def __getitem__(self, key):
                return SimpleNamespace(to_pylist=lambda: {
                    "open_time": [prior_minute], "close": [100.0]
                }[key])

        class FakeDataset:
            def to_table(self, **kwargs):
                self.kwargs = kwargs
                return FakeTable()

        fake_dataset = FakeDataset()
        rel = "binance/um_markPriceKlines_1m/BTCUSDT/2026-05.parquet"
        with patch.object(r50, "MONTHS", ("2026-05",)), \
             patch.object(r50, "require_within_trading_data", side_effect=lambda p: Path(p)), \
             patch.object(r50.ds, "dataset", return_value=fake_dataset) as dataset:
            marks, wanted = r50._read_marks(
                Path("/repo/trading_data"), "BTCUSDT", {rel: {"rows": "1"}},
                [(settlement, 0.001, 8)])
        self.assertEqual(marks, {prior_minute: 100.0})
        self.assertEqual(wanted, {prior_minute})
        self.assertTrue(str(dataset.call_args.args[0]).endswith("/2026-05.parquet"))
        actual, proxy, count = r50._make_funding_maps(
            [(settlement, 0.001, 8)], {}, {prior_minute: 99.0})
        self.assertIsNone(actual[settlement].mark_price)
        self.assertEqual(proxy[settlement].mark_price, 99.0)
        self.assertTrue(proxy[settlement].used_candle_close_fallback)
        self.assertEqual(count, 1)

    def test_month_boundary_fragments_are_not_joined_into_bars(self) -> None:
        month_boundary = int(pd.Timestamp("2022-02-01T00:00:00Z").timestamp() * 1000)
        january = pd.DataFrame({
            "open_time": list(range(month_boundary - 30 * r50.MINUTE_MS,
                                     month_boundary, r50.MINUTE_MS)),
            "open": [10.0] * 30, "high": [10.2] * 30, "low": [9.8] * 30,
            "close": [10.0] * 30, "volume": [1.0] * 30,
        })
        february = pd.DataFrame({
            "open_time": list(range(month_boundary,
                                     month_boundary + 30 * r50.MINUTE_MS, r50.MINUTE_MS)),
            "open": [10.0] * 30, "high": [10.2] * 30, "low": [9.8] * 30,
            "close": [10.0] * 30, "volume": [1.0] * 30,
        })
        jan_bars, jan_bad, _ = r50._aggregate_minutes(january, r50.HOUR_MS)
        feb_bars, feb_bad, _ = r50._aggregate_minutes(february, r50.HOUR_MS)
        self.assertEqual((jan_bars, feb_bars), ([], []))
        self.assertEqual(jan_bad + feb_bad, 2)

    def test_four_hour_aggregation_requires_all_240_minutes(self) -> None:
        start = r50.DATA_START_MS
        frame = pd.DataFrame({
            "open_time": list(range(start, start + r50.FOUR_HOUR_MS, r50.MINUTE_MS)),
            "open": [10.0] * 240, "high": [11.0] * 240, "low": [9.0] * 240,
            "close": [10.5] * 240, "volume": [2.0] * 240,
        })
        bars, incomplete, gaps = r50._aggregate_minutes(frame, r50.FOUR_HOUR_MS)
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars[0].volume, 480.0)
        self.assertEqual((incomplete, gaps), (0, 0))

    def test_bos_appears_only_after_confirmed_break_close(self) -> None:
        bars = [_bar(i * r50.FOUR_HOUR_MS, 10.0, 10.5, 9.5, 10.1)
                for i in range(27)]
        bars[22] = _bar(bars[22].timestamp, 10.0, 12.0, 9.0, 10.0)
        bars[24] = _bar(bars[24].timestamp, 10.0, 10.5, 9.5, 9.9)
        bars[26] = _bar(bars[26].timestamp, 12.0, 13.2, 11.8, 13.0)
        before_break_close = r50.r4_zones(bars[:26], "bos_origin")
        after_break_close = r50.r4_zones(bars, "bos_origin")
        self.assertEqual(before_break_close, [])
        self.assertTrue(any(zone.signal_index == 26 for zone in after_break_close))
        mutated_future = copy.deepcopy(bars)
        mutated_future.append(_bar(27 * r50.FOUR_HOUR_MS, 1.0, 1000.0, 0.5, 900.0))
        mutated_zones = r50.r4_zones(mutated_future, "bos_origin")
        earlier = [zone for zone in mutated_zones if zone.signal_index <= 26]
        self.assertEqual(earlier, after_break_close)

    def test_simulation_period_excludes_bars_after_train_end(self) -> None:
        start = r50.DATA_START_MS
        bars1 = [_bar(start + i * r50.HOUR_MS) for i in range(6)]
        bars4 = [_bar(start + i * r50.FOUR_HOUR_MS) for i in range(2)]
        zone = r50.ZoneEvent(0, "long", 9.0, 11.0, 1.0, f"BTCUSDT|{start}|long", start, start)
        captured = []

        def fake_simulate(bars, *args, **kwargs):
            captured.extend(bar.timestamp for bar in bars)
            return [], {}

        with patch.object(r50, "_segments", side_effect=[[bars1], [bars4]]), \
             patch.object(r50, "_bos_variants", return_value=([zone], [zone], [zone], {})), \
             patch.object(r50, "_simulate_segment", side_effect=fake_simulate):
            r50._simulate_variant("BTCUSDT", bars1, bars4, {}, {}, start,
                                  start + 3 * r50.HOUR_MS, "A")
        self.assertEqual(captured, [start, start + r50.HOUR_MS, start + 2 * r50.HOUR_MS])

    def test_zone_variants_share_bos_and_require_exact_activation_alignment(self) -> None:
        bars1 = [_bar(i * r50.HOUR_MS) for i in range(9)]
        bars4 = [_bar(i * r50.FOUR_HOUR_MS) for i in range(3)]
        start = bars4[0].timestamp
        variants = [
            r50.ZoneEvent(0, "long", 9.0, 11.0, 1.0, f"BTCUSDT|{start}|long", 0, 0),
            r50.ZoneEvent(0, "long", 9.0, 11.0, 1.0, f"BTCUSDT|{start}|long", 0, 0),
            r50.ZoneEvent(0, "long", 8.0, 12.0, 1.0, f"BTCUSDT|{start}|long", 0, 0),
        ]
        captured = {}

        def fake_simulate(bars, actual, proxy, zones, **kwargs):
            captured[kwargs.get("variant", "mapped")] = zones
            return [], {}

        def collect(bars, actual, proxy, zones, **kwargs):
            captured["activation_indices"] = sorted(zones)
            return [], {}

        with patch.object(r50, "_segments", side_effect=[[bars1], [bars4]]), \
             patch.object(r50, "_bos_variants", return_value=(variants[0:1], variants[1:2],
                                                                variants[2:3], {})), \
             patch.object(r50, "_simulate_segment", side_effect=collect):
            r50._simulate_variant("BTCUSDT", bars1, bars4, {}, {}, 0,
                                  9 * r50.HOUR_MS, "C")
        self.assertEqual(captured["activation_indices"], [4])
        self.assertEqual(variants[0].bos_id, variants[1].bos_id)
        self.assertEqual(variants[1].bos_id, variants[2].bos_id)

        shifted = [_bar(i * r50.HOUR_MS + r50.MINUTE_MS) for i in range(9)]
        with patch.object(r50, "_segments", side_effect=[[shifted], [bars4]]), \
             patch.object(r50, "_bos_variants", return_value=(variants[0:1], variants[1:2],
                                                                variants[2:3], {})), \
             patch.object(r50, "_simulate_segment", side_effect=collect):
            _, audit = r50._simulate_variant("BTCUSDT", shifted, bars4, {}, {}, 0,
                                            9 * r50.HOUR_MS, "C")
        self.assertEqual(audit["unaligned_zones"], 1)

    def test_zones_observed_during_position_are_dropped_through_exit(self) -> None:
        bars = _simulation_bars(8)
        first = r50.ZoneEvent(0, "long", 9.0, 11.0, 1.0, "BTCUSDT|0|long", 0, 0)
        later = r50.ZoneEvent(3, "short", 9.0, 11.0, 1.0, "BTCUSDT|3|short", 3, 3)
        trade = r50.Trade(Setup(Zone(0, 0, "long", 9.0, 11.0, 1.0), 1, 10.0, 9.0, 10.5),
                          4, 10.5, "target", 0.05, 0.0, 12.0, 0.0488)
        with patch.object(r50, "simulate_trade", return_value=trade):
            events, audit = r50._simulate_segment(
                bars, {}, {}, {0: first, 2: later, 3: later})
        self.assertEqual(len(events), 1)
        self.assertEqual(audit["superseding_zones_dropped"], 2)

    def test_failed_first_touch_consumes_zone_and_invalidation_precedes_touch(self) -> None:
        failed = _simulation_bars(8)
        failed[1] = _bar(r50.HOUR_MS, 10.0, 10.1, 9.2, 9.8)
        zone = r50.ZoneEvent(0, "long", 9.0, 11.0, 1.0, "BTCUSDT|0|long", 0, 0)
        events, audit = r50._simulate_segment(failed, {}, {}, {0: zone})
        self.assertEqual(events, [])
        self.assertEqual(audit["first_touches"], 1)
        self.assertEqual(audit["midpoint_failures"], 1)

        invalidated = _simulation_bars(8)
        invalidated[1] = _bar(r50.HOUR_MS, 10.0, 10.7, 9.0, 10.6)
        events, audit = r50._simulate_segment(invalidated, {}, {}, {0: zone})
        self.assertEqual(events, [])
        self.assertEqual(audit["invalidated_zones"], 1)
        self.assertEqual(audit["first_touches"], 0)

    def test_zone_expires_after_24_bars_without_touch(self) -> None:
        bars = [_bar(i * r50.HOUR_MS, 12.0, 12.3, 11.7, 12.0) for i in range(27)]
        zone = r50.ZoneEvent(0, "long", 9.0, 11.0, 1.0, "BTCUSDT|0|long", 0, 0)
        events, audit = r50._simulate_segment(bars, {}, {}, {0: zone})
        self.assertEqual(events, [])
        self.assertEqual(audit["expired_zones"], 1)

    def test_double_cost_stress_and_one_bar_delay_are_applied(self) -> None:
        bars = _simulation_bars(32)
        bars[2] = _bar(2 * r50.HOUR_MS, 10.0, 10.7, 9.8, 10.6)
        zone = r50.ZoneEvent(0, "long", 9.0, 11.0, 1.0, "BTCUSDT|0|long", 0, 0)
        base, _ = r50._simulate_segment(bars, {}, {}, {0: zone}, fee=4.0, slip=2.0)
        stress, _ = r50._simulate_segment(bars, {}, {}, {0: zone}, fee=8.0, slip=4.0)
        delayed, _ = r50._simulate_segment(bars, {}, {}, {0: zone}, delay=1)
        self.assertEqual(base[0]["exit_reason"], "target")
        self.assertAlmostEqual(base[0]["net_actual"] - stress[0]["net_actual"], 0.0012)
        self.assertEqual(delayed[0]["entry_ms"], 3 * r50.HOUR_MS)

    def test_setup_uses_next_open_and_rejects_gap_through_zone(self) -> None:
        zone = r50.ZoneEvent(0, "long", 9.0, 11.0, 1.0, "BTCUSDT|0|long", 0, 0)
        bars = _simulation_bars(8)
        setup, reason = r50._setup(zone, bars, 1)
        self.assertEqual(reason, "setup")
        self.assertEqual(setup.entry_index, 2)
        self.assertEqual(setup.entry_price, bars[2].open)
        delayed, delayed_reason = r50._setup(zone, bars, 1, delay_bars=1)
        self.assertEqual(delayed_reason, "setup")
        self.assertEqual(delayed.entry_index, 3)
        self.assertEqual(delayed.entry_price, bars[3].open)
        bars[2] = _bar(2 * r50.HOUR_MS, 8.8, 9.1, 8.5, 8.9)
        setup, reason = r50._setup(zone, bars, 1)
        self.assertIsNone(setup)
        self.assertEqual(reason, "entry_gapped_past_zone")

    def test_completed_time_exit_is_explicitly_recorded(self) -> None:
        bars = _simulation_bars(30)
        zone = r50.ZoneEvent(0, "long", 9.0, 11.0, 1.0, "BTCUSDT|0|long", 0, 0)
        events, _ = r50._simulate_segment(bars, {}, {}, {0: zone})
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["status"], "completed")
        self.assertEqual(events[0]["exit_reason"], "time")

    def test_multi_interval_funding_gap_fails_closed_for_trade_after_first_gap(self) -> None:
        rows = [(0, 0.001, 8), (24 * r50.HOUR_MS, 0.001, 8)]
        with patch.object(r50, "CUTOFF_MS", 32 * r50.HOUR_MS):
            missing = r50._funding_gaps(rows)
            self.assertEqual(missing, [8 * r50.HOUR_MS, 16 * r50.HOUR_MS])
            actual, proxy, _ = r50._make_funding_maps(rows, {}, {})
        bars = [_bar(i * r50.HOUR_MS, 10.0, 10.3, 9.7, 10.1) for i in range(40)]
        zone = r50.ZoneEvent(7, "long", 9.0, 11.0, 1.0, "BTCUSDT|7|long", 0, 0)
        events, audit = r50._simulate_segment(bars, actual, proxy, {7: zone})
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["status"], "completed")
        self.assertIsNone(events[0]["net_actual"])
        self.assertEqual(audit["funding_unscorable_trades"], 1)

    def test_existing_result_blocks_one_shot_claim_before_any_input_read(self) -> None:
        with patch.object(r50, "require_within_trading_data", side_effect=lambda p: Path(p)), \
             patch.object(Path, "exists", return_value=True), \
             patch.object(r50, "create_exclusive_data_file") as create_file:
            with self.assertRaises(FileExistsError):
                r50._claim_one_shot(Path("/repo/trading_data"))
        create_file.assert_not_called()


    def test_three_bar_origin_is_exact_span_and_future_invariant(self) -> None:
        start = r50.DATA_START_MS
        bars = [_bar(start + i * r50.FOUR_HOUR_MS) for i in range(26)]
        bars[20] = _bar(bars[20].timestamp, 11.0, 11.5, 9.0, 9.5)
        bars[21] = _bar(bars[21].timestamp, 10.5, 11.0, 8.8, 9.2)
        bars[22] = _bar(bars[22].timestamp, 10.1, 10.7, 8.7, 9.4)
        bos = Zone(23, 22, "long", bars[22].low, bars[22].high, 1.0)
        zone, reason = r50._three_bar_zone(bars, bos, "BTCUSDT")
        self.assertEqual(reason, "eligible")
        self.assertIsNotNone(zone)
        self.assertEqual(zone.origin_start_ms, bars[20].timestamp)
        self.assertEqual(zone.origin_end_ms, bars[22].timestamp)
        self.assertEqual(zone.low, 8.7)
        self.assertEqual(zone.high, 11.5)
        mutated = copy.deepcopy(bars)
        mutated[25] = _bar(mutated[25].timestamp, 1.0, 1000.0, 0.5, 900.0)
        future_zone, future_reason = r50._three_bar_zone(mutated, bos, "BTCUSDT")
        self.assertEqual(future_reason, "eligible")
        self.assertEqual(future_zone, zone)


    def test_three_bar_origin_rejects_doji_and_gap(self) -> None:
        start = r50.DATA_START_MS
        bars = [_bar(start + i * r50.FOUR_HOUR_MS) for i in range(26)]
        for i in (20, 21, 22):
            bars[i] = _bar(bars[i].timestamp, 11.0, 11.5, 9.0, 9.5)
        zone = Zone(23, 22, "long", 9.0, 11.5, 1.0)
        bars[21] = _bar(bars[21].timestamp, 10.0, 10.5, 9.5, 10.0)
        result, reason = r50._three_bar_zone(bars, zone, "BTCUSDT")
        self.assertIsNone(result)
        self.assertEqual(reason, "not_three_opposite_bars")
        bars[21] = _bar(bars[21].timestamp, 11.0, 11.5, 9.0, 9.5)
        bars[21] = Bar(bars[21].timestamp + r50.MINUTE_MS,
                       bars[21].open, bars[21].high, bars[21].low, bars[21].close,
                       bars[21].volume, True)
        result, reason = r50._three_bar_zone(bars, zone, "BTCUSDT")
        self.assertIsNone(result)
        self.assertEqual(reason, "pre_bos_gap")


    def test_same_bar_stop_and_target_tie_is_stop_first_and_funding_unscorable_stays_in_m2(self) -> None:
        bars = _simulation_bars(8, both_barriers=True)
        zone = r50.ZoneEvent(0, "long", 9.0, 11.0, 1.0, "BTCUSDT|0|long", 0, 0)
        gap = FundingEvent(2 * r50.HOUR_MS, 0.001, None, coverage_gap=True)
        events, audit = r50._simulate_segment(
            bars, {gap.timestamp: gap}, {gap.timestamp: gap}, {0: zone})
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["m2"], 0)
        self.assertEqual(events[0]["exit_reason"], "stop")
        self.assertIsNone(events[0]["net_actual"])
        self.assertEqual(audit["funding_unscorable_trades"], 1)


    def test_entered_censored_trade_counts_as_m2_failure(self) -> None:
        bars = _simulation_bars(26)
        zone = r50.ZoneEvent(0, "long", 9.0, 11.0, 1.0, "BTCUSDT|0|long", 0, 0)
        events, audit = r50._simulate_segment(bars, {}, {}, {0: zone})
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["status"], "right_censored")
        self.assertEqual(events[0]["m2"], 0)
        self.assertEqual(audit["right_censored_trades"], 1)
        summary = r50._metric_summary(events, audit)
        self.assertEqual(summary["m2_n"], 1)
        self.assertEqual(summary["m2_hits"], 0)

    def test_all_winner_profit_factor_serializes_as_explicit_unbounded_value(self) -> None:
        event = {"m2": 1, "net_actual": 0.01, "net_proxy": 0.01}
        summary = r50._metric_summary([event], {})
        self.assertEqual(summary["actual_mark_pf"], "unbounded_no_losses")
        self.assertEqual(summary["proxy_inclusive_pf"], "unbounded_no_losses")
        json.dumps(summary, allow_nan=False)

    def test_unbounded_profit_factor_cannot_pass_fixed_screen(self) -> None:
        events = [{"m2": 1, "net_actual": 0.02, "net_proxy": 0.02}
                  for _ in range(200)]
        summary = r50._metric_summary(events, {})
        screen = summary["fixed_exploratory_screen"]
        self.assertTrue(screen["m2_screen_pass"])
        self.assertTrue(screen["actual_mark_net_sample_pass"])
        self.assertTrue(screen["actual_mark_ev_pass"])
        self.assertFalse(screen["actual_mark_pf_pass"])
        self.assertFalse(screen["actual_mark_net_screen_pass"])


    def test_month_block_bootstrap_is_deterministic(self) -> None:
        events = {
            "A": [{"entry_ms": r50.OOS_START_MS + i * 30 * 86_400_000,
                   "m2": i % 2, "net_actual": 0.001} for i in range(4)],
            "B": [{"entry_ms": r50.OOS_START_MS + i * 30 * 86_400_000,
                   "m2": 0, "net_actual": -0.001} for i in range(4)],
            "C": [{"entry_ms": r50.OOS_START_MS + i * 30 * 86_400_000,
                   "m2": 1, "net_actual": 0.002} for i in range(4)],
        }
        first = r50._month_block_bootstrap(events, replicates=10_000, seed=17)
        second = r50._month_block_bootstrap(events, replicates=10_000, seed=17)
        self.assertEqual(first, second)

    def test_year_symbol_and_regime_summaries_are_assigned(self) -> None:
        ts = int(pd.Timestamp("2024-10-01T00:00:00Z").timestamp() * 1000)
        event = {"entry_ms": ts, "signal_ms": 100, "symbol": "BTCUSDT",
                 "m2": 1, "net_actual": 0.002}
        summaries = {"C": {}}
        r50._attach_year_symbol_regime(summaries, {"C": [event]}, {100: "up"})
        groups = summaries["C"]["by_symbol_year_regime"]
        self.assertEqual(groups["symbol:BTCUSDT"]["n"], 1)
        self.assertEqual(groups["year:2024"]["m2"], 1.0)
        self.assertEqual(groups["btc_4h_ema200:up"]["actual_mark_net_n"], 1)


if __name__ == "__main__":
    unittest.main()
