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

    def test_mutants(self):
        src = Path(w.__file__).read_text()
        for before, after, test in [
            ("COST = .0006", "COST = 0", self.test_cost),
            ("ratio*bars", "0*ratio*bars", self.test_cost),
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
