"""Offline tests and seeded fault injections for RM3."""
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from rm0_contract import ModuleRegistry, ParamAxis, Scenario, Slot, compute_cell_id
from rm3_budget import Addition, Budget, ModuleStatus, proposals
from rm3_registry import (Component, Identity, Registry, Result, Space, State,
                          Versions, identify, require_trading_data_dir)

A = Component("feature", "1")
B = Component("other", "1")
C = Component("cash", "1")
VERSIONS = Versions(Component("kernel", "1"), B, C, Component("gates", "1"))
AXES = {
    "lookback": ParamAxis(1, 6, 1, int, (2,)),
    "flag": ParamAxis(False, True, 1, bool, active_if=(("lookback", 3),)),
    "depth": ParamAxis(0.0, 0.2, 0.1, float, active_if=(("flag", True),)),
}


class Indicator:
    name = "rm3_indicator"
    version = "1"
    slot = Slot.INDICATOR
    param_axes = AXES
    requires_fields = ("close",)
    warmup = 1

    def evaluate(self, view, params, inputs):
        return view.history("close", params["lookback"])


def identity(index=0, versions=VERSIONS):
    return Identity(sha256(str(index).encode()).hexdigest(), versions)


def catalog():
    registry = Registry()
    registry.declare("demo", Space({"n": ParamAxis(0, 7, 1, int)}))
    for index, state in enumerate((State.COMPLETED, State.FAILED,
                                   State.VALID_CANDIDATE, State.EXCLUDED,
                                   State.DATA_INSUFFICIENT)):
        registry.record("demo", index, Result(identity(index), state))
    return registry


def verify_count():
    modules = ModuleRegistry()
    modules.register(Indicator())
    expected = {node.canonical_json() for node in modules.iter_nodes(Slot.INDICATOR)}
    space = Space(AXES)
    from rm0_contract import ModuleNode

    module = modules.register(type("Other", (Indicator,), {"name": "other"})())
    observed = [space.params_at(i) for i in range(space.total)]
    expected_params = {tuple(sorted(node.params.items()))
                       for node in modules.iter_nodes(Slot.INDICATOR)}
    decoded = {tuple(sorted(ModuleNode(module, params).params.items()))
               for params in observed}
    assert space.total == len(expected) == len(decoded) == 8
    assert decoded == expected_params


def verify_budget():
    new = Addition("data", Component("dataset", "2"))
    indicator = Addition("indicator", Component("new_feature", "1"))
    modules = [ModuleStatus(A, State.FAILED), ModuleStatus(B, State.COMPLETED),
               ModuleStatus(C, State.FAILED)]
    budget = Budget(10)
    assert (budget.failed_slots, budget.regular_slots) == (2, 8)
    result = list(proposals(modules, budget, lambda *_: True, additions=(indicator, new)))
    assert len(result) == 2 and result[0].addition == new and A in result[0].pair
    assert any(item.pair == (C, A) for item in result)
    replay = list(proposals(modules, budget, lambda *_: True,
                            additions=(indicator, new), seen=result))
    assert len(replay) == 2 and not set(replay).intersection(result)
    only_indicator = list(proposals(modules, budget,
                         lambda pair, addition: addition == indicator,
                         additions=(new, indicator)))
    assert len(only_indicator) == 2 and all(item.addition == indicator for item in only_indicator)


def verify_scope():
    registry = catalog()
    registry.record("demo", 7, Result(identity(8, replace(
        VERSIONS, benchmark=Component("unaffected", "1"))), State.COMPLETED))
    registry.record("demo", 6, Result(identity(9, replace(
        VERSIONS, benchmark=Component(B.name, "2"))), State.COMPLETED))
    assert registry.mark_stale("benchmark", Component(B.name, "2")) == 4
    assert registry.mark_stale("benchmark", Component(B.name, "2")) == 0
    assert registry.results["demo"][7].state is State.COMPLETED
    assert registry.results["demo"][6].state is State.COMPLETED
    assert registry.results["demo"][3].state is State.EXCLUDED
    assert registry.results["demo"][0].identity == identity()


