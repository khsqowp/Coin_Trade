"""Causality, weight-sum, and --module integration tests for plugins_us_b."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import hx_us
import plugins_us
import plugins_us_b


class TestPluginsUsB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.ao, cls.ac, _ = hx_us.load_panel()

    def test_no_lookahead_and_truncation(self):
        n = len(self.ac)
        rng = np.random.default_rng(42)
        for p in plugins_us_b.PLUGINS:
            days = np.array([max(p.warmup, 350), 900, 1500, 2300, 3100])
            a = p.axes[0][len(p.axes[0]) // 2]
            b = p.axes[1][len(p.axes[1]) // 2]
            base = p.weights(self.ac, self.ao, days, a, b)
            self.assertEqual(base.shape, (len(days), len(hx_us.SYMBOLS)), p.name)
            self.assertTrue(np.isfinite(base).all(), p.name)
            self.assertTrue(np.allclose(base.sum(axis=1), 1.0, atol=1e-12), p.name)
            self.assertTrue((base >= -1e-12).all(), p.name)
            for k, d in enumerate(days):
                d_int = int(d)
                noisy_c = self.ac.copy()
                noisy_o = self.ao.copy()
                mult = rng.uniform(0.5, 2.0, size=(n - d_int - 1, self.ac.shape[1]))
                noisy_c.iloc[d_int + 1:] *= mult
                noisy_o.iloc[d_int + 1:] *= mult
                alt = p.weights(noisy_c, noisy_o, days[k:k + 1], a, b)
                self.assertTrue(np.allclose(base[k], alt[0], atol=1e-12), (p.name, d_int, "perturb"))
                trunc = p.weights(self.ac.iloc[:d_int + 1], self.ao.iloc[:d_int + 1], days[k:k + 1], a, b)
                self.assertTrue(np.allclose(base[k], trunc[0], atol=1e-12), (p.name, d_int, "truncate"))

    def test_load_plugins_module_merge(self):
        base = hx_us.load_plugins("")
        self.assertEqual([p.name for p in base], [p.name for p in plugins_us.PLUGINS])
        merged = hx_us.load_plugins("plugins_us_b")
        self.assertEqual(len(merged), len(plugins_us.PLUGINS) + len(plugins_us_b.PLUGINS))
        self.assertEqual(
            [p.name for p in merged],
            [p.name for p in plugins_us.PLUGINS] + [p.name for p in plugins_us_b.PLUGINS],
        )
        with self.assertRaises(ValueError):
            hx_us.load_plugins("plugins_us_b,plugins_us_b")

    def test_out_path_guard(self):
        with self.assertRaises((ValueError, RuntimeError)):
            hx_us.main(["--out", "/tmp/should_fail_hx_us.json"])


if __name__ == "__main__":
    unittest.main()
