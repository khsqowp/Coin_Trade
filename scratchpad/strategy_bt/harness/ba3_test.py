"""Run with the repository venv and -B. No source market data is read."""
import os
from dataclasses import replace
import unittest

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ba3_engine import FEE, fixed_weights, thresholds, validate_dates
from ba3_analysis import adjustments, estimate_trials, fine_rules, terrain
from ba3_run import (ROW, corrections, digest, infer_gate, require_trading_data_dir,
                     require_within_trading_data, score_for, surface_scan, synthetic, window)


class TestGrid(unittest.TestCase):
    def test_frozen_coin_funding_cost_delay(self):
        import hx_coin as hx

        panel = synthetic(days=48)
        panel = panel.slice(0, 25, np.arange(5))
        n, m = panel.opens.shape
        dates = pd.DatetimeIndex(panel.dates, tz="UTC")
        z = np.zeros((n-1, m))
        ref = hx.CryptoPanel("um", panel.symbols, dates.asi8 // 10**6, dates,
                             panel.opens, z, z, panel.closes, z, z,
                             panel.settlements, z, 0., None)
        days = np.arange(1, n-1, 3)
        rng = np.random.default_rng(5)
        weights = rng.dirichlet(np.ones(m), len(days))
        weights[1::2, -1] = 0.
        tape = np.full((1, n, m), np.nan)
        tape[:, days] = weights
        for fee, lag in hx.SCENARIOS.values():
            expected, _, _ = hx.simulate_weights(ref, days, weights, fee, lag)
            nav, ep = fixed_weights(panel, tape, fee, lag)
            np.testing.assert_allclose(nav[0], expected.nav, atol=2e-12, rtol=0)
            pnl = np.array([x[0] for x in expected.trades])
            np.testing.assert_allclose(ep[:3].sum(axis=2)[:, 0],
                [len(pnl), np.maximum(pnl, 0.).sum(), np.maximum(-pnl, 0.).sum()], atol=2e-12, rtol=0)

    def test_frozen_us_cost_delay(self):
        import hx_us

        panel = synthetic("us_etf", days=42, n=11)
        rng = np.random.default_rng(19)
        days = np.arange(2, len(panel.dates)-1, 3)
        weights = rng.dirichlet(np.ones(11), len(days))
        tape = np.full((1, len(panel.dates), 11), np.nan)
        tape[:, days] = weights
        for fee, lag in hx_us.L.SCENARIOS.values():
            observed, _ = fixed_weights(panel, tape, fee, lag)
            oracle, *_ = hx_us.L.simulate(panel.opens, panel.closes, days, weights, fee, lag)
            np.testing.assert_allclose(observed[0], oracle, atol=2e-12, rtol=0)

    def test_grid_cell_maps_to_frozen_tape(self):
        import hx_us

        panel = synthetic("us_etf", days=33, n=11)
        signal = np.ones_like(panel.opens)*100
        nav, _ = thresholds(panel, signal, np.asarray([[50., 20., 0., 0.]]), .001, 2)
        days = np.arange(len(panel.dates)-1)
        expected, *_ = hx_us.L.simulate(panel.opens, panel.closes, days,
                                        np.full((len(days), 11), 1/11), .001, 2)
        np.testing.assert_allclose(nav[0], expected, atol=2e-12, rtol=0)

    def test_prefix_causality_and_blocks(self):
        panel = synthetic()
        signal = score_for(panel, "momentum")
        rule = np.array([[55., 47., .04, .03], [50., 40., .1, 0.]])
        for lag in (1, 2):
            before, _ = thresholds(panel, signal, rule, FEE["coin"], lag)
            latter = panel.closes.copy()
            latter[54:] *= 3.
            altered = replace(panel, closes=latter)
            after, _ = thresholds(altered, score_for(altered, "momentum"), rule, FEE["coin"], lag)
            np.testing.assert_array_equal(before[:, :54], after[:, :54])
            prefix = panel.slice(0, 54, np.arange(len(panel.symbols)))
            cut, _ = thresholds(prefix, score_for(prefix, "momentum"), rule, FEE["coin"], lag)
            np.testing.assert_array_equal(before[:, :53], cut[:, :53])
            for i in range(len(rule)):
                single, _ = thresholds(panel, signal, rule[i:i+1], FEE["coin"], lag)
                np.testing.assert_allclose(single[0], before[i], atol=2e-12, rtol=0)

    def test_stop_is_next_open(self):
        panel = synthetic("us_etf", days=8, n=1)
        opening = np.full((8, 1), 100.)
        close = opening.copy()
        close[2, 0] = 85.
        opening[3, 0] = 80.
        panel = replace(panel, opens=opening, closes=close)
        signal = np.ones_like(opening) * 100
        signal[3:] = 40.
        nav, ep = thresholds(panel, signal, np.array([[80., 20., 0., .10]]), 0., 1)
        np.testing.assert_allclose(nav[0, 1:5], [1., .85, .8, .8])
        self.assertEqual(ep[0, 0, 3], 1)

    def test_forced_settlement_haircut(self):
        panel = synthetic()
        signal = np.full_like(panel.opens, 100.)
        rule = np.array([[80., 0., 0., 0.]])
        nav, ep = thresholds(panel, signal, rule, FEE["coin"], 1)
        baseline, _ = thresholds(replace(panel, haircut=0.), signal, rule, FEE["coin"], 1)
        self.assertEqual(ep[3].sum(), 2)
        self.assertLess(nav[0, -1], baseline[0, -1])

    def test_terrain_counts_and_corrections(self):
        scores = np.ones((5,))
        scores[3] = 10.
        _, flags = terrain(scores)
        self.assertTrue(flags[1])
        self.assertFalse(flags[3])
        axes = ((0, 1, 2, 3, 4, 5, 6), (1,), (0,), (0,))
        coarse = (axes[0][::2], *axes[1:])
        fine = list(fine_rules(axes, [(1, 0, 0, 0), (2, 0, 0, 0)], coarse))
        self.assertEqual(sorted(x[0] for x in fine), [1, 3, 5])
        bonf, holm = adjustments([.001, .004], 20)
        np.testing.assert_allclose(bonf, [.02, .08])
        np.testing.assert_allclose(holm, [.02, .076])
        self.assertEqual(estimate_trials([[1, 2, 3], [3, 2, 1], [1, 0, 1]]), 2)
        self.assertEqual(digest({"b": 1, "a": 2}), digest({"a": 2, "b": 1}))

    def test_fine_surface_persists_every_rule(self):
        panel = synthetic()
        score = score_for(panel, "momentum")
        cols = np.arange(4)
        dataset = (window(panel, score, 0, 41, cols), window(panel, score, 40, 81, cols))
        axes = ((30., 35., 40., 45., 50.), (20.,), (0.,), (0.,))
        coarse = (axes[0][::2], *axes[1:])
        _, flags = terrain(np.ones((3, 1, 1, 1)))
        buffer = pa.BufferOutputStream()
        with pq.ParquetWriter(buffer, ROW, compression="zstd") as writer:
            count, grid, _ = surface_scan(writer, dataset, "momentum",
                fine_rules(axes, np.argwhere(flags), coarse), 0, "fine", 1, axes)
        result = pq.read_table(pa.BufferReader(buffer.getvalue()))
        self.assertEqual(count, 4)
        self.assertEqual(result.num_rows, count)
        self.assertEqual(sorted(rule[0] for rule in grid), [35., 45.])
        self.assertEqual(set(result["stage"].to_pylist()), {"fine"})

    def test_paths_and_training_cutoff(self):
        for market, end in (("coin", "2023-11-07"), ("us_etf", "2018-10-27"), ("kr", "2018-10-27")):
            with self.assertRaises(ValueError):
                validate_dates(["2015-01-01", "2015-01-02", end], market)
        with self.assertRaises(RuntimeError):
            require_within_trading_data("../ba3_escape")
        with self.assertRaises(RuntimeError):
            require_trading_data_dir(None)
        self.assertTrue(require_trading_data_dir(os.environ["TRADING_DATA_DIR"]).is_absolute())

    def test_outer_gate_null_and_parquet_rows(self):
        panel = synthetic()
        signal = score_for(panel, "momentum")
        buffer = pa.BufferOutputStream()
        with pq.ParquetWriter(buffer, ROW, compression="zstd") as writer:
            count, gates, daily = infer_gate(writer, (panel, signal), "momentum", (45., 30., 0., 0.),
                0, (0, 61, 121, np.arange(4), np.arange(4, 8)))
        written = pq.read_table(pa.BufferReader(buffer.getvalue()))
        self.assertEqual(written.num_rows, count)
        self.assertEqual(count, 15)
        self.assertEqual(gates["null_stats"]["n_shifts"], 1000)
        self.assertGreaterEqual(gates["null_stats"]["emp_p_net"], 1/1001)
        item = dict(gates=gates)
        self.assertEqual(corrections([], [(item, daily)], count, 1000)["raw_trials"], 1015)
        self.assertFalse(gates["corrected_null_pass"])
        self.assertFalse(gates["all_pass"])
        self.assertIn("survivorship_pass", gates)
        self.assertIn(2018, gates["missing_bear_years"])
        self.assertEqual(len({row["row_id"] for row in written.to_pylist()}), count)
        pairs = [r for r in written.to_pylist() if r["window"] == "time_second_full"]
        self.assertEqual(len({r["pair_key"] for r in pairs}), 3)
        self.assertTrue(all(r["counts_in_denominator"] and r["SURVIVORSHIP_FLAG"] is not None for r in pairs))


if __name__ == "__main__":
    unittest.main()
