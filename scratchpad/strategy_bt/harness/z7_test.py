"""Local synthetic tests for Z7 registration, deduplication and ledger recovery."""
from copy import deepcopy
import hashlib
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from rm0_contract import TrialState
import z7_backfill_z1 as z7


def fixture(market):
    version = {"name": "synthetic", "version": "1"}
    doc = {
        "market": market, "provenance": {"train_cutoff": z7.INPUTS[market][0]},
        "versions": dict.fromkeys(("kernel", "benchmark", "cost", "validation"), version),
        "axes": {"lookback": [], "threshold": [], "funding": []},
        "excluded_year": z7.EXCLUDED_YEAR[market], "cells": [],
    }
    for scenario, (cost, delay) in z7.SCENARIOS.items():
        v2 = hashlib.sha256(f"{market}:{scenario}".encode()).hexdigest()
        key = z7.Identity(v2, z7.versions_of(doc["versions"])).v21
        primary = z7.ze.PRIMARY_BENCH[market]
        doc["cells"].append({
            "v21": key, "v2": v2, "state": "SCREENED", "failure_codes": [],
            "scenario": scenario, "cell": {"lookback": 20, "threshold": 0, "modules": [],
                                          "cost": cost, "delay": delay},
            "error": None, "excess_vs_benchmark": 0.5,
            "benchmarks": {primary: {"excess_cagr": 0.5}},
            "benchmarks_excluding_year": {
                primary: {"excess_cagr": -0.1 if scenario == "delay_1bar" else 0.3}},
        })
    return f"synthetic_{market}", doc


class BackfillTests(unittest.TestCase):
    def test_corrupt_or_duplicate_id_is_rejected(self):
        _, doc = fixture("coin")
        doc["cells"].append(deepcopy(doc["cells"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            z7.index_source(doc)
        doc["cells"].pop()
        doc["cells"][0]["v21"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            z7.index_source(doc)

    def test_collision_never_replaces_existing_v21(self):
        filename, doc = fixture("coin")
        rows, _ = z7.plan_market({}, filename, doc)
        existing = {rows[0]["key"]: rows[0]}
        fresh, counts = z7.plan_market(existing, filename, doc)
        self.assertEqual(counts, {"existing_v21": 1})
        self.assertEqual(len(fresh), 2)

    def test_coordinate_dedup_needs_matching_evidence(self):
        filename, doc = fixture("coin")
        rows, _ = z7.plan_market({}, filename, doc)
        old = {**rows[0], "key": "old", "scope": "y3:coin"}
        self.assertEqual(z7.plan_market({"old": old}, filename, doc)[1], {"y3": 1})
        for change in ({"data_hash": "wrong"}, {"excess": None},
                       {"benchmarks_json": '{"BTC":{"excess_cagr":0.4}}'}):
            with self.subTest(change=change):
                fresh, counts = z7.plan_market({"old": {**old, **change}}, filename, doc)
                self.assertEqual((len(fresh), counts), (3, {}))

    def test_delayed_concentration_and_missing_regime(self):
        filename, doc = fixture("coin")
        base = z7.plan_market({}, filename, doc)[0][0]
        self.assertEqual(base["validation_status"], TrialState.FAILED.value)
        self.assertIn("DELAY_2021_CONCENTRATION", json.loads(base["metrics_json"])["failure_reasons"])
        metrics = json.loads(base["regime_json"])["regimes"]
        self.assertEqual(set(metrics), {"bull", "bear", "sideways"})
        self.assertTrue(all(r["status"] == "NOT_EVALUATED" and r["log_excess"] is None
                            for r in metrics.values()))

    def test_supplied_regime_is_normalized(self):
        filename, doc = fixture("coin")
        doc["cells"][0]["regime_metrics"] = {"BTC": {"bear": {"days": 5, "log_excess": 0.2}}}
        row = z7.plan_market({}, filename, doc)[0][0]
        self.assertEqual(json.loads(row["regime_json"])["regimes"]["bear"]["days"], 5)

    def test_registration_retry_recovers_snapshot(self):
        root = z7.zb.trading_dir() / "ky_store" / "_z7_tests" / uuid4().hex
        with patch.object(z7, "load_input", side_effect=lambda td, market: fixture(market)):
            with patch.object(z7.zb, "write_trial_ledger_snapshot", side_effect=OSError("interrupted")):
                with self.assertRaises(OSError):
                    z7.backfill(root)
            self.assertEqual(z7.report_counts(root)["denominator_cells"], 6)
            recovered = z7.backfill(root)
            repeated = z7.backfill(root)
        self.assertEqual(recovered["written"], 0)
        self.assertEqual(repeated["before"], repeated["after"])
        self.assertEqual(recovered["snapshot"], repeated["snapshot"])
        self.assertEqual(repeated["after"]["trial_ledger"]["cells_counted_in_denominator"], 6)
        cells = z7.KnowledgeStore(root).latest("cells")
        row = next(iter(cells.values()))
        payload = {k: v for k, v in row.items() if k not in {"seq", "digest"}}
        self.assertEqual(z7.InsertOnlyStore(root).append(
            "cells", [{**payload, "source": "racing-writer replacement"}]), 0)


def run_mutants():
    mutants = (
        ("score_guard_removed", "test_coordinate_dedup_needs_matching_evidence",
         patch.object(z7, "matching_score", return_value=True)),
        ("cutover_overwrites_key", "test_registration_retry_recovers_snapshot",
         patch.object(z7.InsertOnlyStore, "is_duplicate", z7.KnowledgeStore.is_duplicate)),
        ("missing_year_diagnostic", "test_delayed_concentration_and_missing_regime",
         patch.object(z7, "dropped_year", return_value={})),
    )
    for name, test, mutation in mutants:
        with mutation:
            result = unittest.TestResult()
            BackfillTests(test).run(result)
        if not result.failures or result.errors:
            raise AssertionError(f"mutant not detected by assertion: {name}")
        print(f"detected {name}")
    print(f"{len(mutants)}/{len(mutants)} mutants detected")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(BackfillTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    run_mutants()
