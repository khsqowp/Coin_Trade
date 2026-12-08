"""Synthetic transport, budget and mutation checks with no signing or cloud access."""
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

from ba5_common import data, digest, encode
from ba5_collect import collect_z8
from ba1_batch import iter_cells

from rm3_registry import Component, Versions
from z8_budget import BudgetStop, RunBudget
from z8_collect_merge import merge
from z8_k3_worker import ALLOWED_AXES, ARMS, Grid, Run, tree_factory
from z8_promote import promote, shortlist
from z8_transport import promotion_configs, stop_at, work

POLICY = dict(spot_usd_hour=".45", budget_usd="6", overhead_reserve_usd="2",
              attempts=1, timeout_seconds=3600)


class MemoryStore:
    def __init__(self):
        self.objects = {}

    def keys(self, prefix=""):
        return [key for key in self.objects if key.startswith(prefix)]

    def get(self, key, limit):
        blob = self.objects[key]
        if len(blob) > limit:
            raise ValueError("oversize test object")
        return blob

    def put(self, key, blob, *, exclusive=False):
        if exclusive and key in self.objects:
            raise ValueError("duplicated publish")
        self.objects[key] = blob


class Evaluator:
    def __init__(self):
        self.tree_for = tree_factory("us")
        self.calls = 0

    def __call__(self, cell):
        self.calls += 1
        return {"excess_vs_benchmark": 1.0, "nav": [1.]}


