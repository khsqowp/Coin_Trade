"""Synthetic FX7 regressions. No market data is loaded."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import ba1_panel
import ba2_eval
import ba2_smoke_run
from ba2_loaders import compute_pit_liquidity_mask, make_synthetic_coin_panel
import ba3_run
import ba4_registry
from ba4_test import synthetic_us
from sa7_audit import boundary
from sa8_audit import _make_coin_panel_with_late_listing_and_gap
from research_paths import require_within_trading_data


class FX7(unittest.TestCase):
    def test_zip_comment_reads_no_price(self):
        with TemporaryDirectory(dir=require_within_trading_data(Path("cache"))) as tmp:
            for label, date in (("holdout", 1699228800001), ("sealed", 1780272000000)):
                with self.subTest(label=label):
                    self.assertEqual(boundary(Path(tmp), label, date, True)["price_bytes_returned"], 0)

    def test_invalid_null_p_is_rejected_before_correction(self):
        floor = 1 / 1001
        row = dict(market="coin", status="OK", universe_mode="with_delisted", metrics={}, null_stats=dict(
            null_skipped=False, n_shifts=1000, n_unique_sampled_shifts=1000,
            n_unique_possible_shifts=1200, null_resolution_warning=False,
            min_achievable_p=floor, emp_p_sharpe=floor, emp_p_net=floor))
        for key, value in (("emp_p_net", 0.), ("emp_p_sharpe", float("nan")),
                           ("emp_p_sharpe", 1.1), ("min_achievable_p", floor / 2),
                           ("n_unique_sampled_shifts", 1001)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                altered = deepcopy(row)
                altered["null_stats"][key] = value
                ba2_smoke_run.apply_batch_post_processing([altered])
        self.assertEqual(ba2_smoke_run.apply_batch_post_processing([row]), 1)
        self.assertTrue(row["post_processing"]["null_pass"])

    def test_inactive_coin_features_are_invariant(self):
        clean = _make_coin_panel_with_late_listing_and_gap()
        dummy = _make_coin_panel_with_late_listing_and_gap(dummy_inactive=True)
        for spec in (p for p in ba4_registry.NEW_PLUGINS if p.market == "coin"):
            days = np.arange(spec.warmup, clean.n_complete, spec.step_fn(spec.default_params))
            with self.subTest(plugin=spec.name):
                np.testing.assert_array_equal(spec.weights_fn(clean, days, spec.default_params),
                                              spec.weights_fn(dummy, days, spec.default_params))

    def test_ba1_preserves_late_listing_and_gap_in_ba4_signal_history(self):
        source = _make_coin_panel_with_late_listing_and_gap()
        panel = ba1_panel.from_ba2_coin_panel(source)
        source.eligible[:] = compute_pit_liquidity_mask(
            source.qvol_eff, source.closes[:-1], source.tradable[:-1],
            min_qvol_usd=source.min_qvol_usd, delist_day=source.delist_day)
        for spec in (p for p in ba4_registry.NEW_PLUGINS if p.market == "coin"):
            with self.subTest(plugin=spec.name):
                days, weights = ba1_panel.registered_targets(
                    panel, spec, spec.default_params, source.min_qvol_usd, source.symbols)
                np.testing.assert_array_equal(weights, spec.weights_fn(source, days, spec.default_params))

    def test_ba1_ba2_late_listing_final_nav_parity(self):
        source = _make_coin_panel_with_late_listing_and_gap(300)
        panel = ba1_panel.from_ba2_coin_panel(source)
        spec = ba4_registry.get_plugin("ba4_coin_vol_breakout")
        days, weights = ba1_panel.registered_targets(
            panel, spec, dict(lb=21, k=2, rebal_step=5), source.min_qvol_usd, source.symbols)
        engine = ba1_panel.Execution(panel, "crypto", .0006, 1, panel.symbols)
        ba1_nav = engine.run(days, weights)
        ba2_nav = ba2_eval.simulate_coin_weights(source, days, weights)["nav"]
        self.assertAlmostEqual(ba1_nav[-1], ba2_nav[-1], places=12)

    def test_failed_shift_counts_against_both_tails(self):
        panel = make_synthetic_coin_panel(n_days=125)
        days = np.arange(25, 124)
        weights = np.zeros((len(days), panel.n_symbols))
        observed = dict(failed=False, metrics=dict(net_return=.2, sharpe=2.))
        failed = np.array([True, False, False])
        with patch.object(ba2_eval, "simulate_coin_weights", return_value=observed), patch.object(
            ba2_eval, "_simulate_coin_batch", return_value=(np.ones((126, 3)), failed)
        ):
            result = ba2_eval.circular_shift_null_coin(panel, days, weights, n_shifts=3)
        self.assertEqual(result["emp_p_net"], .5)
        self.assertEqual(result["emp_p_sharpe"], .5)
        self.assertEqual(result["n_failed_shifts"], 1)

    def test_funding_change_long_and_short_directions(self):
        panel = make_synthetic_coin_panel(n_days=125, n_survivors=6, n_delisted=2)
        spec = ba4_registry.get_plugin("ba4_coin_funding_change")
        panel.eligible[:] = False
        panel.eligible[:, :6] = True
        panel.funding[:] = 1e-6 * np.arange(panel.n_complete)[:, None] * np.arange(panel.n_symbols)
        w, = spec.weights_fn(panel, np.array([100]), dict(lb=10, k=1, rebal_step=1))
        expected = np.zeros(panel.n_symbols)
        expected[0], expected[5] = .5, -.5
        np.testing.assert_array_equal(w, expected)
        from ba4_signals import ranked_weights

        def reversed_signal(feature, days, params, score, **kwargs):
            return ranked_weights(feature, days, params, lambda f, n: -score(f, n), **kwargs)

        with patch.object(ba4_registry, "ranked_weights", side_effect=reversed_signal):
            flipped, = spec.weights_fn(panel, np.array([100]), dict(lb=10, k=1, rebal_step=1))
        np.testing.assert_array_equal(flipped, -expected)

    def test_ineligible_ief_cannot_receive_cash_sleeve(self):
        from dataclasses import replace

        source = synthetic_us()
        idx = source.symbols.index("IEF")
        eligible = np.ones(source.adj_closes.shape, dtype=bool)
        eligible[:, idx] = False
        panel = replace(source, eligible=eligible)
        for spec in (p for p in ba4_registry.NEW_PLUGINS if p.market == "us_etf"):
            days = np.arange(spec.warmup, panel.n_complete)
            with self.subTest(plugin=spec.name):
                weights = spec.weights_fn(panel, days, spec.default_params)
                np.testing.assert_array_equal(weights[:, idx], 0.)

    def test_ba1_identity_pins_ba4_and_keeps_btc_reference(self):
        with patch.object(ba1_panel, "checksum", side_effect=lambda p: p.name) as checksum:
            ba1_panel.batch_identity({"families": {"ba4_coin_btc_rotation": {}}})
        self.assertTrue({"ba4_registry.py", "ba4_signals.py"} <=
                        {call.args[0].name for call in checksum.call_args_list})
        self.assertIn("ba4_coin_btc_rotation", ba1_panel.BTC_REFERENCE_PLUGINS)

    def test_ba3_registered_uses_1000_distinct_offsets(self):
        panel = ba3_run.synthetic("coin", days=1100, n=4)
        days = np.arange(40, 1098, 21)
        weights = np.full_like(panel.opens, np.nan)
        weights[days] = .25
        null = ba3_run.registered_null(panel, weights, days, .001, 1,
                                      dict(net_return=.1, sharpe=1.), 252, 12345)
        self.assertEqual(null["unique_offsets"], 1000)
        self.assertFalse(null["null_resolution_warning"])

    def test_ba3_coin_grid_accepts_long_only(self):
        spec = ba4_registry.get_plugin("ba4_coin_vol_breakout")
        source = _make_coin_panel_with_late_listing_and_gap()
        arrays = ba3_run.coin_snapshot_arrays(source)
        arrays["symbols"] = tuple(arrays["symbols"])
        signal_fields = {name: arrays.pop(name) for name in ba3_run.COIN_SIGNAL_FIELDS}
        panel = ba3_run.Panel("coin", min_qvol_usd=source.min_qvol_usd,
                              signal_fields=signal_fields, **arrays).validate()
        rows = list(ba3_run.registered_grid(panel, {spec.name: {
            key: [value] for key, value in spec.default_params.items()
        }}))
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(row["status"] == "OK" for row in rows))

    def test_ba3_resolves_ba4_us(self):
        spec = ba4_registry.list_plugins("us_etf")[-1]
        source = synthetic_us()
        arrays = ba3_run.us_snapshot_arrays(source)
        arrays["symbols"] = tuple(arrays["symbols"])
        panel = ba3_run.Panel("us_etf", **arrays).validate()
        rows = list(ba3_run.registered_grid(panel, {spec.name: {
            key: [value] for key, value in spec.default_params.items()
        }}))
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(row["status"] == "OK" for row in rows))


if __name__ == "__main__":
    unittest.main()
