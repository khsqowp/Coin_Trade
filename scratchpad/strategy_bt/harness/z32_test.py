"""Unit and mutation tests for r19 selection, economic deduplication and accounting."""
from contextlib import closing
import sqlite3
import unittest

from ba5_common import SCOPE, digest, encode
from rm0_contract import TrialState
from z21_design import ARMS
from z32_analysis import process
from z32_audit import key, prior_tree
from z32_design import portfolio_moves, tree_candidates
from z32_evidence import classify, part_rows
from z32_merge import SCHEMA, summary, upsert
from z32_run import declaration
from z32_shared import DiskIndex
from z32_verify import source_checks
from z32_worker import Grid
from z21_design import SNAPSHOT_SHA

ROSTER = [["0" * 64, 0], ["1" * 64, 0], ["2" * 64, 2]]
MODULES = ["k2_momentum", 1, False, "none", False, False, 0]
POINT = ["tree", 20, 121, 2, MODULES, []]


def score(excess=.25):
    return dict(excess_vs_benchmark=excess, benchmarks={"BTC": {"dates": ["2020-11-01", "2023-11-05"]}},
                year_metrics={"BTC": dict(excess_by_year={"2021": .3, "2022": .2},
                                          without_largest_year=.2)})


def source_row(grid, ordinal, status="ok"):
    return dict(cell_id=f"{ordinal:064x}", v2=f"{ordinal+100:064x}", ordinal=ordinal,
                versions="{}", data_hash="f"*64, cell=encode(grid.cell(ordinal)).decode(),
                error=None, evidence=encode(score()).decode() if status == "ok" else None,
                status=status, scope=SCOPE, market="coin")


class GridTests(unittest.TestCase):
    def test_mixed_grid_preserves_arm_order(self):
        grid = Grid([POINT, ["portfolio", 0, 0, 1]], ROSTER)
        self.assertEqual((grid.total, grid.groups), (14, 1))
        for start in (0, 7):
            self.assertEqual(tuple((cell["sample"], cell["cost"], cell["delay"])
                                   for cell in (grid.cell(start+i) for i in range(7))), ARMS)
        self.assertEqual(grid.cell(0)["threshold"], 121 / 640)

    def test_mutated_declaration_rejected(self):
        base = dict(run="r19", deadline_seconds=28800, shards=256,
                    points=[POINT], input_bytes=10, input_sha256=SNAPSHOT_SHA,
                    target_sha256="a"*64, roster=ROSTER)
        self.assertEqual(declaration(base)[0][1].total, 7)
        for mutation in (dict(deadline_seconds=28801), dict(shards=255),
                         dict(run="r18"), dict(input_sha256="f"*64),
                         dict(points=[POINT, POINT])):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                declaration(dict(base, **mutation))

    def test_equivalent_economic_representation(self):
        prior = prior_tree((20, 61, 2, ()), ())
        point = ("tree", 20, 122, 2, tuple(MODULES), ())
        self.assertEqual(key(point, ROSTER), prior)


class SelectionTests(unittest.TestCase):
    def test_midpoint_requires_both_keep_and_cross_round(self):
        def row(tick, status):
            return [[20, tick, 2, MODULES, []], status, [.2, .4]]
        records = [row(120, "KEEP"), row(122, "KEEP")]
        timeline = {(20, 2, tuple(MODULES)): {"r9": ({120}, set())}}
        candidates, n = tree_candidates(records, timeline)
        self.assertEqual(n, 2)
        self.assertEqual({point[2] for point in candidates}, {121})
        for mutated in ([row(120, "KEEP"), row(122, "PRUNED_DELAY_FRAGILE")],
                        [row(120, "KEEP"), row(121, "PRUNED_SPLIT_FAIL"), row(122, "KEEP")]):
            self.assertFalse(tree_candidates(mutated, timeline)[0])
        self.assertFalse(tree_candidates(records, {})[0])

    def test_portfolio_changes_one_member(self):
        moves = set(portfolio_moves((0, 0, 2), {0, 1, 2}, {1: {0}, 0: {1}, 2: set()}))
        self.assertEqual(moves, {(0, 0, 1, 2), (0, 1, 2)})

    def test_cost_delay_split_and_year_order(self):
        cells = [Grid([POINT], ROSTER).cell(0)] * 7
        arms = [score()] * 7
        self.assertEqual(classify("r11", cells, arms, refined=True)[1], "KEEP")
        for index, code in ((0, "NO_EDGE"), (1, "COST_FRAGILE"),
                            (2, "DELAY_FRAGILE"), (3, "SPLIT_FAIL")):
            mutated = arms[:]
            mutated[index] = score(-.01)
            self.assertEqual(classify("r11", cells, mutated, refined=True)[1], "PRUNED_" + code)
        mutated = arms[:]
        mutated[0] = score()
        mutated[0]["year_metrics"]["BTC"]["without_largest_year"] = -.01
        self.assertEqual(classify("r11", cells, mutated, refined=True)[1], "PRUNED_YEAR_DEPENDENT")


class ReconciliationTests(unittest.TestCase):
    def test_stream_summary_and_monotone_replay(self):
        grid = Grid([POINT], ROSTER)
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            for i in range(7):
                missing = source_row(grid, i, "missing")
                scored = source_row(grid, i)
                self.assertEqual(upsert(db, "r19", missing, None, "a", "b", 0.), "inserted")
                self.assertEqual(upsert(db, "r19", scored, "c", "a", "b", 1.), "upgraded")
                self.assertEqual(upsert(db, "r19", scored, "c", "a", "b", 1.), "replayed")
                with self.assertRaises(ValueError):
                    upsert(db, "r19", scored, "different", "a", "b", 1.)
            self.assertEqual(summary(db)["cpu_seconds"], 7.)
            self.assertEqual(summary(db)["cells_counted_in_denominator"], 7)
            self.assertEqual(process(db)["setting_states"], {"tree.KEEP": 1})

    def test_disk_index_rejects_older_versions(self):
        with closing(sqlite3.connect(":memory:")) as db:
            disk = DiskIndex(db)
            new = ("pin", 2, "z32:r19:coin", "v2", "data", True, TrialState.SCREENED, "coin", (), 1.)
            old = ("older", 1, *new[2:])
            disk.admit_latest((("cid", new), ("cid", old)))
            self.assertEqual(disk["cid"], new)
            self.assertEqual(list(disk.items()), [("cid", new)])
            self.assertNotIn("missing", disk)

    def test_corrupted_part_digest_rejected_before_decode(self):
        raw = b"mutated data"
        with self.assertRaisesRegex(ValueError, "digest"):
            list(part_rows("r14", "z8_coin_00000000.parquet", raw,
                           dict(bytes=len(raw), sha256=digest(b"other"), cells=7), {}))

    def test_environment_mutation(self):
        runner = 'os.environ.get("Z32_CLOUD_RUNTIME")'
        with self.assertRaisesRegex(ValueError, "runtime variable"):
            source_checks("export Z32_CLOUD_RUNTIM=1", runner)


if __name__ == "__main__":
    unittest.main(verbosity=2)
