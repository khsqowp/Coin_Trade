"""Self-contained accounting, malformed input, and mutation checks for r13."""
import json
import sqlite3
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from ba5_common import encode
from k1_kernel import AccountingKernel
from k1_view import Panel
from k3_exec import Views, execute as daily_execute
from rm4_position import PositionTarget
from z15_checkpoint import stage as checkpoint
from z26_data import PINS, STOP, root, validate_pins
from z26_design import candidates, unique_clocks
from z26_exec import execute
from z26_make_job import source_read
from z26_merge import SCHEMA, summary, upsert
from z26_run import declaration
from z26_worker import ARMS, CLOCKS, Grid, decision_mask, tree_factory


def tiny():
    dates = pd.date_range("2022-01-01", periods=150, freq="1h", tz="UTC")
    i = np.arange(len(dates))
    opens = 100. + np.column_stack((i, i / 4))
    closes = opens + .05
    settlements = np.zeros((len(dates), 3, 2))
    settlements[80, 0] = [2., .3]
    status = np.ones_like(opens, dtype=bool)
    panel = Panel("coin_um", dates, ("A", "B"), opens, closes, settlements,
                  status, status, ~status)
    cell = Grid([[60, 4, -1, 5, 0, 1, 1, False, "none", False, 0, 0, 0]]).cell(0)
    cell["lookback"] = 5
    return panel, Views(panel), tree_factory()(cell)


def compare_accounting(run, delay, cost):
    panel, views, tree = tiny()
    decisions = decision_mask(panel.dates, 60, 4, -1)
    result, tape = run(tree, panel, views, (.0006, .0006), decisions=decisions,
                       cost=cost, delay=delay)
    if not tape or not all(decisions[day] for day in tape):
        raise AssertionError("trade scheduled outside decision mask")
    reference = AccountingKernel(panel, (.0006, .0006), delay, cost).run([
        {day: PositionTarget({s: float(w) for s, w in zip(panel.symbols, weights) if w})
         for day, weights in tape.items()}
    ])
    np.testing.assert_array_equal(result.fills, reference.fills)
    np.testing.assert_allclose(result.nav, reference.nav, rtol=1e-13, atol=1e-13)
    np.testing.assert_allclose(result.episodes, reference.episodes, rtol=1e-13, atol=1e-13)
    return result


