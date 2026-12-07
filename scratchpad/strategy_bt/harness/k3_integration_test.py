"""Synthetic parity, boundary, causal and mutation regressions."""
from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import ba3_engine
from k1_kernel import AccountingKernel
from k1_view import Panel
from k2_compose import build_registry, make_node
from k3_exec import Book, Views, execute, unlevered
from k3_hash import cell_identity
from k3_pilot import HERE, ROOT, tree_factory
from rm0_contract import Scenario
from rm3_registry import Component, Versions
from rm4_position import PositionTarget


def sample():
    t = 90
    dates = pd.date_range("2017-01-01", periods=t)
    close = np.column_stack([100 * 1.001**np.arange(t), np.full(t, 100.)])
    opening = close.copy()
    opening[61, 0] = 200
    mask = np.ones(close.shape, bool)
    return Panel("us_equity", dates, ("A", "B"), opening, close,
                 np.zeros((t, 3, 2)), mask, mask, ~mask)


def threshold_tree(protection=None):
    _, handles = build_registry()
    score = make_node(handles["k2_momentum"], {"lookback": 5, "sign": 1})
    entry = make_node(handles["k2_entry_threshold"], {"threshold": .5}, (("score", score),))
    children = [("score", score), ("entry", entry)]
    if protection:
        children.append(("exit", make_node(handles[protection], {"pct": .1})))
    return make_node(handles["k2_sizing_topk"], {"k": 1, "mode": 0}, children)


def replay(panel, tape, delay=1, cost=1):
    targets = {day: PositionTarget({symbol: float(weight)
                                    for symbol, weight in zip(panel.symbols, row) if weight})
               for day, row in tape.items()}
    return AccountingKernel(panel, (.001, .001), delay, cost).run([targets])


class Integration(unittest.TestCase):
    def test_hash_common_mutation_changes_v21(self):
        tree = threshold_tree()
        versions = Versions(*(Component("test", "1") for _ in range(4)))
        scenario = Scenario("test", 1, 1)
        original = cell_identity(tree, ROOT, "a" * 64, scenario, versions)
        read = Path.read_bytes

        def changed(path):
            raw = read(path)
            return raw + b"\n# K3 mutation\n" if path == HERE / "k2_common.py" else raw

        with patch.object(Path, "read_bytes", changed):
            mutant = cell_identity(tree, ROOT, "a" * 64, scenario, versions)
        self.assertNotEqual(original.v21, mutant.v21)
        self.assertEqual(original, cell_identity(tree, ROOT, "a" * 64, scenario, versions))

    def test_threshold_ba3_and_k1_parity(self):
        panel = sample()
        result, tape = execute(threshold_tree(), panel, Views(panel), (.001, .001))
        other = ba3_engine.Panel("us_etf", panel.dates.to_numpy(), panel.symbols,
                                panel.opens, panel.closes, panel.settlements, panel.tradable,
                                panel.eligible, panel.retire, np.ones(2, bool)).validate()
        score = np.full(panel.opens.shape, np.nan)
        score[60:, :] = [1., -1.]
        nav, episodes = ba3_engine.thresholds(other, score, [[.5, .5, 0., 0.]], .001, 1)
        np.testing.assert_allclose(result.nav, nav, atol=1e-12, rtol=0)
        np.testing.assert_allclose(result.episodes, episodes, atol=1e-12, rtol=0)
        for delay, cost in [(1, 1), (2, 1), (1, 2)]:
            result, tape = execute(threshold_tree(), panel, Views(panel), (.001, .001),
                                   delay=delay, cost=cost)
            expected = replay(panel, tape, delay, cost)
            np.testing.assert_array_equal(result.fills, expected.fills)
            np.testing.assert_allclose(result.episodes, expected.episodes, atol=1e-12, rtol=0)
            np.testing.assert_allclose(result.nav, expected.nav, atol=1e-12, rtol=0)

    def assert_stop(self):
        panel = sample()
        result, tape = execute(threshold_tree("k2_stop_fixed"), panel, Views(panel), (.001, .001))
        self.assertEqual(tape[60][0], 1.)
        self.assertEqual(tape[61][0], 0.)
        self.assertEqual(result.episodes[0, 0, 61], 0.)
        self.assertEqual(result.episodes[0, 0, 62], 1.)

    def test_fill_based_stop_and_mutant(self):
        self.assert_stop()
        original = Book.trade

        def close_proxy(book, delta, price, *args):
            before = book.qty[0].copy()
            original(book, delta, price, *args)
            book.entry[(before == 0) & (book.qty[0] > 0)] = 100.

        with patch.object(Book, "trade", close_proxy), self.assertRaises(AssertionError):
            self.assert_stop()

    def test_fill_based_take_profit(self):
        panel = sample()
        opening = panel.opens.copy()
        opening[61, 0] = 50.
        panel = replace(panel, opens=opening)
        result, tape = execute(threshold_tree("k2_take_profit_fixed"), panel, Views(panel), (.001, .001))
        self.assertEqual(tape[61][0], 0.)
        self.assertEqual(result.episodes[0, 0, 62], 1.)

    def test_failed_entry_and_delay_change_state(self):
        panel = sample()
        tradable = panel.tradable.copy()
        tradable[61, 0] = False
        blocked = replace(panel, tradable=tradable)
        tree = threshold_tree("k2_stop_fixed")
        for current, delay in ((blocked, 1), (panel, 2)):
            result, tape = execute(tree, current, Views(current), (.001, .001), delay=delay)
            self.assertEqual(tape[61][0], 1.)
            self.assertEqual(result.episodes[0, 0, 62], 0.)

    def test_future_mutation_and_prefix(self):
        panel = sample()
        rng = np.random.default_rng(17)
        fields = {"high": panel.closes * 1.02, "low": panel.closes * .98,
                  "funding": rng.normal(0, .001, panel.opens.shape)}
        tree = tree_factory("coin")({"threshold": -1., "lookback": 10})
        pivot = 75
        result, tape = execute(tree, panel, Views(panel, fields), (.001, .001))
        close = panel.closes.copy()
        close[pivot + 1:] *= 100
        future = replace(panel, closes=close)
        changed = {k: v.copy() for k, v in fields.items()}
        for values in changed.values():
            values[pivot + 1:] *= 100
        comparison, other = execute(tree, future, Views(future, changed), (.001, .001))
        for day in range(min(tape), pivot + 1):
            np.testing.assert_array_equal(tape[day], other[day])
        np.testing.assert_array_equal(result.nav[:, :pivot + 1], comparison.nav[:, :pivot + 1])

    def test_unit_gross_roundoff_only(self):
        rounding = PositionTarget({"A": .3, "B": .7000000000000003})
        leverage = PositionTarget({"A": .3, "B": .71})
        self.assertLessEqual(unlevered(rounding).gross, 1.)
        self.assertGreater(rounding.gross, 1.)
        self.assertIs(unlevered(leverage), leverage)

    def test_boundary_rejects_holdout(self):
        panel = sample()
        for start in ("2018-10-27", "2026-06-01"):
            with self.assertRaises(ValueError):
                replace(panel, dates=pd.date_range(start, periods=len(panel.dates)))


if __name__ == "__main__":
    unittest.main()
