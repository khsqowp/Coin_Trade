"""Y2 tests: store integrity, ingest honesty on the real result files, incremental staleness,
the recombination queue, and mutation checks (python -B y2_test.py --mutants)."""
from __future__ import annotations

import io
import json
import shutil
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from unittest import mock
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import y2_incremental  # noqa: E402
import y2_ingest  # noqa: E402
import y2_recompose_queue as queue  # noqa: E402
import y2_store  # noqa: E402
from rm3_registry import Component, Identity, Versions  # noqa: E402
from y2_incremental import Change  # noqa: E402
from y2_store import TABLES, IntegrityError, KnowledgeStore, aggregate, canonical, select  # noqa: E402

TEST_BASE = y2_store.require_trading_data_dir(
    __import__("os").environ.get("TRADING_DATA_DIR")) / "ky_store" / "_tests"
VERSIONS = Versions(Component("kern", "1"), Component("bench", "1"),
                    Component("cost", "1"), Component("val", "1"))
DATA = sha256(b"data-old").hexdigest()


def hx(text):
    return sha256(text.encode()).hexdigest()


def cell(name, modules, excess=None, status="SCREENED", versions=VERSIONS, module_version="1",
         data=DATA, v2=None):
    v2 = v2 or hx(name)
    row = {column: None for column, _ in TABLES["cells"]}
    row.update(
        key=Identity(v2, versions).v21, v2=v2,
        versions_json=canonical({r: vars(getattr(versions, r))
                                 for r in ("kernel", "benchmark", "cost", "validation")}),
        module_versions_json=canonical({m: module_version for m in modules}),
        data_hash=data, cell_json=canonical({"cell": {"name": name}, "modules": sorted(modules)}),
        scope="k3:coin", market="coin", status=status, failure_code="", excess=excess,
        research_status="TRAIN_ONLY_NOT_G", denominator=True, space_member=False,
        identity_kind="v2_recorded", source="test", source_ref=name, stale_reason="")
    return row


def module(name, slot, status, market="coin", version="1", evidence=()):
    return {"key": f"{market}:{name}@{version}", "name": name, "version": version, "slot": slot,
            "market": market, "status": status, "evidence_json": canonical(list(evidence)),
            "regime_validity": "NOT_EVALUATED", "source": "test"}


class Fresh(unittest.TestCase):
    def fresh(self):
        root = TEST_BASE / uuid4().hex
        self.addCleanup(shutil.rmtree, root, True)
        return KnowledgeStore(root)


class StoreTests(Fresh):
    def test_round_trip_query_and_aggregate(self):
        store = self.fresh()
        rows = [cell("a", ["funding"], 1.0), cell("b", ["atr_stop"], -0.5, status="FAILED")]
        self.assertEqual(store.append("cells", rows), 2)
        self.assertEqual({r["key"] for r in store.query("cells")}, {r["key"] for r in rows})
        failed = store.query("cells", where={"status": "FAILED"})
        self.assertEqual(len(failed), 1)
        self.assertEqual(aggregate(rows, ["status"], "excess", "max"),
                         {("SCREENED",): 1.0, ("FAILED",): -0.5})
        self.assertEqual(select(rows, order_by="excess", desc=True)[0]["excess"], 1.0)

    def test_duplicate_insert_is_noop(self):
        store = self.fresh()
        rows = [cell("a", ["funding"], 1.0)]
        self.assertEqual(store.append("cells", rows), 1)
        self.assertEqual(store.append("cells", rows), 0)
        self.assertEqual(len(store.rows("cells")), 1)

    def test_unknown_column_and_conflicting_batch_rejected(self):
        store = self.fresh()
        bad = cell("a", ["funding"], 1.0)
        bad["extra"] = 1
        with self.assertRaises(ValueError):
            store.append("cells", [bad])
        first, second = cell("c", ["funding"], 1.0), cell("c", ["funding"], 2.0)
        with self.assertRaises(ValueError):
            store.append("cells", [first, second])

    def test_part_tamper_detected(self):
        store = self.fresh()
        store.append("cells", [cell("a", ["funding"], 1.0)])
        part = store._manifest()["parts"]["cells"][0]["file"]
        table = pq.read_table(store.root / part)
        changed = table.set_column(table.schema.get_field_index("excess"), "excess",
                                   pa.array([9.0], pa.float64()))
        pq.write_table(changed, store.root / part)
        with self.assertRaises(IntegrityError):
            store.rows("cells")

    def test_manifest_tamper_detected(self):
        store = self.fresh()
        store.append("cells", [cell("a", ["funding"], 1.0)])
        path = store.root / "manifest.json"
        path.write_text(path.read_text().replace('"rows":1', '"rows":2'))
        with self.assertRaises(IntegrityError):
            KnowledgeStore(store.root).rows("cells")


