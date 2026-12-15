"""Z42 synthetic unit tests and in-memory mutation checks."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest import TestCase, TextTestRunner, TestSuite
from unittest.mock import patch

import numpy as np
import pandas as pd

from ba5_common import data
import z42_eval as scoring
import z42_signals as signals


def fixture():
    dates = pd.bdate_range("2004-11-18", "2007-04-30")
    columns = sorted(signals.COHORTS["A"] + signals.COHORTS["B"])
    slopes = np.arange(1, 12) / 9000.
    price = 100. * np.exp(np.arange(len(dates))[:, None] * slopes)
    return pd.DataFrame(price, index=dates, columns=columns)


class FixedRules(TestCase):
    def test_family_and_cohorts(self):
        self.assertEqual(len(scoring.coordinates()), 42)
        self.assertEqual(len(set(scoring.coordinates())), 42)
        self.assertEqual(len(signals.RULES), 8)
        self.assertFalse(set(signals.COHORTS["A"]) & set(signals.COHORTS["B"]))

    def test_momentum_excludes_current_month(self):
        close = fixture()
        day = int(signals.month_starts(close.index)[14])
        expected = {"TLT": .5, "SPY": .5}
        self.assertEqual(signals.target_tape(close, [day], "top2")[day], expected)
        changed = close.copy()
        changed.loc[close.index[day]:, "DIA"] *= 100.
        self.assertEqual(signals.target_tape(changed, [day], "top2")[day], expected)
        self.assertEqual(signals.target_tape(close.iloc[:day + 1], [day], "top2")[day], expected)

    def test_gem_defense_and_cohorts(self):
        prices = fixture()
        day = int(signals.month_starts(prices.index)[14])
        for cohort, bond in (("full", "IEF"), ("A", "IEF"), ("B", "TLT")):
            weights = signals.target_tape(1. / prices, [day], "gem", cohort)[day]
            self.assertEqual(weights, {bond: 1.})
            weights = signals.target_tape(prices, [day], "inverse", cohort)[day]
            self.assertAlmostEqual(sum(weights.values()), 1.)
            self.assertLessEqual(scoring.PositionTarget(weights).gross, 1.)
            self.assertEqual(set(weights), set(prices if cohort == "full" else signals.COHORTS[cohort]))

    def test_filters_leave_cash(self):
        prices = 1. / fixture()
        day = int(signals.month_starts(prices.index)[14])
        for rule in ("sma", "absolute"):
            self.assertEqual(signals.target_tape(prices, [day], rule)[day], {})

    def test_vol_cap(self):
        prices = fixture() * np.resize([.99, 1.01], (fixture().shape[0], 1))
        day = int(signals.month_starts(prices.index)[14])
        weights = signals.target_tape(prices, [day], "vol")[day]
        self.assertGreater(sum(weights.values()), 0.)
        self.assertLess(sum(weights.values()), 1.)
        self.assertEqual(len(set(weights.values())), 1)
        scoring.PositionTarget(weights)

    def test_next_open_cost_and_delay(self):
        prices = fixture()
        start = int(signals.month_starts(prices.index)[14])
        prices.iloc[start + 1:, prices.columns.get_loc("SPY")] *= 2.
        engine = scoring.Execution(prices, prices, start, start + 5)
        base = engine.returns("SPY", "base")
        delayed = engine.returns("SPY", "delay2")
        double = engine.returns("SPY", "cost2")
        self.assertAlmostEqual(base[0], 1. / 1.0005 - 1.)
        self.assertEqual(delayed[0], 0.)
        self.assertAlmostEqual(double[0], 1. / 1.001 - 1.)

    def test_holm_and_drawdown(self):
        adjusted = scoring.holm({"a": .01, "b": .02, "c": .2})
        np.testing.assert_allclose([adjusted[s] for s in "abc"], [.03, .04, .2])
        self.assertAlmostEqual(scoring.stats(np.array([-.2, .25]))["mdd"], -.2)

    def test_time_windows(self):
        dates = fixture().index
        bounds = scoring.windows(dates)
        self.assertEqual(bounds["early"][1], bounds["late"][0])
        self.assertEqual(bounds["full"], (bounds["early"][0], bounds["late"][1]))
        self.assertIn(bounds["late"][0], signals.month_starts(dates))


MUTATIONS = (
    (signals, "starts[starts <= day] - 1", "starts[starts <= day]", "test_momentum_excludes_current_month"),
    (signals, "momentum[domestic] > 0.", "momentum[domestic] < 0.", "test_gem_defense_and_cohorts"),
    (signals, "end > monthly", "end < monthly", "test_filters_leave_cash"),
    (signals, ".10 / annual", "1. / annual", "test_vol_cap"),
    (scoring, "(.0005, .0005), lag, cost", "(.0005, .0005), 1, cost", "test_next_open_cost_and_delay"),
    (scoring, "pvalues[name] * (len(ordered) - rank)", "pvalues[name]", "test_holm_and_drawdown"),
)


def mutations():
    for module, original, replacement, test in MUTATIONS:
        path = Path(module.__file__)
        source = path.read_text()
        if source.count(original) != 1:
            raise AssertionError(f"mutation target is ambiguous: {original}")
        changed = dict(vars(module))
        exec(compile(source.replace(original, replacement), str(path), "exec"), changed)
        keys = {key: value for key, value in changed.items()
                if key in vars(module) and value is not vars(module)[key]}
        with patch.multiple(module, **keys), redirect_stderr(StringIO()):
            result = TextTestRunner(stream=StringIO()).run(TestSuite([FixedRules(test)]))
        if len(result.failures) != 1 or result.errors:
            raise AssertionError(f"mutation not killed by assertion: {original}, {result.errors}")
    print(f"Mutation assertions: {len(MUTATIONS)}/{len(MUTATIONS)}")


if __name__ == "__main__":
    data("cache/z42_20261214")
    suite = TestSuite(FixedRules(name) for name in sorted(vars(FixedRules)) if name.startswith("test_"))
    if not TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    mutations()
