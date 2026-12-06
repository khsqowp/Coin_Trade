"""Prefix, alignment, neutrality, accounting and configuration tests."""
import unittest

import numpy as np

from CR4_diagnostics import attribution, regimes
from CR4_inputs import BASE, cells, funding_inputs, targets
from CR4_run import evaluate, score_orders
from ir1_data import DAYS
from ir1_model import targets as ir1_targets


def fixture():
    rng = np.random.default_rng(32)
    shape = (len(DAYS), 20)
    close = np.exp(rng.normal(.001, .04, shape).cumsum(axis=0))
    opening = close * np.exp(rng.normal(0., .015, shape))
    rate = rng.normal(0, .01, shape)
    return dict(close=close, open=opening, volume=rng.lognormal(18, 2, shape),
                rate=rate, delist=np.zeros(shape), mid_cash=rate * opening / 3,
                day_cash=rate * close * 2 / 3)


class CR4Tests(unittest.TestCase):
    def test_one_axis(self):
        spec = dict(cells())
        self.assertEqual(len(spec), 18)
        self.assertTrue(all(sum(x != y for x, y in zip(BASE, case)) == 1
                            for key, case in spec.items() if key != "base"))

    def test_all_signals_prefix_invariant(self):
        original = fixture()
        changed = {key: value.copy() for key, value in original.items()}
        cut = 550
        for key in ("close", "open", "volume", "rate"):
            changed[key][cut:] *= 17
        days = np.arange(0, 800, 2)
        for case in dict(cells()).values():
            a = score_orders(funding_inputs(original, 0, case), days, case)
            b = score_orders(funding_inputs(changed, 0, case), days, case)
            np.testing.assert_array_equal(a[days < cut], b[days < cut])

    def test_ir1_and_tail_constraints(self):
        panel = fixture()
        score, beta, valid = funding_inputs(panel, 0, BASE)
        np.testing.assert_array_equal(targets(score, beta, valid, 3), ir1_targets(score, beta, valid))
        for denominator in (2, 3, 4, 5):
            weights = targets(score, beta, valid, denominator)
            live = np.isfinite(weights).any(axis=1)
            np.testing.assert_allclose(weights[live].sum(axis=1), 0., atol=1e-12)
            np.testing.assert_allclose((weights[live] * beta[live]).sum(axis=1), 0., atol=1e-12)
            np.testing.assert_allclose(np.abs(weights[live]).sum(axis=1), 1., atol=1e-12)

    def test_next_open_and_accounting(self):
        panel = fixture()
        panel["delist"][500, 3] = 1
        days = np.arange(40, 620, 2)
        weights = score_orders(funding_inputs(panel, 0, BASE), days, BASE)
        _, nav, audit, order = evaluate(panel, days, weights)
        np.testing.assert_array_equal(nav[:42], 1.)
        self.assertNotEqual(nav[42], 1.)
        result = attribution(panel, order, nav, audit, 0)
        np.testing.assert_allclose(np.array(result["liquidity_deciles"])[:, -1].sum(), nav[-1] - 1.)
        np.testing.assert_allclose(sum(leg[-1] for leg in result["legs"].values()), nav[-1] - 1.)
        self.assertLessEqual(sum(regimes(panel, 0, panel["volume"] > 0, np.diff(nav) / nav[:-1])[name]["days"]
                                 for name in ("up", "down", "flat")), len(DAYS) - 31)


if __name__ == "__main__":
    unittest.main()
