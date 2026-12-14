"""Small synthetic compatibility and mutation tests for Z35."""
from collections import Counter
from hashlib import sha256
from itertools import chain
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ba5_common import data, encode
from y2_store import IntegrityError
from z2_backfill_y3 import LEDGER_SNAPSHOT_NAME
from z17_merge import ChunkStore, append, ledger_snapshot, pin_row, projection
from z24_merge import summary as z24_summary
from z30_make_job import undefined_names
from z32_merge import shared_snapshot as z32_snapshot
from z32_shared import Store as Z32Store
from z35_merge_all import LANES, lane_plan, merge_lane, streaming_summary
from z35_store import CompactIndex, Store, publish_snapshot, verify_snapshot


def cell(n, status="UNTESTED", cpu=0.0, **fields):
    key = f"{n:064x}"
    return dict(dict(key=key, v2=key, scope="z35:synthetic", data_hash="a" * 64,
                     denominator=True, status=status, market="coin", failure_code="",
                     metrics_json=encode(dict(y3_cpu_seconds=cpu)).decode()), **fields)


class MergeTests(unittest.TestCase):
    def setUp(self):
        cache = data("cache/z35_20261214")
        cache.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=cache)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def apply(self, cls, name, *, comparator=False):
        store = cls(self.root / name)
        changes = Counter()
        with store.transaction():
            store.scan()
            append(store, [cell(8, "SCREENED", 1e16), cell(1), cell(3, "STALE", 1),
                           cell(2, "DATA_INSUFFICIENT", 1, failure_code="DATA_FIELDS"),
                           cell(5, "STALE", 1, failure_code="EXECUTION"),
                           cell(6, "UNTESTED", -0.0, v2="c" * 64, market="us"),
                           cell(7, denominator=False, key="legacy", v2=None)], changes)
            append(store, [cell(1, "FAILED", 1, failure_code="EXECUTION")], changes)
            append(store, [cell(8, "SCREENED", 1e16), cell(1)], changes)
            snapshot = (ledger_snapshot if comparator else publish_snapshot)(store, {"fixture": True})
        return changes, snapshot, (store.root / LEDGER_SNAPSHOT_NAME).read_bytes()

    def test_z17_byte_parity_and_reopen(self):
        old = self.apply(ChunkStore, "old", comparator=True)
        result = self.apply(Store, "new")
        self.assertEqual(old, result)
        self.assertEqual(result[0], dict(new=7, upgraded=1, replay_or_already_scored=2))
        self.assertEqual(result[1]["summary"]["cells_counted_in_denominator"], 6)
        self.assertEqual(verify_snapshot(self.root / "new")["sha256"], result[1]["sha256"])
        self.assertEqual(result[1]["sha256"], sha256(result[2]).hexdigest())
        payload = json.loads(result[2])
        self.assertEqual([row["cell_id"] for row in payload["records"]],
                         [f"{n:064x}" for n in (1, 2, 3, 5, 6, 8)])
        self.assertEqual(payload["confirmed_count"], 0)

    def test_z32_byte_parity(self):
        self.apply(Store, "new")
        path = self.root / "new"
        legacy = Z32Store(path)
        with sqlite3.connect(":memory:") as db:
            legacy.scan_to(db)
            expected = z32_snapshot(legacy, {})
        original = (path / LEDGER_SNAPSHOT_NAME).read_bytes()
        store = Store(path)
        with store.transaction():
            store.scan()
            self.assertEqual(expected, publish_snapshot(store, {}, sorted_totals=True))
        self.assertEqual(original, (path / LEDGER_SNAPSHOT_NAME).read_bytes())

    def test_index_preserves_full_identity_and_sequence(self):
        index = CompactIndex()
        older = dict(cell(4), seq=2)
        newer = dict(cell(4, "SCREENED", 1.5), seq=3)
        for row in (newer, older):
            row["digest"] = pin_row(row)
            index.admit_latest(row)
        self.assertEqual(index.get(older["key"]), projection(newer, newer["digest"], 3))
        store = Store(self.root / "conflicts")
        with store.transaction():
            store.scan()
            append(store, [cell(4, "SCREENED", 1)], Counter())
            with self.assertRaisesRegex(ValueError, "identity or denominator"):
                append(store, [cell(4, "SCREENED", 1, denominator=False)], Counter())
            with self.assertRaisesRegex(ValueError, "divergent evidence"):
                append(store, [cell(4, "SCREENED", 2)], Counter())
            with self.assertRaisesRegex(ValueError, "confirmed record"):
                append(store, [cell(5, "CONFIRMED")], Counter())

    def test_tampered_manifest_row_count_and_sha(self):
        self.apply(Store, "new")
        store = Store(self.root / "new")
        manifest = store._manifest()
        mutated = manifest["parts"]["cells"][0]
        with store.transaction():
            mutated["rows"] += 1
            store._commit(manifest)
            with self.assertRaisesRegex(IntegrityError, "part count"):
                store.scan()
            mutated["rows"] -= 1
            mutated["sha256"] = "0" * 64
            store._commit(manifest)
            with self.assertRaisesRegex(IntegrityError, "part SHA"):
                store.scan()

    def test_snapshot_order_mutation_is_detected(self):
        self.apply(Store, "new")
        original = CompactIndex.items

        def mutant(index, *, sorted_keys=False):
            return original(index, sorted_keys=False)

        with patch.object(CompactIndex, "items", mutant):
            with self.assertRaisesRegex(IntegrityError, "snapshot SHA mismatch"):
                verify_snapshot(self.root / "new")

    def test_snapshot_prefix_with_later_manifest_parts(self):
        self.apply(Store, "new")
        store = Store(self.root / "new")
        with store.transaction():
            store.scan()
            boundary = store._manifest()["parts"]["cells"][-1]["file"]
            append(store, [cell(10, "SCREENED", 2)], Counter())
        with self.assertRaisesRegex(IntegrityError, "snapshot header differs"):
            verify_snapshot(store.root)
        result = verify_snapshot(store.root, last_part=boundary)
        self.assertEqual(result["summary"]["cells_counted_in_denominator"], 6)
        self.assertEqual(result["current_manifest"]["summary"]["cells_counted_in_denominator"], 7)

    def test_stage_summary_and_pipeline_replay(self):
        import z29_merge
        from z32_merge import summary as z32_summary

        db_path = self.root / "stage.sqlite3"
        fixtures = [cell(2, "SCREENED", 1e16), cell(1), cell(9, "FAILED", 1.0, failure_code="EXECUTION"),
                    cell(3, "SCREENED", 1.0), cell(6, "SCREENED", 1.0)]
        staged = [(row["key"], "r16", ordinal, status, None, encode(row))
                  for ordinal, (row, status) in enumerate(zip(fixtures, ("ok", "missing", "failed", "ok", "ok")))]

        def stage(db, job, results):
            self.assertEqual(job, self.root / "job_r16")
            self.assertEqual(results, self.root / "results")
            with db:
                db.executemany("INSERT OR IGNORE INTO cells VALUES(?,?,?,?,?,?)", staged)
            return Counter(fixture=len(staged))

        module = SimpleNamespace(connect=lambda: z29_merge.connect(db_path),
                                 root=lambda: self.root, stage=stage)
        store = Store(self.root / "synthetic_shared")
        first = merge_lane(29, "r16", module, self.root / "results", store)
        second = merge_lane(29, "r16", module, self.root / "results", store)
        with sqlite3.connect(db_path) as db:
            self.assertEqual(first["denominator"], z29_merge.summary(db))
            self.assertEqual(first["denominator"], z24_summary(db))
            self.assertEqual(streaming_summary(db, sequential_sum=True), z32_summary(db))
        self.assertEqual(first["shared"]["summary"], second["shared"]["summary"])
        self.assertEqual(first["shared"]["summary"]["cells_counted_in_denominator"], len(fixtures))
        self.assertEqual(store._manifest()["seq"], len(fixtures))

    def test_readiness_requires_both_markers(self):
        import z29_merge

        with patch.object(z29_merge, "root", return_value=self.root):
            _, results, missing = lane_plan(29, "r16")
            self.assertEqual(len(missing), 2)
            results.mkdir(parents=True)
            (results / "manifest.json").touch()
            self.assertEqual(len(lane_plan(29, "r16")[2]), 1)
            (results.parent / ".unpacked").touch()
            self.assertEqual(lane_plan(29, "r16")[2], [])

    def test_ast_undefined_names(self):
        directory = Path(__file__).resolve().parent
        modules = chain(("z35_merge_all", "z35_store", "z35_test"),
                        (f"z{lane}_merge" for lane, _ in LANES))
        for name in modules:
            with self.subTest(module=name):
                self.assertEqual(undefined_names(directory / f"{name}.py"), [])


if __name__ == "__main__":
    unittest.main()