class IngestTests(Fresh):
    def ingest_once(self):
        return y2_ingest.ingest(self.fresh().root)

    def test_real_ingest_counts_and_idempotent(self):
        store = self.fresh()
        _, first = y2_ingest.ingest(store.root)
        self.assertEqual(first, {"cells": 1567, "experiments": 328, "modules": 4})
        _, second = y2_ingest.ingest(store.root)
        self.assertEqual(second, {"cells": 0, "experiments": 0, "modules": 0})
        self.assertEqual(store.verify()["rows"]["cells"], 1567)

    def test_honest_statuses(self):
        store, _ = y2_ingest.ingest(self.fresh().root)
        cells = store.latest("cells").values()
        self.assertFalse([r for r in cells if r["status"] == "CONFIRMED"])
        self.assertTrue(all(r["research_status"] == "TRAIN_ONLY_NOT_G" for r in cells))
        experiments = store.latest("experiments").values()
        allowed = {"TRAIN_ONLY_NOT_G", "EARLY_FIXED_RULE_CHECK_NOT_G"}  # X1 keeps its source status
        self.assertTrue(all(r["research_status"] in allowed for r in experiments))
        legacy = [r for r in experiments if r["scope"].startswith("registry:")]
        self.assertEqual(len(legacy), 324)
        self.assertEqual(sum(1 for r in legacy if r["status"] == "FAILED"), 195)
        self.assertEqual(sum(1 for r in legacy if r["denominator"]), 0)

    def test_progress_partitions_each_space(self):
        store, _ = y2_ingest.ingest(self.fresh().root)
        table = {row["scope"]: row for row in y2_ingest.progress_table(store)}
        self.assertEqual({s: table[s]["total"] for s in table},
                         {"k3:coin": 100, "k3:us": 100, "x2:switch": 507})
        for row in table.values():
            parts = (row["done"] + row["insufficient"] + row["excluded"] + row["stale"]
                     + row["unexplored"])
            self.assertEqual(parts, row["total"])
            self.assertGreaterEqual(row["unexplored"], 0)
        self.assertEqual(table["x2:switch"]["denominator_cells"], 1525)
        self.assertEqual(sum(r["denominator_cells"] for r in table.values()), 1567)


class IncrementalTests(Fresh):
    def seeded(self):
        store = self.fresh()
        store.append("cells", [
            cell("A", ["funding", "atr_stop"], 1.0),
            cell("B", ["atr_stop"], 0.2),
            cell("C", ["funding"], 0.5),
        ])
        return store

    def test_module_change_flags_only_dependents(self):
        store = self.seeded()
        rows = list(store.latest("cells").values())
        result = y2_incremental.plan(rows, [Change("module", "funding", "1", "2")])
        names = {json.loads(rows[i]["cell_json"])["cell"]["name"]
                 for i, r in enumerate(rows) if r["key"] in result["stale"]}
        self.assertEqual(names, {"A", "C"})

    def test_data_change_flags_matching_snapshot_only(self):
        store = self.fresh()
        store.append("cells", [cell("old", ["funding"], 1.0),
                               cell("new", ["funding"], 1.0, data=hx("data-new"))])
        rows = list(store.latest("cells").values())
        result = y2_incremental.plan(rows, [Change("data", "panel", DATA, hx("data-x"))])
        self.assertEqual(len(result["stale"]), 1)

    def test_cache_hit_reuses_existing_identity(self):
        store = self.fresh()
        a = cell("A", ["funding"], 1.0)
        after = cell("A2", ["funding"], 1.5, module_version="2", v2=hx("A-after"))
        store.append("cells", [a, after])
        rows = list(store.latest("cells").values())
        rebuild = lambda row, changes: hx("A-after") if row["key"] == a["key"] else None
        result = y2_incremental.plan(rows, [Change("module", "funding", "1", "2")], rebuild)
        self.assertEqual(result["hits"], [{"key": a["key"], "reused": after["key"]}])
        self.assertEqual(result["rerun"], [])

    def test_no_rebuild_means_rerun_not_reuse(self):
        rows = list(self.seeded().latest("cells").values())
        result = y2_incremental.plan(rows, [Change("module", "funding", "1", "2")])
        self.assertEqual(result["hits"], [])
        self.assertEqual({r["reason"] for r in result["rerun"]}, {"NO_CACHE_KEY"})

    def test_rerun_order_by_prior_promise(self):
        store = self.fresh()
        store.append("cells", [cell("x", ["m"], 0.5), cell("y", ["m"], 2.0),
                               cell("z", ["m"], None)])
        rows = list(store.latest("cells").values())
        result = y2_incremental.plan(rows, [Change("module", "m", "1", "2")])
        ordered = [json.loads(next(r for r in rows if r["key"] == item["key"])["cell_json"])
                   ["cell"]["name"] for item in result["rerun"]]
        self.assertEqual(ordered, ["y", "x", "z"])

    def test_apply_marks_once_and_keeps_history(self):
        store = self.seeded()
        change = [Change("module", "funding", "1", "2")]
        first = y2_incremental.apply(store, change)
        self.assertEqual(first["written"], 2)
        self.assertEqual(y2_incremental.apply(store, change)["written"], 0)
        statuses = sorted(r["status"] for r in store.latest("cells").values())
        self.assertEqual(statuses, ["SCREENED", "STALE", "STALE"])
        self.assertTrue(all(r["stale_reason"] == "module:funding" for r in store.query(
            "cells", where={"status": "STALE"})))
        self.assertGreater(len(store.rows("cells")), 3)


