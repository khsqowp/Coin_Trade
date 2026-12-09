"""Z15 unit, regression, mutation and local checkpoint tests."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from ba5_common import atomic, data, encode
from k2_indicators import INDICATORS
from rm0_contract import ParamAxis
from rm3_registry import Space
from z8_k3_worker import AXES, checked_space
import z12_standalone_run as runner
import z12_test
from z12_make_job import spec_from_z11
from z15_checkpoint import stage
from z15_modules import FIELDS, catalog, tree_factory


HERE = Path(__file__).resolve().parent
BASE = "80c6403"
SOURCE = "cache/z11_20261208"


class Z15Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads((HERE / "z12_spec_r2.json").read_bytes())
        cls.spec["grids"][0].update(count=33, axes=Space(AXES).declaration())
        cls.spec["grids"].pop()
        cls.extended = deepcopy(cls.spec)
        cls.extended["grids"][0]["expansion"] = dict(precision_cells=19, expansion_cells=14)

    def test_axes_and_mutants(self):
        axes = dict(AXES, lookback=ParamAxis(11, 19, 1, int),
                    threshold=ParamAxis(-.15, .15, .05, float))
        self.assertEqual(checked_space(axes).total, 63)
        for bad in (ParamAxis(-.15, .15, .025, float),
                    ParamAxis(-2.05, .15, .05, float),
                    ParamAxis(-.16, .15, .05, float)):
            with self.assertRaises(ValueError):
                checked_space(dict(axes, threshold=bad))
        tree = tree_factory("coin")
        node = tree(dict(lookback=11, threshold=-.15, modules=[]))
        self.assertEqual(dict(node.children)["score"].params["lookback"], 11)
        self.assertEqual(dict(node.children)["entry"].params["threshold"], -.15)

    def test_catalog_and_mutants(self):
        for market in ("coin", "us"):
            combos = catalog(market)
            self.assertGreaterEqual(len(combos), 300)
            self.assertEqual(len(combos), len(set(combos)))
            classes = {module.name for module in INDICATORS
                       if set(module.requires_fields) <= FIELDS[market]}
            self.assertEqual({row[0] for row in combos}, classes)
            factory = tree_factory(market)
            for combo in combos:
                factory(dict(combination=combo, threshold=.05, top_k=2))
        with self.assertRaisesRegex(ValueError, "unsupported"):
            tree_factory("us")(dict(combination=catalog("coin")[-1][0:3] +
                                    ("atr", True, True, 1), threshold=.05))

    def test_schedule_distribution_and_grid_bounds(self):
        specs = deepcopy(self.extended)
        specs["deadline_seconds"] = 30000
        _, grid = next(runner.declaration(specs))
        counts = [sum("modules" in grid.cell(i) for i in range(n)) for n in range(1, 34)]
        self.assertEqual(counts, [n * 19 // 33 for n in range(1, 34)])
        self.assertEqual(len({encode(grid.cell(i)) for i in range(33)}), 33)
        for key, value in (("deadline_seconds", 30001), ("shards", 257)):
            with self.assertRaises(ValueError):
                list(runner.declaration(dict(specs, **{key: value})))

    def test_baseline_legacy_ids_and_bytes(self):
        legacy = subprocess.check_output(
            ["git", "show", f"{BASE}:scratchpad/strategy_bt/harness/z8_k3_worker.py"])
        namespace = {}
        exec(compile(legacy, "<baseline>", "exec"), namespace)
        for plan in (spec_from_z11(data(SOURCE), 3600, 16), json.loads((HERE / "z12_spec_r2.json").read_bytes())):
            for _, grid in runner.declaration(plan):
                versions = namespace["k3"].versions_for(grid.market)
                versions = replace(versions, validation=replace(versions.validation, name="z8-k3-train/v1"))
                fingerprints = {sample: f"{i + 1:064x}" for i, sample in enumerate(namespace["SAMPLES"])}
                deadline = runner.Deadline(90)

                class Fixed:
                    def __init__(self, factory):
                        self.tree_for = factory

                    def __call__(self, _):
                        return {"excess_vs_benchmark": 0.}

                old_grid = namespace["Grid"](grid.market, grid.total, axes=dict(grid.space.axes))
                old = namespace["Run"](old_grid, Fixed(namespace["tree_factory"](grid.market)),
                                       versions, fingerprints, deadline)
                from z8_k3_worker import Run, tree_factory as worker_factory
                new = Run(grid, Fixed(worker_factory(grid.market)), versions, fingerprints, deadline)
                self.assertEqual(old.batch, new.batch)
                for group in (0, grid.groups // 2, grid.groups - 1):
                    self.assertEqual(old.evaluate_group(group), new.evaluate_group(group))

    def test_r3_stage_resume_and_mutation(self):
        import tempfile
        root = Path(tempfile.mkdtemp(prefix="z15_test_", dir=data("cache/z15_20261208")))
        batch, output, staging = root / "batch.json", root / "results", root / "upload"
        source = data(SOURCE)
        atomic(batch, encode(self.extended))

        def fake_parallel(_inputs, _spec, target, runs, _workers, _deadline):
            run, = runs
            for group in range(run.grid.groups):
                part, sidecar = runner.part_paths(target, run, group)
                if part.exists():
                    continue
                blob = z12_test.Z12Tests.fake_part(run, group)
                atomic(sidecar, encode(runner.receipt(run, group, blob, 0, 0)))
                if group == 1:
                    raise runner.BudgetStop("fixture interruption")
                atomic(part, blob)

        with patch.object(runner, "parallel", fake_parallel):
            stopped = runner.execute(source, batch, output, 1)
        self.assertEqual(stopped["evaluated_cells"], 16)
        self.assertEqual(stopped["ledger"]["cells_counted_in_denominator"], 33)
        stage(output, staging)
        self.assertEqual(json.loads((staging / "progress.json").read_text()), {"completed_cells": 16})
        self.assertFalse(list(staging.glob("*00000001*")))
        completed = runner.execute(source, batch, staging, 2)
        self.assertEqual(completed["evaluated_cells"], 33)
        self.assertEqual(completed["failed_cells"], 0)
        part = output / "z8_coin_00000000.parquet"
        self.assertEqual(part.stat().st_ino, (staging / part.name).stat().st_ino)
        sidecar = staging / "z8_coin_00000001.receipt.json"
        bad = json.loads(sidecar.read_bytes())
        bad["sha256"] = "0" * 64
        atomic(sidecar, encode(bad))
        with self.assertRaisesRegex(ValueError, "receipt mismatch"):
            runner.execute(source, batch, staging, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
