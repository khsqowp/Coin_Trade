"""Unit and source-mutation tests for Z38."""
import ast
import builtins
import inspect
import symtable
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

import z38_data
import z38_eval
import z38_signals
from z38_data import DataUnavailable, DataGate, admit_pinned_us_dates, safe_groups
from z38_eval import ARMS, US, criterion, holm, plan
from z38_signals import Candidate, apply_atr, weights


def fixture_reader(days, group_size, stats=True):
    sink = pa.BufferOutputStream()
    pq.write_table(pa.table(dict(date=pd.to_datetime(days), close=[1.] * len(days))),
                   sink, row_group_size=group_size, write_statistics=stats)
    return pq.ParquetFile(pa.BufferReader(sink.getvalue()))


class Checks(unittest.TestCase):
    def test_cutoff_metadata(self):
        dates = ["2018-10-25", "2018-10-26", "2018-10-29", "2018-10-30"]
        self.assertEqual(safe_groups(fixture_reader(dates, 2), "date", "fixture"), [0])
        with self.assertRaisesRegex(DataUnavailable, "mixes"):
            safe_groups(fixture_reader(dates, 3), "date", "fixture")

    def test_pinned_us_without_footer_stats(self):
        admit_pinned_us_dates(fixture_reader(
            ["2018-10-24", "2018-10-25", "2018-10-26"], 2, False))
        with self.assertRaisesRegex(ValueError, "holdout"):
            admit_pinned_us_dates(fixture_reader(
                ["2018-10-24", "2018-10-25", "2018-10-29"], 2, False))

    def test_no_date_promotion(self):
        with self.assertRaises(ValueError):
            DataGate.calendar("kr_equity", pd.date_range("2018-10-25", periods=3))

    def test_target_prefix(self):
        close = pd.DataFrame({"SPY": [10, 10, 20, 30, 40, 45, 80],
                              "A": [11, 11, 11, 11, 12, 13, 14]})
        mask = np.ones(close.shape, bool)
        candidate = Candidate("market_ma", 2, 0, 1, "fixture", True, ("ma", 2, 0, 1, 0))
        first = weights(close, mask, close.SPY, candidate, 3, 1)
        self.assertAlmostEqual(first[2, 0], 1.)
        changed = close.astype(float)
        changed.iloc[3:] = changed.iloc[3:] * 0.001
        later = weights(changed, mask, changed.SPY, candidate, 3, 1)
        np.testing.assert_array_equal(first[:3], later[:3])

    def test_atr_exits_only_after_entry(self):
        tape = np.ones((5, 1))
        levels = np.full((5, 1), 10.)
        closes = levels.copy()
        closes[1] = 7.
        atr = np.full((5, 1), .10)
        result = apply_atr(tape, levels, levels, closes, atr, 1, 1)
        np.testing.assert_array_equal(result[:3, 0], [1., 0., 1.])

    def test_holm_family(self):
        out = holm(dict(a=.01, b=.011, c=1.))
        self.assertEqual(out, dict(a=.03, b=.03, c=1.))

    def test_no_base_only_pass(self):
        metrics = dict(excess_cagr=1., first=1., second=1., year2018=1., without_largest=1.)
        base = {"SPY": metrics}
        all_arms = dict.fromkeys(ARMS, base)
        self.assertTrue(criterion(all_arms, .05))
        self.assertFalse(criterion(dict(base=base), .05))
        self.assertFalse(criterion(all_arms, .051))
        metrics["second"] = -1.
        self.assertFalse(criterion(all_arms, .05))

    def test_budget(self):
        roster = [Candidate(str(i), 7, 0, 1, "fixture", True) for i in range(7)]
        self.assertEqual(len(set(plan(roster))), 45)

    def test_next_open(self):
        # BA3 target timed on day 2, executed day 3. Earlier 2x jump is missed.
        from types import SimpleNamespace
        dates = pd.bdate_range("2016-01-04", periods=260)
        price = np.ones(len(dates))
        price[252:] = 2.
        price[254:] = 4.
        frame = pd.DataFrame({"SPY": price}, index=dates)
        market = US(SimpleNamespace(dates=dates, symbols=("SPY",),
                                    adj_closes=frame, adj_opens=frame))
        tape = np.full((len(dates), 1), np.nan)
        tape[252] = 1.
        profit = market.run(tape, 1, 1)
        self.assertLess(profit[0], 0.)
        self.assertAlmostEqual(profit[1], 1.)
        self.assertLess(market.run(tape, 1, 2).sum(), 0.)


def ast_globals():
    files = sorted(Path(__file__).parent.glob("z38_*.py"))
    for path in files:
        source = path.read_text()
        ast.parse(source, filename=str(path))
        table = symtable.symtable(source, str(path), "exec")
        names = {s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported()}
        names.update(vars(builtins))
        names.update(("__file__", "__name__", "__doc__"))
        pending = [table]
        while pending:
            current = pending.pop()
            undefined = {s.get_name() for s in current.get_symbols()
                         if s.is_global() and s.is_referenced()} - names
            if undefined:
                raise AssertionError(f"{path.name}: undefined names {sorted(undefined)}")
            pending.extend(current.get_children())
    print(f"AST/global-name check {len(files)}/{len(files)}")


def mutations():
    cases = (
        (z38_data, "safe_groups", "last <= CUTOFF", "first <= CUTOFF", "test_cutoff_metadata"),
        (z38_data, "admit_pinned_us_dates", "dates.unique().sort_values()", "dates.unique().sort_values() - pd.Timedelta(days=3)", "test_pinned_us_without_footer_stats"),
        (z38_eval, "holm", "len(tests) - offset", "1", "test_holm_family"),
        (z38_eval, "criterion", "adjusted > .05", "adjusted > .5", "test_no_base_only_pass"),
        (z38_signals, "weights", "multiplier[day + 1]", "multiplier[day + 2]", "test_target_prefix"),
        (z38_signals, "apply_atr", "1 - 2 * atr", "1 - 5 * atr", "test_atr_exits_only_after_entry"),
    )
    for module, name, original, changed, test in cases:
        source = inspect.getsource(getattr(module, name))
        if source.count(original) != 1:
            raise AssertionError(f"invalid mutation {name}")
        scope = vars(module).copy()
        exec(compile(source.replace(original, changed), "<z38 mutation>", "exec"), scope)
        with patch.dict(globals(), {name: scope[name]}):
            result = Checks(test).run()
        if len(result.failures) != 1:
            raise AssertionError(f"mutation was not detected by assertion: {name}")
    print(f"mutations {len(cases)}/{len(cases)}")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    ast_globals()
    mutations()
