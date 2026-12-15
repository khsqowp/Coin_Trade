"""Synthetic unit checks and focused source mutations for Z44."""
import inspect
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

import z44_run as runner
import z44_signals as signals


class Tests(unittest.TestCase):
    def test_family(self):
        self.assertEqual(len(set(signals.family())), 64)
        self.assertEqual(len(set(runner.plan())), 268)

    def assert_cluster(self, fn):
        dates = pd.date_range("2020-03-01", periods=40)
        prices = np.cumprod(np.where(np.isin(range(40), [1, 2, 6, 9, 13, 26, 38]), .88, 1.))
        self.assertEqual(list(fn(prices, dates, 0, 8)), [1, 13, 26])

    def test_crash_clustering(self):
        self.assert_cluster(signals.crash_days)
        dates = pd.date_range("2020-01-01", periods=5)
        self.assertEqual(list(signals.crash_days([100, 100, 92, 92, 92], dates, 0, 8, 1)), [2])

    def assert_position(self, fn):
        self.assertEqual(fn(2., (0, 0), 4), (-1, 4))
        self.assertEqual(fn(-2., (0, 0), 4), (1, 4))
        self.assertEqual(fn(.5, (-1, 4), 5), (0, 5))
        self.assertEqual(fn(3., (-1, 4), 14), (0, 14))
        self.assertEqual(fn(3., (-1, 4), 13), (-1, 4))

    def test_position(self):
        self.assert_position(signals.next_position)

    def assert_bootstrap(self, fn):
        interval, p = fn(np.arange(7.) / 100, True)
        self.assertLess(interval[0], interval[1])
        self.assertEqual(p, 1.)
        self.assertEqual(fn(np.full(8, .1))[1], .0001)

    def test_bootstrap(self):
        self.assert_bootstrap(runner.bootstrap)

    def test_coint_filter_and_cap(self):
        rng = np.random.default_rng(37)
        walk = rng.normal(size=90).cumsum()
        history = walk[:, None] + rng.normal(0, .01, size=(90, 10))
        symbols = tuple(map(str, range(10)))
        with patch.object(signals, "coint", return_value=(0., .051)) as test:
            self.assertEqual(signals.choose_pairs(history, np.ones(10, bool), symbols, .85), [])
            self.assertEqual(test.call_count, 12)
        with patch.object(signals, "coint", return_value=(0., .01)):
            found = signals.choose_pairs(history, np.ones(10, bool), symbols, .85)
            self.assertTrue(0 < len(found) <= 3)
            self.assertEqual(len({i for pair in found for i in pair[:2]}), 2 * len(found))

    def test_event_causality(self):
        rng = np.random.default_rng(44)
        closes = np.exp(rng.normal(0, .01, (55, 7)).cumsum(axis=0))
        closes[35:, -1] *= .8
        panel = SimpleNamespace(closes=closes, opens=closes.copy(), symbols=tuple("abcdefS"),
                                dates=pd.date_range("2020-01-01", periods=55),
                                eligible=np.ones_like(closes, bool), tradable=np.ones_like(closes, bool))
        market = SimpleNamespace(panel=panel, start=0)
        for basket in ("all", "beta", "lowvol"):
            cell = ("event", 12, basket, 4)
            orders, spans = signals.event_orders(market, np.ones(6, bool), cell)
            self.assertEqual(spans, [(35, 40, True)])
            self.assertEqual(set(orders), {36, 40})
            self.assertEqual(np.count_nonzero(orders[36]), 6 if basket == "all" else 2)
            self.assertFalse(orders[40].any())
            panel.closes[36:, :-1] *= 2
            changed, _ = signals.event_orders(market, np.ones(6, bool), cell)
            np.testing.assert_array_equal(orders[36], changed[36])

    def test_pair_window(self):
        price = np.exp(np.arange(100.)[:, None] * np.array([[.02, .01]]))
        panel = SimpleNamespace(closes=np.c_[price, np.ones(100)], symbols=("A", "B", "S"),
                                dates=pd.date_range("2020-01-01", periods=100),
                                eligible=np.ones((100, 3), bool), tradable=np.ones((100, 3), bool))
        with patch.object(signals, "choose_pairs", return_value=[(0, 1, 1., 0., .1)]) as choose:
            orders = signals.pair_orders(SimpleNamespace(panel=panel, start=0),
                                         np.ones(2, bool), ("pair", 60, .7), 1)
            np.testing.assert_allclose(choose.call_args_list[0].args[0], np.log(price[:60]))
            self.assertFalse(orders[61].any())
            np.testing.assert_allclose(orders[62], [-1/6, 1/6, 0])

    def test_mutations(self):
        mutations = (
            (signals.crash_days, "day - previous >= 11", "day - previous >= 1", self.assert_cluster),
            (signals.crash_days, "len(spot) - hold - 1", "len(spot)", self.assert_cluster),
            (signals.next_position, "abs(z) >= 2", "abs(z) > 2", self.assert_position),
            (signals.next_position, "day - entered >= 10", "day - entered > 10", self.assert_position),
            (signals.next_position, "-sign * z <= .5", "-sign * z < .5", self.assert_position),
            (runner.bootstrap, "count >= 8", "count >= 7", self.assert_bootstrap),
        )
        for fn, before, after, check in mutations:
            with self.subTest(function=fn.__name__, mutation=before):
                source = inspect.getsource(fn)
                self.assertEqual(source.count(before), 1)
                namespace = dict(fn.__globals__)
                exec(compile(source.replace(before, after), "<synthetic mutation>", "exec"), namespace)
                with self.assertRaises(AssertionError):
                    check(namespace[fn.__name__])


if __name__ == "__main__":
    unittest.main()
