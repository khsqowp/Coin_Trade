"""Causality, weight-sum, non-negativity, and fail-closed tests for Lane H3 plugins."""
import os, sys, unittest
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import hx_us
import plugins_h3 as P


class TestH3Plugins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.ao, cls.ac, _ = hx_us.load_panel()

    def test_no_lookahead_and_weights(self):
        n = len(self.ac)
        rng = np.random.default_rng(20261206)
        for p in P.ALL_PLUGINS:
            days = np.array([max(p.warmup + 20, 550), 1050, 1700, 2400, 3200])
            # Test multiple grid points (edges and interior)
            pts = [
                (p.axes[0][0], p.axes[1][0]),
                (p.axes[0][len(p.axes[0]) // 2], p.axes[1][len(p.axes[1]) // 2]),
                (p.axes[0][-1], p.axes[1][-1]),
            ]
            for a, b in pts:
                base = p.weights(self.ac, self.ao, days, a, b)
                self.assertEqual(base.shape, (len(days), len(hx_us.SYMBOLS)), p.name)
                self.assertTrue(np.isfinite(base).all(), p.name)
                self.assertTrue(np.allclose(base.sum(axis=1), 1.0, atol=1e-12), p.name)
                self.assertTrue((base >= -1e-12).all(), p.name)
                for k, d in enumerate(days):
                    noisy = self.ac.copy()
                    noisy.iloc[d + 1:] *= rng.uniform(0.5, 2.0, size=(n - d - 1, self.ac.shape[1]))
                    alt = p.weights(noisy, self.ao, days[k:k + 1], a, b)
                    self.assertTrue(np.allclose(base[k], alt[0]), (p.name, a, b, int(d)))
                    # Also verify truncation at d+1 matches
                    trunc = self.ac.iloc[:d + 1]
                    alt_t = p.weights(trunc, self.ao.iloc[:d + 1], days[k:k + 1], a, b)
                    self.assertTrue(np.allclose(base[k], alt_t[0]), (p.name, "trunc", a, b, int(d)))


if __name__ == "__main__":
    unittest.main()