class QueueTests(Fresh):
    def setUpLane(self):
        store = self.fresh()
        mods = [module("A", "Indicator", "SCREENED"), module("B", "Stop", "SCREENED"),
                module("F", "Sizing", "FAILED"), module("G", "Stop", "FAILED", market="us")]
        new = module("N", "Signal", "UNTESTED")
        store.append("modules", mods + [new])
        return store, new

    def test_lanes_and_budget(self):
        store, new = self.setUpLane()
        rows = queue.enqueue_new(store, new["key"], slots=5)
        lanes = {}
        for row in rows:
            lanes.setdefault(row["lane"], set()).add(row["key"])
        self.assertEqual(lanes["regular"], {queue.pair_key(new["key"], f"coin:{n}@1")
                                             for n in ("A", "B")})
        self.assertEqual(lanes["failed_reserve"], {queue.pair_key(new["key"], "coin:F@1")})

    def test_failed_module_never_in_regular_lane(self):
        store, new = self.setUpLane()
        rows = queue.enqueue_new(store, new["key"], slots=5)
        failed_keys = {queue.pair_key(new["key"], "coin:F@1")}
        self.assertFalse([r for r in rows if r["lane"] == "regular" and r["key"] in failed_keys])

    def test_no_duplicates_on_rerun(self):
        store, new = self.setUpLane()
        self.assertTrue(queue.enqueue_new(store, new["key"], slots=5))
        self.assertEqual(queue.enqueue_new(store, new["key"], slots=5), [])
        self.assertEqual(len(store.rows("queue")), 3)

    def test_stored_cell_blocks_pair(self):
        store, new = self.setUpLane()
        store.append("cells", [cell("has-both", ["A", "N"], 1.0)])
        rows = queue.enqueue_new(store, new["key"], slots=5)
        self.assertNotIn(queue.pair_key(new["key"], "coin:A@1"), {r["key"] for r in rows})


class MutantTests(unittest.TestCase):
    """Only used by --mutants; deliberately not run in the normal pass."""


def unchecked_rows(self, table, manifest=None):
    manifest = manifest or self._manifest()
    out = []
    for part in manifest["parts"][table]:
        out.extend(pq.read_table(self.root / part["file"]).to_pylist())
    return out


def mutant_patches():
    return {
        "dup_insert_allowed": [mock.patch.object(KnowledgeStore, "is_duplicate",
                                                 lambda self, p, d: False)],
        "stale_not_flagged": [mock.patch.object(y2_incremental, "stale_by",
                                                lambda row, change: False)],
        "failed_module_excluded": [mock.patch.object(queue, "FAILED_LANE_ENABLED", False)],
        "manifest_tamper_undetected": [mock.patch.object(KnowledgeStore, "rows",
                                                         unchecked_rows)],
    }


def run_suite():
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    stream = io.StringIO()
    return unittest.TextTestRunner(stream=stream).run(suite)


def run_mutants():
    control = run_suite()
    report = {"control_passes": control.wasSuccessful(), "mutants": {}}
    for name, patches in mutant_patches().items():
        for patch in patches:
            patch.start()
        try:
            result = run_suite()
        finally:
            for patch in patches:
                patch.stop()
        report["mutants"][name] = "DETECTED" if not result.wasSuccessful() else "MISSED"
    report["detected"] = sum(v == "DETECTED" for v in report["mutants"].values())
    report["total"] = len(report["mutants"])
    return report


if __name__ == "__main__":
    if "--mutants" in sys.argv:
        print(json.dumps(run_mutants(), indent=1, sort_keys=True))
    else:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
