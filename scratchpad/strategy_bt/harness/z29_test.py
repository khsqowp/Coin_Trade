"""Z29 unit tests, AST/cloud-env contract checks, and targeted code mutations."""
from contextlib import closing
from dataclasses import replace
from io import StringIO
import inspect
import os
from pathlib import Path
import sqlite3
from textwrap import dedent
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from ba5_common import SCOPE, data, encode
from k1_kernel import AccountingKernel
from k3_exec import Views, execute as k3_execute
from k3_integration_test import sample, threshold_tree
from rm4_position import PositionTarget
from z21_design import state as prune_state
import z29_exec
import z29_make_job
import z29_merge
import z29_run
import z29_sources
import z29_stats
import z29_worker
from z29_make_job import ast_undefined_check, check_cloud_env_contract, spec
from z29_worker import ARMS, Grid, Regimes, bear_2022, coordinate, root


class Tests(unittest.TestCase):
    def test_declaration_and_cloud_runtime_guard(self):
        meta = dict(roster=[f"{i:064x}" for i in range(4)], target_sha256="a" * 64)
        batch = spec([[0, 0, 0, 0, 0, 25]], 1, meta)
        self.assertEqual(z29_run.declaration(batch)[0][1].total, 7)
        for bad in (dict(batch, shards=255), dict(batch, run="r15"),
                    dict(batch, deadline_seconds=100)):
            with self.assertRaises(ValueError):
                z29_run.declaration(bad)
        with patch.dict(os.environ, {"Z29_CLOUD_RUNTIME": "0"}):
            with self.assertRaises(ValueError):
                z29_run.execute(data("z12/r16/inputs"), data("z12/r16/inputs/batch.json"),
                                data("z12/r16/results"), 4)
        with patch.dict(os.environ, {"Z29_CLOUD_RUNTIME": "1"}):
            with self.assertRaises(ValueError):
                z29_run.execute(data("cache/z29_20261214/job_r16/inputs"),
                                data("cache/z29_20261214/job_r16/inputs/batch.json"),
                                data("cache/z29_20261214/tmp_out"), 4)

    def test_coordinate_and_plan_normalization(self):
        self.assertEqual(coordinate([0, 0, 0, 0, 0, 25], 4), (0, 0, 0, 0, 0, 25))
        self.assertEqual(coordinate([1, 20, 5, 100, 0, 100], 4), (1, 20, 5, 100, 0, 100))
        self.assertEqual(coordinate([2, 260, 30, 200, 75, 50], 4), (2, 260, 30, 200, 75, 50))
        for bad in (
            [0, 0, 0, 0, 0, 0],       # baseline (reuse prior cell)
            [0, 0, 0, 0, 25, 25],     # constant hedge with trim
            [0, 20, 5, 100, 0, 0],    # gated no-op
            [0, 20, 5, 100, 25, 100], # 100% hedge with nonzero trim
            [4, 20, 5, 100, 25, 0],   # base out of bounds
            [0, 22, 5, 100, 25, 0],   # MA not in grid
        ):
            with self.assertRaises(ValueError):
                coordinate(bad, 4)
        roster = [f"{i:064x}" for i in range(4)]
        pts = [(b, 0, 0, 0, 0, h) for h in (25, 50, 100) for b in range(4)]
        grid = Grid(pts, roster)
        for workers in (1, 2, 16, 256):
            shards = [g for i in range(workers) for g in grid.groups_for(i, workers)]
            self.assertEqual(sorted(shards), list(range(grid.groups)))
        self.assertEqual([tuple(grid.cell(i)[k] for k in ("sample", "cost", "delay"))
                          for i in range(7)], list(ARMS))

    def test_regime_causality_and_mask_dedup(self):
        rng = np.random.default_rng(20261214)
        close = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.03, 350)))
        close[200:260] *= np.linspace(1.0, 0.5, 60)
        reg = Regimes(close)
        mutated = close.copy()
        mutated[220:] *= 3.0
        reg_mut = Regimes(mutated)
        for ma in (20, 60, 120):
            for vol in (5, 20):
                for spike in (100, 125):
                    np.testing.assert_array_equal(
                        reg.mask(ma, vol, spike)[:220],
                        reg_mut.mask(ma, vol, spike)[:220],
                    )
        # Verify prior 120d std strictly excludes day t (shift(1)):
        # A single extreme move at day t=250 must raise short vol at t=250 without raising prior[250].
        flat = np.full(300, 100.0)
        flat[1:250] = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.005, 249)))
        flat[250] = flat[249] * 0.60  # -40% crash on day 250
        r_flat = Regimes(flat)
        ratio_no_shift = (
            pd.Series(np.log(flat)).diff().rolling(5).std().iloc[250]
            / pd.Series(np.log(flat)).diff().rolling(120).std().iloc[250]
        )
        self.assertGreater(r_flat.spike[5][250], ratio_no_shift * 1.5)
        pts = list(z29_sources.points(reg, 2))
        self.assertEqual(pts[:6], [(b, 0, 0, 0, 0, h) for h in (25, 50, 100) for b in range(2)])
        self.assertEqual(len(set(pts)), len(pts))

    def test_overlay_netting_gross_cap_and_symbol_split(self):
        targets = np.asarray([[0.4, 0.6], [0.5, 0.5], [0.0, 0.8]])
        mask = np.asarray([True, False, True])
        eligible = np.asarray([[True, True], [True, True], [True, True]])
        # Day 0: trim=50%, hedge=50%, L=1.0 -> longs = [0.1, 0.15], btc short -= 0.5 -> [-0.4, 0.15]
        out = z29_exec.overlay(targets, mask, btc=0, haircut=0.5, hedge=0.5, eligible=eligible)
        np.testing.assert_allclose(out[0], [-0.4, 0.15])
        np.testing.assert_allclose(out[1], [0.5, 0.5])  # mask=False untouched
        # Day 2: L=0.8 -> longs = [0.0, 0.2], btc short -= 0.4 -> [-0.4, 0.2]
        np.testing.assert_allclose(out[2], [-0.4, 0.2])
        self.assertTrue((np.abs(out).sum(axis=1) <= 1.0 + 1e-12).all())
        # Hedge=100% leaves pure BTC short = -L even when BTC was not in base long tape.
        pure_short = z29_exec.overlay(targets, mask, btc=0, haircut=0.0, hedge=1.0, eligible=eligible)
        np.testing.assert_allclose(pure_short[0], [-1.0, 0.0])
        np.testing.assert_allclose(pure_short[2], [-0.8, 0.0])

    def test_signed_um_k3_parity_short_funding_retirement_and_margin(self):
        panel = sample()
        funding = panel.settlements.copy()
        funding[:, 0, 0] = 0.02
        funding[50, 1, 0] = -0.05
        retirement = panel.retire.copy()
        retirement[70, 0] = True
        live = panel.tradable.copy()
        live[70:, 0] = False
        panel = replace(panel, market="coin_um", settlements=funding, retire=retirement,
                        tradable=live, eligible=live)
        low = np.minimum(panel.opens, panel.closes) * 0.99
        high = np.maximum(panel.opens, panel.closes) * 1.01
        fees = (0.001, 0.001)
        # 1. Long-only parity against k3_exec.execute
        for delay, cost, start, stop in ((1, 1, 0, 89), (2, 1, 10, 80), (1, 2, 0, 89)):
            expected, tape = k3_execute(threshold_tree(), panel, Views(panel), fees,
                                        delay=delay, cost=cost, start=start, stop=stop)
            targets = np.zeros(panel.opens.shape)
            for day, target in tape.items():
                targets[day] = target
            result = z29_exec.execute(targets, panel, low, high, fees,
                                      delay=delay, cost=cost, start=start, stop=stop)
            np.testing.assert_array_equal(result.nav, expected.nav)
            np.testing.assert_array_equal(result.episodes, expected.episodes)

        # 2. Signed short parity against K1 AccountingKernel (funding sign + fees + forced retirement)
        short_targets = np.zeros(panel.opens.shape)
        short_targets[5:75, 0] = -0.5
        short_targets[5:75, 1] = 0.5
        short_targets *= panel.eligible
        tape_k1 = {
            day: PositionTarget(
                {panel.symbols[j]: float(short_targets[day, j])
                 for j in range(len(panel.symbols)) if short_targets[day, j] != 0.0},
                frozenset({panel.symbols[0]}) if short_targets[day, 0] < 0 else frozenset(),
            )
            for day in range(0, len(panel.dates) - 2)
        }
        k1_res = AccountingKernel(panel, fees, delay_bars=1, cost_multiplier=1).run([tape_k1])
        z29_res = z29_exec.execute(short_targets, panel, low, high, fees,
                                   delay=1, cost=1, start=0, stop=len(panel.dates) - 1)
        np.testing.assert_allclose(z29_res.nav, k1_res.nav, rtol=0, atol=1e-13)
        np.testing.assert_allclose(z29_res.episodes, k1_res.episodes, rtol=0, atol=1e-13)

        # 3. Intraday margin stress breach: 100% short when intraday high spikes +95% (equity <= 5% notional)
        full_short = np.zeros(panel.opens.shape)
        full_short[5:30, 1] = -1.0
        full_short *= panel.eligible
        spike_high = high.copy()
        spike_high[10, 1] = panel.opens[10, 1] * 1.95
        with self.assertRaises(ArithmeticError):
            z29_exec.execute(full_short, panel, low, spike_high, fees,
                             delay=1, cost=1, start=0, stop=len(panel.dates) - 1)
        # Milder +90.0% spike keeps equity > 5% notional? 2 - 1.90 = 0.10 > 0.05 * 1.90 = 0.095 -> survives!
        # Whereas +91% spike gives 2 - 1.91 = 0.09 <= 0.05 * 1.91 = 0.0955 (equity > 0, but <= 5% floor!)
        border_high = high.copy()
        border_high[10, 1] = panel.opens[10, 1] * 1.92
        with self.assertRaises(ArithmeticError):
            z29_exec.execute(full_short, panel, low, border_high, fees,
                             delay=1, cost=1, start=0, stop=len(panel.dates) - 1)

    def test_bear_2022_and_hac_intersection_p(self):
        idx = pd.date_range("2021-12-20", "2023-01-10", freq="D")
        btc = pd.Series(np.linspace(1.0, 0.4, len(idx)), index=idx)
        strat = pd.Series(np.linspace(1.0, 0.9, len(idx)), index=idx)
        b22 = bear_2022(strat, btc)
        self.assertGreater(b22["excess"], 0.0)
        self.assertGreater(b22["drawdown_improvement"], 0.0)
        self.assertEqual(z29_stats.hac_p(np.zeros(5)), 1.0)
        rng = np.random.default_rng(7)
        good = pd.Series(np.exp(np.cumsum(np.full(300, 0.005) + rng.normal(0, 0.002, 300))),
                         index=pd.date_range("2021-01-01", periods=300, freq="D"))
        bench = pd.Series(np.ones(300), index=good.index)
        self.assertLess(z29_stats.intersection_p(good, {"BTC": bench}), 1e-4)
        self.assertGreater(z29_stats.intersection_p(bench, {"BTC": good}), 0.99)

    def test_pruning_order_and_year_rule(self):
        good = dict(excess_vs_benchmark=0.1,
                    year_metrics={"BTC": {"excess_by_year": {"2021": 0.2, "2022": 0.05, "2023": 0.1},
                                          "without_largest_year": 0.15}})
        bad = dict(good, excess_vs_benchmark=-0.01)
        bad_2022 = dict(good, year_metrics={"BTC": {"excess_by_year": {"2021": 0.5, "2022": -0.01},
                                                    "without_largest_year": 0.1}})
        bad_conc = dict(good, year_metrics={"BTC": {"excess_by_year": {"2021": 0.5, "2022": 0.01},
                                                    "without_largest_year": -0.02}})
        self.assertEqual(prune_state([good] * 7), "KEEP")
        self.assertEqual(prune_state([None, *([good] * 6)]), "PRUNED_INCOMPLETE")
        self.assertEqual(prune_state([bad, *([good] * 6)]), "PRUNED_NO_EDGE")
        self.assertEqual(prune_state([good, bad, *([good] * 5)]), "PRUNED_COST_FRAGILE")
        self.assertEqual(prune_state([good, good, bad, *([good] * 4)]), "PRUNED_DELAY_FRAGILE")
        self.assertEqual(prune_state([good, good, good, bad, *([good] * 3)]), "PRUNED_SPLIT_FAIL")
        self.assertEqual(prune_state([bad_2022, *([good] * 6)]), "PRUNED_YEAR_DEPENDENT")
        self.assertEqual(prune_state([bad_conc, *([good] * 6)]), "PRUNED_YEAR_DEPENDENT")

    def test_merge_idempotence_and_denominator(self):
        row = dict(cell_id="a" * 64, v2="b" * 64, ordinal=0, versions="{}", data_hash="d",
                   cell=encode(dict(sample="full", cost=1, delay=1)).decode(), market="coin",
                   error=None, evidence=None, status="missing", denominator=True, scope=SCOPE)
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(z29_merge.SCHEMA)
            self.assertEqual(z29_merge.upsert(db, "r16", row, None, "batch", "part", 0), "inserted")
            result = dict(row, status="ok", evidence='{"excess_vs_benchmark":0.1}')
            args = (db, "r16", result, "sha", "batch", "part", 1)
            self.assertEqual(z29_merge.upsert(*args), "upgraded")
            self.assertEqual(z29_merge.upsert(*args), "replayed")
            with self.assertRaises(ValueError):
                z29_merge.upsert(db, "r16", result, "changed", "batch", "part", 1)
            failed = dict(row, cell_id="c" * 64, v2="d" * 64, ordinal=1, status="failed",
                          error="ArithmeticError")
            self.assertEqual(z29_merge.upsert(db, "r16", failed, "sha2", "batch", "part2", 0.5),
                             "inserted")
            self.assertEqual(z29_merge.summary(db)["cells_counted_in_denominator"], 2)

    def test_ast_undefined_names_and_userdata_env_contract(self):
        checked = ast_undefined_check(Path(__file__).resolve().parent)
        self.assertGreaterEqual(len(checked), 11)
        self.assertTrue(all(v == 0 for v in checked.values()))
        job = root() / "job_r16"
        if (job / "userdata.sh").exists():
            contract = check_cloud_env_contract(job)
            self.assertTrue(contract["matched"])
            self.assertEqual(contract["userdata_env"], "Z29_CLOUD_RUNTIME")


