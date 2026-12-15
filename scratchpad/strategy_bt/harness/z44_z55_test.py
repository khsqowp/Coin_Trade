"""Synthetic unit tests plus deliberate operator mutations."""
import unittest
from unittest.mock import patch
import numpy as np
import z44_z55_worker as w
from z44_z55_run import adjust, drawdown, minimum

NAMES = ["BTCUSDT", "ETHUSDT"]


def fixture():
    a = np.ones((70, 2))
    mask = a.astype(bool)
    return dict(o=a.copy(), c=a.copy(), ok=mask, eligible=mask.copy(), retire=~mask,
                fund=np.zeros((70, 3, 2)), spot=a.copy())


def result(d):
    return w.replay(w.returns(d), NAMES)


class Tests(unittest.TestCase):
    def test_grid(self):
        self.assertEqual((len(set(w.GRID)), len(w.KEYS)), (26, 37))

    def test_cost(self):
        np.testing.assert_allclose(result(fixture())[0, -3:], [-.0006, -.0006, -.0003])

    def test_gap(self):
        d = fixture()
        d["ok"][3, 0] = False
        d["o"][3, 0] = np.nan
        d["fund"][3, :, 0] = .1
        np.testing.assert_allclose(result(d)[3, -3:], 0., atol=1e-12)
        self.assertEqual(result(d)[21, 9], 0.)

    def test_end(self):
        d = fixture()
        d["ok"][-1, 0] = False
        with self.assertRaises(ValueError):
            result(d)

    def test_funding(self):
        d = fixture()
        d["fund"][0, :, 0] = [.1, .02, .04]
        self.assertAlmostEqual(result(d)[0, -3], -.0306)

    def test_causal(self):
        d = fixture()
        d["c"][30:, 0] = 2
        r = result(d)
        self.assertEqual(r[30, 0], 0)
        self.assertAlmostEqual(r[31, 0], .9994)
        d["c"][40:, 0] = .4
        np.testing.assert_array_equal(r[:40], result(d)[:40])

    def test_blocks(self):
        idx = w.blocks(10000, np.random.default_rng(42))
        self.assertTrue(np.all((idx >= 0) & (idx < 10000)))
        self.assertAlmostEqual(np.mean(np.diff(idx) == 1), .95, delta=.01)

    def test_dd(self):
        self.assertAlmostEqual(drawdown(np.log([[.8], [1.5], [.7]]))[0], .3)

    def test_family(self):
        null = np.array([[0., 3.], [1., 0.], [2., 2.]])
        q, p, fw, holm = adjust(np.array([1.5, 4.]), null)
        np.testing.assert_allclose([q, *p, *fw, *holm], [3, .5, .25, .75, .25, .5, .5])

    def test_min(self):
        self.assertEqual(minimum(np.arange(18).reshape(3, 2, 3)).tolist(), [0, 3])

    def test_mutations(self):
        original = w.targets
        def early(*args):
            return np.roll(original(*args), -1, axis=0)
        for name, mutant, check in (("COST", 0., self.test_cost), ("targets", early, self.test_causal)):
            with patch.object(w, name, mutant), self.assertRaises(AssertionError):
                check()
        with patch("z44_z55_run.np.quantile", return_value=-1), self.assertRaises(AssertionError):
            self.test_family()


if __name__ == "__main__":
    unittest.main()
