"""Unit and mutation checks for Z23 identities, selection and bounded declarations."""
import unittest

from z21_design import ARMS, state
from z23_audit import coordinates
from z23_design import nearby9, nearby10, r9_key, take
from z23_make_job import cell_cap, spec
from z23_run import declaration
from z23_select import ranked
from z23_worker import Grid


class SelectionTest(unittest.TestCase):
    def test_only_highest_robust_quartile(self):
        self.assertEqual(ranked([("big base", [10, .1]), ("robust", [2, 1]),
                                 ("fragile", [3, 0]), ("small", [.6, .4])]), ["robust"])

    def test_previous_alias_mutation(self):
        p = (20, 32, 2, ("atr_stop",))
        alternative = (20, 32, 2, ("k2_momentum", 1, False, "atr", False, False, 0))
        self.assertEqual(r9_key(p), r9_key(alternative))
        self.assertEqual(take([p], lambda _: iter([alternative]), {r9_key(p)}, r9_key, lambda _: 7), [])
        self.assertNotEqual(r9_key(p), r9_key((20, 33, 2, p[3])))

    def test_r9_halfstep_and_bounds(self):
        points = list(nearby9((5, -160, 1, ())))
        self.assertIn((5, -319, 1, ()), points)
        self.assertTrue(all(n >= 5 and tick >= -320 and top >= 1 for n, tick, top, _ in points))

    def test_overlay_sources_and_midpoints(self):
        pts = list(nearby10(("r8", (0, ("high", 20, 20, 3, 2)))))
        self.assertIn(("breadth", 0, ("high", 17, 35, 3, 2)), pts)
        cell = dict(base=0, overlay=("ma", 20, 20.5, 3, 2))
        self.assertNotEqual(coordinates(cell, "z21:r7a:coin"),
                            coordinates(cell, "z22:r8:coin"))

    def test_failed_split_and_year_mutants(self):
        base = dict(excess_vs_benchmark=1, year_metrics={"BTC": {
            "excess_by_year": {"2022": 1}, "without_largest_year": 1}})
        arms = [base] * 7
        self.assertEqual(state(arms), "KEEP")
        self.assertEqual(state([*arms[:6], None]), "PRUNED_INCOMPLETE")
        self.assertEqual(state([*arms[:6], dict(base, excess_vs_benchmark=0)]), "PRUNED_SPLIT_FAIL")
        mutant = dict(base, year_metrics={"BTC": dict(excess_by_year={"2022": 1},
                                                     without_largest_year=0)})
        self.assertEqual(state([mutant, *arms[1:]]), "PRUNED_YEAR_DEPENDENT")


class DeclarationTest(unittest.TestCase):
    def test_time_and_cell_budget(self):
        self.assertEqual(cell_cap(85000), 318750)
        self.assertEqual(cell_cap(76257), 300006)
        self.assertEqual(cell_cap(74000), 296000)

    def test_scenarios_and_btc_alias(self):
        point = ("btc", 5, ("ma", 20, 1, 3, 2))
        grid = Grid("r10", [point, ("btc", 0, point[2])])
        arms = [tuple(c[k] for k in ("sample", "cost", "delay"))
                for c in map(grid.cell, range(grid.total))]
        self.assertEqual(arms, list(ARMS[:5] + ARMS))
        self.assertEqual(grid.total, 12)

    def test_declaration_mutations(self):
        point = (20, 31, 2, ())
        original = spec("r9", [point], 100)
        declaration(original)
        for altered in (dict(original, deadline_seconds=28801), dict(original, shards=255),
                        dict(original, points=[point, point]), dict(original, input_sha256="0"*64)):
            with self.assertRaises(ValueError):
                declaration(altered)

    def test_point_hash_binds_order_and_threshold(self):
        point = (20, 31, 2, ())
        next_point = (20, 32, 2, ())
        grid = Grid("r9", [point, next_point])
        for mutant in ([next_point, point], [point, (20, 33, 2, ())]):
            self.assertNotEqual(grid.plan.declaration(), Grid("r9", mutant).plan.declaration())


if __name__ == "__main__":
    unittest.main()
