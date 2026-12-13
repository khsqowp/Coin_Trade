"""Z27 unit tests and targeted in-memory code mutations."""
from contextlib import closing
from dataclasses import replace
from io import StringIO
import inspect
import sqlite3
from textwrap import dedent
import unittest
from unittest.mock import patch

import numpy as np

from ba5_common import SCOPE, encode
from k3_exec import Views, execute as k3_execute
from k3_integration_test import sample, threshold_tree
import z27_analysis
from z27_analysis import holm
from z27_design import points
import z27_exec
import z27_merge
import z27_run
import z27_worker
from z27_make_job import spec
from z27_worker import ARMS, Grid, allocate, canonical, coefficients


class Tests(unittest.TestCase):
    def test_declaration_guard(self):
        meta = dict(roster=[[f"{i:064x}", i] for i in range(4)], target_sha256="a"*64)
        batch = spec([[0, 0, 1]], 1, meta)
        self.assertEqual(z27_run.declaration(batch)[0][1].total, 7)
        with self.assertRaises(ValueError):
            z27_run.declaration(dict(batch, shards=255))

    def test_canonical_coordinate(self):
        self.assertEqual(canonical([1, 0, 1, 2], [0, 0, 1]), (1, 0, 1, 2))
        for point in ([0, 1, 0], [0, 2, 2], [1, 0, 1], [4, 0, 1]):
            with self.assertRaises(ValueError):
                canonical(point, [0, 0, 1])

    def test_grid_coordinates_and_shards(self):
        roster = [[f"{i:064x}", i // 2] for i in range(12)]
        selected = points(roster, 1400)
        self.assertEqual(selected[:14], points(roster, 14))
        self.assertEqual(len(set(selected)), 1400)
        self.assertEqual({len(p)-1 for p in selected}, set(range(2, 9)))
        grid = Grid(selected, roster)
        for workers in (1, 2, 16, 256):
            shards = [g for i in range(workers) for g in grid.groups_for(i, workers)]
            self.assertEqual(sorted(shards), list(range(grid.groups)))
        self.assertEqual([tuple(grid.cell(i)[k] for k in ("sample", "cost", "delay"))
                          for i in range(7)], list(ARMS))

    def test_allocation_keeps_cash_and_nets(self):
        values = np.asarray([[[1., 0.], [0., 1.]], [[0., 1.], [1., 0.]],
                             [[0., 0.], [0., 0.]]])
        iv = np.asarray([[1., 1.], [2., 2.], [4., 4.]])
        regimes = np.asarray(["bull", "bear"])
        cluster = coefficients(1, [0, 0, 1], iv, regimes)
        np.testing.assert_allclose(allocate(values, cluster), [[.25, .25], [.25, .25]])
        switch = coefficients(3, [0, 0, 1], iv, regimes)
        np.testing.assert_allclose(allocate(values, switch), [[1/7, 2/7], [.25, .25]])

    def test_volatility_lags_and_future_mutation(self):
        alpha = np.vstack([np.sin(np.arange(100)), np.cos(np.arange(100))])
        expected = z27_worker.inverse(alpha)
        changed = alpha.copy()
        changed[:, 70:] += 9
        np.testing.assert_equal(expected[:, :71], z27_worker.inverse(changed)[:, :71])
        self.assertTrue(np.isnan(expected[:, :20]).all())
        self.assertTrue(np.isfinite(expected[:, 20]).all())

    def test_k3_cash_fees_funding_delay_parity(self):
        panel = sample()
        funding = panel.settlements.copy()
        funding[:, 0, 0] = .13
        funding[50, 1, 0] = -.50
        retirement = panel.retire.copy()
        retirement[70, 0] = True
        live = panel.tradable.copy()
        live[70:, 0] = False
        panel = replace(panel, market="coin_um", settlements=funding, retire=retirement,
                        tradable=live, eligible=live)
        for delay, cost, start, stop in ((1, 1, 0, 89), (2, 2, 12, 80)):
            fees = (.001, .001)
            expected, tape = k3_execute(threshold_tree(), panel, Views(panel), fees,
                                       delay=delay, cost=cost, start=start, stop=stop)
            targets = np.zeros(panel.opens.shape)
            for day, target in tape.items():
                targets[day] = target
            result = z27_exec.execute(targets, panel, fees, delay=delay, cost=cost, start=start, stop=stop)
            np.testing.assert_array_equal(result.nav, expected.nav)
            np.testing.assert_array_equal(result.episodes, expected.episodes)

    def test_concentration_and_regime_gates(self):
        years = {"excess_by_year": {"2021": .2, "2022": .1, "2023": .1}}
        arm = dict(excess_vs_benchmark=.1, year_metrics={"BTC": years},
                   regime_metrics={"BTC": {k: {"log_excess": .1} for k in z27_analysis.REGIMES}})
        self.assertEqual(z27_analysis.verdict([arm]*7)[0], "KEEP")
        concentrated = dict(arm, year_metrics={"BTC": {"excess_by_year":
                            {"2021": .8, "2022": .1, "2023": .1}}})
        self.assertEqual(z27_analysis.verdict([arm, arm, concentrated, *([arm]*4)])[0], "YEAR")
        missing = dict(arm, regime_metrics={"BTC": dict(arm["regime_metrics"]["BTC"], bear={})})
        self.assertEqual(z27_analysis.verdict([missing, *([arm]*6)])[0], "REGIME")

    def test_holm_uses_shared_denominator(self):
        self.assertEqual(holm([(1e-9, "a"), (1e-5, "b")], 3_860_256), {"a"})
        with self.assertRaises(ValueError):
            holm([(1e-9, "a")], 7)

    def test_merge_idempotence(self):
        row = dict(cell_id="a"*64, v2="b"*64, ordinal=0, versions="{}", data_hash="d",
                   cell=encode(dict(sample="full", cost=1, delay=1)).decode(), market="coin",
                   error=None, evidence=None, status="missing", denominator=True, scope=SCOPE)
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(z27_merge.SCHEMA)
            self.assertEqual(z27_merge.upsert(db, "r14", row, None, "batch", "part", 0), "inserted")
            result = dict(row, status="ok", evidence='{"excess_vs_benchmark":0.1}')
            args = (db, "r14", result, "sha", "batch", "part", 1)
            self.assertEqual(z27_merge.upsert(*args), "upgraded")
            self.assertEqual(z27_merge.upsert(*args), "replayed")
            with self.assertRaises(ValueError):
                z27_merge.upsert(db, "r14", result, "changed", "batch", "part", 1)
            self.assertEqual(z27_merge.summary(db)["cells_counted_in_denominator"], 1)


def mutations():
    cases = (
        (z27_run, "declaration", ' or spec["shards"] != 256', "", "test_declaration_guard"),
        (z27_worker, "inverse", ".shift(1)", "", "test_volatility_lags_and_future_mutation"),
        (z27_exec, "execute", "fees = tuple(f * cost for f in fees)", "fees = tuple(fees)",
         "test_k3_cash_fees_funding_delay_parity"),
        (z27_analysis, "verdict", 'btc["largest_positive_share"] >= .75', "False",
         "test_concentration_and_regime_gates"),
        (z27_merge, "upsert", 'if old[1] != "missing":', "if False:", "test_merge_idempotence"),
    )
    for module, name, before, after, test in cases:
        fn = getattr(module, name)
        source = dedent(inspect.getsource(fn))
        if source.count(before) != 1:
            raise ValueError(f"ambiguous mutation for {name}")
        namespace = dict(fn.__globals__)
        exec(compile(source.replace(before, after), "<z27 mutation>", "exec"), namespace)
        with patch.object(module, name, namespace[name]):
            result = unittest.TextTestRunner(stream=StringIO()).run(unittest.TestSuite([Tests(test)]))
        if len(result.failures) != 1 or result.errors:
            raise AssertionError(f"mutation survived: {name}")
        print("killed", name, flush=True)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    mutations()
