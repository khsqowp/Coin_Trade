"""Z51 unit and look-ahead checks. Prints no strategy results."""
import os
import unittest

import numpy as np
import pandas as pd

import z51_run as R
from ba2_eval import holm_adjust
from z37_portfolio import PROFILES, target_book, score_grid
from z40_signals import scores as z40_scores


def arrays():
    """Synthetic panel with the same mask conventions as the pre2020 npz."""
    rng = np.random.default_rng(7)
    T, N = 240, 12
    dates = pd.date_range("2018-01-01", periods=T, tz="UTC")
    closes = np.exp(np.cumsum(rng.normal(0, .03, (T, N)), axis=0)) * 100
    tradable = np.ones((T, N), bool)
    tradable[:30, 6:] = False
    eligible = tradable & (np.arange(T)[:, None] > 40)
    closes = np.where(tradable, closes, np.nan)
    quote = np.where(tradable, 1e6 * rng.uniform(.5, 2, (T, N)), np.nan)
    return dates, closes, tradable, eligible, quote


def panel_of(dates, closes, tradable, eligible):
    from k1_view import Panel
    T, N = closes.shape
    filled = pd.DataFrame(closes).ffill().bfill().to_numpy()
    return Panel("coin_um", dates, tuple(f"S{i}USDT" for i in range(N)), filled, filled,
                 np.zeros((T, 3, N)), tradable, eligible, np.zeros((T, N), bool), 0.)


class Pre2020Checks(unittest.TestCase):
    def test_panel_file_and_guard(self):
        if not R.NPZ.exists():
            self.skipTest("panel not present")
        env = R.load()
        self.assertEqual(len(env["panel"].dates), 867)
        self.assertEqual(env["panel"].dates[-1].date().isoformat(), "2019-12-31")
        self.assertTrue(np.isfinite(env["panel"].closes).all())

    def test_cell_definitions(self):
        if not R.NPZ.exists():
            self.skipTest("panel not present")
        env = R.load()
        cells = R.build_cells(env)
        fams = [c[0] for c in cells]
        self.assertEqual(fams.count("Z37"), 48)
        self.assertEqual(fams.count("Z40"), 14)
        self.assertFalse(any("volume_change" in c[1] for c in cells))
        self.assertFalse(any("funding" in c[1] for c in cells))
        self.assertEqual(len(cells), 62)

    def test_fill_keeps_observed_values(self):
        raw = np.array([[np.nan, 2.], [3., np.nan], [4., 5.]])
        out = R.fill(raw)
        self.assertEqual(out[1, 0], 3.)
        self.assertTrue(np.isfinite(out).all())
        self.assertEqual(out[0, 0], 3.)  # leading gap filled from first observation

    def test_holm_denominator_is_conservative(self):
        p = [.01, .02, .5]
        base = holm_adjust(p, 3)
        big = holm_adjust(p, 4_327_751 + 3)
        self.assertTrue(all(b >= a for a, b in zip(base, big)))

    def test_ew_benchmark_weights_sum_to_one(self):
        dates, closes, tradable, eligible, quote = arrays()
        panel = panel_of(dates, closes, tradable, eligible)
        orders = R.ew_orders(panel, 60)
        for d, target in list(orders.items())[:20]:
            if target.weights:
                self.assertAlmostEqual(sum(target.weights.values()), 1.0, places=12)

    def test_no_lookahead_signals_and_books(self):
        """Truncating future rows must not change decisions made on earlier rows."""
        dates, closes, tradable, eligible, quote = arrays()
        cut = 150
        full = R.build_source(tradable, eligible, closes, quote)
        short = R.build_source(tradable[:cut], eligible[:cut], closes[:cut], quote[:cut])
        for name, a, b in (
            ("z37", score_grid(full), score_grid(short)),
        ):
            for key in a:
                if key[0][0] == "volume_change":
                    continue
                x, y = a[key][:cut - 3], b[key][:cut - 3]
                self.assertTrue(np.array_equal(x, y, equal_nan=True), (name, key))
        g_full = z40_scores(full, closes[:-1, 0])
        g_short = z40_scores(short, closes[:cut - 1, 0])
        for key in g_short:
            if key[0] in R.Z40_SKIP:
                continue
            self.assertTrue(np.array_equal(g_full[key][:cut - 3], g_short[key][:cut - 3], equal_nan=True), key)
        p_full = panel_of(dates, closes, tradable, eligible)
        p_short = panel_of(dates[:cut], closes[:cut], tradable[:cut], eligible[:cut])
        score = g_full[("max", 14)]
        allowed = np.ones(closes.shape[1], bool)
        o_full, _ = target_book(score, p_full, allowed, 60, 3, PROFILES[0])
        o_short, _ = target_book(g_short[("max", 14)], p_short, allowed, 60, 3, PROFILES[0])
        for d in o_short:
            if d < cut - 3:
                self.assertEqual(o_full[d].weights, o_short[d].weights, d)


if __name__ == "__main__":
    unittest.main(verbosity=2)
