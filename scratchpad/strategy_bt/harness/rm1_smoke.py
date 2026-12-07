"""Small in-memory regression and mutation tests for RM1."""
import inspect
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import rm1_benchmark as bm
import rm1_regime as rg
import rm1_rescore as replay


def sample():
    index = pd.date_range("2021-01-01", periods=160)
    return pd.Series(np.r_[np.linspace(1, 2, 80), np.linspace(2, .3, 80)], index=index)


def check_causality(labeler):
    nav = sample()
    original = labeler(nav, "coin")
    for cut in (63, 79, 90, 139):
        changed = nav.copy()
        changed.iloc[cut:] *= 20
        pd.testing.assert_series_equal(original.iloc[:cut + 1],
                                      labeler(changed, "coin").iloc[:cut + 1])


class Smoke(unittest.TestCase):
    def test_causality(self):
        check_causality(rg.label_regimes)

    def test_current_close_mutation(self):
        source = inspect.getsource(rg.label_regimes)
        mutated = source.replace('.shift(1, fill_value="warmup")', "")
        namespace = dict(vars(rg))
        exec(mutated, namespace)
        with self.assertRaises(AssertionError):
            check_causality(namespace["label_regimes"])

    def test_label_coverage(self):
        labels = rg.label_regimes(sample(), "coin")
        summary = rg.summarize_regimes(labels)
        self.assertEqual(summary["days"]["warmup"], 63)
        self.assertEqual(sum(summary["days"].values()), len(labels))
        self.assertEqual(sum(row["days"] for row in summary["intervals"]), len(labels))
        self.assertGreater(summary["days"]["bull"], 0)
        self.assertGreater(summary["days"]["bear"], 0)

    def test_relative_metrics(self):
        nav = sample()
        labels = rg.label_regimes(nav, "coin")
        report = bm.BenchmarkSuite("coin", {"BTC": nav}).score(nav, labels)["BTC"]
        for key in ("relative_return", "excess_cagr", "excess_sharpe", "mdd_difference"):
            self.assertEqual(report["groups"]["all"][key], 0)
        groups = report["groups"]
        self.assertEqual(sum(groups[k]["days"] for k in ("bull", "bear", "sideways", "warmup")),
                         groups["all"]["days"])

    def test_cost_and_cost_mutation(self):
        def verify(cost_model):
            gross = sample()
            btc, balanced = cost_model(gross).values()
            expected = gross.iloc[-1] * (1 - bm.COIN_FEE) / (1 + bm.COIN_FEE)
            np.testing.assert_allclose([btc.iloc[-1], balanced.iloc[-1]],
                                       [expected, (1 + expected) / 2], rtol=1e-12)

        verify(bm._btc_paths)
        source = inspect.getsource(bm._btc_paths).replace("net.iloc[-1] *= 1 - COIN_FEE", "pass")
        namespace = dict(vars(bm))
        exec(source, namespace)
        with self.assertRaises(AssertionError):
            verify(namespace["_btc_paths"])

    def test_internal_gap_and_missing(self):
        nav = sample()
        suite = bm.BenchmarkSuite("coin", {"BTC": nav.drop(nav.index[50])})
        result = suite.score(nav, rg.label_regimes(nav, "coin"))
        self.assertEqual({item["status"] for item in result.values()}, {"DATA_INSUFFICIENT"})

    def test_boundary_and_boundary_mutation(self):
        dates = pd.to_datetime(["2023-11-06", "2023-11-07"])
        with self.assertRaises(ValueError):
            replay.validate_source_dates(dates, "coin")
        source = inspect.getsource(replay.validate_source_dates).replace("dates.max()", "dates.min()")
        namespace = dict(vars(replay))
        exec(source, namespace)
        with self.assertRaises(AssertionError):
            with self.assertRaises(ValueError):
                namespace["validate_source_dates"](dates, "coin")

    def test_cr3_terminal_fold_and_mutation(self):
        dates = pd.date_range(*bm.WINDOWS["coin"])
        axis = dates.strftime("%Y-%m-%d").tolist()
        payload = {"dates": [*axis, axis[-1]],
                   "rows": {"funding-2d": {"daily_returns": [0.] * len(axis) + [-.01]}}}
        self.assertAlmostEqual(replay.cr3_funding_nav(payload).iloc[-1], .99)
        source = inspect.getsource(replay.cr3_funding_nav).replace("nav[-1] *= 1 + values[-1]", "pass")
        namespace = dict(vars(replay))
        exec(source, namespace)
        with self.assertRaises(AssertionError):
            self.assertAlmostEqual(namespace["cr3_funding_nav"](payload).iloc[-1], .99)

    def test_static_dispatch(self):
        from types import SimpleNamespace
        panel = SimpleNamespace(dates=sample().index, symbols=("ETHUSDT",))
        with patch("ba2_eval.simulate_coin_static_ew", return_value={"net": .1}) as run:
            self.assertEqual(bm.simulate_static_reference("coin", "ALT_EW", panel, 5), {"net": .1})
            run.assert_called_once_with(panel, 5)
            panel.symbols = ("BTCUSDT", "ETHUSDT")
            with self.assertRaises(ValueError):
                bm.simulate_static_reference("coin", "ALT_EW", panel, 5)
            self.assertEqual(run.call_count, 1)


if __name__ == "__main__":
    unittest.main()