class TestR13(unittest.TestCase):
    def test_dense_mask_matches_k3(self):
        panel, views, tree = tiny()
        args = tree, panel, views, (.0006, .0006)
        expected, _ = daily_execute(*args)
        actual, _ = execute(*args, decisions=np.ones(len(panel.dates), dtype=bool))
        np.testing.assert_array_equal(actual.nav, expected.nav)
        np.testing.assert_array_equal(actual.episodes, expected.episodes)

    def test_scheduled_accounting(self):
        base = compare_accounting(execute, 1, 1)
        cost = compare_accounting(execute, 1, 2)
        delay = compare_accounting(execute, 2, 1)
        self.assertLess(cost.nav[0, -1], base.nav[0, -1])
        self.assertEqual(np.flatnonzero(delay.fills[0])[0], np.flatnonzero(base.fills[0])[0] + 1)

    def test_future_bars_do_not_change_earlier_decisions(self):
        panel, views, tree = tiny()
        from dataclasses import replace

        closes = panel.closes.copy()
        closes[90:] *= [0.3, 3.]
        changed = replace(panel, closes=closes)
        mask = decision_mask(panel.dates, 60, 4, -1)
        before, tape0 = execute(tree, panel, views, (.0006, .0006), decisions=mask)
        after, tape1 = execute(tree, changed, Views(changed), (.0006, .0006), decisions=mask)
        np.testing.assert_array_equal(before.nav[:, :90], after.nav[:, :90])
        for day in sorted(day for day in tape0 if day < 90):
            np.testing.assert_array_equal(tape0[day], tape1[day])

    def test_clock_shards_and_seven_arms(self):
        self.assertEqual(len(CLOCKS), len(set(CLOCKS)))
        self.assertEqual(len(tuple(unique_clocks())), 20)
        dates = pd.date_range("2022-01-01", periods=48, freq="30min", tz="UTC")
        self.assertEqual(np.flatnonzero(decision_mask(dates, 30, 8, 0)).tolist(), [47])
        points = [[*clock, 20, 10, 2, 1, False, "atr", False, 3, 1, 2] for clock in CLOCKS]
        grid = Grid(points)
        self.assertEqual(grid.total, 7*len(CLOCKS))
        self.assertEqual(sorted(g for worker in range(2) for g in grid.groups_for(worker, 2)),
                         list(range(grid.groups)))
        for i, arm in enumerate(ARMS):
            cell = grid.cell(i)
            self.assertEqual(arm, tuple(cell[k] for k in ("sample", "cost", "delay")))
            self.assertEqual(cell["lookback"], 20 * (1440 // cell["bar_minutes"]))
            self.assertEqual(cell["hold_bars"], 3 * (1440 // cell["bar_minutes"]))

    def test_cross_keep_and_nearest_failure(self):
        band = ("k2_momentum", 1, False, "atr", False, 10, 1, 2)
        key = lambda t: (20, t, 2, band)
        keep = (None, "KEEP", [1.])
        fail = (None, "PRUNED_COST_FRAGILE", [0.])
        usable = candidates({key(0): {"r6": keep, "r9": keep}, key(2): {"r9": keep}})
        self.assertEqual({row[1] for row in usable}, {0, 1, 2})
        blocked = candidates({key(0): {"r6": keep}, key(2): {"r9": keep}, key(4): {"r6": fail}})
        self.assertEqual(blocked, [])

    def test_fail_closed_boundary_and_pin(self):
        panel, _, _ = tiny()
        from dataclasses import replace

        with self.assertRaisesRegex(ValueError, "holdout"):
            replace(panel, dates=panel.dates + (STOP - panel.dates[-2]))
        pins = {name: {"sha256": sha, "bytes": cap} for name, (sha, cap) in PINS.items()}
        validate_pins(pins)
        for name in pins:
            failed = {**pins, name: dict(pins[name], bytes=pins[name]["bytes"] + 1)}
            with self.assertRaises(ValueError):
                validate_pins(failed)
        batch = dict(run="r13", deadline_seconds=28800, shards=256, inputs=pins,
                     points=[[60, 4, -1, 20, .5, 2, 1, False, "none", False, 0, 0, 0]])
        with self.assertRaisesRegex(ValueError, "serialized"):
            declaration(batch)

    def test_trial_ledger_replay_and_conflict(self):
        cell = Grid([[60, 4, -1, 20, 10, 2, 1, False, "none", False, 0, 0, 0]]).cell(0)
        row = dict(ordinal=0, cell_id="a"*64, v2="b"*64, market="coin", versions="{}",
                   cell=encode(cell).decode(), data_hash="c"*64, status="missing",
                   evidence=None, error=None)
        with sqlite3.connect(":memory:") as db:
            db.executescript(SCHEMA)
            args = ("r13", row, None, "batch", "part", 0.)
            self.assertEqual(upsert(db, *args), "inserted")
            self.assertEqual(upsert(db, *args), "replayed")
            result = dict(row, status="ok", evidence=json.dumps({"excess_vs_benchmark": 1.}))
            self.assertEqual(upsert(db, "r13", result, "sha", "batch", "part", 1.0), "upgraded")
            self.assertEqual(summary(db)["cells_counted_in_denominator"], 1)
            with self.assertRaisesRegex(ValueError, "conflicting outcome"):
                upsert(db, "r13", result, "different", "batch", "part", 1.)

    def test_checkpoint_accepts_over_one_mib_binding(self):
        folder = root() / "z26_tests"
        results, upload = folder / "results", folder / "upload"
        results.mkdir(parents=True, exist_ok=True)
        raw = b"x" * (1024**2 + 1)
        (results / "z12_binding.json").write_bytes(raw)
        checkpoint(results, upload)
        with (upload / "z12_binding.json").open("rb") as stream:
            self.assertEqual(stream.read(len(raw) + 1), raw)


MUTATIONS = (
    ("schedule", "if decisions[day] and", "if True and", 1, 1),
    ("funding", "book.funding(panel.settlements[day, 0])", "pass", 1, 1),
    ("stress fee", "f * cost for f in fees", "f for f in fees", 1, 2),
    ("delay", "pending[day + delay] = weights", "pending[day + 1] = weights", 2, 1),
    ("hold age", "book.age += book.qty[0] > 0", "book.age += book.qty[0] < 0", 1, 1),
)


def age_check(run):
    panel, views, _ = tiny()
    cell = Grid([[60, 4, -1, 5, 0, 1, 1, False, "none", False, 1, 0, 0]]).cell(0)
    cell.update(lookback=5, hold_bars=4)
    tree = tree_factory()(cell)
    mask = decision_mask(panel.dates, 60, 4, -1)
    _, tape = run(tree, panel, views, (.0006, .0006), decisions=mask)
    reference = execute(tree, panel, views, (.0006, .0006), decisions=mask)[1]
    np.testing.assert_array_equal(list(tape), list(reference))
    for day in tape:
        np.testing.assert_array_equal(tape[day], reference[day])


def mutation_checks():
    path = Path(__file__).with_name("z26_exec.py")
    raw = source_read(path).decode()
    for name, old, new, delay, cost in MUTATIONS:
        if raw.count(old) != 1:
            raise ValueError(f"mutation target is ambiguous: {name}")
        scope = {}
        exec(compile(raw.replace(old, new), str(path), "exec"), scope)
        try:
            if name == "hold age":
                age_check(scope["execute"])
            else:
                compare_accounting(scope["execute"], delay, cost)
        except AssertionError:
            print(f"mutation detected: {name}", flush=True)
        else:
            raise AssertionError(f"mutation survived: {name}")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestR13)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    mutation_checks()
