"""Self-tests and mutation checks for x2_switch.py. Real TRAIN coin inputs only."""
import os
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import x2_switch as x  # noqa: E402
from k1_kernel import AccountingKernel  # noqa: E402
from rm4_regime_modules import Regime  # noqa: E402


class X2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        panels, _, _ = x.kp.data_for("coin")
        cls.panel, cls.views = panels["full"]
        col = cls.panel.symbols.index(x.BTC)
        cls.closes = np.asarray(cls.views.values["close"][:, col], float)
        cls.n = len(cls.closes) - 1

    def test_detectors_causal_on_data_up_to_d_minus_1(self):
        # Perturb rows >= k. Decisions d <= k read rows < d <= k only, so they must not move.
        k = 400
        perturbed = self.closes.copy()
        perturbed[k:] *= np.random.default_rng(7).lognormal(0.0, 0.05, len(perturbed) - k)
        for kind, w, t in (("MA", 40, None), ("VOL", 20, 0.03), ("DD", 60, 0.2)):
            a = x.raw_series(self.closes, kind, w, t, self.n)
            b = x.raw_series(perturbed, kind, w, t, self.n)
            self.assertEqual(a[:k + 1], b[:k + 1], kind)
            self.assertNotEqual(a[k + 1:], b[k + 1:], kind)  # the perturbation is visible later

    def test_mutation_leaky_detector_is_caught(self):
        # Mutation: reading close d (leak=1) must fail the same causal check.
        k = 400
        perturbed = self.closes.copy()
        perturbed[k] *= 1.5
        leaky_a = x.raw_series(self.closes, "MA", 40, None, self.n, leak=1)
        leaky_b = x.raw_series(perturbed, "MA", 40, None, self.n, leak=1)
        self.assertNotEqual(leaky_a[k], leaky_b[k])

    def test_min_hold_spacing_and_identity(self):
        raw = [None, None] + [Regime.LOW, Regime.HIGH] * 40
        for hold in (1, 10, 30):
            states = x.hold_states(raw, hold)
            changes = [d for d in range(1, len(states))
                       if states[d] is not None and states[d - 1] is not None and states[d] != states[d - 1]]
            gaps = np.diff(changes) if len(changes) > 1 else []
            self.assertTrue(all(g >= hold for g in gaps), (hold, gaps))
        self.assertEqual(x.hold_states(raw, 1)[2:], raw[2:])

    def test_empty_tape_is_flat_cash(self):
        kernel = AccountingKernel(self.panel, x.FEES)
        tape = {d: x.EMPTY for d in range(self.n)}
        nav = kernel.run([tape]).nav[0]
        self.assertTrue(np.allclose(nav, 1.0))

    def test_search_space_and_budget(self):
        base = x.base_cells()
        self.assertEqual(len(base), 3 + 28 * 3 * 6)
        total = 3 * len(base) + 4  # base, 2x cost, +1 bar delay, plus 4 symbol-half diagnostics
        self.assertLessEqual(total, x.MAX_CELLS)

    def test_coin_window_is_train_only(self):
        self.assertLess(str(self.panel.dates[-1].date()), "2023-11-06")
        self.assertEqual(str(self.panel.dates[0].date()), "2020-11-01")


if __name__ == "__main__":
    os.environ.setdefault("TRADING_DATA_DIR", "/home/noroot/CODE/Coin_Trade/trading_data")
    unittest.main(verbosity=2)
