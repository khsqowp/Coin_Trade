"""Causality: weights at day d must not change when rows after d are removed/perturbed."""
import os, sys, unittest
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import hx_us
from plugins_us import PLUGINS


class Causal(unittest.TestCase):
    def test_no_lookahead(self):
        panel = hx_us.load_panel(); _, _, ao, ac, _ = panel
        n = len(ac); days = np.array([400, 900, 1500, 2300])
        for p in PLUGINS:
            a, b = p.axes[0][len(p.axes[0]) // 2], p.axes[1][len(p.axes[1]) // 2]
            base = p.weights(ac, ao, days, a, b)
            for k, d in enumerate(days):
                noisy = ac.copy(); noisy.iloc[d + 1:] *= np.random.default_rng(1).uniform(0.5, 2, size=(n - d - 1, ac.shape[1]))
                alt = p.weights(noisy, ao, days[k:k + 1], a, b)
                self.assertTrue(np.allclose(base[k], alt[0]), (p.name, int(d)))
            self.assertTrue(np.allclose(base.sum(axis=1), 1.0) and (base >= -1e-12).all(), p.name)


if __name__ == "__main__":
    unittest.main()
