"""Synthetic checks and in-memory mutation kills for Z41."""
from io import BytesIO
import inspect
import unittest
from unittest.mock import patch
import pandas as pd
import z41_data as inputs

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from z41_data import HOUR, Market, assert_bounds, metadata, ms
import z41_model as model
from z41_run import plan


def market():
    axis = ms("2021-01-01") + np.arange(200) * HOUR
    closes = np.ones((200, 3))
    closes[10:, 0] = 1.02
    prices = np.ones_like(closes)
    return Market(axis, prices, closes, prices[:, 0],
                  tuple((np.array([], dtype="i8"), np.array([])) for _ in range(3)), {})


def changed(function, before, after):
    source = inspect.getsource(function)
    if source.count(before) != 1:
        raise AssertionError(before)
    namespace = function.__globals__.copy()
    exec(compile(source.replace(before, after), "<mutation>", "exec"), namespace)
    return namespace[function.__name__]


class Z41Test(unittest.TestCase):
    def test_malformed_bar_is_missing(self):
        frame = pd.DataFrame({"open": [2., 1.], "close": [2., 1.],
                              "close_time": [59999, 119000]}, index=[0, 60000])
        with patch.object(inputs, "monthly", return_value=frame):
            self.assertEqual(list(inputs.candles("k", "s", "", "", {}).index), [0])

    def test_missing_mark_only(self):
        rates = pd.DataFrame({"funding_interval_hours": [8, 8],
                              "last_funding_rate": [.01, -.02]}, index=[0, 8 * HOUR])
        mark = pd.DataFrame({"open": [100.]}, index=[0])
        with patch.object(inputs, "monthly", return_value=rates), patch.object(
                inputs, "candles", return_value=mark):
            traded = pd.Series([90., 110.], index=rates.index)
            np.testing.assert_allclose(inputs.funding("s", "", "", {}, traded)[1], [1., -2.2])
            with self.assertRaises(ValueError):
                inputs.funding("s", "", "", {}, traded.iloc[:1])

    def test_family(self):
        self.assertEqual(len(set(model.family())), 33)
        self.assertEqual(len(set(plan())), 252)

    def test_lag_causality_and_hold(self):
        sample = market()
        cell = ("lag", 1, 4)
        w = model.targets(sample, (0, 1, 2), cell)
        np.testing.assert_array_equal(np.flatnonzero(w[:, 1]), [10, 11, 12, 13])
        np.testing.assert_equal(w[:, 0], 0.)
        sample.closes[11:] *= 4.
        np.testing.assert_array_equal(model.targets(sample, (0, 1, 2), cell)[:11], w[:11])

    def test_week_and_settlement_clock(self):
        sample = market()
        w = model.targets(sample, (0,), ("weekday", 4))
        np.testing.assert_array_equal(np.flatnonzero(w[:, 0])[:24], np.arange(24))
        w = model.targets(sample, (0,), ("funding_clock", -1))
        np.testing.assert_array_equal(np.flatnonzero(w[:, 0])[:3], [7, 15, 23])

    def test_vol_warmup(self):
        sample = market()
        sample.closes[:, 1] = np.exp(np.cumsum(np.r_[np.full(190, .01), np.full(10, .0001)]))
        w = model.targets(sample, (1,), ("vol", 6, .75, False))
        self.assertEqual(w[:168].sum(), 0)
        self.assertEqual(w[-1, 0], 1)

    def test_funding_and_fee(self):
        prices = np.array([[100.], [110.], [100.]])
        rates = model.funding_by_interval(np.array([0, 8, 16]),
                                           [(np.array([0, 8, 16]), np.array([5., 2., 0.]))], prices)
        np.testing.assert_allclose(rates[:, 0], [.02, 0.])
        net, _ = model.execute(prices, rates, np.ones_like(prices), .001)
        rebalance = (1 - .001 * 1.1 / 1.08) / (1 - .001)
        self.assertAlmostEqual(np.exp(net.sum()), 1.08 * 100 / 110 * rebalance * (1 - .001) / (1 + .001))

    def test_bounds(self):
        buffer = BytesIO()
        pq.write_table(pa.table({"open_time": [0, 1, 2, 99]}), buffer, row_group_size=2)
        foot = metadata(buffer)
        with self.assertRaises(ValueError):
            assert_bounds(foot, ("open_time",), 0, 99)
        assert_bounds(foot, ("open_time",), 0, 100)

    def test_mutation_lookahead(self):
        buggy = changed(model.targets, ").diff()", ").diff().shift(-1)")
        self.assertGreater(buggy(market(), (1, 2), ("lag", 1, 4))[9].sum(), 0)
        self.assertEqual(model.targets(market(), (1, 2), ("lag", 1, 4))[9].sum(), 0)

    def test_mutation_funding_boundary(self):
        buggy = changed(model.funding_by_interval, 'side="left"', 'side="right"')
        payload = (np.array([0, 8, 16]), [(np.array([8]), np.array([1.]))], np.ones((3, 1)))
        self.assertEqual(model.funding_by_interval(*payload)[0, 0], 1)
        self.assertEqual(buggy(*payload)[0, 0], 0)

    def test_mutation_fee_omission(self):
        buggy = changed(model.execute, "fee * turnover", "0 * turnover")
        prices = np.ones((2, 1))
        payload = (prices, np.zeros((1, 1)), prices, .001)
        self.assertLess(model.execute(*payload)[0][0], 0)
        self.assertEqual(buggy(*payload)[0][0], 0)


if __name__ == "__main__":
    unittest.main()
