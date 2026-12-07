"""Z2 self tests and mutation tests for Y3 backfill, regime/validation ingest, and recompose queue.

Run:
  TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/z2_test.py
  TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/z2_test.py --mutants
"""
from __future__ import annotations

from fractions import Fraction
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import shutil
import sys
import unittest
from unittest import mock
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))

import y2_ingest  # noqa: E402
import y2_recompose_queue as rq  # noqa: E402
import y2_store  # noqa: E402
import y3_batch  # noqa: E402
import z2_backfill_y3 as zb  # noqa: E402
import z2_enrich_ingest as ze  # noqa: E402
import z2_ledger_report as zr  # noqa: E402
from research_paths import require_trading_data_dir  # noqa: E402
from rm0_contract import ParamAxis, TrialLedger, TrialState  # noqa: E402
from rm3_budget import Budget  # noqa: E402
from y2_store import KnowledgeStore, TABLES, canonical  # noqa: E402

TEST_BASE = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR")) / "ky_store" / "_z2_tests"


def _hx(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def _mod(name: str, slot: str, status: str, market: str = "coin", version: str = "1",
         evidence: list[str] | None = None) -> dict:
    return {
        "key": f"{market}:{name}@{version}",
        "name": name,
        "version": version,
        "slot": slot,
        "market": market,
        "status": status,
        "evidence_json": canonical(list(evidence or [])),
        "regime_validity": "NOT_EVALUATED",
        "source": "z2_test",
    }


def _cell(name: str, modules: list[str] | None, excess: float | None = 1.0,
          status: str = "SCREENED", market: str = "coin") -> dict:
    row = {col: None for col, _ in TABLES["cells"]}
    payload = {"cell": {"name": name}}
    if modules is not None:
        payload["modules"] = sorted(modules)
    row.update(
        key=_hx(f"{market}:{name}"),
        v2=_hx(f"v2:{market}:{name}"),
        versions_json="{}",
        module_versions_json="{}",
        data_hash=_hx("data"),
        cell_json=canonical(payload),
        scenario_json="{}",
        scope=f"test:{market}",
        market=market,
        status=status,
        failure_code="" if status == "SCREENED" else "BENCHMARK",
        excess=excess,
        excess_json="{}",
        metrics_json="{}",
        regime_json="{}",
        benchmarks_json="{}",
        research_status="TRAIN_ONLY_NOT_G",
        validation_status=status,
        denominator=True,
        space_member=False,
        coord="",
        identity_kind="v2_derived",
        source="z2_test",
        source_ref=name,
        stale_reason="",
    )
    return row


class FreshStore(unittest.TestCase):
    def fresh(self) -> KnowledgeStore:
        root = TEST_BASE / uuid4().hex
        self.addCleanup(shutil.rmtree, root, True)
        return KnowledgeStore(root)


class Y3BackfillTests(FreshStore):
    def test_y3_backfill_counts_dedup_and_idempotency(self):
        store = self.fresh()
        y2_ingest.ingest(store.root)
        first = zb.backfill_y3(store.root)
        self.assertEqual(first["before_denominator"], 1567)
        self.assertEqual(first["y3_audit"]["raw_evaluated_y3"], 1080)
        self.assertEqual(first["y3_audit"]["dedup_within_y3"], 432)
        self.assertEqual(first["y3_audit"]["unique_y3_cells"], 648)
        self.assertEqual(first["written"]["cells"], 648)
        self.assertEqual(first["after_denominator"], 2215)
        self.assertEqual(first["trial_ledger"]["cells_counted_in_denominator"], 2215)

        # Snapshot sidecar integrity check
        snap_path = Path(first["snapshot"]["path"])
        sidecar = snap_path.with_name(zb.LEDGER_SIDECAR_NAME)
        self.assertEqual(sha256(snap_path.read_bytes()).hexdigest(), sidecar.read_text().strip())

        # Re-run MUST write 0 rows and leave denominator strictly unchanged
        second = zb.backfill_y3(store.root)
        self.assertEqual(second["before_denominator"], 2215)
        self.assertEqual(second["after_denominator"], 2215)
        self.assertEqual(second["delta_denominator"], 0)
        self.assertEqual(second["already_in_store"], 648)
        self.assertEqual(second["written"]["cells"], 0)
        self.assertEqual(second["written"]["experiments"], 0)
        self.assertEqual(second["trial_ledger"]["cells_counted_in_denominator"], 2215)

    def test_y3_batch_register_ledger_rows_dedupes(self):
        grid = y3_batch.Grid({"x": ParamAxis(1, 3, 1, int)}, ((1, 1), (2, 1)), group_size=4)
        rows = [
            {"ordinal": o, "status": "ok",
             "evidence": canonical({"excess_vs_benchmark": 0.5 if o % 2 == 0 else -0.2})}
            for o in range(grid.total)
        ]
        id_fn = lambda c: _hx(canonical(c))
        ledger, s1 = y3_batch.register_ledger_rows(rows, grid, id_fn)
        self.assertEqual(s1, {"admitted_new": 6, "deduped": 0, "denominator": 6})
        # Re-registering exact same rows must not change denominator
        ledger, s2 = y3_batch.register_ledger_rows(rows, grid, id_fn, ledger=ledger)
        self.assertEqual(s2, {"admitted_new": 0, "deduped": 6, "denominator": 6})
        self.assertEqual(ledger.summary()["cells_counted_in_denominator"], 6)

    def test_y3_conflicting_evidence_for_same_v21_rejected(self):
        td = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        orig_smoke = zb._smoke_entries

        def tampered_smoke(t, prov, pin):
            entries = orig_smoke(t, prov, pin)
            ev = json.loads(entries[0]["evidence_str"])
            ev["excess_vs_benchmark"] = 999.0
            entries[0]["evidence_str"] = canonical(ev)
            return entries

        with mock.patch.object(zb, "_smoke_entries", tampered_smoke):
            with self.assertRaises(ValueError):
                zb.collect_y3_rows(td)


class ValidationLifecycleAndEnrichTests(FreshStore):
    def test_lifecycle_transitions_and_confirm_guard(self):
        self.assertEqual(ze.advance_lifecycle(["SCREENED"]), "SCREENED")
        self.assertEqual(ze.advance_lifecycle(["SCREENED", "FAILED"]), "FAILED")
        self.assertEqual(ze.advance_lifecycle(["DATA_INSUFFICIENT"]), "DATA_INSUFFICIENT")
        # Illegal transitions
        with self.assertRaises(ValueError):
            ze.validate_transition("UNTESTED", "CONFIRMED", allow_confirm=True)
        with self.assertRaises(ValueError):
            ze.validate_transition("SCREENED", "CONFIRMED")  # allow_confirm defaults False
        with self.assertRaises(ValueError):
            ze.validate_transition("FAILED", "SCREENED")
        with self.assertRaises(ValueError):
            ze.validate_transition("DATA_INSUFFICIENT", "SCREENED")

    def test_diagnose_cell_failure_reasons(self):
        # Execution error -> FAILED / EXECUTION
        d_exec = ze.diagnose_cell(None, "coin", error="RuntimeError")
        self.assertEqual(d_exec["validation_status"], "FAILED")
        self.assertIn("EXECUTION", d_exec["rm0_codes"])

        # Missing excess -> DATA_INSUFFICIENT
        d_ins = ze.diagnose_cell(None, "coin")
        self.assertEqual(d_ins["validation_status"], "DATA_INSUFFICIENT")
        self.assertIn("DATA_SAMPLE", d_ins["rm0_codes"])

        # Negative excess -> FAILED / BENCHMARK
        d_neg = ze.diagnose_cell(-0.1, "us")
        self.assertEqual(d_neg["validation_status"], "FAILED")
        self.assertIn("BENCHMARK_UNDERPERFORM", d_neg["failure_reasons"])

        # Positive base but 2021-drop negative under delay -> SCREENED -> FAILED
        d_2021 = ze.diagnose_cell(
            3.5, "coin",
            drop_year={"BTC": {"2021": 0.49, "2022": 3.0}},
            cost2_excess=2.8,
            delay_excess=1.1,
            delay_drop_year={"BTC": {"2021": -0.58, "2022": 1.77}},
        )
        self.assertEqual(d_2021["validation_status"], "FAILED")
        self.assertEqual(d_2021["lifecycle_path"], ["UNTESTED", "SCREENED", "FAILED"])
        self.assertIn("DELAY_2021_CONCENTRATION", d_2021["failure_reasons"])
        self.assertIn("DELAY_SENSITIVE", d_2021["failure_reasons"])

        # Positive base with passing cost/delay/concentration stays SCREENED (never CONFIRMED)
        d_ok = ze.diagnose_cell(
            1.5, "coin",
            drop_year={"BTC": {"2021": 0.4, "2022": 0.5}},
            cost2_excess=1.2,
            delay_excess=1.0,
            delay_drop_year={"BTC": {"2021": 0.2, "2022": 0.3}},
        )
        self.assertEqual(d_ok["validation_status"], "SCREENED")
        self.assertEqual(d_ok["rm0_codes"], [])

    def test_full_z2_pipeline_real_artifacts_and_idempotency(self):
        store = self.fresh()
        y2_ingest.ingest(store.root)
        zb.backfill_y3(store.root)
        r1 = ze.enrich_ingest(store.root)
        self.assertEqual(r1["confirmed_cells"], 0)
        self.assertEqual(r1["modules_not_evaluated"], 0)
        self.assertEqual(r1["denominator_cells"], 1567 + 648 + 17 + 128)
        self.assertLess(r1["rm1_regime_parity"]["k3_coin_max_diff"], 1e-10)
        self.assertLess(r1["rm1_regime_parity"]["k3_us_max_diff"], 1e-10)

        # Verify every module has bull/bear/sideways or explicit execution failure
        for mod in store.latest("modules").values():
            rv = json.loads(mod["regime_validity"])
            self.assertEqual(rv["labeler"], "rm1_regime.label_regimes")
            self.assertNotEqual(rv["validation_status"], "CONFIRMED")
            if rv["scored_cells"] > 0:
                for reg_key, ko in (("bull", "상승"), ("bear", "하락"), ("sideways", "횡보")):
                    self.assertIn(reg_key, rv["regimes"])
                    self.assertEqual(rv["regimes"][reg_key]["label_ko"], ko)

        # Idempotent re-run writes 0 rows and keeps denominator invariant
        r2 = ze.enrich_ingest(store.root)
        self.assertEqual(r2["written"], {"cells": 0, "experiments": 0, "modules": 0})
        self.assertEqual(r2["denominator_cells"], r1["denominator_cells"])

        # Ledger report consistency
        summary = zr.summarize_store(store.root)
        self.assertEqual(summary["denominator_cells"], r1["denominator_cells"])
        self.assertEqual(summary["trial_ledger"]["cells_counted_in_denominator"],
                         r1["denominator_cells"])
        self.assertEqual(summary["confirmed_cells"], 0)
        self.assertEqual(summary["modules_not_evaluated"], 0)


class RecomposeQueueBudgetTests(FreshStore):
    def _seed_many(self, n_screened: int, n_failed: int, new_status: str = "UNTESTED"):
        store = self.fresh()
        mods = [_mod(f"S{i}", f"SlotS{i}", "SCREENED") for i in range(n_screened)]
        mods += [_mod(f"F{i}", f"SlotF{i}", "FAILED") for i in range(n_failed)]
        new = _mod("NEW", "NewSlot", new_status)
        store.append("modules", mods + [new])
        return store, new

    def test_20pct_failed_budget_strictly_enforced(self):
        # 10 screened + 10 failed, slots=10 -> 8 regular + 2 failed (20.0%)
        store, new = self._seed_many(10, 10)
        rows = rq.enqueue_new(store, new["key"], slots=10)
        audit = rq.budget_audit(rows, store.latest("modules"), slots=10)
        self.assertTrue(audit["compliant"])
        self.assertEqual(audit["regular_enqueued"], 8)
        self.assertEqual(audit["failed_enqueued"], 2)
        self.assertEqual(audit["failed_in_regular"], [])

        # slots=20 with 0 screened + 10 failed -> failed NEVER steals regular's 80%
        store2, new2 = self._seed_many(0, 10)
        rows2 = rq.enqueue_new(store2, new2["key"], slots=20)
        audit2 = rq.budget_audit(rows2, store2.latest("modules"), slots=20)
        self.assertTrue(audit2["compliant"])
        self.assertEqual(audit2["regular_enqueued"], 0)
        self.assertEqual(audit2["failed_enqueued"], 4)

        # slots=10 with 10 screened + 0 failed -> regular NEVER steals failed's 20%
        store3, new3 = self._seed_many(10, 0)
        rows3 = rq.enqueue_new(store3, new3["key"], slots=10)
        audit3 = rq.budget_audit(rows3, store3.latest("modules"), slots=10)
        self.assertTrue(audit3["compliant"])
        self.assertEqual(audit3["regular_enqueued"], 8)
        self.assertEqual(audit3["failed_enqueued"], 0)

    def test_failed_new_module_never_enters_regular_lane(self):
        store, new = self._seed_many(10, 5, new_status="FAILED")
        rows = rq.enqueue_new(store, new["key"], slots=10)
        audit = rq.budget_audit(rows, store.latest("modules"), slots=10)
        self.assertTrue(audit["compliant"])
        self.assertEqual(audit["regular_enqueued"], 0)
        self.assertEqual(audit["failed_enqueued"], 2)
        self.assertEqual(audit["failed_in_regular"], [])

    def test_custom_failed_ratio_and_non_module_cells_tolerated(self):
        store, new = self._seed_many(10, 10)
        # Insert an x2-style cell without "modules" key, a US cell, and a STALE coin cell
        store.append("cells", [
            _cell("x2_no_modules", None, 1.0, market="coin"),
            _cell("us_other", ["S0", "NEW"], 1.0, market="us"),
            _cell("stale_coin", ["S0", "NEW"], 1.0, status="STALE", market="coin"),
        ])
        rows = rq.enqueue_new(store, new["key"], slots=8, failed_ratio=Fraction(1, 4))
        audit = rq.budget_audit(rows, store.latest("modules"), slots=8, failed_ratio=Fraction(1, 4))
        self.assertTrue(audit["compliant"])
        self.assertEqual(audit["regular_enqueued"], 6)
        self.assertEqual(audit["failed_enqueued"], 2)
        # S0 must NOT be blocked by US or STALE cells
        self.assertIn(rq.pair_key(new["key"], "coin:S0@1"), {r["key"] for r in rows})

    def test_recompose_queue_on_full_enriched_store(self):
        store = self.fresh()
        y2_ingest.ingest(store.root)
        zb.backfill_y3(store.root)
        ze.enrich_ingest(store.root)
        new_mod = _mod("new_filter", "Filter", "UNTESTED", market="coin", version="z2")
        rows = rq.register_module(store, new_mod, slots=10)
        audit = rq.budget_audit(rows, store.latest("modules"), slots=10)
        self.assertTrue(audit["compliant"])
        self.assertEqual(audit["failed_in_regular"], [])
        self.assertLessEqual(audit["failed_enqueued"], 2)
        self.assertGreater(audit["total_enqueued"], 0)


def _mutant_patches() -> dict:
    def _bad_failed_new_enqueue(store, new_key, slots=10, failed_ratio=rq.DEFAULT_FAILED_RATIO):
        # Planted defect: puts new=FAILED x SCREENED into regular lane
        modules = {r["key"]: r for r in store.latest("modules").values()}
        cells = store.latest("cells")
        new = modules[new_key]
        budget = Budget(slots, failed_recombination_ratio=failed_ratio)
        cands = [(rq.module_promise(m, cells), m) for m in modules.values()
                 if m["key"] != new_key and rq.compatible(new, m)]
        reg = sorted([(p, m) for p, m in cands if m["status"] in rq.PROMOTABLE], key=rq._order)
        rows = [{"key": rq.pair_key(new_key, m["key"]), "lane": "regular",
                 "members_json": canonical(sorted([new_key, m["key"]])),
                 "addition_json": canonical(new_key), "priority": p,
                 "state": "QUEUED", "source": "mutant"}
                for p, m in reg[:budget.regular_slots]]
        store.append("queue", rows)
        return rows

    return {
        "allow_dup_v21_admission": [
            mock.patch.object(KnowledgeStore, "is_duplicate", lambda self, p, d: False)
        ],
        "allow_illegal_confirm": [
            mock.patch.object(ze, "validate_transition", lambda prev, nxt, allow_confirm=False: nxt)
        ],
        "drop_2021_concentration_gate": [
            mock.patch.object(ze, "_check_concentration", lambda ym, dy, m: (False, []))
        ],
        "failed_new_in_regular_lane": [
            mock.patch.object(rq, "enqueue_new", _bad_failed_new_enqueue)
        ],
        "exceed_failed_20pct_cap": [
            mock.patch.object(Budget, "failed_slots", property(lambda self: self.slots))
        ],
        "y3_batch_no_dedup": [
            mock.patch.object(
                y3_batch, "register_ledger_rows",
                lambda rows, grid, id_fn, ledger=None: (
                    TrialLedger(), {"admitted_new": len(rows), "deduped": 0, "denominator": len(rows)}
                ),
            )
        ],
    }


def _run_suite():
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    stream = io.StringIO()
    return unittest.TextTestRunner(stream=stream).run(suite)


def run_mutants() -> dict:
    control = _run_suite()
    report = {"control_passes": control.wasSuccessful(), "mutants": {}}
    for name, patches in _mutant_patches().items():
        for p in patches:
            p.start()
        try:
            res = _run_suite()
        finally:
            for p in patches:
                p.stop()
        report["mutants"][name] = "DETECTED" if not res.wasSuccessful() else "MISSED"
    report["detected"] = sum(v == "DETECTED" for v in report["mutants"].values())
    report["total"] = len(report["mutants"])
    return report


if __name__ == "__main__":
    if "--mutants" in sys.argv:
        print(json.dumps(run_mutants(), indent=2, sort_keys=True))
    else:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