def mutations():
    cases = (
        (z29_run, "declaration", ' or spec["shards"] != 256', "",
         "test_declaration_and_cloud_runtime_guard"),
        (z29_worker.Regimes, "__init__", ".shift(1)", "",
         "test_regime_causality_and_mask_dedup"),
        (z29_exec, "overlay", "weights[:, btc] -= mask * hedge * targets.sum(axis=1)", "pass",
         "test_overlay_netting_gross_cap_and_symbol_split"),
        (z29_exec, "execute", "fees = tuple(f * cost for f in fees)", "fees = tuple(fees)",
         "test_signed_um_k3_parity_short_funding_retirement_and_margin"),
        (z29_exec, "check_margin", "MARGIN_FLOOR * np.abs(notionals).sum()", "0.0",
         "test_signed_um_k3_parity_short_funding_retirement_and_margin"),
        (z29_merge, "upsert", 'if old[1] != "missing":', "if False:",
         "test_merge_idempotence_and_denominator"),
    )
    for owner, name, before, after, test in cases:
        fn = getattr(owner, name)
        source = dedent(inspect.getsource(fn))
        if source.count(before) != 1:
            raise ValueError(f"ambiguous mutation for {name}")
        namespace = dict(fn.__globals__)
        exec(compile(source.replace(before, after), "<z29 mutation>", "exec"), namespace)
        with patch.object(owner, name, namespace[name]):
            result = unittest.TextTestRunner(stream=StringIO()).run(unittest.TestSuite([Tests(test)]))
        if len(result.failures) != 1 or result.errors:
            raise AssertionError(f"mutation survived: {name}")
        print("killed", name, flush=True)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    mutations()
