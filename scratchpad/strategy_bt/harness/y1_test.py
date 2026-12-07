"""Y1 tests: routing, parity, composite registration, transitive hashes, and mutants.

Synthetic data only; nothing is written to the repository. Run from the repository root with
TRADING_DATA_DIR set: `python -B scratchpad/strategy_bt/harness/y1_test.py`.
"""
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

HERE = Path(__file__).resolve().parent
for _path in (HERE, HERE.parent / "aws_sprint"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import y1_route  # noqa: E402
from y1_parity import assert_routed, plugin_parity, synthetic_k1, tree_parity  # noqa: E402
from y1_registry import fresh_registry, register_composite, sample_tree  # noqa: E402
from y1_route import Context, TreeCell, evaluate_cell_v2  # noqa: E402

from ba2_registry import make_cell_spec  # noqa: E402
from k1_kernel import AccountingKernel  # noqa: E402
from k2_compose import ConditionCombiner, build_registry, make_node  # noqa: E402
from k2_extension_example import RangePosition  # noqa: E402
from k3_hash import cell_identity, source_hash  # noqa: E402
from rm0_contract import Scenario, Slot, compute_cell_id  # noqa: E402
from rm3_registry import Component, Versions  # noqa: E402

COPY = ("k2_common.py", "k2_indicators.py", "k2_atoms.py", "k2_compose.py", "k2_executor.py",
        "rm0_contract.py", "rm4_position.py")
DATA = "a" * 64


class NoCost(AccountingKernel):
    """Mutant: a kernel that drops fees. Stands in for bypassing the cost model."""

    def __init__(self, panel, fees, delay, cost):
        super().__init__(panel, (0., 0.), delay, cost)


def versions():
    return Versions(*(Component(n, "1") for n in ("kernel", "benchmark", "cost", "validation")))


def composite_tree(handles):
    mom = make_node(handles["k2_momentum"], {"lookback": 5, "sign": 1})
    fund = make_node(handles["k2_funding_level"], {"sign": -1})
    return make_node(handles["k2_condition_combiner"], {"mode": 0}, (("c0", mom), ("c1", fund)))


class Y1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import k1_parity

        cls.config, cls.ba1, _ = k1_parity.coin_fixture()
        cls.ctx = Context(ba1=cls.ba1)

    def test_plugin_cells_match_legacy_144(self):
        rows = plugin_parity(self.config, self.ba1)
        self.assertEqual(len(rows), 144)
        self.assertLessEqual(max(r["max_nav_error"] for r in rows), y1_route.TOLERANCE)

    def test_tree_cells_match_closed_loop(self):
        rows = tree_parity()
        self.assertTrue(all(r["fills"] > 0 for r in rows))
        self.assertLessEqual(max(r["max_nav_error"] for r in rows), y1_route.TOLERANCE)

    def test_unsupported_features_raise(self):
        spec = make_cell_spec(market="coin", plugin="ba2_coin_funding_carry", universe_mode="survivor_only",
                              params={"lb": 3, "k": 3, "rebal_step": 2, "weighting": "equal"})
        for feature in ("benchmark", "null", "time"):
            with self.assertRaises(NotImplementedError):
                evaluate_cell_v2(spec, self.ctx, features=(feature,))
        kr = make_cell_spec(market="kr", plugin="ba2_coin_funding_carry", universe_mode="survivor_only",
                            params={"lb": 3, "k": 3, "rebal_step": 2, "weighting": "equal"})
        with self.assertRaises(NotImplementedError):
            evaluate_cell_v2(kr, self.ctx)

    def test_ba3_and_unknown_cells_are_not_routed(self):
        with self.assertRaises(NotImplementedError):
            evaluate_cell_v2({"entry": 40}, self.ctx)

    def test_wrong_routing_rejected(self):
        spec = make_cell_spec(market="coin", plugin="ba2_coin_funding_carry", universe_mode="survivor_only",
                              params={"lb": 3, "k": 3, "rebal_step": 2, "weighting": "equal"})
        _, handles = build_registry()
        tree = sample_tree(handles)
        with self.assertRaises(TypeError):
            y1_route._route_plugin(TreeCell(tree), self.ctx)
        with self.assertRaises(TypeError):
            y1_route._route_tree(spec, self.ctx)
        with self.assertRaises(ValueError):
            evaluate_cell_v2(TreeCell(tree), self.ctx)  # no K1 panel: must not fall back to plugins

    def test_mutant_kernel_bypass_detected(self):
        with patch.object(y1_route, "AccountingKernel", NoCost):
            with self.assertRaises(AssertionError):
                plugin_parity(self.config, self.ba1)
            panel = synthetic_k1()
            from k3_exec import Views
            _, handles = build_registry()
            ctx = Context(k1_panel=panel, views=Views(panel), fees=(.001, .001))
            with self.assertRaises(ArithmeticError):
                evaluate_cell_v2(TreeCell(sample_tree(handles)), ctx)

    def test_assert_routed_rejects_gaps_and_drift(self):
        base = np.ones(5)
        self.assertEqual(assert_routed(base, base), 0.)
        with self.assertRaises(AssertionError):
            assert_routed(base * (1 + 1e-9), base)

    def test_new_atomic_and_composite_are_enumerated(self):
        registry, handles = fresh_registry(extra=(RangePosition,))
        before = [n for n in registry.iter_nodes(Slot.INDICATOR) if n.module.name == "k2_range_position"]
        self.assertEqual(len(before), 8)  # window 5..20 step 5 (4) x sign in {-1, 1}
        combo = register_composite(registry, name="y1_momentum_funding", version="1",
                                   base=ConditionCombiner,
                                   children=(("c0", make_node(handles["k2_momentum"],
                                                              {"lookback": 5, "sign": 1})),
                                             ("c1", make_node(handles["k2_funding_level"],
                                                              {"sign": -1}))))
        nodes = [n for n in registry.iter_nodes(Slot.CONDITION) if n.module.name == combo.name]
        self.assertGreater(len(nodes), 0)
        self.assertTrue(all([p for p, _ in n.children] == ["c0", "c1"] for n in nodes))

    def test_port_violation_rejected_at_registration(self):
        registry, handles = fresh_registry()
        with self.assertRaises(ValueError):
            register_composite(registry, name="y1_bad", version="1", base=ConditionCombiner,
                               children=(("signal", make_node(handles["k2_momentum"],
                                                              {"lookback": 5, "sign": 1})),))

    def test_transitive_hash_changes_when_shared_helper_changes(self):
        tmp = Path(tempfile.mkdtemp(dir=HERE))
        try:
            for name in COPY:
                shutil.copy(HERE / name, tmp / name)
            entry = tmp / "k2_compose.py"
            before = source_hash(entry, tmp)
            with open(tmp / "k2_common.py", "a") as handle:
                handle.write("\n# y1 mutation: shared helper edit\n")
            after = source_hash(entry, tmp)
        finally:
            shutil.rmtree(tmp)
        self.assertNotEqual(before, after)
        # The changed digest must reach the cell ID of a composite that depends on k2_common.py.
        _, handles = build_registry()
        tree = composite_tree(handles)
        scenario = Scenario("cost_v1", 1.0, 1)
        real = sys.modules["k2_compose"].__file__
        id_before = cell_identity(tree, HERE.parents[2], DATA, scenario, versions(), {real: before}).v2
        id_after = cell_identity(tree, HERE.parents[2], DATA, scenario, versions(), {real: after}).v2
        self.assertNotEqual(id_before, id_after)

    def test_rm0_hash_covers_only_the_module_file(self):
        # RM0 hashes the class name and its own file. A helper edit leaves that hash unchanged.
        _, handles = build_registry()
        raw = Path(sys.modules["k2_compose"].__file__).read_bytes()
        expected = sha256(b"ConditionCombiner\0" + raw).hexdigest()
        self.assertEqual(handles["k2_condition_combiner"].code_hash, expected)

    def test_mutant_stale_hash_detected(self):
        _, handles = build_registry()
        tree = composite_tree(handles)
        scenario = Scenario("cost_v1", 1.0, 1)
        real = sys.modules["k2_compose"].__file__
        fresh_id = cell_identity(tree, HERE.parents[2], DATA, scenario, versions(),
                                 {real: "1" * 64}).v2
        stale_id = cell_identity(tree, HERE.parents[2], DATA, scenario, versions(),
                                 {real: "0" * 64}).v2
        self.assertNotEqual(fresh_id, stale_id)


if __name__ == "__main__":
    unittest.main()
