import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from z44_z45_features import RATIO, daily, family, month_data, orders_for
from z44_z45_run import DENOMS, plan


class Tests(unittest.TestCase):
    def setUp(self):
        self.panel = SimpleNamespace(symbols=("BTCUSDT", "A", "B", "spot"),
            dates=pd.date_range("2021-01-03", periods=10, tz="UTC"),
            eligible=np.ones((10, 4), bool), tradable=np.ones((10, 4), bool))
        self.market = SimpleNamespace(panel=self.panel, start=0)
        self.values = np.ones((10, 3))

    def get(self, mode="xs", delay=False):
        return orders_for(self.market, np.ones(3, bool), ("flow", 1, mode), self.values, delay)

    def test_plan(self):
        self.assertEqual((len(set(plan())), len(family()), DENOMS[0]), (64, 12, 12))

    def test_future_mutation(self):
        before = self.get()[0][1]
        self.values[1:, 2] = 100
        np.testing.assert_equal(before, self.get()[0][1])
        np.testing.assert_equal(before, [0, 1, 0, 0])
        self.assertEqual(set(self.get(delay=True)[0]), {2, 9})

    def test_missing_mutation(self):
        self.values[:, 2] = np.nan
        self.assertIsNone(self.get()[1])
        self.assertEqual(self.get("btc")[0][1][-1], 1)
        self.values[:, 0] = -1
        self.assertFalse(self.get("btc")[0][1].any())

    def test_duplicate_mutation(self):
        x = pd.DataFrame({"create_time": pd.date_range("2021-01-01", periods=260, freq="5min"),
                          RATIO: 2.})
        self.assertAlmostEqual(daily(pd.concat([x, x]), "flow").iloc[0], np.log(2))
        self.assertTrue(daily(pd.concat([x, x.iloc[:1].assign(**{RATIO: 3})]), "flow").isna().all())

    def test_direction(self):
        x = pd.DataFrame({"open_time": np.arange(1296)*60000, "high": .03, "low": -.01})
        self.assertAlmostEqual(daily(x, "premium").iloc[0], -.01)

    def test_boundary_mutation(self):
        with self.assertRaisesRegex(ValueError, "outside research"):
            month_data(None, "flow", "2023-11")


class Mutants(unittest.TestCase):
    def test_kill_mutants(self):
        import inspect
        import z44_z45_features as features
        from unittest.mock import patch
        for fn, old, new, test in [
            (daily, "-(high + low)", "(high + low)", "test_direction"),
            (daily, "nunique() == 1", "nunique() >= 1", "test_duplicate_mutation"),
            (orders_for, "scores[day]", "scores[day + 1]", "test_future_mutation"),
            (orders_for, "len(idx) >= 3", "len(idx) >= 2", "test_missing_mutation"),
        ]:
            source = inspect.getsource(fn)
            self.assertEqual(source.count(old), 1)
            namespace = vars(features).copy()
            exec(source.replace(old, new), namespace)
            case = Tests(test)
            case.setUp()
            with patch.dict(globals(), {fn.__name__: namespace[fn.__name__]}):
                with self.assertRaises(AssertionError):
                    getattr(case, test)()


if __name__ == "__main__":
    unittest.main()
