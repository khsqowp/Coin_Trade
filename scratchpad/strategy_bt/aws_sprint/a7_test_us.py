"""Synthetic verification for the A7 frozen TRAIN runner."""

from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import a7_us as a7
from lane_n import simulate


class A7Tests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(7)
        self.dates = pd.bdate_range("2007-01-01", periods=700)
        prices = 100 * np.exp(rng.normal(0, 0.015, (700, len(a7.SYMBOLS))).cumsum(axis=0))
        self.closes = pd.DataFrame(prices, index=self.dates, columns=a7.SYMBOLS)
        self.opens = self.closes * 0.999
        rates = 3 + rng.normal(0, 0.1, (700, 4)).cumsum(axis=0)
        self.rates = pd.DataFrame(rates, columns=a7.YIELDS).assign(date=self.dates)

    def test_joint_fill_and_lag(self):
        rates = self.rates.copy()
        rates.loc[1:4, "3_mo"] = np.nan
        rates.loc[0, "3_mo"] = 0
        yields, gaps = a7.available_yields(rates, self.dates)
        self.assertEqual(gaps, 4)
        self.assertTrue(yields.iloc[0].isna().all())
        self.assertEqual(yields.iloc[4]["3_mo"], 0)
        self.assertTrue(yields.iloc[5].isna().all())

    def test_curve_regimes(self):
        yields, _ = a7.available_yields(self.rates, self.dates)
        days = a7.signal_days(len(yields))
        neutral = a7.curve_targets(yields, days, 126, 1000)
        np.testing.assert_equal(neutral[:, a7.SYMBOLS.index("TLT")], 0.5)
        tight = a7.curve_targets(yields, days, 126, 0.01)
        self.assertTrue((tight[:, a7.SYMBOLS.index("SPY")] > 0).any())
        self.assertTrue((tight[:, a7.SYMBOLS.index("GLD")] > 0).any())
        np.testing.assert_equal(tight.sum(axis=1), 1)

    def test_vol_formula_and_zero_variance(self):
        row, window, lookback = 252, 20, 126
        target = a7.vol_targets(self.closes, [row], window, lookback)[0]
        log = np.log(self.closes.iloc[:, a7.NINE].to_numpy())
        var = np.diff(log[row - window:row + 1], axis=0).var(axis=0, ddof=1)
        raw = np.where(log[row] > log[row - lookback], 1.5, 0.5) / var
        np.testing.assert_allclose(target[a7.NINE], raw / raw.sum())
        self.assertEqual(np.count_nonzero(target), 9)
        with self.assertRaises(ValueError):
            a7.vol_targets(self.closes * 0 + 1, [row], window, lookback)

    def test_future_mutations_preserve_targets_and_nav_prefix(self):
        end = 420
        days = a7.signal_days(len(self.dates))
        rates = self.rates.copy()
        rates.loc[end + 1:, "2_yr"] += 30
        changed = self.closes.copy()
        changed.iloc[end + 1:] *= 3
        original_yields, _ = a7.available_yields(self.rates, self.dates)
        changed_yields, _ = a7.available_yields(rates, self.dates)
        families = [
            (a7.curve_targets(original_yields, days, 63, 0.5),
             a7.curve_targets(changed_yields, days, 63, 0.5)),
            (a7.vol_targets(self.closes, days, 40, 126),
             a7.vol_targets(changed, days, 40, 126)),
        ]
        for before, after in families:
            np.testing.assert_equal(before[days <= end], after[days <= end])
            for lag in (1, 2):
                nav, *_ = simulate(self.opens.to_numpy(), self.closes.to_numpy(), days, before, 0.001, lag)
                altered, *_ = simulate((changed * 0.999).to_numpy(), changed.to_numpy(), days, after, 0.001, lag)
                np.testing.assert_equal(nav[:end + 1], altered[:end + 1])

    def test_full_synthetic_grids(self):
        families, quality = a7.run(self.opens, self.closes, self.rates)
        self.assertEqual(sum(f["settings"] for f in families.values()), 48)
        self.assertEqual(quality["joint_treasury_gap_sessions"], 0)
        for family in families.values():
            self.assertEqual(len(family["cells"]), 24)
            for cell in family["cells"]:
                self.assertEqual(set(cell["paths"]), {"base", "cost_2x", "delay_1bar"})

    def test_clearing_cost_and_delay(self):
        prices = np.ones((7, len(a7.SYMBOLS)))
        target = np.eye(len(a7.SYMBOLS))[[0, 1]]
        base, first, reallocations, _ = simulate(prices, prices, [0, 4], target, 0.001, 1)
        delayed, delayed_first, delayed_reallocations, _ = simulate(prices, prices, [0, 4], target, 0.001, 2)
        self.assertEqual((first, reallocations, delayed_first, delayed_reallocations), (1, 1, 2, 0))
        self.assertAlmostEqual(base[-1], ((1 - 0.001) / (1 + 0.001)) ** 2)
        self.assertAlmostEqual(delayed[-1], (1 - 0.001) / (1 + 0.001))

    def test_manifest_exactness(self):
        rows = [f"raw/{key},{a7.INPUTS[key][0]},{a7.INPUTS[key][1]}" for key in a7.KEYS]
        header = "key,size_bytes,sha256\n"
        with patch.object(a7, "data_path", lambda path: path), patch.object(a7, "pinned_snapshot", return_value=b"x"):
            with patch.object(a7, "read_regular", return_value=(header + "\n".join(rows)).encode()):
                snapshots, _ = a7.verify_inputs(Path("unused"))
                self.assertEqual(set(snapshots), set(a7.KEYS))
            with patch.object(a7, "read_regular", return_value=(header + "\n".join(rows + rows)).encode()):
                with self.assertRaises(ValueError):
                    a7.verify_inputs(Path("unused"))


if __name__ == "__main__":
    unittest.main()
