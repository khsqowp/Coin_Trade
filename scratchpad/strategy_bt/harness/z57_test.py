import unittest
import numpy as np
import pandas as pd
import z57_run as z


class Calendar(unittest.TestCase):
    def test_prefix(self):
        d = pd.date_range("2019-12-01", "2020-06-01")
        for rule in set(z.COIN + z.ETF) - {"clock"}:
            full = z.positions(d, rule)
            for i in (2, 32, 80, 121, 165):
                np.testing.assert_array_equal(full[:i], z.positions(d[:i], rule))
                changed = d[:i-1].append(d[i-1:] + pd.Timedelta(days=9))
                np.testing.assert_array_equal(full[:i], z.positions(changed, rule)[:i])
        for signal, fill in z.clock_orders(d):
            self.assertTrue((signal < fill).all())
            self.assertTrue((fill - signal == pd.Timedelta(minutes=1)).all())

    def test_dates(self):
        d = pd.date_range("2020-05-10", periods=8)
        self.assertEqual(z.signals(d, "halve").tolist(), [False]+[True]*7)
        self.assertEqual(z.signals(d, "expiry").sum(), 5)
        self.assertEqual(z.signals(pd.date_range("2020-02-01", periods=29), "turn").sum(), 6)

    def test_future_prices(self):
        d = pd.date_range("2020-01-01", periods=40)
        o = np.arange(80.).reshape(40, 2)+10
        for rule in set(z.COIN+z.ETF)-{"clock"}:
            w = z.positions(d, rule)
            c = o.copy()
            before = z.daily(o, c, w, .0006)
            c[19:] *= 3
            np.testing.assert_array_equal(before[:19], z.daily(o, c, w, .0006)[:19])
        np.testing.assert_allclose(z.clock(o, o, c, .0006), (1-.0006)**2-1)

    def test_mutants(self):
        d = pd.date_range("2020-01-06", periods=4)
        o = np.array([[1.], [1.], [1.2], [1.]])
        w = z.positions(d, "mon")
        def oracle(r):
            np.testing.assert_allclose(r, [0, -.01, .188, 0], atol=1e-12)
        r = z.daily(o, o, w, .01)
        oracle(r)
        for mutant in (z.daily(o, o, w, 0), z.daily(o, o, z.signals(d, "mon"), .01), -r):
            with self.assertRaises(AssertionError):
                oracle(mutant)

    def test_ew(self):
        o = np.array([[1., 1.], [2., 1.]])
        r = z.daily(o, o, np.ones(2, bool), .01)
        self.assertAlmostEqual(np.prod(1+r), .99*1.5*(1-.01/3)*.99)

    def test_adjust(self):
        self.assertEqual(z.holm({"a": .02, "b": .01, "c": .9}, 3),
                         {"b": .03, "a": .04, "c": .9})


if __name__ == "__main__":
    unittest.main()
