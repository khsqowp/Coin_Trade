import unittest
from pathlib import Path

import numpy as np

import z44_z46_worker as w
from z44_z46_run import adjust, fixture


class Tests(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(len(set(w.GRID)), 11520)
        self.assertEqual(min(c[4] for c in w.GRID), 24)

    def test_causal(self):
        a = fixture(1)[0]
        b = a.copy()
        b[720:] *= 2
        for width in (1, 4):
            for mode in range(5):
                end = 720//width+1
                np.testing.assert_equal(w.scores(a, width, mode, 6)[:end],
                                        w.scores(b, width, mode, 6)[:end])

    def test_cost(self):
        a = fixture(1)[0]
        a[:, :, 0] = 1
        r, count, funding = w.path(a, [(0, 24, 0)])
        self.assertEqual(count, 1)
        self.assertAlmostEqual(funding, .0003)
        self.assertAlmostEqual(np.expm1(r.sum()), -.0015)

    def test_hold(self):
        a = np.ones((1440, 4))
        trades = list(w.orders(a, w.GRID[0], range(4), len(a)))
        self.assertEqual(trades[1][:2], (24, 48))
        self.assertTrue(all(b-a == 24 for a, b, j in trades))

    def test_holm(self):
        rows = [dict(cell=(1, i), part=0, p=p, positive=True, max_share=.5)
                for i, p in enumerate((.02, .06))]
        adjust(rows, "train")
        self.assertEqual(rows[0]["holm"], .04)
        self.assertFalse(rows[0]["pass"])

    def test_missing(self):
        a = fixture(1)[0]
        a[24, 0, 8] = 0
        self.assertEqual(w.path(a, [(0, 24, 0), (24, 48, 1)])[1], 1)
        a[:48, 2, 8] = 0
        refs = w.references(a, a[:, 0, 0])
        a[:48, 2, 0] *= 50
        np.testing.assert_equal(refs, w.references(a, a[:, 0, 0]))

    def test_nan_gap(self):
        a, spot, _ = fixture(2)
        a[22, 2, 3] = 1.25
        a[23:26, 2, :7] = np.nan
        a[23:26, 2, 7:] = 0
        expected = a.copy()
        expected[23:26, 2, 0] = 1.25
        expected[23:26, 2, 6] = 0.
        expected[23:26, 2, 8] = 1
        np.testing.assert_equal(w.references(a, spot), w.references(expected, spot))
        actual = w.path(a, [(0, 24, 2), (24, 48, 2)])
        target = w.path(expected, [(0, 26, 2)])
        np.testing.assert_equal(actual[0], target[0])
        self.assertEqual(actual[1:], target[1:])
        self.assertTrue(np.isnan(a[23, 2, 0]))

    def test_snapshot_gap_layout(self):
        # Server layout: open carried, high/low/close NaN, settlement still listed.
        a, spot, _ = fixture(4)
        a[100:103, 3, 0] = a[99, 3, 3]
        a[100:103, 3, 1:4] = np.nan
        a[100:103, 3, 7:] = 0
        a[100:103, 3, 6] = .002
        quiet = a.copy()
        quiet[100:103, 3, 6] = 0.
        np.testing.assert_equal(w.references(a, spot), w.references(quiet, spot))
        actual, target = w.path(a, [(96, 120, 3)]), w.path(quiet, [(96, 120, 3)])
        np.testing.assert_equal(actual[0], target[0])
        self.assertEqual(actual[1:], target[1:])
        for width in (1, 4):
            for mode in range(5):
                s = w.scores(a, width, mode, 6)
                self.assertFalse(np.isinf(s).any())

    def test_insolvent_benchmark(self):
        a, spot, _ = fixture(3)
        a[12, :, 6] = 2.
        with self.assertRaisesRegex(ArithmeticError, "nonpositive benchmark NAV"):
            w.references(a, spot)

    def flat(self, n=48):
        a = np.ones((n, 4, 9))
        a[:, :, 6] = 0.
        return a

    def test_ew_nav_positive_under_trend_and_funding(self):
        n = 24*365*3
        a = self.flat(n)
        a[:, :, 0] = a[:, :, 1] = a[:, :, 2] = a[:, :, 3] = np.exp(np.linspace(0, 2.5, n))[:, None]
        a[::8, :, 6] = .0001
        refs = w.references(a, np.ones(n))
        self.assertTrue(np.isfinite(refs).all())
        self.assertTrue(np.isfinite(refs[2].sum()))

    def test_ew_entry_exit_cost_only(self):
        refs = w.references(self.flat(), np.ones(48))
        self.assertAlmostEqual(refs[2].sum(), 2*np.log(1-w.COST))

    def test_ew_rebalance_cost(self):
        a = self.flat()
        a[12:, 0, 0] = a[12:, 0, 1] = a[12:, 0, 2] = a[12:, 0, 3] = 2.
        C = w.COST
        nav = (1-C)*1.25 - C*(1-C)*6/16
        refs = w.references(a, np.ones(48))
        self.assertAlmostEqual(refs[2].sum(), np.log(nav*(1-C)))

    def test_ew_missing_symbol_excluded(self):
        a = self.flat()
        a[:24, 3, 0] = a[:24, 3, 1] = a[:24, 3, 2] = a[:24, 3, 3] = 1e6
        a[:24, 3, 7:] = 0.
        a[:24, 3, 8] = 0.
        C = w.COST
        expected = (1-C)**2*(1-C/2)
        refs = w.references(a, np.ones(48))
        self.assertAlmostEqual(refs[2].sum(), np.log(expected))

    def test_mutants(self):
        src = Path(w.__file__).read_text()
        for before, after, test in [
            ("COST = .0006", "COST = 0", self.test_cost),
            ("ratio*rates", "0*ratio*rates", self.test_cost),
            ("ready = t[i]+hold", "ready = t[i]", self.test_hold),
            ("s.shift().replace", "s.replace", self.test_causal),
        ]:
            self.assertEqual(src.count(before), 1)
            try:
                exec(compile(src.replace(before, after), w.__file__, "exec"), vars(w))
                with self.assertRaises(AssertionError):
                    test()
            finally:
                exec(compile(src, w.__file__, "exec"), vars(w))


if __name__ == "__main__":
    unittest.main()