def verify_versions():
    modules = ModuleRegistry()
    modules.register(Indicator())
    tree = next(modules.iter_nodes(Slot.INDICATOR))
    scenario = Scenario("fees/1", 1, 1)
    cell = identify(tree, "a" * 64, scenario, VERSIONS)
    assert cell.v2 == compute_cell_id(tree, "a" * 64, scenario)
    assert cell == identify(tree, "a" * 64, scenario, VERSIONS)
    versions = [replace(VERSIONS, **{role: replace(component, version="2")})
                for role, component in vars(VERSIONS).items()]
    assert len({cell.v21, *(Identity(cell.v2, version).v21 for version in versions)}) == 5
    assert identify(tree, "b" * 64, scenario, VERSIONS).v21 != cell.v21
    assert identify(tree, "a" * 64, Scenario("fees/1", 1, 2), VERSIONS).v21 != cell.v21


def verify_claims():
    registry = catalog()
    assert registry.next_range("demo", 1) == (5, 6)
    assert registry.next_range("demo", 10) == (6, 8)
    assert registry.next_range("demo", 1) is None
    registry.bind_claim("demo", 5, identity(5))
    try:
        registry.bind_claim("demo", 6, identity(5))
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate claim accepted")
    registry.record("demo", 5, Result(identity(5), State.FAILED))
    registry.release("demo", 6)
    assert registry.next_range("demo", 1) == (6, 7)
    assert registry.summary("demo")["counts"]["UNEXPLORED"] == 2


class Tests(unittest.TestCase):
    def test_conditional_count(self):
        verify_count()

    def test_huge_grid_no_materialization(self):
        with patch.object(ParamAxis, "values", side_effect=AssertionError("enumerated")):
            space = Space({"a": ParamAxis(0, 10**12, 1, int),
                           "b": ParamAxis(0, 10**12, 1, int, (99,))})
            self.assertEqual(space.total, 10**12 * (10**12 + 1))
            self.assertEqual(space.params_at(space.total - 1), {"a": 10**12, "b": 10**12})
        self.assertEqual(Space({}).total, 1)
        self.assertEqual(Space({"a": ParamAxis(0, 0, 1, int, (0,))}).total, 0)

    def test_state_progress(self):
        summary = catalog().summary("demo")
        self.assertEqual(sum(summary["counts"].values()), summary["total"])
        self.assertEqual(summary["progress"], 3 / 8)
        self.assertEqual(summary["counts"]["UNEXPLORED"], 3)

    def test_claims(self):
        verify_claims()

    def test_budget(self):
        verify_budget()

    def test_identity(self):
        verify_versions()

    def test_selective_stale(self):
        verify_scope()

    def test_causality(self):
        modules = ModuleRegistry()
        modules.register(Indicator())
        node = next(modules.iter_nodes(Slot.INDICATOR))

        class View:
            def __init__(self, tape):
                self.tape = tape

            def history(self, field, bars):
                assert field == "close"
                return tuple(self.tape[:2][-bars:])

        self.assertEqual(node.evaluate(View([1, 2, 3])), node.evaluate(View([1, 2, -100])))

    def test_output_path(self):
        from rm3_registry import data_path

        with self.assertRaises(RuntimeError):
            data_path(Path("cache/../rm3_escape.parquet"), ".parquet")
        with patch.dict(os.environ, {"TRADING_DATA_DIR": ""}):
            with self.assertRaises(RuntimeError):
                data_path(Path("cache/rm3_guard.parquet"), ".parquet")


def mutations():
    """Run each same production check with one behavior deliberately broken."""
    from rm3_budget import Budget

    def broken_bind(self, name, ordinal, value):
        self.claims[name][ordinal] = value

    cases = [
        ("cartesian_count", Space, "total", property(lambda self: 7), verify_count),
        ("duplicate_claim", Registry, "bind_claim", broken_bind, verify_claims),
        ("no_failed_budget", Budget, "failed_slots", property(lambda self: 0), verify_budget),
        ("omit_version", Identity, "v21", property(lambda self: self.v2), verify_versions),
        ("global_stale", Registry, "mark_stale", lambda *args: 7, verify_scope),
    ]
    detected = {}
    for name, owner, attribute, mutant, verify in cases:
        verify()
        with patch.object(owner, attribute, mutant):
            try:
                verify()
            except (AssertionError, IndexError):
                detected[name] = True
            else:
                detected[name] = False
    return detected


if __name__ == "__main__":
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    unittest.main()
