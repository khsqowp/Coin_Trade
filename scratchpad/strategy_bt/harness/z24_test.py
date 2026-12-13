"""Unit and mutation tests for r11 with synthetic evidence and checkpoints."""
import json
import sqlite3
import unittest
from unittest.mock import patch

import numpy as np

from ba5_common import SCOPE, encode
from z21_design import ARMS, state
from z23_post_test import fake
from z24_audit import prior_coordinates
from z24_design import coordinate, overlay_support, ranked_candidates
from z24_merge import SCHEMA, summary, upsert, verified_rows
from z24_run import declaration
from z24_tree import tree_factory
from z24_worker import Grid
from z21_cashweight import exposure
from z22_breadth import Breadth
from z23_make_job import spec

CORE = (20, 567, 1, ())
BTC = ("btc", "ma", 20, 0, 3, 0)
BREADTH = ("breadth", "ma", 20, 160, 3, 0)


class Z24Test(unittest.TestCase):
    def test_grid_order_and_all_seven_scenarios(self):
        grid = Grid(((1, CORE, ()), (2, CORE, (BTC,)), (3, CORE, (BTC, BREADTH))))
        self.assertEqual(grid.total, 21)
        self.assertEqual(tuple(ARMS)*3, tuple(tuple(grid.cell(i)[k] for k in ("sample", "cost", "delay"))
                                              for i in range(grid.total)))
        self.assertEqual(sorted(i for slot in range(2) for i in grid.groups_for(slot, 2)), [0, 1])
        self.assertEqual(tree_factory("coin")(grid.cell(0)).params["k"], 1)

    def test_declaration_mutations_fail(self):
        baseline = spec("r11", ((3, CORE, (BTC, BREADTH)),), 1)
        self.assertEqual(declaration(baseline)[0][1].total, 7)
        for change in (dict(run="r10"), dict(shards=16), dict(deadline_seconds=30000),
                       dict(points=((3, CORE, (BREADTH, BTC)),)),
                       dict(points=((3, CORE, (BTC, BTC)),) * 2)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                declaration({**baseline, **change})

    def test_keep_support_requires_prior_local_keep(self):
        key = 20, 2, 3, 0
        old = "r7a", 20, 0, 3, 0
        recent = "r10", *key
        rows = {old: ("KEEP", [.2]), recent: ("KEEP", [.5])}
        self.assertEqual(overlay_support(rows), {key: (.2, 1)})
        self.assertEqual(overlay_support({**rows, old: ("PRUNED_DELAY_FRAGILE", [])}), {})
        self.assertEqual(overlay_support({**rows, ("r7a", *key): ("PRUNED_SPLIT_FAIL", [])}), {})

    def test_all_refinement_stages_and_failed_axis_gap(self):
        family = ("k2_momentum", 1, False, "none", False, 0, 0, 0)
        momentum = {(20, 0, 1, family): {"r6": ((20, 0, 1, ()), "KEEP", [.4]),
                                         "r9": ((20, 0, 1, ()), "KEEP", [.3])},
                    (20, 2, 1, family): {"r9": ((20, 2, 1, ()), "KEEP", [.2])}}
        inverse = (*family[:6], 1, *family[7:])
        combo = ("k2_momentum", 1, False, "none", False, False, 1)
        momentum[20, 0, 1, inverse] = {"r6": ((20, 0, 1, combo), "KEEP", [.5]),
                                       "r9": ((20, 0, 1, combo), "KEEP", [.4])}
        momentum[20, 2, 1, inverse] = {"r9": ((20, 2, 1, combo), "KEEP", [.3])}
        def source(run, tick):
            return {(rid, 20, tick, 3, 0): ("KEEP", [.2]) for rid in (run, "r10")}
        overlays = {("btc", 0, "ma"): source("r7a", 0),
                    ("btc", 0, "trend"): source("r7a", 4),
                    ("breadth", 0, "ma"): source("r8", 160)}
        for name in ("r7a", "r10"):
            overlays["btc", 0, "ma"][name, 20, 2, 3, 0] = "KEEP", [.2]
            overlays["btc", 0, "trend"][name, 20, 6, 3, 0] = "KEEP", [.2]
            overlays["btc", 0, "ma"][name, 24, 0, 3, 0] = "KEEP", [.2]
        overlays["btc", 0, "ma"]["r10", 22, 0, 3, 0] = "PRUNED_DELAY_FRAGILE", []
        small, swap, combined = ranked_candidates(momentum, overlays)
        self.assertEqual([row[3] for row in small], [((20, 1, 1, ()), ())])
        self.assertEqual(len(swap), 3)
        self.assertEqual(len(combined), 5)
        self.assertEqual(tuple(layer[0] for layer in combined[0][3][1]), ("btc", "breadth"))

    def test_legacy_economics_canonicalize_units_and_aliases(self):
        a = dict(base=0, overlay=("ma", 20, 3, 5, 0))
        b = dict(base=0, overlay=("ma", 20, 6, 5, 0), overlay_source="btc")
        self.assertEqual(list(prior_coordinates(a, "z21:r7a")), list(prior_coordinates(b, "z23:r10")))
        core = dict(lookback=20, threshold=1., top_k=1, modules=[])
        self.assertEqual(list(prior_coordinates(core, "")), [coordinate((20, 320, 1, ()), ())])

    def test_overlay_prefix_causality(self):
        earlier = np.linspace(1., 3., 80)
        mutant = earlier.copy()
        mutant[50:] *= .01
        def combined(prices):
            universe = np.tile(prices[:, None], (1, 6))
            breadth = Breadth(universe, np.ones(universe.shape, dtype=bool), list("abcdef"))
            return exposure(prices, ("ma", 20, 0, 3, 0)) * breadth.exposure(("ma", 20, 40, 3, 0))
        np.testing.assert_array_equal(combined(earlier)[:51], combined(mutant)[:51])
        self.assertGreater(np.max(np.abs(combined(earlier)[51:] - combined(mutant)[51:])), 0)

    def test_merge_replay_and_mutations(self):
        with sqlite3.connect(":memory:") as db:
            db.executescript(SCHEMA)
            def put(row, sha):
                return upsert(db, "r11", row, sha, "batch", "part", .1)
            self.assertEqual(put(fake("missing"), None), "inserted")
            self.assertEqual(put(fake("ok"), "sha"), "upgraded")
            self.assertEqual(put(fake("ok"), "sha"), "replayed")
            self.assertEqual(put(fake("missing"), None), "replayed")
            self.assertEqual(summary(db)["cells_counted_in_denominator"], 1)
            _, raw = db.execute("SELECT id,payload FROM cells").fetchone()
            self.assertEqual(json.loads(raw)["scope"], "z24:r11:coin")
            with self.assertRaisesRegex(ValueError, "conflicting outcome"):
                put(fake("ok", excess=2), "other")
            with self.assertRaisesRegex(ValueError, "changed cell identity"):
                put(fake("ok", cid="b"*64), "sha")

    def test_receipt_and_gate_mutations(self):
        with patch("z24_merge.receipt", return_value={"sha256": "expected"}):
            with self.assertRaisesRegex(ValueError, "receipt or part mismatch"):
                verified_rows(None, 0, b"mutant", dict(cpu_seconds=1, wall_seconds=1, sha256="changed"))
        good = dict(excess_vs_benchmark=.1, year_metrics={"BTC": {
            "excess_by_year": {"2022": .1}, "without_largest_year": .1}})
        bad = dict(good, excess_vs_benchmark=-1)
        self.assertEqual(state([good]*7), "KEEP")
        self.assertEqual(state([good, bad, bad, *([good]*4)]), "PRUNED_COST_FRAGILE")
        self.assertEqual(state([bad, None, *([good]*5)]), "PRUNED_INCOMPLETE")
        self.assertEqual(SCOPE, "TRAIN_ONLY_NOT_G")


if __name__ == "__main__":
    unittest.main()
