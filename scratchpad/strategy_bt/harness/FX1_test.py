"""FX1 synthetic regressions. No market inputs."""
from dataclasses import replace
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
import unittest

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ba3_analysis import dsr, neighbors, terrain
from ba3_engine import _trade, fixed_weights, thresholds
from ba3_run import (PartWriter, load_panel, records, registered_execution, require_within_trading_data, score_for, synthetic)


class FX1(unittest.TestCase):
    def test_no_short_with_locked_nav(self):
        delta = _trade(np.array([[1., 0.]]), np.array([-.5]), np.ones(2),
                       np.array([[0., 1.]]), np.array([True, False]), .0006)
        np.testing.assert_array_equal(delta, [[0., 0.]])

    def test_past_eligibility(self):
        panel = synthetic("us_etf", days=10, n=1)
        panel.eligible[:5] = False
        score = score_for(panel, "momentum", (5, 1))
        self.assertTrue(np.isnan(score[5:9]).all())

    def test_deflation_with_constant_dispersion(self):
        daily = np.array([.01, -.01, .03, .01, .02, -.01])
        self.assertLess(dsr(daily, 1_000_000_000, 0), dsr(daily, 1, 0))

    def test_no_entry_from_failed_order(self):
        panel = synthetic("us_etf", days=8, n=1)
        panel.tradable[1] = False
        signal = np.full((8, 1), 40.)
        signal[0] = 90.
        _, ep = thresholds(panel, signal, np.array([[80., 20., 0., 0.]]), 0., 1)
        self.assertEqual(ep[0].sum(), 0)

    def test_no_entry_from_pending_stop(self):
        panel = synthetic("us_etf", days=10, n=1)
        opening = np.full((10, 1), 100.)
        close = opening.copy()
        close[4] = 85.
        signal = np.full_like(close, 40.)
        signal[[0, 5]] = 90.
        nav, ep = thresholds(replace(panel, opens=opening, closes=close), signal,
                             np.array([[80., 20., 0., .10]]), 0., 2)
        self.assertEqual(ep[0].sum(), 1)
        self.assertEqual(ep[0, 0, 6], 1)

    def test_terrain_matches_scalar_for_edges_and_missing_values(self):
        rng = np.random.default_rng(22)
        score = rng.random((7, 9, 3, 1))
        score[2, 4, 2, 0] = np.nan
        medians, flags = terrain(score)
        for idx in np.ndindex(score.shape):
            x = np.array([score[j] for j in neighbors(idx, score.shape)])
            x = np.where(np.isfinite(x), x, -np.inf)
            expected = np.median(x)
            self.assertEqual(medians[idx], expected)
            inside = all(n == 1 or 0 < i < n-1 for i, n in zip(idx, score.shape))
            self.assertEqual(flags[idx], inside and expected > 0 and
                             (x >= .5*score[idx]).mean() >= .7)

    def test_same_rule_different_evaluation_identity(self):
        panel = synthetic("us_etf", days=8, n=1)
        rule = np.array([[80., 20., 0., 0.]])
        nav = np.ones((1, 8))
        ep = np.zeros((4, 1, 8))
        row = records(panel, "momentum", "survivor_only", rule, 1., 1, 0,
                      "coarse", "inner", nav, ep)[0]
        later = records(panel, "momentum", "survivor_only", rule, 1., 1, 1,
                        "outer", "final", nav, ep)[0]
        self.assertEqual(row["cell_id"], later["cell_id"])
        self.assertNotEqual(row["row_id"], later["row_id"])

    def test_buffered_parts_keep_completed_footer_on_interruption(self):
        root = require_within_trading_data(Path("cache") / f"FX1_parts_{uuid4().hex}")
        root.mkdir()
        schema = pa.schema([("cell", pa.int64())])
        writer = PartWriter(root, "FX1", schema, group_rows=4, part_groups=2)
        with self.assertRaisesRegex(RuntimeError, "fixture interruption"):
            with writer:
                for i in range(13):
                    writer.write_table(pa.table({"cell": [i]}, schema=schema))
                raise RuntimeError("fixture interruption")
        self.assertEqual(len(writer.parts), 1)
        parquet = pq.ParquetFile(writer.parts[0])
        self.assertEqual(parquet.metadata.num_row_groups, 2)
        self.assertEqual(parquet.read()["cell"].to_pylist(), list(range(8)))

    def test_snapshot_rejects_unapproved_path_date_and_kr_before_read(self):
        with patch("pathlib.Path.open", side_effect=AssertionError("payload opened")):
            for name, market, end, error in (
                ("cache/FX1_dummy.npz", "coin", "2023-11-06", "only prepared"),
                ("cache/ba3_inputs/FX1_dummy.npz", "coin", "2023-11-07", "post-TRAIN"),
                ("cache/ba3_inputs/FX1_dummy.npz", "kr", "2018-10-26", "asymmetric"),
            ):
                with self.subTest(market=market, name=name, end=end):
                    with self.assertRaisesRegex(ValueError, error):
                        load_panel(Path(name), market, 0., 0., end, "a"*64)

    def test_intraday_open_insolvency_is_terminal(self):
        panel = synthetic(days=20, n=3)
        panel.opens[:] = panel.closes[:] = 100.
        panel.settlements[:] = 0.
        panel.settlements[2, 0] = 120.
        panel.closes[2] = 250.
        score = np.full_like(panel.closes, 100.)
        nav, _ = thresholds(panel, score, [[80., 20., 0., 0.]], 0., 1)
        self.assertTrue(np.isnan(nav[:, 2:]).all())

    def test_registered_us_v1_schedule_matches_fixed_weights(self):
        from ba2_loaders import UsEtfUniversePanel
        from ba2_registry import get_plugin, make_cell_spec

        panel = replace(synthetic("us_etf", days=300, n=4), symbols=("SPY", "QQQ", "IEF", "GLD"))
        dates = pd.DatetimeIndex(panel.dates, tz="UTC")
        op = pd.DataFrame(panel.opens, index=dates, columns=panel.symbols)
        cl = pd.DataFrame(panel.closes, index=dates, columns=panel.symbols)
        source = UsEtfUniversePanel("survivor_only", panel.symbols, dates, op, cl, op, cl, False, {})
        plugin = get_plugin("ba2_us_vol_scaling")
        cell = make_cell_spec(market="us_etf", plugin=plugin.name,
                              universe_mode="survivor_only", params=plugin.default_params,
                              min_qvol_usd=0.).to_dict()
        nav, _ = registered_execution(panel, source, cell)
        days = np.arange(plugin.warmup, len(dates)-2, plugin.step_fn(cell["params"]))
        target = np.full_like(panel.opens, np.nan)
        target[days] = plugin.weights_fn(source, days, cell["params"])
        ref, _ = fixed_weights(panel, target[None], .001, 1)
        np.testing.assert_array_equal(nav, ref)
        with self.assertRaisesRegex(ValueError, "identity disagree"):
            registered_execution(panel, source, dict(cell, min_qvol_usd=100.))
