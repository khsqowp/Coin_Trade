import unittest
import numpy as np
import z60_run as z


class Tests(unittest.TestCase):
    def test_checksum_mutation(self):
        sha = z.digest(b"abc")
        self.assertEqual(z.checked(b"abc", sha), b"abc")
        with self.assertRaises(ValueError):
            z.checked(b"abd", sha)

    def test_future_mutation(self):
        b = np.ones((96, 37, 9))
        b[:, :, 3] = np.arange(1, 97)[:, None]
        cell = (4, 2, 0, 6, 24, 0., 4)
        a = z.score(b, cell)
        b[51, :, 3] = .1
        c = z.score(b, cell)
        np.testing.assert_equal(a[:13], c[:13])
        self.assertFalse(np.array_equal(a[13], c[13]))

    def test_open_mutation(self):
        b = np.ones((48, 4, 9))
        b[:, :, 6] = 0
        b[22, 0, 3] = 2
        b[23, 0, 8] = 0
        b[23, 0, 0] = 999
        self.assertEqual(z.w.marks(b)[0][23, 0], 2)
        self.assertEqual(z.w.path(b, [(23, 30, 0)])[1], 0)

    def test_holm(self):
        rows = [dict(phase="A", p=p, direction=True, positive=True, max_share=.7)
                for p in [.04, .02, .001]]
        z.adjust(rows)
        self.assertEqual([r["holm"] for r in rows], [.04, .04, .003])
        self.assertTrue(all(r["confirmed"] for r in rows))

    def test_rank(self):
        rows = [dict(cell=c, part=0, p=.5) for c in reversed(z.w.GRID)]
        self.assertEqual([r["cell"] for r in z.select(rows)], sorted(z.w.GRID)[:40])
        with self.assertRaises(ValueError):
            z.select(rows[1:])


if __name__ == "__main__":
    unittest.main()
