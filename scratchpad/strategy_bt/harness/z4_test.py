"""Synthetic Z4 regressions and in-memory policy mutations."""
from itertools import product
from pathlib import Path
from types import SimpleNamespace
import unittest

import z4_search_policy as policy
from k3_pilot import tree_factory
from z4_audit import verify
from z4_grid import axes, module_sets, tree_builder

Budget, Grid, Visits = policy.Budget, policy.Grid, policy.Visits


def grid_fixture(modules=((),)):
    return Grid(range(10, 61, 5), [i / 10 for i in range(-10, 11)], modules)


def recorder(grid, score, cells=None, cpu=None):
    return Visits(score, lambda _: .1, Budget(len(grid.cells) if cells is None else cells,
                                              len(grid.cells) / 10 if cpu is None else cpu))


def mutate(fragment, replacement):
    path = Path(policy.__file__)
    code = path.read_text()
    if code.count(fragment) != 1:
        raise AssertionError("mutation anchor must be unique")
    namespace = {"__name__": policy.__name__}
    exec(compile(code.replace(fragment, replacement), path, "exec"), namespace)
    return SimpleNamespace(**namespace)


def edge_ridge(cell):
    _, x, y = cell
    return 2. if x >= 8 and 8 <= y <= 12 else -.1


class GridTests(unittest.TestCase):
    def test_grid_expands_z1(self):
        for market, n in (("coin", 8844), ("us", 924)):
            grid = Grid(*(list(axis.values()) for axis in axes(market).values()), module_sets(market))
            self.assertEqual(len(grid.cells), n)
            self.assertIn(55, grid.lookbacks)
            self.assertEqual(set(range(10, 51, 10)) - set(grid.lookbacks), set())
            self.assertTrue({-1., -.5, 0., .5, 1.} <= set(grid.thresholds))

    def test_tree_changes_only_entry_declaration(self):
        for market in ("coin", "us"):
            nodes = tree_builder(market)
            original = tree_factory(market)
            for modules in module_sets(market):
                cell = {"lookback": 20, "threshold": .5, "modules": modules}
                before, after = original(cell), nodes(cell)
                self.assertEqual(before.params, after.params)
                old_children, new_children = dict(before.children), dict(after.children)
                self.assertEqual(set(old_children), set(new_children))
                self.assertEqual(old_children["entry"].params, new_children["entry"].params)
                self.assertIs(type(new_children["entry"].module.implementation).evaluate,
                              type(old_children["entry"].module.implementation).evaluate)
                for key in set(old_children) - {"entry"}:
                    self.assertEqual(old_children[key].params, new_children[key].params)
                self.assertEqual(nodes({**cell, "threshold": .01}).children[0][1].params,
                                 {"threshold": .01})

    def test_budget_and_repeated_cell(self):
        grid = grid_fixture()
        visits = recorder(grid, lambda _: 1., cells=9, cpu=.3)
        visits.visit([grid.cells[0], *grid.cells])
        self.assertEqual(len(visits.scores), 3)
        self.assertEqual(float(visits.cpu_used), .3)
        visits = recorder(grid, lambda _: 1., cells=2, cpu=2.)
        visits.visit(grid.cells)
        self.assertEqual(len(visits.scores), 2)

    def test_unaffordable_probe_skips_to_affordable(self):
        visits = Visits(lambda cell: cell, lambda cell: cell, Budget(2, 1))
        visits.visit([2, 1, 0, 1])
        self.assertEqual(visits.scores, {1: 1, 0: 0})

    def test_zero_cap_and_invalid_budget(self):
        grid = grid_fixture()
        visits = recorder(grid, lambda _: 1., cells=0)
        policy.search(grid, visits)
        self.assertFalse(visits.scores)
        for args in ((True, 1), (1, float("nan")), (1, -1)):
            with self.assertRaises(ValueError):
                Budget(*args)

    def test_exhaustive_small_space(self):
        grid = grid_fixture()
        visits = recorder(grid, edge_ridge)
        policy.search(grid, visits)
        self.assertEqual(tuple(visits.scores), grid.cells)

    def test_edge_policy_recovers_missed_plateaus(self):
        grid = grid_fixture()
        baseline = recorder(grid, edge_ridge)
        self.assertFalse(policy.staged_baseline(grid, baseline))
        self.assertEqual(len(baseline.scores), 9)
        visits = recorder(grid, edge_ridge, cells=110)
        policy.search(grid, visits, exhaustive_limit=0)
        full = policy.plateau_index(grid, {cell: edge_ridge(cell) for cell in grid.cells})
        self.assertTrue(full & policy.plateau_index(grid, visits.scores))
        self.assertTrue(all(cell[1] == 9 for cell in full))

    def test_missing_neighbors_and_no_cross_module_credit(self):
        grid = grid_fixture(modules=((), ("funding",)))
        center = (), 3, 3
        scores = {c: 1. for c in product((("funding",),), range(2, 5), range(2, 5))}
        scores[center] = 2.
        self.assertNotIn(center, policy.plateau_index(grid, scores))

    def test_negative_grid_has_no_plateaus(self):
        grid = grid_fixture()
        self.assertFalse(policy.plateau_index(grid, dict.fromkeys(grid.cells, -.01)))

    def test_curve_visits_only_declared_points(self):
        grid = grid_fixture()
        visits = recorder(grid, lambda _: 1., cells=100)
        policy.staged_baseline(grid, visits)
        self.assertEqual(len(visits.scores), 100)
        self.assertLessEqual(visits.scores.keys(), set(grid.cells))


