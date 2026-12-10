"""Exercise Z23 merge replay, receipt, manifest and statistics rules without market execution."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import json
import sqlite3
import unittest

from ba5_common import SCOPE, encode
from z21_analysis import comparisons, paired_stats
from z21_design import state
from z23_analysis import holm_dsr
from z23_merge import SCHEMA, read_manifest, summary, upsert, verified_rows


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
            def put(row, checksum=None, run="r9"):
                return upsert(db, run, row, checksum, "batch", "part", 0.)
            self.assertEqual(put(fake("missing")), "inserted")
            self.assertEqual(put(fake("ok"), "sha"), "upgraded")
            self.assertEqual(put(fake("missing")), "replayed")
            self.assertEqual(put(fake("ok"), "sha"), "replayed")
            self.assertEqual(summary(db)["cells_counted_in_denominator"], 1)
            with self.assertRaisesRegex(ValueError, "conflicting outcome"):
                put(fake("ok", excess=2), "sha2")
            with self.assertRaisesRegex(ValueError, "changed cell identity"):
                put(fake("ok", cid="b" * 64), "sha")

    def test_runs_are_separate_scopes(self):
        with sqlite3.connect(":memory:") as db:
            db.executescript(SCHEMA)
            upsert(db, "r9", fake("ok"), "sha", "batch", "part", 0.)
            upsert(db, "r10", fake("ok", cid="c" * 64), "sha", "batch", "part", 0.)
            scopes = {json.loads(blob)["scope"] for blob, in db.execute("SELECT payload FROM cells")}
            self.assertEqual(scopes, {"z23:r9:coin", "z23:r10:coin"})
            self.assertEqual(summary(db)["cells_counted_in_denominator"], 2)

    def test_receipt_mutants_rejected(self):
        with patch("z23_merge.receipt", return_value={"sha256": "actual"}):
            with self.assertRaisesRegex(ValueError, "part mismatch"):
                verified_rows(None, 0, b"changed", dict(cpu_seconds=1, wall_seconds=1, sha256="fake"))
            with self.assertRaisesRegex(ValueError, "invalid receipt timing"):
                verified_rows(None, 0, b"changed", dict(cpu_seconds=float("nan"), wall_seconds=1))

    def test_manifest_gates(self):
        run = SimpleNamespace(grid=SimpleNamespace(total=2, groups=1), part=lambda g: "z8_g.parquet")
        good = dict(scope=SCOPE, g_pass=0, state="complete", declared_cell_ids=["x", "y"],
                    ledger=dict(cells_counted_in_denominator=2, cost_micros=0),
                    parts={"z8_g.parquet": {}}, evaluated_cells=2)
        def load(**changes):
            payload = encode({**good, **changes})
            with patch("z23_merge.data", return_value=MagicMock(exists=lambda: True)), \
                    patch("z23_merge.read", return_value=payload):
                return read_manifest(Path("results"), run)
        self.assertEqual(load()["evaluated_cells"], 2)
        with self.assertRaisesRegex(ValueError, "invalid result manifest"):
            load(g_pass=1)
        with self.assertRaisesRegex(ValueError, "invalid result manifest"):
            load(ledger=dict(cells_counted_in_denominator=2, cost_micros=5))
        with self.assertRaisesRegex(ValueError, "complete manifest has missing cells"):
            load(evaluated_cells=1)

    def test_fixed_failure_order(self):
        good = dict(excess_vs_benchmark=.1,
                    year_metrics={"BTC": dict(excess_by_year={"2022": .1}, without_largest_year=.1)})
        bad = {**good, "excess_vs_benchmark": -1}
        self.assertEqual(state([good] * 7), "KEEP")
        self.assertEqual(state([None] * 7), "PRUNED_INCOMPLETE")
        self.assertEqual(state([good, bad, bad, *([good] * 4)]), "PRUNED_COST_FRAGILE")
        self.assertEqual(state([bad, None, *([good] * 5)]), "PRUNED_INCOMPLETE")

    def test_statistics_use_cumulative_denominator(self):
        tape = [.003, -.001, .002, .001, -.001] * 12
        small = paired_stats({"test": tape}, 10)["test"]
        large = paired_stats({"test": tape}, 1000)["test"]
        self.assertGreater(large["target_paths"], small["target_paths"])
        self.assertLessEqual(large["dsr"], small["dsr"])
        json.dumps(large, allow_nan=False)

    def test_holm_dsr_summary_counts(self):
        stats = {"a": dict(holm="FAIL", dsr=.1), "b": dict(holm="UNVERIFIED", dsr=.4),
                 "c": dict(holm="FAIL", dsr=.2)}
        summary_ = holm_dsr(stats)
        self.assertEqual((summary_["holm_fail"], summary_["holm_unverified"]), (2, 1))
        self.assertEqual(summary_["dsr_max"], .4)
        self.assertEqual((holm_dsr({})["holm_fail"], holm_dsr({})["dsr_max"]), (0, None))

    def test_control_dates_withhold_delta(self):
        benchmark = {"total_return": .1, "mdd": .2, "cagr": .1}
        leg = dict(dates=["2022-01-01", "2022-01-03"], days=2, strategy=benchmark,
                   benchmark=benchmark, excess_cagr=0.)
        evidence = dict(benchmarks={"BTC": leg}, mean_target_exposure=.5, excess_vs_benchmark=0.,
                        year_metrics={"BTC": dict(excess_by_year={"2022": 0.}, without_largest_year=0.)},
                        regime_metrics={"BTC": {"bear": {}}})
        control = dict(evidence, benchmarks={"BTC": dict(leg, dates=["2022-01-01", "2022-01-04"])})
        result = comparisons(evidence, ("control", control))
        self.assertEqual(result["control_status"], "INCOMPARABLE_VALUATION_AXIS")
        self.assertNotIn("cagr_vs_control", result)


if __name__ == "__main__":
    unittest.main()
