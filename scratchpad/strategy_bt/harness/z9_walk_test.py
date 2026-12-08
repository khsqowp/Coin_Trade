"""Synthetic navigation checks for BA3 kernel walk-forward and sparse schedules."""
from dataclasses import replace
import unittest

import numpy as np

import ba3_run as ba3
from ba2_registry import get_plugin
from z3_cli import with_binding
from z3_route import Trials
from z9_registered import kernel_tape, registered_cells
from z9_walk import Discard, KernelWalk


class KernelModes(unittest.TestCase):
    def test_default_walk_and_kernel_same_selection_surface(self):
        panel = ba3.synthetic("us_etf")
        axes = ((35., 45., 55.), (25., 35., 45.), (0.15,), (0.15,))
        scores = {"momentum": ba3.score_for(panel, "momentum")}
        args = (Discard(), Discard(), panel, axes, axes, scores, 9, 1)
        legacy = ba3.walk(*args)
        runner = KernelWalk()
        actual = runner.walk(*args)
        self.assertEqual(actual[:2], legacy[:2])
        summary = runner.trials.ledger.summary()
        self.assertGreaterEqual(summary["cells_counted_in_denominator"], 18)
        self.assertLessEqual(max(runner.errors.values()), 1e-12)

    def test_outer_fold_routes_stress_scenarios(self):
        panel = ba3.synthetic("us_etf", days=81)
        score = ba3.score_for(panel, "momentum")
        rule = (52., 34., .15, .15)
        split = (0, 40, 81, np.arange(0, 8, 2), np.arange(1, 8, 2))
        runner = KernelWalk()
        outer = with_binding(ba3.infer_gate, evaluate=runner.evaluate)
        total, _, _ = outer(Discard(), (panel, score), "momentum", rule, 0, split)
        self.assertEqual(total, 12)
        self.assertEqual(len(runner.errors), 12)
        self.assertLessEqual(max(runner.errors.values()), 1e-12)

    def test_sparse_schedule_keeps_no_order_distinct_from_cash(self):
        panel = ba3.synthetic("coin", days=65)
        tape = np.full_like(panel.opens, np.nan)
        tape[0] = 0.
        tape[0, 0] = .6
        tape[15] = 0.
        reference, _ = ba3.fixed_weights(panel, tape[None], .0006, 1)
        kernel = kernel_tape(panel, tape, .0006, 1)
        np.testing.assert_allclose(kernel.nav, reference, atol=1e-12, rtol=0)
        self.assertEqual(np.flatnonzero(kernel.fills[0]).tolist(), [1, 16])
        mutant = tape.copy()
        mutant[1] = 0.
        mutated = kernel_tape(panel, mutant, .0006, 1)
        self.assertGreater(float(np.max(np.abs(mutated.nav - reference))), 1e-12)


    def test_registered_ba3_grid_reaches_sparse_kernel(self):
        symbols = ("SPY", "QQQ", "IWM", "EFA", "EEM", "IEF", "TLT", "SHY", "LQD", "HYG", "GLD")
        panel = replace(ba3.synthetic("us_etf", days=340, n=len(symbols)), symbols=symbols)
        plugin = get_plugin("ba2_us_vol_scaling")
        families = {plugin.name: {k: [v] for k, v in plugin.default_params.items()}}
        trials = Trials()
        rows = list(registered_cells(panel, families, trials))
        self.assertEqual(len(rows), 3)
        self.assertEqual(trials.ledger.summary()["cells_counted_in_denominator"], 3)
        self.assertLessEqual(max(row["max_nav_error"] for row in rows), 1e-12)


if __name__ == "__main__":
    unittest.main()
