"""Synthetic PIT, exposure, and execution parity checks for M4."""
import unittest
from io import BytesIO
from dataclasses import replace

import numpy as np
import pandas as pd

import hx_coin as H
from h5_coin_core import simulate_weights_fast
from m4_run import R2_AXES, R3_GRIDS, kraken_prefix
from m4_plugins import ALT, BTC, DAY, FAMILIES, MINUTE, build_plugin, funding_feature, minute_features


class M4Tests(unittest.TestCase):
    def test_minute_publication_boundary(self):
        times = np.arange(2880) * MINUTE
        frames = {f"spot_{s}": pd.Series(100.0, index=times) for s in (BTC, *ALT)}
        for key in ("um_btc", "kraken_btc_usdt"):
            frames[key] = pd.Series(100.0, index=times)
        for key in ("premium_btc", "premium_eth"):
            frames[key] = pd.Series(0.01, index=times)
        before = minute_features(frames)
        for factor, values in enumerate(frames.values(), start=2):
            values.loc[DAY - 2 * MINUTE:] *= factor
        after = minute_features(frames)
        pd.testing.assert_series_equal(before.iloc[0], after.iloc[0])
        for column in ("premium", "basis", "ratio", "dominance", "kraken_gap"):
            self.assertNotEqual(before.iloc[1][column], after.iloc[1][column])
        frames["premium_btc"].loc[:20 * MINUTE] = np.nan
        self.assertTrue(np.isnan(minute_features(frames).iloc[0]["premium"]))

    def test_kraken_price_parser_stops_before_boundary_payload(self):
        csv = BytesIO(b"60,1,2,3,4,5,6\n120,2,3,4,5,6,7\n180,do-not-parse\n240,do-not-read\n")
        values = kraken_prefix(csv, 60, 180)
        self.assertEqual(list(values.items()), [(60000, 4.0), (120000, 5.0)])
        self.assertEqual(csv.readline(), b"240,do-not-read\n")

    def test_funding_publication_boundary_and_missingness(self):
        times = [0, DAY // 3, 2 * DAY // 3, DAY - MINUTE, DAY + MINUTE, DAY + 2 * MINUTE]
        rates = pd.Series([1, 2, 3, 7, 4, 5], index=times)
        self.assertEqual(funding_feature(rates).tolist(), [6, 16])
        self.assertTrue(np.isnan(funding_feature(rates.drop(DAY + MINUTE)).iloc[1]))

    def test_all_plugins_prefix_invariance_and_exposure(self):
        dates = pd.date_range("2021-01-01", periods=160, tz="UTC")
        rng = np.random.default_rng(20261206)
        columns = sorted({fields[1] for fields in FAMILIES.values()})
        features = pd.DataFrame(rng.normal(size=(len(dates), len(columns))), index=dates, columns=columns)
        symbols = H.UM_SYMBOLS
        raw = rng.uniform(1, 100, (len(dates), len(symbols)))
        sf = H.SignalFrame("um", symbols, dates, raw, raw, raw, raw, raw, raw, raw, symbols.index(BTC))
        cut = 110
        future = features.copy()
        future.iloc[cut:] *= -1000
        future_raw = raw.copy()
        future_raw[cut:] *= 200
        grids = [(key, None, 2, 1.0) for key in FAMILIES]
        grids += [(key, axes, 1, 1.0) for key, axes in R2_AXES.items()]
        grids += [(key, axes, 2, exposure) for key, (axes, exposure) in R3_GRIDS.items()]
        for key, axes, step, exposure in grids:
            plugin = build_plugin(features, key, axes, step, exposure)
            other = build_plugin(future, key, axes, step, exposure)
            for a in plugin.axes[0]:
                for b in plugin.axes[1]:
                    with self.subTest(family=key, a=a, b=b):
                        days = np.arange(plugin.warmup, len(dates), plugin.step(a, b))
                        expected = plugin.fn(sf, days, a, b)
                        actual = other.fn(replace(sf, closes=future_raw, funding=future_raw), days, a, b)
                        np.testing.assert_array_equal(expected[days < cut], actual[days < cut])
                        self.assertTrue(np.isfinite(expected).all())
                        self.assertTrue((np.abs(expected).sum(axis=1) <= exposure + 1e-12).all())
                        if plugin.long_only:
                            self.assertTrue((expected >= 0).all())

    def test_next_open_delay_funding_and_fast_null_parity(self):
        dates = pd.date_range("2022-01-01", periods=8, tz="UTC")
        opens = np.arange(10.0, 18.0)[:, None]
        closes = opens + 0.1
        closes[-1] = opens[-1]
        settlements = np.full((len(opens), 3, 1), 0.001)
        complete = opens[:-1]
        panel = H.CryptoPanel("um", (BTC,), dates.asi8 // 1_000_000, dates, opens, complete,
                              complete, closes, complete, complete, settlements, complete, 0, None)
        days, weights = np.array([1, 4]), np.array([[1.0], [-1.0]])
        for fee, lag in H.SCENARIOS.values():
            path, _, _ = H.simulate_weights(panel, days, weights, fee, lag)
            self.assertEqual(path.nav[:1 + lag], [1.0] * (1 + lag))
            no_funding = replace(panel, settlements=np.zeros_like(settlements))
            free, _, _ = H.simulate_weights(no_funding, days, weights, fee, lag)
            self.assertNotEqual(path.nav[1 + lag], free.nav[1 + lag])
            failed, net, _, _ = simulate_weights_fast(opens, closes, settlements, days, weights, fee, lag)
            self.assertFalse(failed)
            self.assertAlmostEqual(net, path.nav[-1] - 1.0, places=12)


if __name__ == "__main__":
    unittest.main()
