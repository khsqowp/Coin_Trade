"""Z36 unit and mutation controls (no strategy cells)."""
from io import BytesIO
from types import SimpleNamespace
import json
import unittest

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from ba5_common import digest, encode
from k1_view import Panel
from k2_executor import to_weights
from k3_exec import Views
from z32_tree import tree_factory
from z12_standalone_run import read
from z30_make_job import undefined_names
from z34_analysis import classify
from z34_inputs import unpack
from z34_panel import cashflows, cohorts, relative_labels
from z36_paths import root
from z36_run import declaration
from z36_select import rank
from z36_worker import ARMS, Grid


def synthetic():
    dates = pd.date_range("2020-01-01", periods=22, tz="UTC")
    frame = pd.DataFrame(dict(date=dates[5:], symbol="BTCUSDT", open=10., close=10.,
                              qvol_eff=10_000_000., tradable=True))
    return dates, frame


def valid_arms():
    return [{"excess_vs_benchmark": 1., "regime_metrics": {
        ref: {reg: {"days": 40, "log_excess": .1}
              for reg in ("bear", "bull", "sideways")} for ref in ("BTC", "ALT_EW", "BTC_CASH_50_50")}}
        for _ in ARMS]


class TestZ36(unittest.TestCase):
    def test_listing_and_liquidity_prefix(self):
        dates, daily = synthetic()
        _, _, active, eligible, _ = cohorts(daily, dates, ["BTCUSDT"])
        self.assertFalse(active[:5].any())
        self.assertFalse(eligible[:10].any())
        self.assertTrue(eligible[10:].all())
        daily.loc[daily.date >= dates[15], "qvol_eff"] = 1.
        _, _, _, changed, _ = cohorts(daily, dates, ["BTCUSDT"])
        np.testing.assert_array_equal(eligible[:15], changed[:15])

    def test_regime_future_and_same_day_mutation(self):
        days = pd.date_range("2020-01-01", periods=100)
        nav = pd.Series(np.linspace(1., 2., len(days)), index=days)
        before = relative_labels(nav)
        nav.iloc[75:] *= .3
        after = relative_labels(nav)
        pd.testing.assert_series_equal(before.iloc[:76], after.iloc[:76])
        self.assertFalse(before.iloc[76:].equals(after.iloc[76:]))

    def test_k2_decision_ignores_future_close_mutation(self):
        dates = pd.date_range("2020-01-01", periods=30, tz="UTC")
        prices = np.column_stack((np.linspace(1., 3., 30), np.linspace(3., 1., 30)))
        mask = np.ones(prices.shape, bool)
        panel = Panel("coin_um", dates, ("A", "B"), prices, prices,
                      np.zeros((30, 3, 2)), mask, mask, ~mask)
        tree = tree_factory("coin")(dict(lookback=5, threshold=0., top_k=1))
        original = Views(panel, {"signal_close": prices})
        changed_prices = prices.copy()
        changed_prices[20:] = changed_prices[20:, ::-1]
        mutated = Views(panel, {"signal_close": changed_prices})
        first = to_weights(tree, original.at(19, ("close",)))
        self.assertEqual(first.weights, {"A": 1.})
        self.assertEqual(first.weights, to_weights(tree, mutated.at(19, ("close",))).weights)
        self.assertNotEqual(to_weights(tree, original.at(24, ("close",))).weights,
                            to_weights(tree, mutated.at(24, ("close",))).weights)

    def test_missing_funding_mutation(self):
        shape = (6, 2)
        cash = np.zeros((6, 3, 2))
        active = np.ones(shape, bool)
        cash[3, 1, 0] = np.nan
        active[3, 0] = False  # Holding can survive an opening-data gap.
        _, bad = cashflows(cash, active, np.zeros(shape, bool), np.ones(shape))
        self.assertEqual(bad.tolist(), [True, False])

    def test_pruned_priority_and_weak_regime(self):
        arms = valid_arms()
        self.assertEqual(classify(arms), "KEEP")
        arms[4]["excess_vs_benchmark"] = -1
        arms[2]["excess_vs_benchmark"] = -1
        self.assertEqual(classify(arms), "PRUNED_DELAY_FRAGILE")
        arms[1]["excess_vs_benchmark"] = -1
        self.assertEqual(classify(arms), "PRUNED_COST_FRAGILE")
        arms[0]["excess_vs_benchmark"] = 0
        self.assertEqual(classify(arms), "PRUNED_NO_EDGE")
        arms[3] = None
        self.assertEqual(classify(arms), "PRUNED_INCOMPLETE")
        arms = valid_arms()
        arms[0]["regime_metrics"]["BTC"]["bear"]["log_excess"] = -.01
        self.assertEqual(classify(arms), "PRUNED_REGIME")

    def test_weak_regime_is_not_imputed(self):
        arms = valid_arms()
        arms[0]["regime_metrics"]["BTC"]["bear"]["days"] = 0
        self.assertEqual(classify(arms), "PRUNED_REGIME_INCOMPLETE")
        arms = valid_arms()
        arms[0]["regime_metrics"]["BTC"]["sideways"]["log_excess"] = -.11
        self.assertEqual(classify(arms), "PRUNED_REGIME_DEPENDENT")

    def test_pinned_snapshot_rejects_calendar_mutation(self):
        job = root() / "job_r21"
        raw = read(job / "z8_k3_coin.parquet", 8 * 1024**2)
        panels, benches, labels, _ = unpack(raw, "coin")
        self.assertEqual(len(panels["full"][0].dates), 307)
        self.assertEqual(len(benches["BTC"]), 304)
        self.assertEqual(len(labels), 306)
        table = pq.read_table(BytesIO(raw), use_threads=False)
        meta = json.loads(table.schema.metadata[b"z8_input"])
        meta["benchmark_dates"]["BTC"][-1] = "2020-11-01"
        target = BytesIO()
        pq.write_table(table.replace_schema_metadata({b"z8_input": encode(meta)}), target)
        with self.assertRaisesRegex(ValueError, "benchmark calendar"):
            unpack(target.getvalue(), "coin")

    def test_scenarios_and_duplicate_mutation(self):
        point = [20, 0, 2, [], []]
        grid = Grid([point])
        self.assertEqual([tuple(grid.cell(i)[k] for k in ("sample", "cost", "delay"))
                          for i in range(grid.total)], list(ARMS))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            Grid([point, point])

    def test_rank_keeps_run_coverage_and_rejects_r20_coordinate(self):
        original = [20, 0, 2, [], []]
        alternative = [22, 1, 2, [], []]
        points, origins, rejects = rank([(30, "r9", 0, original),
                                         (3, "r11", 1, alternative),
                                         (2, "r18", 2, alternative)], {encode(original)})
        self.assertEqual(points[0], alternative)
        self.assertEqual(origins[0]["run"], "r11")
        self.assertNotIn(original, points)
        self.assertEqual(rejects["r20_overlap"], 1)
        self.assertGreaterEqual(rejects["duplicate"], 1)

    def test_refined_ticks_are_distinct_and_bounds_are_exact(self):
        points = [[20, tick, 2, [], []] for tick in (0, 1)]
        grid = Grid(points)
        self.assertNotEqual(grid.cell(0)["threshold"], grid.cell(len(ARMS))["threshold"])
        with self.assertRaisesRegex(ValueError, "threshold"):
            Grid([[20, 1281, 2, [], []]])

    def test_run_and_shard_mutation(self):
        spec = dict(run="r21", shards=256, deadline_seconds=28800, input_bytes=10,
                    input_sha256=digest(b"test"), points=[[20, 0, 2, [], []]])
        self.assertEqual(declaration(spec)[0][1].groups, 1)
        for mutation in (dict(run="r19"), dict(shards=16), dict(deadline_seconds=1)):
            with self.assertRaises(ValueError):
                declaration(dict(spec, **mutation))

    def test_undefined_name_mutation(self):
        mutant = SimpleNamespace(name="z36_mutant.py",
                                 read_text=lambda: "def bad():\n    return undefined_z36\n")
        self.assertEqual(undefined_names(mutant)[0][2], "undefined_z36")


if __name__ == "__main__":
    unittest.main()
