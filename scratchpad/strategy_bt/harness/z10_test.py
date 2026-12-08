"""Synthetic Z10 admission, provenance, and replay checks."""
from copy import deepcopy
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import z10_backfill_z4 as z10
from z7_test import fixture


def source(market):
    filename, doc = fixture(market)
    doc["data_hash"] = "synthetic-fingerprint"
    for item in doc["cells"]:
        item["cpu_seconds"] = 1.25
    return filename, doc


class BackfillTests(unittest.TestCase):
    def test_arrow_nulls_normalized(self):
        _, doc = source("coin")
        doc["grid"] = {"axes": doc["axes"], "modules": [()]}
        row = deepcopy(doc["cells"][0])
        row["cell"].update(cost=None, delay=None)
        self.assertEqual(z10.normalize(doc, [row])["cells"][0]["cell"],
                         {"lookback": 20, "threshold": 0, "modules": []})

    def test_corrupt_identity_rejected(self):
        _, doc = source("coin")
        doc["grid"] = {"axes": doc["axes"], "modules": [()]}
        row = deepcopy(doc["cells"][0])
        row["v21"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            z10.normalize(doc, [row])

    def test_training_cutoff_enforced(self):
        _, doc = source("us")
        doc["grid"] = {"axes": doc["axes"], "modules": [()]}
        row = doc["cells"][0]
        row["benchmarks"]["SPY"]["dates"] = ["2018-10-26", "2018-10-29"]
        with self.assertRaisesRegex(ValueError, "TRAIN cutoff"):
            z10.normalize(doc, [row])

    def test_cross_version_overlap_counted_once_with_matching_evidence(self):
        filename, doc = source("coin")
        base = z10.plan_market({}, filename, doc)[0][0]
        prior = {**base, "scope": z10.z7.SCOPE, "source": "z1_coin_20261208.json"}
        y3 = {**base, "scope": "y3:coin"}
        k3 = {**base, "scope": "k3:coin", "source": z10.z7.HISTORICAL["coin"][0]}
        fresh, audit = z10.plan_market({"z1": prior, "y3": y3, "k3": k3}, filename, doc)
        self.assertEqual((len(fresh), audit["skipped"]), (2, {"k3+y3+z1": 1}))
        for change in ({"excess": 0.6}, {"data_hash": "different"}, {"denominator": False},
                       {"benchmarks_json": '{"BTC":{"excess_cagr":0.6}}'}):
            with self.subTest(change=change):
                fresh, audit = z10.plan_market({"z1": {**prior, **change}}, filename, doc)
                self.assertEqual((len(fresh), audit["skipped"]), (3, {}))

    def test_preserve_exact_admission_and_reject_incompatible_match(self):
        filename, doc = source("coin")
        row = z10.plan_market({}, filename, doc)[0][0]
        key = row["key"]
        fresh, audit = z10.plan_market({key: row}, filename, doc)
        self.assertEqual((len(fresh), audit["skipped"]), (2, {"v21:z10": 1}))
        with self.assertRaisesRegex(ValueError, "incompatible admission"):
            z10.plan_market({key: {**row, "denominator": False}}, filename, doc)

    def test_diagnostics_and_partial_regime_evidence(self):
        filename, doc = source("coin")
        item = doc["cells"][0]
        row = z10.plan_market({}, filename, doc)[0][0]
        self.assertEqual(row["validation_status"], "FAILED")
        metrics = json.loads(row["metrics_json"])
        self.assertEqual(metrics["z4_state"], "SCREENED")
        self.assertIn("DELAY_2021_CONCENTRATION", metrics["failure_reasons"])
        self.assertEqual(z10.zb._row_cpu_seconds(row), 1.25)
        regimes = json.loads(row["regime_json"])["regimes"]
        self.assertEqual(len(regimes), 3)
        self.assertTrue(all(r["status"] == "NOT_EVALUATED" and r["log_excess"] is None
                            for r in regimes.values()))
        item["regime_metrics"] = {"BTC": {"bear": {"days": 5, "log_excess": 0.2}}}
        row = z10.plan_market({}, filename, doc)[0][0]
        self.assertEqual(json.loads(row["regime_json"])["regimes"]["bear"]["days"], 5)

    def test_batch_replay_and_snapshot_recovery(self):
        with TemporaryDirectory(prefix="z10_test_", dir=z10.zb.trading_dir()) as root:
            with patch.object(z10, "load_input", side_effect=lambda td, market: source(market)):
                with patch.object(z10.zb, "write_trial_ledger_snapshot", side_effect=OSError):
                    with self.assertRaises(OSError):
                        z10.backfill(root)
                recovered = z10.backfill(root)
                repeated = z10.backfill(root)
        self.assertEqual(recovered["written"], 0)
        self.assertEqual(recovered["before"], repeated["after"])
        self.assertEqual(recovered["snapshot"], repeated["snapshot"])
        ledger = repeated["after"]["trial_ledger"]
        self.assertEqual(ledger["cells_counted_in_denominator"], 6)
        self.assertEqual(ledger["cpu_seconds"], 7.5)
        self.assertEqual(ledger["cost_micros"], 0)


def run_mutants():
    mutants = (
        ("unchecked_id", "test_corrupt_identity_rejected",
         patch.object(z10.z7, "Identity", side_effect=lambda *_: type("ID", (), {"v21": "f" * 64})())),
        ("overlap_without_evidence", "test_cross_version_overlap_counted_once_with_matching_evidence",
         patch.object(z10.z7, "equivalent", return_value=True)),
        ("lost_cpu", "test_diagnostics_and_partial_regime_evidence",
         patch.object(z10.zb, "_row_cpu_seconds", return_value=0.0)),
        ("lost_stress_diagnostic", "test_diagnostics_and_partial_regime_evidence",
         patch.object(z10.z7, "dropped_year", return_value={})),
    )
    for name, test, mutation in mutants:
        with mutation:
            result = unittest.TestResult()
            BackfillTests(test).run(result)
        if not result.failures or result.errors:
            raise AssertionError(f"mutant escaped assertion: {name}")
        print(f"detected {name}")
    print(f"{len(mutants)}/{len(mutants)} mutants detected")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(BackfillTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    run_mutants()
