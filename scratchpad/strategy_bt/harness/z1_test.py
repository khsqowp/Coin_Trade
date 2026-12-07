"""Synthetic regressions and injected faults for the Z1 K3 path."""
from dataclasses import replace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from k3_evaluate import Evaluator
from k3_exec import Views, execute
from k3_integration_test import sample, threshold_tree
from k3_pilot import PilotRecorder, axis_hash, axis_manifest, failure_counts, tree_factory, versions_for
from rm3_registry import Component, Identity
from rm4_position import PositionTarget
from z1_run import CompactEvaluator, EXCLUDED_YEAR, settings


def context():
    panel = sample()
    panel = replace(panel, dates=pd.date_range("2007-12-01", periods=len(panel.dates)))
    bench = pd.Series(np.linspace(1, 1.1, len(panel.dates)), index=panel.dates)
    return Evaluator("us", {"full": (panel, Views(panel))}, {"SPY": bench},
                     pd.Series("bull", index=panel.dates), "SPY",
                     lambda cell: threshold_tree(), (.001, .001))


CELL = {"lookback": 40, "threshold": -.5}


class Z1Tests(unittest.TestCase):
    def check_schedule(self, targets):
        panel = sample()
        with patch("k3_exec.to_weights", side_effect=targets):
            return execute(threshold_tree(), panel, Views(panel), (.001, .001))

    def test_roundoff_and_legacy_failure_mutation(self):
        target = PositionTarget({"A": .3, "B": .7000000000000003})
        self.assertGreater(target.gross, 1.)
        _, tape = self.check_schedule(lambda *_: target)
        self.assertTrue(all(PositionTarget(dict(zip(("A", "B"), weights.tolist()))).gross <= 1.
                            for weights in tape.values()))
        with patch("k3_exec.unlevered", side_effect=lambda original: original):
            with self.assertRaisesRegex(NotImplementedError, "leveraged targets"):
                self.check_schedule(lambda *_: target)

    def test_inverse_vol_tree_reproduces_old_us_failure(self):
        rng = np.random.default_rng(20261208)
        dates = pd.date_range("2017-01-01", periods=300)
        prices = 100 * np.exp(rng.normal(0, .01, (len(dates), 5)).cumsum(axis=0))
        mask = np.ones_like(prices, dtype=bool)
        panel = replace(sample(), dates=dates, symbols=tuple("ABCDE"), opens=prices,
                        closes=prices, settlements=np.zeros((len(dates), 3, 5)),
                        eligible=mask, tradable=mask, retire=~mask)
        evaluator = Evaluator("us", {"full": (panel, Views(panel))}, {}, pd.Series(dtype=str),
                              "SPY", tree_factory("us"), (.001, .001))
        cell = {"lookback": 10, "threshold": -1.}
        with patch("k3_exec.unlevered", side_effect=lambda original: original):
            with self.assertRaisesRegex(NotImplementedError, "leveraged targets"):
                evaluator.run(cell)
        nav, tape, _ = evaluator.run(cell)
        self.assertTrue(np.isfinite(nav).all())
        self.assertGreater(len(tape), 0)

    def test_long_cash_and_position_constraints(self):
        result, tape = self.check_schedule(lambda *_: PositionTarget({"A": .4}))
        self.assertTrue(all(tuple(weights) == (.4, 0.) for weights in tape.values()))
        first = min(tape) + 1
        panel = sample()
        bought = .4 / (1. + .001 * .4)
        cash = 1. - bought * (1. + .001)
        self.assertAlmostEqual(result.nav[0, first],
                               cash + bought * panel.closes[first, 0] / panel.opens[first, 0])
        flat, _ = self.check_schedule(lambda *_: PositionTarget({}))
        np.testing.assert_array_equal(flat.nav, 1.)
        for weights in ({"A": -.4}, {"A": .4, "Z": .1}, {"A": 1.01}):
            with self.assertRaises((ValueError, NotImplementedError)):
                self.check_schedule(lambda *_: PositionTarget(weights))

    def test_axes_and_hash_mutation(self):
        for market in ("us", "coin"):
            points = list(settings(market))
            self.assertEqual(len(points), 100)
            self.assertEqual(len({(c["lookback"], c["threshold"], tuple(c["modules"]))
                                  for c in points}), 100)
            self.assertIn(40, axis_manifest(market)["lookback"])
            self.assertIn(-.5, axis_manifest(market)["threshold"])
            versions = versions_for(market)
            self.assertIn(axis_hash(market), versions.validation.name)
            base = Identity("b" * 64, versions)
            with patch("k3_pilot.axis_manifest", return_value={"lookback": [10]}):
                mutant = Identity(base.v2, replace(versions, validation=Component(
                    f"k3-train-only/axes-sha256:{axis_hash(market)}", versions.validation.version)))
            self.assertNotEqual(base.v21, mutant.v21)

    def test_failed_evaluation_is_counted_by_reason(self):
        recorder = PilotRecorder(context(), versions_for("us"))
        with patch("k3_evaluate.execute", side_effect=[
                NotImplementedError("leveraged targets"), ValueError("symbol axis")]):
            recorder(CELL)
            recorder(CELL)
            recorder({**CELL, "cost": 2})
        rows = list(recorder.rows())
        self.assertEqual(recorder.ledger.summary()["cells_counted_in_denominator"], 2)
        self.assertEqual(failure_counts(rows), {
            "ledger_failure_counts": {"EXECUTION": 2},
            "execution_failure_counts": {"NotImplementedError: leveraged targets": 1,
                                         "ValueError: symbol axis": 1}})
        with self.assertRaisesRegex(ValueError, "outside"):
            recorder({**CELL, "lookback": 45})

    def test_compact_parity_and_exclusion_mutation(self):
        evaluator = context()
        full = evaluator(CELL)
        compact = CompactEvaluator(evaluator)(CELL)
        self.assertEqual(full["benchmarks"], compact["benchmarks"])
        self.assertEqual(compact["benchmarks_excluding_year"]["SPY"]["days"], 30)
        with patch.dict(EXCLUDED_YEAR, us=2007):
            mutant = CompactEvaluator(evaluator)(CELL)
        self.assertNotEqual(compact["excess_excluding_year"], mutant["excess_excluding_year"])


if __name__ == "__main__":
    unittest.main()
