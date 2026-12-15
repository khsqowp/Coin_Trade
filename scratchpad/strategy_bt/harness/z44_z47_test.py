import unittest
from unittest.mock import patch

import numpy as np
import z44_z47_run as z


class Tests(unittest.TestCase):
    def setUp(self):
        self.c = np.exp(np.arange(101)[:, None] * np.array([.01, .02, .01]))

    def test_plan(self):
        self.assertEqual((len(z.FAMILY), len(set(z.plan()))), (18, 121))

    def test_daily(self):
        daily = z.orders(self.c, 0, "daily", "ref")
        self.assertEqual(list(daily), list(range(1, 101)))
        np.testing.assert_equal(daily[70], [.5, .5, 0])

    def test_hold(self):
        a = z.orders(self.c, 0, z.FAMILY[0], "base")
        self.assertEqual(list(a), list(range(41, 101, 7)))
        np.testing.assert_allclose(a[41], [.5, .5, 0])
        self.assertEqual(min(z.orders(self.c, 0, z.FAMILY[0], "delay")), 42)

    def test_fallback(self):
        for j in (0, 1):
            a = z.orders(1/self.c, 0, z.FAMILY[j], "base")
            np.testing.assert_equal(a[41], [0, 0, j])

    def test_risk(self):
        c = self.c.copy()
        c[::2, 2] *= 1.2
        a = z.orders(c, 0, 20, "ref")[41][2]
        self.assertTrue(0 < a < .1)
        self.assertAlmostEqual(z.orders(c, 0, 40, "ref")[41][2], 2*a)

    def test_stats(self):
        x = np.log([.8, 1.25]*20)
        self.assertAlmostEqual(z.stats(x)[2], .2)
        self.assertEqual(z.test_p(x, x), 1.)

    def prefix(self):
        changed = self.c.copy()
        changed[41:] = .01
        for cell in z.FAMILY[::6]:
            np.testing.assert_equal(z.orders(self.c, 0, cell, "base")[41],
                                    z.orders(changed, 0, cell, "base")[41])

    def test_prefix(self):
        self.prefix()

    def test_future_mutant(self):
        original = z.signals
        with patch.object(z, "signals", lambda c: {
                k: np.roll(v, -1, axis=0) for k, v in original(c).items()}):
            with self.assertRaises(AssertionError):
                self.prefix()

    def test_lag_mutant(self):
        original = z.orders
        with patch.object(z, "orders", lambda *args: {
                k-1: v for k, v in original(*args).items()}):
            with self.assertRaises(AssertionError):
                self.test_hold()


if __name__ == "__main__":
    unittest.main()
