"""Local synthetic contract and in-memory mutation checks."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from time import process_time
from types import ModuleType
import unittest
from unittest.mock import patch

import rm0_contract as contract

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))
from research_paths import create_exclusive_data_file, require_trading_data_dir

DATA_HASH = "a" * 64


class Average:
    name = "average"
    version = "1"
    slot = "Indicator"
    requires_fields = ("close",)
    warmup = 3

    def __init__(self):
        self.param_axes = {"period": contract.ParamAxis(2, 3, 1, int)}

    def evaluate(self, view, params, inputs):
        history = view.history("close", params["period"])
        return sum(history) / len(history)


class Composite:
    name = "condition"
    version = "1"
    slot = "Condition"
    requires_fields = ()
    warmup = 0

    def __init__(self):
        self.param_axes = {
            "weighted": contract.ParamAxis(False, True, 1, bool),
            "weight": contract.ParamAxis(.1, .3, .1, float, (.2,), (("weighted", True),)),
        }

    def evaluate(self, view, params, inputs):
        return inputs["mean"] * params.get("weight", 1)


class SyntheticView:
    def __init__(self, closes, cursor):
        self.closes = closes
        self.cursor = cursor

    def history(self, field, bars):
        if field != "close" or bars > self.cursor + 1:
            raise ValueError("field unavailable")
        return self.closes[self.cursor + 1 - bars:self.cursor + 1]


def trees():
    registry = contract.ModuleRegistry()
    registry.register(Average())
    leaves = tuple(registry.iter_nodes(contract.Slot.INDICATOR))
    registry.register(Composite(), children=(("mean", leaves[0]),))
    return leaves, tuple(registry.iter_nodes(contract.Slot.CONDITION))


def existing_harness_diff():
    return subprocess.check_output(
        ["git", "--no-pager", "diff", "--no-ext-diff", "--no-textconv", "HEAD", "--", "."],
        cwd=HERE, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    )


class ContractTests(unittest.TestCase):
    def test_registry_and_no_existing_diff(self):
        before = existing_harness_diff()
        leaves, nodes = trees()
        self.assertEqual([dict(n.params) for n in leaves], [{"period": 2}, {"period": 3}])
        self.assertEqual([dict(n.params) for n in nodes], [
            {"weighted": False}, {"weighted": True, "weight": .1},
            {"weighted": True, "weight": .3},
        ])
        registry = contract.ModuleRegistry()
        registry.register(Average())
        with self.assertRaises(ValueError):
            registry.register(Average())
        self.assertEqual(before, existing_harness_diff())

    def test_axes_fail_closed(self):
        _, nodes = trees()
        module = nodes[0].module
        for params in ({"weighted": True}, {"weighted": False, "weight": .1},
                       {"weighted": True, "weight": .2}, {"weighted": 1}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                contract.ModuleNode(module, params)
        average = Average()
        average.param_axes = {"p": contract.ParamAxis(1, 2, 1, int,
                                                     active_if=(("p", 1),))}
        with self.assertRaises(ValueError):
            contract.ModuleRegistry().register(average)

    def test_ordered_ports(self):
        leaves, nodes = trees()
        module = nodes[0].module
        edges = (("mean", leaves[0]), ("other", leaves[1]))
        left = contract.ModuleNode(module, nodes[0].params, edges)
        right = contract.ModuleNode(module, nodes[0].params, edges[::-1])
        self.assertNotEqual(left.canonical_json(), right.canonical_json())
        with self.assertRaises(ValueError):
            contract.ModuleRegistry().register(Composite(), children=(edges[0], edges[0]))

    def test_canonical_params(self):
        _, nodes = trees()
        node = nodes[1]
        reordered = contract.ModuleNode(node.module, dict(reversed(tuple(node.params.items()))),
                                        node.children)
        self.assertEqual(node.canonical_json(), reordered.canonical_json())
        self.assertEqual(json.loads(node.canonical_json())["params"], dict(node.params))
        with self.assertRaises(TypeError):
            node.params["weight"] = .3

    def test_causal_composite(self):
        _, nodes = trees()
        view = SyntheticView((2, 4, 6, 10, 20), 2)
        later_changed = SyntheticView((2, 4, 6, -1, -2), 2)
        self.assertEqual(nodes[0].evaluate(view), 5)
        self.assertEqual(nodes[1].evaluate(view), .5)
        self.assertEqual(nodes[1].evaluate(view), nodes[1].evaluate(later_changed))
        with self.assertRaisesRegex(ValueError, "undeclared field"):
            contract._ModuleView(view, ()).history("close", 1)

    def test_source_hash_changes(self):
        original = contract.ModuleRegistry().register(Average()).code_hash
        source = HERE.joinpath("rm0_test.py").read_bytes()
        self.assertEqual(original, sha256(b"Average\0" + source).hexdigest())
        with patch.object(Path, "read_bytes", return_value=source + b"\n# change"):
            changed = contract.ModuleRegistry().register(Average()).code_hash
        self.assertNotEqual(original, changed)

    def test_cell_identity_dimensions(self):
        leaves, nodes = trees()
        node = nodes[0]
        base = contract.Scenario("synthetic/v1", 1, 1)
        key = contract.compute_cell_id(node, DATA_HASH, base)
        self.assertEqual(len(key), 64)
        self.assertEqual(key, contract.compute_cell_id(node, DATA_HASH, replace(base, cost_multiplier=1.0)))
        variants = [
            (nodes[1], DATA_HASH, base, contract.INTERFACE_VERSION),
            (node, "b" * 64, base, contract.INTERFACE_VERSION),
            (node, DATA_HASH, replace(base, cost_multiplier=2), contract.INTERFACE_VERSION),
            (node, DATA_HASH, replace(base, delay_bars=2), contract.INTERFACE_VERSION),
            (node, DATA_HASH, replace(base, cost_model="synthetic/v2"), contract.INTERFACE_VERSION),
            (node, DATA_HASH, base, "rmsre/test"),
            (replace(node, children=(("mean", leaves[1]),)), DATA_HASH, base, contract.INTERFACE_VERSION),
        ]
        for field, value in (("name", "other"), ("version", "2"), ("code_hash", "c" * 64)):
            variants.append((replace(node, module=replace(node.module, **{field: value})),
                             DATA_HASH, base, contract.INTERFACE_VERSION))
        self.assertEqual(len({key, *(contract.compute_cell_id(*args) for args in variants)}),
                         1 + len(variants))
        with self.assertRaises(ValueError):
            contract.Scenario("synthetic/v1", 1, 0)
        with self.assertRaises(ValueError):
            contract.compute_cell_id(node, "a", base)

    def test_legacy_id(self):
        from ba2_registry import make_cell_spec

        spec = make_cell_spec(market="coin", plugin="fixture", universe_mode="with_delisted",
                              params={"x": 2})
        payload = spec.to_dict()
        del payload["cell_id"], payload["pair_key"]
        result = contract.map_legacy_id(DATA_HASH, payload, expected_v1_id=spec.cell_id)
        self.assertEqual(result, {"cell_id": DATA_HASH, "legacy_id": spec.cell_id})
        with self.assertRaises(ValueError):
            contract.map_legacy_id(DATA_HASH, payload, expected_v1_id=spec.pair_key)

    def test_ledger_all_states_count(self):
        ledger = contract.TrialLedger()
        ids = [format(i, "064x") for i in range(5)]
        rows = [ledger.admit(key) for key in ids]
        state, code = contract.TrialState, contract.FailureCode
        ledger.update(replace(rows[1], state=state.SCREENED, cpu_seconds=.25))
        for index in (2, 3):
            ledger.update(replace(rows[index], state=state.SCREENED))
        ledger.update(replace(rows[2], state=state.CONFIRMED, cpu_seconds=.75, cost_micros=2))
        ledger.update(replace(rows[3], state=state.FAILED, failure_codes=(code.BENCHMARK,)))
        final = replace(rows[4], state=state.DATA_INSUFFICIENT, failure_codes=(code.DATA_SAMPLE,))
        ledger.update(final)
        self.assertEqual(ledger.admit(ids[4]), final)
        ledger.update(final)
        self.assertEqual(ledger.summary(), {"cells_counted_in_denominator": 5,
                                            "cpu_seconds": 1., "cost_micros": 2})

    def test_ledger_rejects_skips_and_invalid_records(self):
        ledger = contract.TrialLedger()
        row = ledger.admit(DATA_HASH)
        state, code = contract.TrialState, contract.FailureCode
        for change in ({"state": state.CONFIRMED}, {"state": "UNTESTED"}, {"cost_micros": False},
                       {"cpu_seconds": float("nan")}, {"state": state.FAILED},
                       {"state": state.DATA_INSUFFICIENT, "failure_codes": (code.BENCHMARK,)}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ledger.update(replace(row, **change))
        failed = replace(row, state=state.FAILED, failure_codes=(code.EXECUTION,))
        ledger.update(failed)
        with self.assertRaises(ValueError):
            ledger.update(row)


MUTATIONS = (
    ("ignore_activation", "if not axis.active(selected):", "if False:",
     "test_registry_and_no_existing_diff"),
    ("ignore_port_order", "for port, child in self.children],",
     "for port, child in sorted(self.children)],", "test_ordered_ports"),
    ("ignore_field_scope", "if field not in self._fields:", "if False:",
     "test_causal_composite"),
    ("ignore_source_bytes", '+ path.read_bytes()', '+ b""', "test_source_hash_changes"),
    ("ignore_data_hash", '"data_hash": data_hash', '"data_hash": "constant"',
     "test_cell_identity_dimensions"),
    ("ignore_delay", '"delay_bars": self.delay_bars', '"delay_bars": 1',
     "test_cell_identity_dimensions"),
    ("ignore_legacy_mismatch", "if expected_v1_id is not None and legacy_id != expected_v1_id:",
     "if False:", "test_legacy_id"),
    ("drop_unscored_from_denominator", "len(self._records)",
     "sum(row.state == TrialState.CONFIRMED for row in self._records.values())",
     "test_ledger_all_states_count"),
    ("allow_confirmation_skip", "TrialState.UNTESTED, TrialState.SCREENED, *terminal_failure",
     "TrialState.UNTESTED, TrialState.SCREENED, TrialState.CONFIRMED, *terminal_failure",
     "test_ledger_rejects_skips_and_invalid_records"),
)


def run_mutations():
    path = HERE / "rm0_contract.py"
    source = path.read_text()
    detected = {}
    for name, old, new, test in MUTATIONS:
        if source.count(old) != 1:
            raise RuntimeError(f"mutation site must be unique: {name}")
        mutant = ModuleType("rm0_mutant")
        mutant.__file__ = str(path)
        with patch.dict(sys.modules, {mutant.__name__: mutant}):
            exec(compile(source.replace(old, new), str(path), "exec"), vars(mutant))
            with patch.dict(globals(), {"contract": mutant}):
                check = unittest.TestResult()
                ContractTests(test).run(check)
            detected[name] = bool(check.failures or (
                name == "ignore_activation" and check.errors
                and "ValueError: unknown or inactive parameter" in check.errors[0][1]
            ))
    return detected


def main():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    output = root / "cache/rm0_smoke_20261207.json"
    start = process_time()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ContractTests)
    results = unittest.TextTestRunner(stream=sys.stderr, verbosity=2).run(suite)
    if not results.wasSuccessful():
        return 1
    mutations = run_mutations()
    if not all(mutations.values()):
        print(mutations, file=sys.stderr)
        return 1
    evidence = {
        "scope": "SYNTHETIC_CONTRACT_ONLY",
        "cells_counted_in_denominator": 0,
        "synthetic_ledger_cells": 5,
        "contract_tests_passed": results.testsRun,
        "mutations_detected": mutations,
        "process_cpu_seconds": process_time() - start,
        "research_cost_micros": 0,
        "market_data_bytes_read": 0,
    }
    with os.fdopen(create_exclusive_data_file(output), "w") as stream:
        json.dump(evidence, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
