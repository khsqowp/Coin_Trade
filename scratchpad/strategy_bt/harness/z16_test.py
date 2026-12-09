"""Validate production selection exhaustively at coordinate level; evaluate only a capped sample."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

from hashlib import sha256
import tarfile

from ba5_common import atomic, data, digest, encode
from z12_standalone_run import declaration as r3_declaration
from z15_modules import Plan as R3Plan
from z16_plan import ARMS_PER_POINT, CPU_PER_CELL
from z16_run import declaration
from z16_spec import spec
from z16_tree import tree_factory

HERE = Path(__file__).resolve().parent


def key(params):
    return tuple((name, tuple(value) if isinstance(value, list) else value)
                 for name, value in sorted(params.items()))


def check_disjoint(old, new):
    if len(set(new)) != len(new):
        raise ValueError("r4 duplicate coordinates")
    if set(old).intersection(new):
        raise ValueError("r3/r4 coordinate overlap")


class R4Tests(unittest.TestCase):
    def test_frozen_decl_and_budget(self):
        expected = spec()
        self.assertEqual(json.loads((HERE / "z16_spec_r4.json").read_bytes()), expected)
        coin, us = [grid for _, grid in declaration(expected)]
        self.assertEqual(coin.plan.fine_cells, 36400)
        self.assertEqual(us.total, 7000)
        self.assertLessEqual(us.total / (coin.total + us.total), .05)
        cpu = (coin.plan.fine_cells * CPU_PER_CELL["precision"]
               + coin.plan.broad_cells * CPU_PER_CELL["coin"] + us.total * CPU_PER_CELL["us"])
        self.assertTrue(500000 <= cpu <= 518400)

    def test_broad_exclusion_and_mutants(self):
        old = json.loads((HERE / "z15_spec_r3.json").read_bytes())
        for (_, r3), (_, r4) in zip(r3_declaration(old), declaration(spec()), strict=True):
            # Instantiate the unmodified r3 selector with its precision stream
            # removed so its expansion points can be decoded in native order.
            native = R3Plan(r3.market, 0, r3.plan.broad_cells, r3.arms)
            previous = [key(native.cell(i, r3.modules)[0])
                        for i in range(0, native.broad_cells, ARMS_PER_POINT)]
            selector = r4.plan
            indices = [selector.broad_index(i)
                       for i in range(selector.broad_cells // ARMS_PER_POINT)]
            self.assertEqual(indices, sorted(set(indices)))
            self.assertFalse(set(indices).intersection(selector.skipped))
            selected = [key(selector.broad_point(i)) for i in indices]
            check_disjoint(previous, selected)
            with self.assertRaisesRegex(ValueError, "overlap"):
                check_disjoint(previous, [*selected[:-1], previous[-1]])
            with self.assertRaisesRegex(ValueError, "duplicate"):
                check_disjoint(previous, [*selected[:-1], selected[0]])

    def test_precision_exclusion_and_mutant(self):
        r3 = next(r3_declaration(json.loads((HERE / "z15_spec_r3.json").read_bytes())))[1]
        r4 = next(declaration(spec()))[1]
        native = R3Plan("coin", r3.plan.fine_cells, 1, r3.arms)
        previous = [key(native.cell(i, r3.modules)[0])
                    for i in range(1, native.fine_cells + 1, ARMS_PER_POINT)]
        selected = [key(params) for params in r4.plan.fine]
        check_disjoint(previous, selected)
        with self.assertRaisesRegex(ValueError, "overlap"):
            check_disjoint(previous, [*selected[:-1], previous[0]])
        self.assertEqual({cell["threshold"] for cell in r4.plan.fine},
                         {i / 40 for i in range(-39, 60, 2)})

    def test_interleaving_and_tree(self):
        grid = next(declaration(spec()))[1]
        for ordinal in range(140):
            cell = grid.cell(ordinal)
            self.assertEqual("modules" in cell, ordinal % 2 == 0)
            self.assertEqual((cell["sample"], cell["cost"], cell["delay"]),
                             grid.arms[(ordinal // 2) % ARMS_PER_POINT])
        factory = tree_factory("coin")
        cell = grid.cell(0)
        tree = factory(cell)
        self.assertEqual(dict(tree.children)["entry"].params["threshold"], cell["threshold"])
        with self.assertRaises(ValueError):
            factory(dict(cell, threshold=-.0125))
        self.assertIn("modules", grid.cell(2 * grid.plan.fine_cells - 2))
        self.assertIn("combination", grid.cell(2 * grid.plan.fine_cells))

    def test_bad_allocations(self):
        for mutation in (dict(precision_cells=1), dict(expansion_cells=0),
                         dict(expansion_cells=10**9)):
            batch = deepcopy(spec())
            batch["grids"][0]["r4"].update(mutation)
            with self.assertRaises(ValueError):
                list(declaration(batch))


def sample_spec():
    batch = spec()
    coin = batch["grids"][0]
    # 140 new-resolution cells plus seven known-type cells remain below 150.
    coin.update(count=147, r4=dict(precision_cells=140, expansion_cells=7))
    batch.update(grids=[coin], deadline_seconds=900, shards=2)
    atomic(data("cache/z16_20261209/sample.json"), encode(batch))


def verify_bundle():
    root = data("cache/z16_20261209/job_r4")
    previous = data("cache/z15_20261208/job_r3")
    inventory = json.loads((root / "inventory.json").read_bytes())
    assert inventory["run_id"] == "r4"
    assert json.loads((root / "batch.json").read_bytes()) == spec()
    for name, entry in inventory["input"].items():
        blob = (root / name).read_bytes()
        assert (digest(blob), len(blob)) == (entry["sha256"], entry["bytes"])
        assert entry["key"] == f"z12/r4/input/{name}"
        if name.endswith(".parquet"):
            assert blob == (previous / name).read_bytes()
    userdata = (root / "userdata.sh").read_bytes()
    assert sha256(userdata).hexdigest() == inventory["userdata"]["sha256"]
    for marker in (b"shutdown -h +540", b"sleep 600", b"/z12/r4", b"z16_run.py"):
        assert marker in userdata
    assert b"@RUN@" not in userdata and b"@SUMS@" not in userdata
    assert all(value == f"z12/r4/results/{key}" for key, value in inventory["put"].items())
    with tarfile.open(root / "code.tar") as bundle:
        for path in inventory["code_paths"]:
            assert bundle.getmember(path).isfile()
        for name in ("z16_run.py", "z16_plan.py", "z16_tree.py", "z16_worker.py", "z15_checkpoint.py"):
            path = f"scratchpad/strategy_bt/harness/{name}"
            assert bundle.extractfile(path).read() == (HERE / name).read_bytes()
    print(f"verified {len(inventory['input'])} inputs, userdata, {len(inventory['put'])} result keys")


if __name__ == "__main__":
    data(".")
    if sys.argv[1:] == ["sample-spec"]:
        sample_spec()
    elif sys.argv[1:] == ["verify-bundle"]:
        verify_bundle()
    else:
        unittest.main(verbosity=2)
