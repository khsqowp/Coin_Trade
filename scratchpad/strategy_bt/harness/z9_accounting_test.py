"""Isolate policy differences in the Y5 frozen accounting comparison."""
from hashlib import sha256
import json
import unittest

import numpy as np

from k1_kernel import _trade
from rm1b_rescore import _read_rel
from z3_route import check_nav


class AccountingDiagnostics(unittest.TestCase):
    def test_locked_gross_explains_trade_difference_without_fees(self):
        qty = np.array([[.4, 0.]])
        cash = np.array([.6])
        prices = np.ones(2)
        target = np.array([[0., .5]])
        frozen = np.array([[True, False]])
        k1 = qty + _trade(qty, cash, prices, target, frozen, (0., 0.))
        # h10 keeps the locked quantity and sizes the tradable leg from full NAV.
        np.testing.assert_allclose(k1, [[.4, .3]], atol=1e-14, rtol=0)
        self.assertAlmostEqual(.5 - k1[0, 1], .2)
        mutant = np.array([[.4, .5]])
        with self.assertRaises(AssertionError):
            np.testing.assert_allclose(k1, mutant, atol=1e-12, rtol=0)

    def test_y5_receipt_and_nav_guard(self):
        raw = _read_rel("Y5_funding_parity_20261208.json")
        self.assertEqual(sha256(raw).hexdigest(),
                         "ea22ce86e2f8f4dd60b9b9d0f005c01c1dec24e3e7d824d878edf9225da0aaec")
        row = json.loads(raw)
        self.assertEqual(row["nav_days_compared"], 1096)
        self.assertEqual(row["decisions"], 547)
        self.assertLess(row["signal_target_max_abs_diff_vs_cr2"], 1e-12)
        self.assertGreater(row["nav_max_abs_diff_vs_h10"], .009)
        self.assertAlmostEqual(row["final_nav_k1"] / row["final_nav_h10"] - 1, -.00075, places=5)
        with self.assertRaises(AssertionError):
            check_nav(np.array([1., 1. + 2e-12]), np.ones(2))


if __name__ == "__main__":
    unittest.main()
