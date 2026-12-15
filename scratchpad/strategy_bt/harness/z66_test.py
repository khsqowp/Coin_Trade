"""Z66 unit, causality and mutation tests (synthetic data only, no Z66 result is read here)."""
from __future__ import annotations

import os
import sys
import unittest

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import z65_run as z65  # noqa: E402
import z66_run as z66  # noqa: E402


def synth(seed: int = 0, n: int = 60):
    rng = np.random.default_rng(seed)
    idx = pd.period_range("1990-01", periods=n, freq="M")
    ind = pd.DataFrame(rng.normal(0.005, 0.05, size=(n, 10)), index=idx)
    ew = ind.mean(axis=1)
    return ind, ew


def causal_ok(weight_fn, ind, ew, i) -> bool:
    base = weight_fn(ind, ew, i)
    ind2, ew2 = ind.copy(), ew.copy()
    ind2.iloc[i + 1:] = ind2.iloc[i + 1:] * 3.0 + 0.1
    ew2.iloc[i + 1:] = -ew2.iloc[i + 1:] * 2.0
    return bool(np.allclose(base, weight_fn(ind2, ew2, i)))


def z65_fn(ind, ew, i):
    return z65.target_weights("B", 1, 6, ind, ew, i)


def same_bar_mutant(ind, ew, i):
    mom = np.prod(1 + ind.iloc[i - 5:i + 2].values, axis=0) - 1  # uses month i+1 return
    w = mom
    return w


def future_label_mutant(ind, ew, i):
    fut = np.prod(1 + ew.iloc[i - 11:i + 13].values) - 1  # regime label peeks 12 months ahead
    up = fut > 0
    w = np.zeros(10)
    mom = np.prod(1 + ind.iloc[i - 5:i + 1].values, axis=0) - 1
    if up:
        w[int(np.argmax(mom))] = 1.0
    return w


class Z66Tests(unittest.TestCase):
    def test_monthly_compound_matches_product(self):
        idx = pd.bdate_range("1926-07-01", periods=40)
        d = pd.DataFrame({"a": np.full(40, 0.01)}, index=idx)
        m = z65.monthly_compound(d)
        first = m.iloc[0, 0]
        n = int((idx.to_period("M") == idx.to_period("M")[0]).sum())
        self.assertAlmostEqual(first, (1.01) ** n - 1, places=12)

    def test_weights_sum_and_cash_leg(self):
        ind, ew = synth()
        w = z65.target_weights("B", 1, 6, ind, ew, 30)
        self.assertLessEqual(w.sum(), 1.0 + 1e-12)
        self.assertTrue(np.all(w >= 0))
        w3 = z65.target_weights("C", 3, 6, ind, ew, 30)
        self.assertTrue(abs(w3.sum() - 0.5) < 1e-12 or abs(w3.sum() - 1.0) < 1e-12)

    def test_real_candidate_weights_are_causal(self):
        ind, ew = synth()
        for name, k, L in z65.CANDIDATES:
            fn = lambda a, b, i, n=name, kk=k, LL=L: z65.target_weights(n, kk, LL, a, b, i)  # noqa: E731
            self.assertTrue(causal_ok(fn, ind, ew, 30), (name, k, L))

    def test_regime3_uses_past_only(self):
        ind, ew = synth()
        months = ind.index[20:40]
        base = z66.regime3(ew, months)
        ew2 = ew.copy()
        ew2.iloc[:] = ew2.values
        ew2.iloc[len(ew) - 1] = 5.0  # changes only the last month, a future month for all decision points below
        same = z66.regime3(ew2, months[:-1])
        self.assertTrue(np.array_equal(base[:-1], same))

    def test_cost_is_subtracted_mutant_detected(self):
        ind, ew = synth()
        months = ind.index[15:55]
        r6, t = z65.simulate("A", 1, 3, ind, ew, months)
        r0, _ = z65.simulate("A", 1, 3, ind, ew, months, cost_bps=0.0)
        self.assertGreater(t, 0)
        self.assertTrue(np.all(r0.values >= r6.values - 1e-15))
        self.assertGreater(float((r0.values - r6.values).sum()), 0.0)

    def test_cash_rf_zero_equals_cash_zero(self):
        ind, ew = synth()
        months = ind.index[15:55]
        a, _ = z66.simulate("B", 3, 6, ind, ew, months, 6.0, None)
        b, _ = z66.simulate("B", 3, 6, ind, ew, months, 6.0, pd.Series(0.0, index=ind.index))
        self.assertTrue(np.allclose(a.values, b.values))

    def test_same_bar_mutant_is_detected(self):
        ind, ew = synth()
        self.assertTrue(causal_ok(z65_fn, ind, ew, 30))
        self.assertFalse(causal_ok(same_bar_mutant, ind, ew, 30))

    def test_future_regime_label_mutant_is_detected(self):
        ind, ew = synth(seed=3, n=80)
        self.assertFalse(causal_ok(future_label_mutant, ind, ew, 30))

    def test_window_guard_rejects_post_1992(self):
        with self.assertRaises(AssertionError):
            z66._guard(pd.DatetimeIndex(["1993-01-04"]))
        z66._guard(pd.DatetimeIndex(["1992-12-31"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
