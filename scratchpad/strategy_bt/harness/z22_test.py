"""Exercise breadth timestamps and the real K3 accounting hook."""
import unittest

import numpy as np

from z21_test import CashWeightTest as EndpointReference
from z22_breadth import Breadth
from z22_design import RUNS
from z22_worker import Grid, trees

SYMBOLS = ("BTCUSDT", *("ALT" + str(i) for i in range(8)))


def filters(prices, eligible, point):
    return Breadth(prices, eligible, SYMBOLS).exposure(point)


def causal(filter_fn):
    rng = np.random.default_rng(22)
    prices = 100 * np.exp(np.cumsum(rng.normal(.01, .06, (140, len(SYMBOLS))), axis=0))
    eligible = np.ones(prices.shape, dtype=bool)
    future = prices.copy()
    future[75:] *= rng.uniform(.1, 15, (65, len(SYMBOLS)))
    changed = eligible.copy()
    changed[75:85, 2:] = False
    for family in RUNS["r8"]:
        point = family, 10, 20, 3, 0
        baseline = filter_fn(prices, eligible, point)
        mutated = filter_fn(future, changed, point)
        np.testing.assert_array_equal(baseline[:76], mutated[:76])
        np.testing.assert_array_equal(baseline[:76], filter_fn(prices[:76], eligible[:76], point))
        assert np.any(baseline[76:] != mutated[76:])
        assert np.all((baseline >= 0) & (baseline <= 1))


class BreadthTest(unittest.TestCase):
    def test_causal(self):
        causal(filters)

    def test_future_leak_mutation(self):
        with self.assertRaises(AssertionError):
            causal(lambda p, e, q: np.roll(filters(p, e, q), -1))

    def test_btc_exclusion_and_missing_members(self):
        prices = np.broadcast_to(np.arange(1., 31.)[:, None], (30, len(SYMBOLS))).copy()
        eligible = np.ones(prices.shape, dtype=bool)
        for family in RUNS["r8"]:
            point = family, 10, 20, 3, 0
            before = filters(prices, eligible, point)
            prices[:, 0] *= 10
            np.testing.assert_array_equal(before, filters(prices, eligible, point))
            eligible[:, 5:] = False
            np.testing.assert_array_equal(filters(prices, eligible, point), 0.)
            eligible[:] = True

    def test_known_state_and_warmup(self):
        prices = np.broadcast_to(np.arange(1., 17.)[:, None], (16, len(SYMBOLS)))
        features = Breadth(prices, np.ones(prices.shape, dtype=bool), SYMBOLS)
        for family, lag, state in (("ma", 5, 1.), ("high", 6, 1.), ("dispersion", 6, 0.)):
            series = features.state(family, 5)
            self.assertTrue(series.iloc[:lag].isna().all())
            np.testing.assert_allclose(series.iloc[lag:], state, rtol=0, atol=1e-15)

    def test_real_k3_endpoints(self):
        EndpointReference().test_endpoints_against_real_k3_accounting()

    def test_distinct_registered_nodes_and_groups(self):
        grid = Grid("r8", 18)
        _, identity = trees()
        self.assertEqual(len({identity(grid.cell(i)).canonical_json()
                              for i in range(grid.total)}), 18)
        self.assertEqual(grid.total, 120)
        self.assertEqual(sorted(g for slot in range(2) for g in grid.groups_for(slot, 2)),
                         list(range(grid.groups)))


if __name__ == "__main__":
    unittest.main()
