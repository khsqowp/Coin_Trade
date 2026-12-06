"""Run with the repository Python -B and the canonical data environment."""
import unittest

import numpy as np
import pandas as pd

from US2_scenarios import rebalance_signals, simulate, terminal_proxy


class Scenarios(unittest.TestCase):
    def test_next_open_and_loss_only_when_held(self):
        pit = np.ones((5, 2), bool)
        term = np.zeros_like(pit)
        term[2, 0] = True
        args = pit, pit, np.ones_like(pit, float), term, [0]
        actual, losses = simulate(*args, .001)
        np.testing.assert_allclose(actual, [0, -.001, -.5, 0, 0])
        np.testing.assert_allclose(losses, [0, 0, .5, 0, 0])
        delayed, _ = simulate(*args, .001, delay=1)
        np.testing.assert_allclose(delayed, [0, 0, -.001, 0, 0])

    def test_future_mutation_leaves_prefix_unchanged(self):
        pit = np.ones((8, 2), bool)
        quotes = pit.copy()
        term = np.zeros_like(pit)
        ratios = np.ones(pit.shape)
        base, _ = simulate(pit, quotes, ratios, term, [0, 3, 5], .001, quoted_only=True)
        pit[4:] = False
        quotes[4:, 0] = False
        ratios[4:, 0] = .25
        term[4, 1] = True
        changed, _ = simulate(pit, quotes, ratios, term, [0, 3, 5], .001, quoted_only=True)
        np.testing.assert_array_equal(base[:4], changed[:4])

    def test_proxy_requires_suffix_exit_and_missing_quote(self):
        days = pd.to_datetime(["2010-01-29", "2010-02-01", "2010-02-02"])
        pit = pd.DataFrame([[True, True], [False, False], [False, False]],
                           index=days, columns=["A-201002", "B"])
        panel = pd.DataFrame(np.nan, index=days, columns=pit.columns)
        self.assertEqual(np.argwhere(terminal_proxy(pit, panel)).tolist(), [[1, 0]])
        panel.iloc[1, 0] = 5
        self.assertFalse(terminal_proxy(pit, panel).any())

    def test_calendar_uses_prior_session_signal(self):
        days = pd.to_datetime(["2018-03-28", "2018-03-29", "2018-04-02"])
        self.assertEqual(rebalance_signals(days, "M").tolist(), [1])
        self.assertEqual(rebalance_signals(days, "W-FRI").tolist(), [1])


if __name__ == "__main__":
    unittest.main()
