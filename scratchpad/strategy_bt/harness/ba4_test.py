"""Synthetic-only checks for every BA4 strategy and the combined grid."""
from dataclasses import replace
from itertools import combinations
import os
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from ba4_batch import evaluate_group, groups
from ba4_count import count
from ba4_registry import NEW_PLUGINS, expand_plugin_grid, install_for_batch, list_plugins
from ba2_loaders import UsEtfUniversePanel, extract_survivor_panel, make_synthetic_coin_panel
from ba2_loaders import slice_panel_prefix
from ba2_registry import get_plugin
from research_paths import require_trading_data_dir


def synthetic_us(sessions=520):
    symbols = ("DIA", "EEM", "EFA", "GLD", "IEF", "IWM", "LQD", "MDY", "QQQ", "SPY", "TLT")
    rng = np.random.default_rng(20261207)
    dates = pd.bdate_range("2007-01-02", periods=sessions)
    returns = rng.normal(0.0003, 0.014, (sessions, len(symbols)))
    returns[dates.year == 2008, :3] -= 0.002
    closes = pd.DataFrame(100 * np.exp(returns.cumsum(axis=0)), index=dates, columns=symbols)
    opens = closes * np.exp(rng.normal(0, 0.003, closes.shape))
    return UsEtfUniversePanel(
        "survivor_only", symbols, dates, opens, closes, opens.copy(), closes.copy(),
        False, {"synthetic": True},
    )


def perturb(panel, start, coin):
    rng = np.random.default_rng(702)
    result = panel.copy()
    if coin:
        for name in ("opens", "closes", "highs", "lows", "qvol_eff", "spot_closes", "funding"):
            rows = getattr(result, name)[start:]
            rows *= rng.lognormal(0, 0.45, size=rows.shape)
        result.eligible[start:, -2:] = False
    else:
        for frame in (result.adj_closes, result.adj_opens):
            frame.iloc[start:] *= rng.lognormal(0, 0.3, size=frame.iloc[start:].shape)
    return result


def assert_causal(weights, original, changed, prefix, days, params):
    expected = weights(original, days, params)
    np.testing.assert_allclose(weights(changed, days, params), expected, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(weights(prefix, days, params), expected, rtol=1e-12, atol=1e-12)


def assert_deterministic(weights, panel, days, params):
    expected = weights(panel, days, params)
    np.testing.assert_array_equal(weights(panel, days[::-1], params)[::-1], expected)
    np.testing.assert_array_equal(weights(panel, days, params), expected)


class BA4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        cls.coin = make_synthetic_coin_panel(n_days=520)
        cls.us = synthetic_us()
        install_for_batch()

    def fixtures(self, spec):
        coin = spec.market == "coin"
        panel = self.coin if coin else self.us
        cut = 454
        days = np.arange(spec.warmup, cut + 1, 3)
        return panel, perturb(panel, cut + 1, coin), slice_panel_prefix(panel, cut), days

    def test_each_plugin_causality_constraints_and_determinism(self):
        for spec in NEW_PLUGINS:
            with self.subTest(plugin=spec.name):
                panel, changed, prefix, days = self.fixtures(spec)
                # Axis endpoints and the default use separate trajectories through the same prefix.
                for index in (0, -1, None):
                    params = spec.default_params if index is None else {
                        key: vals[index] for key, vals in spec.axes.items()
                    }
                    assert_causal(spec.weights_fn, panel, changed, prefix, days, params)
                    assert_deterministic(spec.weights_fn, panel, days, params)
                    weights = spec.weights_fn(panel, days, params)
                    self.assertEqual(weights.shape, (len(days), panel.n_symbols))
                    self.assertTrue(np.isfinite(weights).all())
                    self.assertTrue((np.abs(weights).sum(axis=1) <= 1 + 1e-12).all())
                    if spec.long_only:
                        self.assertTrue((weights >= 0).all())
                    if spec.market == "us_etf":
                        np.testing.assert_allclose(weights.sum(axis=1), 1, atol=1e-12)
                    else:
                        self.assertFalse(weights[~panel.eligible[days]].any())
                default = spec.weights_fn(panel, days, spec.default_params)
                other = spec.weights_fn(perturb(panel, 0, spec.market == "coin"),
                                        days, spec.default_params)
                self.assertFalse(np.array_equal(default, other), "unresponsive strategy")

    def test_each_plugin_kills_future_and_stateful_mutants(self):
        for spec in NEW_PLUGINS:
            with self.subTest(plugin=spec.name):
                panel, changed, prefix, days = self.fixtures(spec)

                def lookahead(p, d, params):
                    # Typical off-by-one mutation: score on the next session while
                    # publishing weights as if they were available today.
                    return spec.weights_fn(p, np.minimum(d + 1, p.n_complete - 1), params)

                # Cut at exactly the last queried row so next-bar dependence is observable.
                full_days = np.arange(spec.warmup, 455)
                # Some conditional signals are identical on this one boundary. Scan for
                # an adjacent pair that really changes exposure before building the mutant.
                original = spec.weights_fn(panel, full_days, spec.default_params)
                transitions = np.flatnonzero(np.any(original[1:] != original[:-1], axis=1))
                self.assertGreater(len(transitions), 0)
                d = full_days[transitions[-1]]
                with self.assertRaises(AssertionError):
                    assert_causal(lookahead, panel, perturb(panel, int(d + 1), spec.market == "coin"),
                                  slice_panel_prefix(panel, int(d)), np.array([d]),
                                  spec.default_params)

                calls = 0

                def stateful(p, d, params):
                    nonlocal calls
                    calls += 1
                    return spec.weights_fn(p, d, params) * (1 if calls % 2 else 0.5)

                with self.assertRaises(AssertionError):
                    assert_deterministic(stateful, panel, days, spec.default_params)

    def test_registry_pairs_and_counts(self):
        for market, expected in (("coin", 22), ("us_etf", 14)):
            self.assertEqual(sum(p.market == market for p in NEW_PLUGINS), expected)
        for spec in NEW_PLUGINS:
            self.assertIs(get_plugin(spec.name), spec)
            self.assertEqual(expand_plugin_grid(spec), expand_plugin_grid(spec.name))
            for key, values in spec.axes.items():
                self.assertIn(spec.default_params[key], values)
        results = count()
        all_groups = list(groups())
        ids = [cell.cell_id for group in all_groups for cell in group]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), results["totals"]["native_ba_cells"])
        self.assertEqual(results["cells_counted_in_denominator"], 0)
        self.assertEqual(len(list_plugins()), 48)
        for group in all_groups:
            for first, second in combinations(group, 2):
                if (first.cost_mult, first.lag) == (second.cost_mult, second.lag):
                    self.assertEqual(first.pair_key, second.pair_key)
                    self.assertNotEqual(first.universe_mode, second.universe_mode)

    def test_failed_cells_are_counted_and_pair_unavailable(self):
        cells = next(groups("coin", smoke=True))
        panels = {("coin", "with_delisted"): self.coin,
                  ("coin", "survivor_only"): extract_survivor_panel(self.coin)}
        with patch("ba2_eval.evaluate_cell", side_effect=ValueError("injected failure")):
            rows = evaluate_group(cells, panels)
        self.assertEqual(len(rows), 8)
        for row in rows:
            self.assertTrue(row["counts_in_denominator"])
            self.assertFalse(row["g_eligible"])
            if row["universe_mode"] == "survivor_only":
                self.assertIsNone(row["SURVIVORSHIP_FLAG"])
                self.assertEqual(row["survivorship_pair_status"], "FAILED")


if __name__ == "__main__":
    unittest.main()
