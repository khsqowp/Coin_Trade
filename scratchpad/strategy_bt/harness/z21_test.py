"""Synthetic checks, including active mutations against the timing contract."""
import unittest

import numpy as np

from k3_exec import Views, execute as original
from k3_integration_test import sample, threshold_tree
from z21_cashweight import exposure
from z21_design import ARMS, BASES, RUNS, capacity, economic, settings
from z21_exec import execute
from z21_worker import Grid, trees


def causal(filter_fn):
    prices = 100 * np.exp(np.cumsum(np.random.default_rng(21).normal(.001, .03, 200)))
    changed = prices.copy()
    changed[110:] *= 4
    for family in (*RUNS["r7a"], *RUNS["r7b"]):
        point = (family, 20, 25 if family == "vol" else 0, 5, 0)
        a, b = filter_fn(prices, point), filter_fn(changed, point)
        np.testing.assert_array_equal(a[:111], b[:111])
        np.testing.assert_array_equal(a[:111], filter_fn(prices[:111], point))
        assert min(a) >= 0 and max(a) <= 1
        assert np.any(a[111:] != b[111:])


class CashWeightTest(unittest.TestCase):
    def test_causal(self):
        causal(exposure)

    def test_numpy_exposure_preserves_target_validation(self):
        from rm4_position import PositionTarget
        from z21_cashweight import CashWeight
        self.assertEqual(CashWeight.apply(PositionTarget({"BTC": 1.}),
                                         np.float64(.5)).weights["BTC"], .5)

    def test_future_mutation_is_detected(self):
        with self.assertRaises(AssertionError):
            causal(lambda prices, p: np.roll(exposure(prices, p), -2))

    def test_endpoints_against_real_k3_accounting(self):
        panel = sample()
        views = Views(panel)
        for delay, cost in ((1, 1), (2, 1), (1, 2)):
            base = threshold_tree()
            ref, tape = original(base, panel, views, (.0006, .0006), delay=delay, cost=cost)
            for factor in (1., 0.):
                actual, targets = execute(base, panel, views, (.0006, .0006),
                                          delay=delay, cost=cost,
                                          exposure=np.full(len(panel.dates), factor))
                np.testing.assert_allclose(actual.nav, ref.nav if factor else 1.,
                                           rtol=0, atol=1e-12)
                np.testing.assert_allclose(actual.episodes, ref.episodes if factor else 0.,
                                           rtol=0, atol=1e-12)
                np.testing.assert_allclose(list(targets.values()),
                                           np.array(list(tape.values())) * factor,
                                           rtol=0, atol=1e-12)

    def test_registered_sizing_root_uses_only_declared_exposure(self):
        from k2_executor import ArrayView, weights_vector
        _, identity = trees()
        tree = identity({"base": 5, "overlay": ("ma", 20, 0, 3, 0)})
        view = ArrayView({"z21_exposure": np.array([[0.], [.5], [1.]])}, ("BTCUSDT",), 2)
        np.testing.assert_array_equal(weights_vector(tree, view), [.5])

    def test_disjoint_grid_and_trees(self):
        seen = set()
        underlying, identity = trees()
        for run, families in RUNS.items():
            points = list(settings(run))
            self.assertEqual(len(points), capacity(run))
            self.assertEqual(len(set(points)), len(points))
            for base, point in points:
                key = economic(base, point, ARMS[0])
                self.assertNotIn(key, seen)
                seen.add(key)
            grid = Grid(run, 1 + len(BASES) * len(families))
            for i in range(grid.total):
                cell = grid.cell(i)
                self.assertEqual(identity(cell).children[0][1], underlying(cell["base"]))
            self.assertEqual(sorted(i for w in range(3) for i in grid.groups_for(w, 3)),
                             list(range(grid.groups)))


if __name__ == "__main__":
    unittest.main()
