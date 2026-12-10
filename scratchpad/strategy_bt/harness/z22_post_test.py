"""Exercise the merge replay rules and analysis ordering without market execution."""
import json
import sqlite3
import unittest
from unittest.mock import patch

from ba5_common import SCOPE, encode
from z22_analysis import comparisons, paired_stats
from z22_design import state
from z22_id_audit import check_ids
from z22_merge import SCHEMA, summary, upsert, verified_rows


def fake(status, cid="a" * 64, excess=1):
    evidence = {"excess_vs_benchmark": excess} if status == "ok" else None
    return dict(ordinal=0, cell_id=cid, v2="v2", data_hash="data", versions="{}",
                cell=encode(dict(sample="full", cost=1, delay=1)).decode(),
                status=status, scope=SCOPE, market="coin",
                evidence=encode(evidence).decode() if evidence else None,
                error="ValueError" if status == "failed" else None)


class PostTest(unittest.TestCase):
    def test_reconcile_interruption_then_completion(self):
        with sqlite3.connect(":memory:") as db:
            db.executescript(SCHEMA)
            def put(row, checksum=None):
                return upsert(db, "r8", row, checksum, "batch", "part", 0.)
            self.assertEqual(put(fake("missing")), "inserted")
            self.assertEqual(put(fake("ok"), "sha"), "upgraded")
            self.assertEqual(put(fake("missing")), "replayed")
            self.assertEqual(put(fake("ok"), "sha"), "replayed")
            self.assertEqual(summary(db)["cells_counted_in_denominator"], 1)
            with self.assertRaisesRegex(ValueError, "conflicting outcome"):
                put(fake("ok", excess=2), "sha2")
            with self.assertRaisesRegex(ValueError, "changed cell identity"):
                put(fake("ok", cid="b" * 64), "sha")

    def test_receipt_mutants_rejected(self):
        with patch("z22_merge.receipt", return_value={"sha256": "actual"}):
            with self.assertRaisesRegex(ValueError, "part mismatch"):
                verified_rows(None, 0, b"changed", dict(cpu_seconds=1, wall_seconds=1, sha256="fake"))
            with self.assertRaisesRegex(ValueError, "invalid receipt timing"):
                verified_rows(None, 0, b"changed", dict(cpu_seconds=float("nan"), wall_seconds=1))

    def test_historical_identity_collision_fails_closed(self):
        self.assertEqual(check_ids({"r8"}, iter(("r5", "r7")), "prior"), 2)
        with self.assertRaisesRegex(ValueError, "cell ID overlap"):
            check_ids({"r8"}, iter(("r5", "r8")), "prior")

    def test_fixed_failure_order(self):
        good = dict(excess_vs_benchmark=.1,
                    year_metrics={"BTC": dict(excess_by_year={"2022": .1}, without_largest_year=.1)})
        bad = {**good, "excess_vs_benchmark": -1}
        self.assertEqual(state([good] * 7), "KEEP")
        self.assertEqual(state([None] * 7, duplicate=True), "PRUNED_DUPLICATE")
        self.assertEqual(state([good, bad, bad, *([good] * 4)]), "PRUNED_COST_FRAGILE")
        self.assertEqual(state([bad, None, *([good] * 5)]), "PRUNED_INCOMPLETE")

    def test_invalid_control_dates_withhold_control_delta(self):
        benchmark = {"total_return": .1, "mdd": .2, "cagr": .1}
        leg = dict(dates=["2022-01-01","2022-01-03"], days=2, strategy=benchmark,
                   benchmark=benchmark, excess_cagr=0.)
        evidence = dict(benchmarks={"BTC": leg}, mean_target_exposure=.5,
                        excess_vs_benchmark=0.,
                        year_metrics={"BTC": dict(excess_by_year={"2022": 0.}, without_largest_year=0.)},
                        regime_metrics={"BTC": {"bear": {}}})
        control = dict(evidence, benchmarks={"BTC": dict(leg, dates=["2022-01-01","2022-01-04"])})
        result = comparisons(evidence, ("control", control))
        self.assertEqual(result["control_status"], "INCOMPARABLE_VALUATION_AXIS")
        self.assertNotIn("cagr_vs_control", result)

    def test_statistics_use_cumulative_denominator(self):
        tape = [.003, -.001, .002, .001, -.001] * 12
        small = paired_stats({"test": tape}, 10)["test"]
        large = paired_stats({"test": tape}, 1000)["test"]
        self.assertGreater(large["target_paths"], small["target_paths"])
        self.assertLessEqual(large["dsr"], small["dsr"])
        json.dumps(large, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
