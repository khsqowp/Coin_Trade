"""Z63 unit tests: pins, no-look-ahead, toy cost accounting, listing rules, mutation detection."""
import unittest

import numpy as np

import z63_model as m
import z63_run

FEE = 6 / 10_000
START_MS = 1_577_836_800_000  # 2020-01-01 00:00 UTC
HOUR = m.HOUR_MS


def panel(seed=0, n=120, listed=None):
    rng = np.random.default_rng(seed)
    k = len(m.SYMBOLS)
    base = 100 * np.exp(np.cumsum(rng.normal(0, .01, (n, k)), axis=0))
    opens = base.copy()
    closes = base * np.exp(rng.normal(0, .003, (n, k)))
    if listed:
        for j, first in listed.items():
            opens[:first, j] = np.nan
            closes[:first, j] = np.nan
    axis = START_MS + HOUR * np.arange(n)
    return dict(axis=axis, opens=opens, closes=closes)


def all_cells():
    return [c for c in m.PINNED]


def lookahead_violations(shift=1, t=40, seed=3):
    base = panel(seed)
    changed = {k: v.copy() for k, v in base.items() if k != "axis"}
    changed["closes"][t:] *= 0.7
    changed["opens"][t:] *= 0.93
    alt = dict(axis=base["axis"], **changed)
    bad = []
    for cell in all_cells():
        before = m.signal_weights(base, cell, "full", shift=shift)
        after = m.signal_weights(alt, cell, "full", shift=shift)
        if not np.allclose(before[:t + 1], after[:t + 1], equal_nan=True):
            bad.append(cell)
    if bad:
        raise AssertionError(f"look-ahead in {bad}")


def toy_total(fee):
    p = np.full((6, 1), 100.)
    p = np.hstack((p, p))  # two identical assets, weight only on the first
    w = np.zeros((6, 2))
    w[:, 0] = 1.
    logret, _ = m.simulate(p, w, np.zeros(6, dtype=bool), fee)
    return logret.sum()


class Z63Tests(unittest.TestCase):
    def test_pinned_selection_matches_z41_train(self):
        top, _ = z63_run.select()
        self.assertEqual(len(top), 20)
        self.assertEqual(tuple(top), m.PINNED)

    def test_family_and_pin_sizes(self):
        self.assertEqual(len(set(m.PINNED)), 20)
        self.assertLessEqual(len(m.PINNED), 20)

    def test_no_lookahead_for_all_cells(self):
        lookahead_violations(shift=1)

    def test_toy_cost_accounting(self):
        expected = np.log((1 - FEE) / (1 + FEE))
        self.assertAlmostEqual(toy_total(FEE), expected, places=12)

    def test_cost_is_monotone(self):
        self.assertLess(toy_total(12 / 10_000), toy_total(6 / 10_000))

    def test_hold_bars_have_no_turnover(self):
        p = np.full((5, 2), 100.)
        logret, turnover = m.simulate(p, np.zeros((5, 2)), np.ones(5, dtype=bool), FEE)
        self.assertEqual(turnover, 0.)
        self.assertTrue(np.allclose(logret, 0.))

    def test_listing_aware_zero_weight_before_listing(self):
        base = panel(1, listed={1: 10})
        w = m.signal_weights(base, ("hour", 0), "full")
        self.assertTrue(np.all(w[:10, 1] == 0))
        self.assertTrue(np.allclose(w[:4, 0], 0.25) and np.all(w[:4, 1] == 0))  # four listed names at bars 0-3

    def test_daily_ew_resets_at_utc_midnight_and_holds_between(self):
        p = panel(2, n=50)
        w, hold = m.benchmark_weights(p, "ew_daily")
        hours = (p["axis"] // HOUR) % 24
        self.assertTrue(np.all(hold[hours == 0] == False))  # noqa: E712
        self.assertTrue(np.all(hold[hours != 0]))
        self.assertTrue(np.allclose(w[0], 0.2))

    def test_gap_fill_and_hold_flags(self):
        opens = np.full((12, 2), 100.)
        closes = np.full((12, 2), 100.)
        opens[5, 0] = np.nan
        closes[8, 1] = np.nan
        opens_f, closes_f, gap = m.fill_gaps(opens, closes)
        self.assertEqual(opens_f[5, 0], 100.)
        self.assertEqual(set(np.flatnonzero(gap)), {5, 9, 10})

    def test_panel_axis_is_milliseconds(self):
        import pandas as pd
        import z63_run
        frame = pd.DataFrame({1: [100.], 4: [100.]}, index=pd.DatetimeIndex([pd.Timestamp("2020-01-01 01:00", tz="UTC")]))
        frames = {sym: frame for sym in m.SYMBOLS}
        panel, _ = z63_run.build_panel(frames, "2020-01-01 00:00", "2020-01-01 03:00")
        self.assertEqual(int(panel["axis"][0]), z63_run.ms("2020-01-01 00:00"))
        self.assertEqual(int(panel["axis"][1] - panel["axis"][0]), 3_600_000)

    # mutation tests: each mutant must be caught by the matching assertion
    def test_mutation_cost_removed_is_detected(self):
        with self.assertRaises(AssertionError):
            self.assertAlmostEqual(toy_total(0.), np.log((1 - FEE) / (1 + FEE)), places=12)

    def test_mutation_same_bar_fill_is_detected(self):
        with self.assertRaises(AssertionError):
            lookahead_violations(shift=0)

    def test_mutation_sign_flip_is_detected(self):
        p = panel(4, n=30)
        p["closes"][10:, 0] *= 1.02  # BTC +2% completed bar 10, so alts trigger for bar 11
        good = m.signal_weights(p, ("lag", 1, 1), "full", sign=1)
        mutant = m.signal_weights(p, ("lag", 1, 1), "full", sign=-1)
        with self.assertRaises(AssertionError):
            self.assertGreater(mutant[11, 1:].sum(), 0.)
        self.assertGreater(good[11, 1:].sum(), 0.)


if __name__ == "__main__":
    unittest.main()
