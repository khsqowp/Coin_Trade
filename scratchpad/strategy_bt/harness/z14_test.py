"""Synthetic regression and mutation tests for the Z14 screening contract."""
from copy import deepcopy
import inspect
import json
import unittest

from z14_run import deduplicate, overlap, reason, relative, retained


OFFSETS = [(dx, dy) for dx in (-5, 0, 5) for dy in (-.5, 0, .5) if (dx, dy) != (0, 0)]
CODES = ("NO_EDGE", "COST_FRAGILE", "DELAY_FRAGILE", "YEAR_DEPENDENT", "SPLIT_FAIL")


def gate_contract(gate):
    for index, code in enumerate(CODES):
        margins = [1] * index + [0] * (5 - index)
        assert gate(margins, 0) == "PRUNED_" + code
    assert gate([1] * 5, 5) == "PRUNED_ISOLATED"
    assert gate([1] * 5, 6) == "KEEP"


def row():
    refs = ("ALT_EW", "BTC", "BTC_CASH_50_50")
    cell = dict(lookback=10, threshold=0, top_k=2, modules=[])
    evidence = dict(benchmarks={ref: {"excess_cagr": 0.2} for ref in refs},
                    year_metrics={ref: {"excess_by_year": {"2021": 0.3}} for ref in refs},
                    excess_vs_benchmark=0.2)
    return dict(cell=json.dumps(cell), cell_id="base", v2="v2", data_hash="input",
                versions="versions", evidence=json.dumps(evidence))


class Z14Test(unittest.TestCase):
    def test_priority_including_zero(self):
        gate_contract(reason)

    def test_gate_mutants(self):
        source = inspect.getsource(reason)
        for original, changed in (("margin <= 0", "margin < 0"),
                                  ("neighbors >= 6", "neighbors >= 5"),
                                  ("neighbors >= 6", "neighbors >= 7"),
                                  ("zip(codes, margins, strict=True)",
                                   "reversed(list(zip(codes, margins, strict=True)))")):
            with self.subTest(mutation=changed):
                namespace = {}
                exec(source.replace(original, changed), namespace)
                with self.assertRaises(AssertionError):
                    gate_contract(namespace["reason"])

    def test_neighbors_include_exact_half_and_exclude_other_top_k(self):
        key = (10, 0, 2, ())
        effects = {key: 2, (5, 0, 3, ()): 100}
        self.assertEqual(retained(key, effects, OFFSETS), 0)
        effects[(5, 0, 2, ())] = 1
        effects[(15, 0, 2, ())] = 0.999
        self.assertEqual(retained(key, effects, OFFSETS), 1)

    def test_duplicate_scope(self):
        keys = [(10, t, k, ()) for t, k in ((.5, 2), (-.5, 2), (.5, 3), (1, 2), (0, 2))]
        records = {key: dict(status="KEEP", base_id=str(i)) for i, key in enumerate(keys)}
        records[keys[4]]["status"] = "PRUNED_COST_FRAGILE"
        signatures = dict.fromkeys(keys, b"same")
        signatures[keys[3]] = b"different"
        deduplicate(records, signatures)
        self.assertEqual(records[keys[0]], dict(status="PRUNED_DUPLICATE", base_id="0", representative="1"))
        self.assertEqual([record["status"] for record in records.values()],
                         ["PRUNED_DUPLICATE", "KEEP", "KEEP", "KEEP", "PRUNED_COST_FRAGILE"])

    def test_overlap_mutants(self):
        old = row()
        _, summary = overlap([old], [deepcopy(old)], "coin")
        self.assertEqual(summary, dict(skipped=1, max_cagr=0, max_year_log=0))
        for field in ("cell_id", "v2", "data_hash", "versions"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                overlap([old], [{**old, field: "mismatch"}], "coin")
        for field in ("benchmarks", "year_metrics"):
            new = json.loads(old["evidence"])
            new[field]["ALT_EW"] = ({"excess_cagr": 0.9} if field == "benchmarks"
                                    else {"excess_by_year": {"2021": 0.4}})
            with self.subTest(field=field), self.assertRaises(ValueError):
                overlap([old], [{**old, "evidence": json.dumps(new)}], "coin")
        with self.assertRaises(ValueError):
            overlap([old], [], "coin")

    def test_relative_rejects_invalid_score(self):
        evidence = json.loads(row()["evidence"])
        for value in (float("nan"), float("inf"), -0.3):
            with self.subTest(value=value), self.assertRaises(ValueError):
                evidence["benchmarks"]["BTC"]["excess_cagr"] = value
                relative(evidence, "coin")


if __name__ == "__main__":
    unittest.main()