class LedgerTests(unittest.TestCase):
    def test_parquet_round_trip_and_ledger_mutations(self):
        import pyarrow as pa
        import pyarrow.parquet as pq

        grid = Grid((10, 15, 20), (-1., 0., 1.), ((),))
        rows = []
        for i, cell in enumerate(grid.cells):
            tags = ("base", "cost_2x", "delay_1bar") if i < 5 else ("base",)
            for tag in tags:
                params = {"modules": [], "lookback": grid.lookbacks[cell[1]],
                          "threshold": grid.thresholds[cell[2]]}
                rows.append({**params, "scenario": tag,
                             "cell": {**params, "cost": 2 if tag == "cost_2x" else 1,
                                      "delay": 2 if tag == "delay_1bar" else 1},
                             "v21": f"{i}:{tag}", "counts_in_denominator": True,
                             "cpu_seconds": .1, "cost_micros": 0, "excess_vs_benchmark": -i})
        manifest = {"status": "TRAIN_ONLY_NOT_G", "cells_counted_in_denominator": len(rows),
                    "cpu_seconds": len(rows) / 10, "top": [f"{i}:base" for i in range(5)]}
        stream = pa.BufferOutputStream()
        pq.write_table(pa.Table.from_pylist(rows), stream, compression="zstd")
        loaded = pq.ParquetFile(pa.BufferReader(stream.getvalue())).read().to_pylist()
        base, top = verify(grid, loaded, manifest)
        self.assertEqual(len(base), 9)
        self.assertEqual(len(top), 5)
        for corrupt in (loaded[:-1], [*loaded, loaded[0]],
                        [{**loaded[0], "counts_in_denominator": False}, *loaded[1:]]):
            with self.assertRaises(ValueError):
                verify(grid, corrupt, manifest)


class MutationTests(unittest.TestCase):
    def test_cpu_admission_mutation(self):
        mutant = mutate("self.cpu_used + charge <= cpu_limit", "True")
        v = mutant.Visits(lambda _: 1., lambda _: .1, Budget(2, .1))
        v.visit(range(3))
        self.assertGreater(float(v.cpu_used), .1)

    def test_cell_admission_mutation(self):
        mutant = mutate("len(self.scores) >= cell_limit", "False")
        v = mutant.Visits(lambda _: 1., lambda _: .1, Budget(1, 1))
        v.visit(range(3))
        self.assertGreater(len(v.scores), 1)

    def test_edge_mutation(self):
        mutant = mutate("dict.fromkeys(round_robin((upper, edges)))", "upper")
        grid = grid_fixture()
        visits = recorder(grid, lambda cell: float(100 - abs(cell[1] - 4) * 10 - abs(cell[2] - 10)))
        visits.visit(grid.cells)
        normal = set(policy.ranked_seeds(grid, visits, grid.stages()[-1]))
        changed = set(mutant.ranked_seeds(grid, visits, grid.stages()[-1]))
        self.assertIn(((), 0, 0), normal - changed)

    def test_quartile_mutation(self):
        mutant = mutate("ceil(len(ranked) / 4)", "1")
        grid = grid_fixture()
        visits = recorder(grid, lambda _: 1.)
        visits.visit(grid.cells)
        normal = set(policy.ranked_seeds(grid, visits, grid.stages()[-1]))
        changed = set(mutant.ranked_seeds(grid, visits, grid.stages()[-1]))
        self.assertIn(((), 1, 1), normal - changed)

    def test_fallback_mutation(self):
        mutant = mutate("len(grid.cells) <= exhaustive_limit and visits.fits(grid.cells)", "False")
        grid = grid_fixture()
        visits = recorder(grid, edge_ridge)
        mutant.search(grid, visits)
        self.assertNotEqual(tuple(visits.scores), grid.cells)


if __name__ == "__main__":
    unittest.main(verbosity=2)
