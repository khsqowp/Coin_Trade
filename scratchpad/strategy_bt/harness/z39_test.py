"""Synthetic unit, mutation and undefined-name checks for the Z39 lane."""
import ast
import builtins
from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from k1_view import Panel
from z29_make_job import _check_scope
import z39_model as model
from z39_run import decisions, describe, plan


def fixture():
    prices = np.full((4, 3), 10.)
    active = np.ones_like(prices, dtype=bool)
    funds = np.zeros((4, 3, 3))
    funds[1, 0, 0] = 2.  # Existing book is flat at this settlement.
    funds[1, 1, 0] = 1.
    funds[2, 0, 0] = 1.
    return Panel("coin_um", pd.date_range("2020-01-01", periods=4, tz="UTC"),
                 ("A", "B", "BTCUSDT_SPOT"), prices, prices, funds, active, active, ~active)


def simulate(panel, fees=0, high=None):
    return model.execute(panel, panel.opens if high is None else high, panel.opens,
                         {1: np.array([-.5, 0, .5])}, 0, fees, True)


class Tests(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(len(plan()), 298)
        cells = model.family()
        self.assertEqual(len(cells), 72)
        for name in "ABC":
            self.assertEqual([sum(c[0] == name and c[3] == p for c in cells)
                              for p in (10, 20, 30)], [8, 8, 8])

    def test_prefix(self):
        funds = np.arange(60, dtype=float).reshape(20, 3)
        late = funds.copy()
        late[10:] *= -10
        for name in "ABC":
            np.testing.assert_equal(model.score(funds, name, 2)[:10],
                                    model.score(late, name, 2)[:10])
        self.assertTrue(np.isnan(model.score(funds, "C", 2)[:3]).all())
        self.assertTrue(np.isfinite(model.score(funds, "C", 1)[2:]).all())

    def test_rank(self):
        values = np.array([-3., -1., 0., 4.])
        active = np.ones(4, dtype=bool)
        symbols = tuple("ABCD")
        np.testing.assert_equal(model.allocation(values, active, symbols, "A", 20),
                                [0, 0, 0, -.5, .5])
        np.testing.assert_equal(model.allocation(values, active, symbols, "B", 20),
                                [.5, 0, 0, -.5, 0])
        np.testing.assert_equal(model.allocation(values, active, symbols, "C", 20),
                                [-.5, 0, 0, .5, 0])

    def test_missing_side(self):
        np.testing.assert_equal(model.matched(np.array([.5, -.5]), [True, False], True),
                                [0, 0])

    def test_settlement_clock_and_hold(self):
        returns, funding, episodes = simulate(fixture())
        self.assertAlmostEqual(funding, .1)
        self.assertAlmostEqual(np.expm1(returns.sum()), .1)
        self.assertEqual(episodes, 2)

    def test_cost_and_terminal_close(self):
        panel = fixture()
        fees = simulate(panel, 12)[0].sum()
        self.assertLess(fees, simulate(panel, 6)[0].sum())
        closing = panel.closes.copy()
        closing[-1, -1] *= 2
        self.assertAlmostEqual(np.expm1(simulate(replace(panel, closes=closing))[0].sum()), .6)

    def test_adverse_margin(self):
        panel = fixture()
        high = panel.opens.copy()
        high[2, 0] = 100.
        with self.assertRaisesRegex(ArithmeticError, "margin"):
            simulate(panel, high=high)

    def test_years(self):
        r = np.log1p([.1, .2, -.1, .1])
        years = np.array([2020, 2021, 2021, 2022])
        scores = describe(r, years, {"ref": np.zeros(4)})
        self.assertAlmostEqual(scores["without_2021"]["net"], .21)
        self.assertAlmostEqual(scores["log_share_2021"], r[1:3].sum() / r.sum())

    def test_dual_gate(self):
        good = dict(net=.2, excess={"btc": .1})
        bad = dict(net=.2, excess={"btc": -.1})
        strong = dict(full=good, time=[good, good], p=1e-12)
        weak = dict(full=bad, time=[good, good], p=1e-12)
        train = {group: dict.fromkeys(model.family(), strong)
                 for group in ("full", "symbol_0", "symbol_1")}
        early = dict.fromkeys(model.family(), weak)
        self.assertTrue(all(r["train_pass"] and not r["confirmed"] for r in decisions(train, early)))
        train["symbol_0"][model.family()[0]] = None
        self.assertFalse(decisions(train, early)[0]["train_pass"])


def mutations():
    source = Path(model.__file__).read_text()
    cases = (
        ("return average.to_numpy()", "return average.shift(-1).to_numpy()", "test_prefix"),
        ("weights[upper] = -.5", "weights[upper] = .5", "test_rank"),
        ("return np.zeros_like(weights)", "return weights",
         "test_missing_side"),
        ("funding += settle(book, panel.settlements[day, 0])", "funding += 0.",
         "test_settlement_clock_and_hold"),
        ("book.trade(-book.qty, closing", "book.trade(-book.qty, opening", "test_cost_and_terminal_close"),
        ("high[day], low[day]", "opening, opening", "test_adverse_margin"),
    )
    for before, after, test in cases:
        if source.count(before) != 1:
            raise AssertionError(f"mutation target changed: {before}")
        scope = {}
        exec(compile(source.replace(before, after), "<mutation>", "exec"), scope)
        with patch.multiple(model, **{name: scope[name] for name in
                            ("score", "allocation", "matched", "execute")}):
            result = unittest.TestResult()
            Tests(test).run(result)
            if result.wasSuccessful():
                raise AssertionError(f"mutation survived: {test}")
    print(f"Mutations killed: {len(cases)}/{len(cases)}")


def undefined():
    allowed = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__"}
    paths = sorted(Path(__file__).parent.glob("z39_*.py"))
    for path in paths:
        errors = _check_scope(ast.parse(path.read_text(), str(path)).body, allowed)
        if errors:
            raise AssertionError((path.name, errors))
    print(f"AST undefined names: 0 in {len(paths)} files")


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    mutations()
    undefined()
