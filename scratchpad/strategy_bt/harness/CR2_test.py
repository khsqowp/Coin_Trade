"""Synthetic CR2 prefix, neutralization, and accounting tests."""
import unittest
from dataclasses import replace

import numpy as np
import pandas as pd

from CR2_factors import factors, portfolio
from CR2_null import simulate_batch
from h10_delisted_panel import DynamicPanel, simulate_weights_dynamic
from CR2_panel import CryptoPanel
from CR2_run import btc_buy_hold


def fixture(n=420, names=13):
    rng = np.random.default_rng(15)
    dates = pd.date_range("2020-11-01", periods=n + 1, tz="UTC")
    close = np.exp(np.cumsum(rng.normal(0, .018, (n + 1, names)), axis=0))
    opening = close * np.exp(rng.normal(0, .002, close.shape))
    qvol = rng.uniform(1000, 10000, (n, names))
    funding = rng.normal(0, .00015, (n + 1, 3, names))
    panel = CryptoPanel(
        universe="um", symbols=("BTCUSDT",) + tuple(f"C{i}" for i in range(names - 1)), dates=dates,
        index_ms=dates.as_unit("ms").asi8, opens=opening, closes=close,
        highs=close[:-1] * 1.01, lows=close[:-1] * .99, volume=qvol, qvol_eff=qvol,
        settlements=funding, funding=funding[:-1].sum(axis=1), btc_2018=None, btc_2022=None,
    )
    return panel


class CR2Tests(unittest.TestCase):
    def test_prefix_mutations_and_next_open(self):
        panel = fixture()
        ix = 390
        aux = pd.DataFrame(panel.closes[:-1], columns=panel.symbols)
        revised = aux.copy()
        revised.iloc[ix:] *= 1.7
        changed = {}
        for name in ("closes", "funding", "highs", "qvol_eff"):
            x = getattr(panel, name).copy()
            x[ix:] *= 1.4
            changed[name] = x
        original, beta, valid = factors(panel, aux * 1.02, aux, aux)
        mutated, new_beta, new_valid = factors(replace(panel, **changed), revised * 1.02, revised, revised)
        self.assertEqual(len(original), 18)
        for key, score in original.items():
            np.testing.assert_allclose(score[:ix], mutated[key][:ix], equal_nan=True)
            for mode in ("neutral", "long"):
                np.testing.assert_allclose(portfolio(score[:ix], beta[:ix], valid[:ix], mode),
                                           portfolio(mutated[key][:ix], new_beta[:ix], new_valid[:ix], mode))
        self.assertTrue(np.isfinite(original["mom07"][ix:]).any())
        self.assertTrue(np.nanmax(np.abs(original["basis"][ix:] - mutated["basis"][ix:])) > 0)

    def test_btc_spot_benchmark_accounting(self):
        ret = btc_buy_hold(100.0, np.array([110.0, 95.0, 120.0]), .0006)
        self.assertAlmostEqual(float(np.prod(1 + ret)), 1.2 * (1 - .0006) / (1 + .0006))
        with self.assertRaises(ValueError):
            btc_buy_hold(100.0, np.array([100.0, np.nan]), .0006)

    def test_neutrality_and_unavailable_names(self):
        score = np.arange(12, dtype=float)[None]
        beta = np.array([.5, .2, .9, .8, .5, .4, .5, 1, 1, 1.5, .5, .7])[None]
        valid = np.ones_like(score, dtype=bool)
        valid[0, -1] = False
        w = portfolio(score, beta, valid, "neutral")
        self.assertAlmostEqual(float(w.sum()), 0, places=12)
        self.assertAlmostEqual(float((w * beta).sum()), 0, places=12)
        self.assertAlmostEqual(float(abs(w).sum()), 1, places=12)
        self.assertEqual(w[0, -1], 0)
        self.assertAlmostEqual(float(portfolio(score, beta, valid, "long").sum()), 1)

    def test_frozen_parity_gap_delisting_funding_and_delay(self):
        panel = fixture(n=35)
        valid = np.ones_like(panel.opens, dtype=bool)
        valid[8, 0] = False
        valid[12:, 1] = False
        dp = DynamicPanel(panel, valid, panel.opens, panel.closes,
                          (None, 11) + (None,) * 11, (), {})
        days = np.arange(0, 32, 2)
        weights = np.zeros((len(days), 2, len(panel.symbols)))
        weights[:, 0, :3] = (.3, -.5, .2)
        weights[:, 1, :3] = (-.1, .4, -.5)
        for lag in (1, 2):
            batch = simulate_batch(dp, days, weights, .0006, lag)
            self.assertEqual(batch[0, 0], 1)
            for path in range(2):
                frozen, _, _, events = simulate_weights_dynamic(dp, days, weights[:, path], .0006, lag)
                self.assertEqual(len(events), 1)
                np.testing.assert_allclose(batch[:, path], frozen.nav, rtol=1e-9)
        # Close and funding at the first signal precede the entry.
        altered = panel.settlements.copy()
        altered[0] *= 100
        before = replace(dp, panel=replace(panel, settlements=altered))
        np.testing.assert_allclose(simulate_batch(before, days, weights, .0006),
                                   simulate_batch(dp, days, weights, .0006))


if __name__ == "__main__":
    unittest.main()
