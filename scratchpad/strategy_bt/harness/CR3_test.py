"""Causal and execution checks on synthetic data only."""
import unittest
from dataclasses import replace

import numpy as np

from CR2_test import CR2Tests, fixture
from CR2_null import simulate_batch
from CR3_account import trace
from CR3_run import bootstrap, clusters
from h10_delisted_panel import DynamicPanel, simulate_weights_dynamic


class CR3Test(unittest.TestCase):
    def test_account_and_funding_timing(self):
        p = fixture(n=35)
        valid = np.ones_like(p.opens, dtype=bool)
        valid[12:, 1] = False
        valid[8, 0] = False
        dp = DynamicPanel(p, valid, p.opens, p.closes, (None, 11) + (None,) * 11, (), {})
        days = np.arange(0, 32, 2)
        weights = np.zeros((len(days), len(p.symbols)))
        weights[:, :4] = (.3, -.5, .1, .1)
        weights[8:, [0, 2]] *= -1
        for lag in (1, 2):
            nav, _, carry, cost, _, exits = trace(dp, days, weights, lag=lag)
            expected, _, _, _ = simulate_weights_dynamic(dp, days, weights, .0006, lag)
            np.testing.assert_allclose(nav, expected.nav, rtol=1e-9)
            np.testing.assert_allclose(nav, simulate_batch(dp, days, weights[:, None], .0006, lag)[:, 0])
            self.assertEqual(len(exits), 1)
            self.assertTrue((cost >= 0).all())
            self.assertEqual(float(carry[:lag].sum()), 0)
            self.assertEqual(nav[lag - 1], 1)
            last = p.settlements.copy()
            last[lag + 2:] += .03
            changed = replace(dp, panel=replace(p, settlements=last))
            np.testing.assert_allclose(nav[:lag+2], trace(changed, days, weights, lag=lag)[0][:lag+2])

    def test_cluster_transitivity_and_null_resolution(self):
        self.assertEqual(clusters(np.array([[1, .8, .2], [.8, 1, .71], [.2, .71, 1]])), [[0, 1, 2]])
        self.assertEqual(bootstrap(np.full(100, .01))["p"], 1 / 20_001)


if __name__ == "__main__":
    unittest.main()
