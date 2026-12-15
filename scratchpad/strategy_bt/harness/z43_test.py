"""Synthetic prefix, label, execution, estimator and mutation checks."""
from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

import z43_model as model
from z37_test import synthetic
from z43_data import prepare
from z43_portfolio import FAMILY, account, metrics, targets, window
from z43_run import plan


def fixture(days=95):
    source, panel, _, _ = synthetic(days)
    spot = replace(panel, symbols=panel.symbols[:1], **{
        name: getattr(panel, name)[..., :1] for name in
        ("opens", "closes", "settlements", "tradable", "eligible", "retire")})
    return prepare(source, panel, spot, {"synthetic": True})


class Tests(unittest.TestCase):
    def test_future_feature_change(self):
        source, panel, _, _ = synthetic(100)
        spot = fixture(100).spot
        base, _ = model.features(source, panel, spot)
        for name in ("closes", "volume", "qvol_eff", "funding"):
            values = getattr(source, name).copy()
            values[64:] += 8
            setattr(source, name, values)
        changed, _ = model.features(source, panel, spot)
        np.testing.assert_equal(base[:64], changed[:64])
        self.assertTrue(np.any(base[64:, :, 0] != changed[64:, :, 0]))

    def test_forward_open_target(self):
        market = fixture()
        actual = market.panel.opens[51] / market.panel.opens[50] - 1
        np.testing.assert_allclose(market.returns[49, :, 0], actual)
        np.testing.assert_allclose(market.returns[49, :, 1],
                                   market.panel.opens[57] / market.panel.opens[50] - 1)
        self.assertTrue(np.isnan(market.returns[-8:, :, 1]).all())

    def test_no_leakage_across_refit(self):
        market = fixture(420)
        inner, validate, final = model.split(365)
        self.assertGreaterEqual(validate.start - (inner.stop - 1 + 8), 5)
        self.assertGreaterEqual(365 - (final.stop - 1 + 8), 5)
        base = model.fit(market.values[final], market.ranks[final], "ridge", 10)
        changed = market.ranks.copy()
        changed[final.stop:] = .1
        other = model.fit(market.values[final], changed[final], "ridge", 10)
        np.testing.assert_equal(base.coefficients, other.coefficients)

    def test_models_fit_and_transform_frozen(self):
        market = fixture(320)
        for name, parameters in model.GRID.items():
            fitted = model.fit(market.values, market.ranks, name, parameters[0])
            scores = fitted.predict(market.values[45:46])
            np.testing.assert_allclose(scores, fitted.predict(market.values)[45:46])
            self.assertEqual(scores.shape, (1, 24, 2))
            self.assertTrue((np.ptp(scores, axis=1) > 0).all())

    def test_tied_books_disjoint_and_next_open(self):
        market = fixture()
        score = np.zeros(market.ready.shape)
        score[:, :20] = 1.
        allowed = np.ones(score.shape[1], dtype=bool)
        orders = targets(market.panel, score, allowed, 35, 75, 7, "spread")
        weights = list(orders[0].weights.values())
        self.assertAlmostEqual(sum(weights), 0.)
        self.assertAlmostEqual(sum(map(abs, weights)), 1.)
        panel = window(market.panel, 35, 75)
        logs, _, _ = account(panel, {0: orders[0]}, 6, 2)
        self.assertEqual(logs[0], 0.)
        self.assertNotEqual(logs[1], 0.)

    def test_minimum_labeled_days(self):
        market = fixture(290)
        ranks = market.ranks.copy()
        ranks[249:] = np.nan
        with self.assertRaisesRegex(ValueError, "labeled days"):
            model.fit(market.values, ranks, "ridge", 10)

    def test_year_share(self):
        logs = np.array([.1, -.3, .2])
        out = metrics(logs, {"btc": np.zeros(3)}, np.arange(2021, 2024), -.3, {})
        np.testing.assert_allclose(list(out["positive_log_year_share"].values()), [1/3, 0, 2/3])

    def test_ledger_plan(self):
        keys = list(plan(1095))
        self.assertEqual(len(FAMILY), 16)
        self.assertEqual(len(keys), 274)
        self.assertEqual(len(set(keys)), len(keys))
        self.assertEqual(sum(key[0] == "inner" for key in keys), 175)


def mutations():
    path = Path(model.__file__)
    source = path.read_text()
    cases = (
        ("rows instead of days", "np.count_nonzero(valid.any(axis=1))", "len(y)",
         "test_minimum_labeled_days"),
        ("future price feature", "x.diff(k).to_numpy()", "x.diff(-k).to_numpy()",
         "test_future_feature_change"),
        ("same-open target", "opened[1:-horizon]", "opened[:-horizon-1]",
         "test_forward_open_target"),
        ("no purge", "PURGE, VALIDATION = 365, 30, 5, 60",
         "PURGE, VALIDATION = 365, 30, 0, 60", "test_no_leakage_across_refit"),
        ("constant GBM", "boost(x, y - bias, parameter)", "()", "test_models_fit_and_transform_frozen"),
    )
    for name, original, changed, test in cases:
        mutated = source.replace(original, changed, 1)
        if mutated == source:
            raise AssertionError(f"mutation absent: {name}")
        scope = dict(vars(model))
        exec(compile(mutated, str(path), "exec"), scope)
        swaps = {key: scope[key] for key in ("features", "outcomes", "split", "fit")}
        # prepare imports functions by name, so patch both call sites.
        with patch.multiple(model, **swaps), patch("z43_data.features", scope["features"]), \
                patch("z43_data.outcomes", scope["outcomes"]):
            result = Tests(test).run()
        if not result.failures or result.errors:
            raise AssertionError(f"mutation survived or failed unexpectedly: {name} {result.errors}")
        print(f"detected {name}")


if __name__ == "__main__":
    suite = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    if not suite.wasSuccessful():
        raise SystemExit(1)
    mutations()