class Z8(unittest.TestCase):
    def setUp(self):
        root = data("cache/z8_unit")
        root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.now = 1_000.
        self.budget = RunBudget.from_plan(POLICY, 4_599., clock=lambda: self.now)
        self.grid = Grid("us", 2 * len(ARMS), 3)
        self.eval = Evaluator()
        versions = Versions(*(Component(name, "1") for name in ("kernel", "bench", "cost", "val")))
        fingerprints = {arm[0]: digest(arm[0].encode()) for arm in ARMS}
        self.run = Run(self.grid, self.eval, versions, fingerprints, self.budget)
        self.config = dict(market="us", train_end="2018-10-26", universe_modes=["survivor_only"],
                           survivorship_gap=.05, null_draws=1000,
                           families={"placeholder": {"a": [1]}}, scenarios=[dict(cost=1, delay=0)],
                           panel={"sha256": "a" * 64})

    def test_declared_grid_supports_proposed_sizes_with_k2_parameters(self):
        for market, count in (("coin", 20_000), ("us", 8_000)):
            grid = Grid(market, count, axes=ALLOWED_AXES)
            cell = grid.cell(count - 1)
            self.assertEqual(tree_factory(market)(cell).params["k"], cell["top_k"])
        with self.assertRaisesRegex(ValueError, "subset"):
            Grid("coin", 1, axes=ALLOWED_AXES | {"threshold": type(ALLOWED_AXES["threshold"])(-2., 2., .1, float)})

    def test_byte_identical_split_and_resume(self):
        single, split = self.root / "single", self.root / "split"
        store = MemoryStore()
        self.assertEqual(self.run.shard(single, 0, 1), 14)
        self.run.shard(split, 0, 3, store=store)
        calls = self.eval.calls
        self.assertEqual(self.run.shard(split, 0, 3, store=store), 0)
        self.assertEqual(self.eval.calls, calls)
        for index in (2, 1):
            self.run.shard(split, index, 3, store=store)
        for group in range(self.grid.groups):
            name = self.run.part(group)
            self.assertEqual((single / name).read_bytes(), (split / name).read_bytes())
            self.assertEqual((single / name).read_bytes(), store.objects["results/" + name])

    def test_injected_id_ordinal_scope_and_denominator_mutations(self):
        baseline = self.run.evaluate_group(0)
        rows = self.run.decode(baseline, 0)
        for field, bad in (("cell_id", "a" * 64), ("ordinal", 99),
                           ("scope", "G"), ("denominator", False)):
            with self.subTest(field=field):
                changed = [dict(rows[0], **{field: bad}), *rows[1:]]
                buffer = BytesIO()
                pq.write_table(pa.Table.from_pylist(changed, schema=self.run.schema), buffer)
                with self.assertRaises(ValueError):
                    self.run.decode(buffer.getvalue(), 0)

    def test_partial_merge_resume_and_idempotence(self):
        output, store = self.root / "results", self.root / "ky"
        self.run.shard(output, 0, 2)
        partial = merge([self.run], output, knowledge_root=store)
        self.assertEqual(partial["batch_denominator"], 14)
        self.assertGreater(partial["states"]["UNTESTED"], 0)
        self.run.shard(output, 1, 2)
        complete = merge([self.run], output, knowledge_root=store)
        self.assertEqual(complete["states"], {"SCREENED": 14})
        self.assertEqual(complete["trial_ledger"]["cells_counted_in_denominator"], 14)
        self.assertEqual(merge([self.run], output, knowledge_root=store)["written"], 0)

    def test_deadline_interrupt_discards_unclosed_group_and_stops_collection(self):
        original = self.run.evaluate

        def expire(cell):
            self.now = self.budget.work_end
            return original(cell)

        expire.tree_for = original.tree_for
        self.run.evaluate = expire
        output = self.root / "interrupted"
        with self.assertRaises(BudgetStop):
            self.run.shard(output, 0, 1)
        self.assertEqual(list(output.glob("*.parquet")), [])
        self.assertEqual(merge([self.run], output, knowledge_root=self.root / "ky")
                         ["states"], {"UNTESTED": 14})
        self.now = self.budget.end
        with self.assertRaises(BudgetStop):
            merge([self.run], output, knowledge_root=self.root / "ky")

    def test_time_cost_and_reservation_mutations(self):
        for edit in ({"timeout_seconds": 8 * 3600}, {"budget_usd": "6.01"}):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                RunBudget.from_plan(POLICY | edit, 4000, clock=lambda: self.now)
        for phase in (False, True):
            with self.subTest(collecting=phase), self.assertRaises(BudgetStop):
                self.budget.check(collecting=phase, accrued_usd=Decimal("6.01"))
        with self.assertRaises(BudgetStop):
            self.budget.check(seconds=3600)

    def test_shortlist_rejects_missing_stress_and_enforces_limit(self):
        rows = [dict(self.run.expected(i), status="ok",
                     evidence='{"excess_vs_benchmark":1}') for i in range(14)]
        self.assertEqual(len(shortlist(rows, 1)), 1)
        self.assertEqual(len(shortlist(rows[1:], 50)), 1)
        with self.assertRaises(ValueError):
            shortlist(rows, 51)

    def test_promotion_calls_ba1_once_and_rejects_999_nulls(self):
        rows = [dict(self.run.expected(i), status="ok",
                     evidence='{"excess_vs_benchmark":1}') for i in range(14)]
        source = shortlist(rows, 1)[0]
        target = next(iter_cells(self.config))[0]
        mapping = {source["cell_id"]: target}
        metrics = dict(net=1., excess=.5, returns=[.1], time=[1., 1.], symbols=[1., 1.],
                       concentration=[1.], null_sharpe_exceed=0)
        for count, state in ((999, "FAILED"), (1000, "SCREENED")):
            output = self.root / str(count)
            output.mkdir()
            from unittest.mock import Mock
            evaluate = Mock(return_value=dict(metrics, null=[0.] * count))
            with patch("z8_promote.batch_identity", return_value="mock"), \
                    patch("z8_promote.build_evaluator", return_value=evaluate), \
                    patch("z8_promote.null_test", return_value=dict(paths=1000, distinct_offsets=1000)):
                result, skipped = promote(self.run, rows, self.config, mapping, output, limit=1)
                self.assertEqual(result[0]["status"], state)
                self.assertEqual(skipped, [])
                self.assertEqual(promote(self.run, rows, self.config, mapping, output, limit=1)[0],
                                 result)
            evaluate.assert_called_once()

    def test_alarm_interrupts_a_running_operation(self):
        for collecting in (False, True):
            now = time.time()
            budget = RunBudget(now + .1, now + .1, Decimal("6"), Decimal("1"))
            with self.assertRaises(BudgetStop), stop_at(budget, collecting=collecting):
                time.sleep(2)

    def test_approved_input_checksum_mutation(self):
        from z8_transport import read_input
        store = MemoryStore()
        key = "input/z8_k3_us.parquet"
        store.put(key, b"AB")
        plan = {"inputs": {key: {"bytes": 2, "sha256": digest(b"AB")}}}
        self.assertEqual(read_input(store, plan, key), b"AB")
        store.put(key, b"BA")
        with self.assertRaisesRegex(ValueError, "approved plan"):
            read_input(store, plan, key)

    def test_secondary_config_requires_pin_and_independent_train_check(self):
        other = self.config | {"market": "crypto", "train_end": "2023-11-06",
                               "panel": {"sha256": "b" * 64, "path": "secondary.parquet"},
                               "universe_modes": ["survivor_only", "with_delisted"]}
        self.config["panel"]["path"] = "primary.parquet"
        blob = encode(other)
        config_path = self.root / "secondary.json"
        config_path.write_bytes(blob)
        secondary = dict(config=str(config_path), sha256=digest(blob), train_source=None)
        with patch("ba5_authority.verify_train_source") as verify:
            result = promotion_configs(self.config, {"secondary": secondary})
            self.assertEqual(set(result), {"us", "crypto"})
            verify.assert_called_once_with(None, other)
            with self.assertRaisesRegex(ValueError, "differs"):
                promotion_configs(self.config, {"secondary": secondary | {"sha256": "0" * 64}})

    def test_ba5_prepare_pins_z8_and_guards_mutated_plan(self):
        from ba5_launch import prepare, Z8_CODE
        from ba5_test import fixture
        _, spec, _ = fixture(self.root, self.root)
        spec["config"] = str(self.root / "ba5_config.json")
        # Prepare checks config and the signed plan association without minting approvals.
        declaration = dict(grids=[dict(market="us", count=14, group_size=3,
                          axes=self.grid.space.declaration(), batch=self.run.batch)],
                          promotion=dict(limit=0, mapping={}))
        with patch("ba5_launch.panel_snapshot", return_value=(b"synthetic", {})), \
                patch("z8_transport.capture_inputs", return_value={"input/z8_k3_us.parquet": b"mock"}):
            plan = prepare(spec, z8=declaration)[0]
            self.assertEqual(plan["planned_cells"], 14)
            self.assertTrue(set(Z8_CODE) <= plan["sources"].keys())
            invalid = declaration | {"promotion": dict(limit=51, mapping={})}
            with self.assertRaisesRegex(ValueError, "promotion"):
                prepare(spec, z8=invalid)

    def test_ba5_mock_transport_and_collect(self):
        output, remote = self.root / "worker", MemoryStore()
        deadline = time.time() + 3400
        plan = dict(POLICY, shards=3, z8=dict(
            grids=[dict(market="us", count=14, group_size=3,
                        axes=self.grid.space.declaration(), batch=self.run.batch)],
            promotion=dict(limit=0, mapping={})))

        def prepared(grid, budget, **_):
            return Run(grid, self.eval, self.run.versions, self.run.fingerprints, budget)

        with patch("z8_transport.load_run", side_effect=prepared), \
                patch("z8_promote.batch_identity", return_value="mock"):
            work(remote, self.config, output, plan, deadline)
            result = collect_z8(remote, self.config, self.root / "fetched", plan, deadline,
                                cleanup_until=deadline + 900, knowledge_root=self.root / "ky")
            self.assertEqual(result["states"], {"SCREENED": 14})
            self.assertIn("results/done.json", remote.objects)


if __name__ == "__main__":
    unittest.main()
