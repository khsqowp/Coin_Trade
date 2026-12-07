"""Synthetic tests for S1 analyzers. No market data, no holdout, no writes outside the tests."""
from hashlib import sha256
import math
import unittest

import numpy as np

from ba6_surface import Surface
from rm0_contract import ParamAxis, TrialState
from rm3_registry import Component, State
from s1_ablation import ablate
from s1_interaction import pair_scan
from s1_recompose import CandidateRegistry, Verdict, decide
from s1_search import (Budget, BudgetExhausted, Recorder, agreement, canonical, full_enumeration,
                       sample_audit, staged_search)
from s1_sensitivity import neighbor_retention


def grid2(step=0.1):
    return {"x": ParamAxis(0.0, 1.0, step, float), "y": ParamAxis(0.0, 1.0, step, float)}


def wrap(fn):
    """Adapt a plain (x, y) -> excess landscape to the evaluate(cell) contract."""
    def evaluate(cell):
        value = fn(cell["x"], cell["y"])
        return {"excess_vs_benchmark": value, "metrics": {}, "regime_metrics": {}}
    return evaluate


def blob(x, y):
    return 0.02 * math.exp(-((x - 0.7) ** 2 + (y - 0.3) ** 2) / (2 * 0.2 ** 2)) - 0.001


def narrow_ridge(x, y):
    return 0.02 if 0.42 <= x <= 0.44 else -0.001


def wide_ridge(x, y):
    return 0.02 if 0.3 <= x <= 0.6 else -0.001


def spike(x, y):
    return 0.02 if (x, y) == (0.5, 0.5) else -0.001


class FakeClock:
    def __init__(self, tick=0.5):
        self.t, self.tick = 0.0, tick

    def __call__(self):
        self.t += self.tick
        return self.t


def seeded_noise(cell, scale=0.01, length=256):
    seed = int.from_bytes(sha256(canonical(cell).encode()).digest()[:8], "big")
    return np.random.default_rng(seed).normal(0.0, scale, length)


class RecorderTests(unittest.TestCase):
    def test_each_distinct_cell_is_evaluated_once_and_counted_once(self):
        calls = []

        def evaluate(cell):
            calls.append(cell)
            return {"excess_vs_benchmark": 0.01}

        rec = Recorder(evaluate)
        rec({"x": 0.1}), rec({"x": 0.1}), rec({"x": 0.2})
        self.assertEqual(len(calls), 2)
        self.assertEqual(rec.ledger.summary()["cells_counted_in_denominator"], 2)

    def test_failed_and_unscored_admissions_stay_in_denominator(self):
        def evaluate(cell):
            if cell["x"] == 1:
                raise ValueError("boom")
            if cell["x"] == 2:
                return {"excess_vs_benchmark": None}
            return {"excess_vs_benchmark": -0.1}

        rec = Recorder(evaluate)
        for x in (0, 1, 2):
            rec({"x": x})
        states = sorted(record.state.value for record in rec.ledger._records.values())
        self.assertEqual(states, ["FAILED", "FAILED", "FAILED"])
        self.assertEqual(rec.ledger.summary()["cells_counted_in_denominator"], 3)

    def test_budget_refusal_happens_before_admission(self):
        rec = Recorder(lambda cell: {"excess_vs_benchmark": 0.01}, budget=Budget(max_cells=3))
        for x in range(3):
            rec({"x": x})
        with self.assertRaises(BudgetExhausted):
            rec({"x": 99})
        self.assertEqual(rec.ledger.summary()["cells_counted_in_denominator"], 3)

    def test_cpu_budget_uses_the_injected_clock(self):
        rec = Recorder(lambda cell: {"excess_vs_benchmark": 0.01},
                       budget=Budget(max_cpu_seconds=1.25), clock=FakeClock())
        with self.assertRaises(BudgetExhausted):
            for x in range(10):
                rec({"x": x})
        self.assertEqual(rec.cells, 3)

    def test_data_failure_maps_to_data_insufficient(self):
        rec = Recorder(lambda cell: {"excess_vs_benchmark": None, "data_failure": "DATA_SAMPLE"})
        rec({"x": 0})
        self.assertIs(next(iter(rec.ledger._records.values())).state, TrialState.DATA_INSUFFICIENT)

    def test_cell_identity_ignores_key_order_and_negative_zero(self):
        from s1_search import cell_id
        self.assertEqual(cell_id({"x": -0.0, "y": 1}), cell_id({"y": 1, "x": 0.0}))


class StagedSearchTests(unittest.TestCase):
    def test_planted_peak_is_recovered_at_the_finest_step(self):
        rec = Recorder(wrap(blob))
        out = staged_search(grid2(), rec, divisors=(1, 10))
        self.assertEqual(out["status"], "COMPLETE")
        best = out["final_plateaus"][0]["params"]
        self.assertLessEqual(abs(best["x"] - 0.7), 0.05)
        self.assertLessEqual(abs(best["y"] - 0.3), 0.05)
        self.assertEqual(round(best["x"] * 100), best["x"] * 100)
        self.assertEqual(out["search_space_total"], 101 * 101)

    def test_narrow_ridge_is_missed_by_staged_and_found_by_full_enumeration(self):
        staged = staged_search(grid2(), Recorder(wrap(narrow_ridge)), divisors=(1, 10))
        self.assertEqual(staged["status"], "NO_PLATEAU")
        self.assertEqual(staged["valid"], [])
        fine = {"x": ParamAxis(0.0, 1.0, 0.01, float), "y": ParamAxis(0.0, 1.0, 0.01, float)}
        full = full_enumeration(fine, Recorder(wrap(narrow_ridge)))
        self.assertGreater(len(full["plateaus"]), 0)
        self.assertEqual(agreement(staged["final_plateaus"], full["plateaus"]), 0.0)

    def test_wide_ridge_staged_agrees_with_full_enumeration(self):
        staged = staged_search(grid2(), Recorder(wrap(wide_ridge)), divisors=(1, 10))
        fine = {"x": ParamAxis(0.0, 1.0, 0.01, float), "y": ParamAxis(0.0, 1.0, 0.01, float)}
        full = full_enumeration(fine, Recorder(wrap(wide_ridge)))
        self.assertGreater(len(staged["final_plateaus"]), 0)
        self.assertGreaterEqual(agreement(staged["final_plateaus"], full["plateaus"]), 0.6)

    def test_isolated_spike_is_not_a_plateau(self):
        full = full_enumeration(grid2(), Recorder(wrap(spike)))
        self.assertEqual(full["plateaus"], [])

    def test_budget_stops_cleanly_and_denominator_matches(self):
        rec = Recorder(wrap(blob), budget=Budget(max_cells=5))
        out = staged_search(grid2(), rec, divisors=(1, 10))
        self.assertEqual(out["status"], "BUDGET_EXHAUSTED")
        self.assertEqual(rec.cells, 5)
        self.assertEqual(out["ledger"]["cells_counted_in_denominator"], 5)

    def test_denominator_equals_distinct_evaluated_cells(self):
        rec = Recorder(wrap(blob))
        out = staged_search(grid2(), rec, divisors=(1, 10))
        self.assertEqual(out["ledger"]["cells_counted_in_denominator"], len(rec.cache))

    def test_integer_axis_plateau(self):
        axes = {"n": ParamAxis(1, 10, 1, int)}
        rec = Recorder(lambda cell: {"excess_vs_benchmark": 0.02 - 0.002 * abs(cell["n"] - 5)})
        out = staged_search(axes, rec, divisors=(1, 10))
        self.assertIn({"n": 5}, [p["params"] for p in out["final_plateaus"]])

    def test_conditional_axes_are_rejected_by_the_staged_driver(self):
        axes = {"x": ParamAxis(0.0, 1.0, 0.5, float), "flag": ParamAxis(False, True, 1, bool,
                                                                       active_if=(("x", 0.5),))}
        with self.assertRaises(NotImplementedError):
            staged_search(axes, Recorder(lambda cell: {"excess_vs_benchmark": 0.0}))

    def test_sample_audit_flags_a_narrow_region_the_staged_search_missed(self):
        rec = Recorder(wrap(narrow_ridge))
        staged = staged_search(grid2(), rec, divisors=(1, 10))
        fine = {"x": ParamAxis(0.0, 1.0, 0.01, float), "y": ParamAxis(0.0, 1.0, 0.01, float)}
        audit = sample_audit(fine, rec, staged["valid"], declared_step={"x": 0.1, "y": 0.1},
                             n=2000, seed=1)
        self.assertGreater(audit["sampled_valid"], 0)
        self.assertGreaterEqual(audit["miss_rate"], 0.9)

    def test_sample_audit_is_clean_on_a_wide_region(self):
        rec = Recorder(wrap(wide_ridge))
        staged = staged_search(grid2(), rec, divisors=(1, 10))
        fine = {"x": ParamAxis(0.0, 1.0, 0.01, float), "y": ParamAxis(0.0, 1.0, 0.01, float)}
        audit = sample_audit(fine, rec, staged["valid"], declared_step={"x": 0.1, "y": 0.1},
                             n=2000, seed=1)
        self.assertGreater(audit["sampled_valid"], 0)
        self.assertEqual(audit["misses"], 0)


class AblationTests(unittest.TestCase):
    EFFECTS = {"a": 0.02, "b": 0.01, "c": 0.005, "useless": 0.0}

    def evaluate(self, cell):
        return {"excess_vs_benchmark": 0.001 + sum(self.EFFECTS[m] for m in cell["modules"])}

    def test_planted_useless_module_is_neutral_and_real_ones_are_essential(self):
        out = ablate({"a": "indicator", "b": "condition", "c": "entry", "useless": "indicator"},
                     Recorder(self.evaluate), tolerance=0.001)
        verdicts = {row["module"]: row["verdict"] for row in out["rows"]}
        self.assertEqual(verdicts, {"a": "ESSENTIAL", "b": "ESSENTIAL", "c": "ESSENTIAL",
                                    "useless": "NEUTRAL"})
        self.assertAlmostEqual(out["rows"][0]["contribution"], 0.02)

    def test_harmful_module_is_flagged(self):
        effects = dict(self.EFFECTS, bad=-0.004)
        out = ablate(sorted(effects), Recorder(lambda cell: {
            "excess_vs_benchmark": 0.001 + sum(effects[m] for m in cell["modules"])}),
            tolerance=0.001)
        self.assertEqual({r["module"]: r["verdict"] for r in out["rows"]}["bad"], "HARMFUL")

    def test_each_ablation_is_one_admitted_cell(self):
        rec = Recorder(self.evaluate)
        ablate(["a", "b", "c"], rec, tolerance=0.001)
        self.assertEqual(rec.ledger.summary()["cells_counted_in_denominator"], 4)

    def test_unscored_ablation_cell_raises(self):
        rec = Recorder(lambda cell: {"excess_vs_benchmark": None})
        with self.assertRaises(ValueError):
            ablate(["a", "b"], rec, tolerance=0.0)


class InteractionTests(unittest.TestCase):
    @staticmethod
    def xor_eval(cell):
        tape = seeded_noise(cell)
        if {"a", "b"} <= set(cell["factors"]):
            tape = tape + 0.01
        return {"excess_vs_benchmark": float(tape.mean()), "daily_excess": tape.tolist()}

    def test_planted_xor_pair_is_found_and_singles_are_null(self):
        # 9999 paths so the planted pair is not tied at the 1/(B+1) floor with noise pairs.
        out = pair_scan(["a", "b", "c", "d"], Recorder(self.xor_eval), paths=9999)
        rows = {tuple(r["pair"]): r for r in out["pairs"]}
        self.assertEqual(rows[("a", "b")]["verdict"], "XOR_LIKE")
        self.assertTrue(rows[("a", "b")]["individually_null"])
        planted = rows[("a", "b")]["holm_interaction"]
        self.assertTrue(all(planted < r["holm_interaction"] for k, r in rows.items() if k != ("a", "b")))

    def test_pair_with_standalone_effect_is_interaction_not_xor(self):
        def evaluate(cell):
            tape = seeded_noise(cell)
            if "a" in cell["factors"]:
                tape = tape + 0.01
            if {"a", "b"} <= set(cell["factors"]):
                tape = tape + 0.01
            return {"excess_vs_benchmark": float(tape.mean()), "daily_excess": tape.tolist()}
        out = pair_scan(["a", "b"], Recorder(evaluate), paths=1999)
        self.assertEqual(out["pairs"][0]["verdict"], "INTERACTION")
        self.assertFalse(out["pairs"][0]["individually_null"])

    def test_noise_only_families_stay_within_nominal_false_positive_rate(self):
        families, flagged = 120, 0
        for family in range(families):
            def evaluate(cell, family=family):
                tape = seeded_noise({"family": family, **cell})
                return {"excess_vs_benchmark": float(tape.mean()), "daily_excess": tape.tolist()}
            out = pair_scan(["f1", "f2", "f3", "f4", "f5"], Recorder(evaluate), paths=1999,
                            label=f"fam{family}")
            flagged += any(r["verdict"] in ("XOR_LIKE", "INTERACTION") for r in out["pairs"])
        # Nominal 5 percent with 3 SD slack for 120 families; Holm is conservative.
        self.assertLessEqual(flagged, 13, flagged)

    def test_insufficient_paths_are_reported_as_unresolved(self):
        out = pair_scan(["a", "b"], Recorder(self.xor_eval), paths=19)
        self.assertEqual(out["pairs"][0]["verdict"], "UNRESOLVED")


class SensitivityTests(unittest.TestCase):
    def test_matches_ba6_surface_plateau_rule_in_two_and_three_dimensions(self):
        rng = np.random.default_rng(7)
        for dims in (2, 3):
            for trial in range(15):
                names = [f"p{i}" for i in range(dims)]
                axes = {name: [round(0.1 * k, 1) for k in range(int(rng.integers(3, 5)))]
                        for name in names}
                coords = list(np.ndindex(*(len(axes[n]) for n in names)))
                scores = {c: float(rng.choice([-0.5, 0.3, 1.0]) + rng.normal(0, 0.05))
                          for c in coords}
                rec = Recorder(lambda cell: {"excess_vs_benchmark": scores[tuple(
                    axes[n].index(cell[n]) for n in names)]})
                surface = Surface(axes)
                for c in coords:
                    center = {n: axes[n][i] for n, i in zip(names, c)}
                    ours = neighbor_retention(axes, center, rec)["pass"]
                    self.assertEqual(ours, surface.plateau(c, scores)["pass"], (dims, trial, c))

    def test_isolated_spike_fails_and_blob_center_passes(self):
        axes = {"x": [0.0, 0.1, 0.2, 0.3, 0.4], "y": [0.0, 0.1, 0.2, 0.3, 0.4]}
        rec = Recorder(lambda cell: {"excess_vs_benchmark":
                       0.02 if (round(cell["x"], 1), round(cell["y"], 1)) == (0.2, 0.2) else -0.001})
        spike_out = neighbor_retention(axes, {"x": 0.2, "y": 0.2}, rec)
        self.assertFalse(spike_out["pass"])
        self.assertEqual(spike_out["retention"], 0.0)
        blob_rec = Recorder(lambda cell: {"excess_vs_benchmark": 0.02 - 0.001 * abs(cell["x"] - 0.2)
                                          - 0.001 * abs(cell["y"] - 0.2)})
        blob_out = neighbor_retention(axes, {"x": 0.2, "y": 0.2}, blob_rec)
        self.assertTrue(blob_out["pass"])
        self.assertIsNotNone(blob_out["weakest_axis"])

    def test_edge_center_is_not_a_plateau(self):
        axes = {"x": [0.0, 0.1, 0.2], "y": [0.0, 0.1, 0.2]}
        out = neighbor_retention(axes, {"x": 0.0, "y": 0.1},
                                 Recorder(lambda cell: {"excess_vs_benchmark": 0.02}))
        self.assertEqual(out["reason"], "edge")
        self.assertFalse(out["pass"])


class RecomposeTests(unittest.TestCase):
    A = Component("a", "1")
    B = Component("b", "1")

    def verdict(self, **over):
        base = dict(members=(self.A, self.B), cell={"w": 1}, plateau_pass=True, confirmed=True,
                    excess_vs_benchmark=0.01, evidence=("cell:abc", "rm2:sha"))
        base.update(over)
        return Verdict(**base)

    def test_promotion_requires_plateau_confirmation_and_excess(self):
        self.assertIs(decide(self.verdict()), State.VALID_CANDIDATE)
        self.assertIs(decide(self.verdict(plateau_pass=False)), State.FAILED)
        self.assertIs(decide(self.verdict(confirmed=False)), State.FAILED)
        self.assertIs(decide(self.verdict(excess_vs_benchmark=0.0)), State.FAILED)
        self.assertIs(decide(self.verdict(excess_vs_benchmark=None)), State.FAILED)

    def test_promotion_without_evidence_is_refused(self):
        with self.assertRaises(ValueError):
            decide(self.verdict(evidence=()))

    def test_failed_composite_is_kept_and_requeued_from_the_reserved_share(self):
        reg = CandidateRegistry()
        key, state = reg.register(self.verdict(confirmed=False))
        self.assertIs(state, State.FAILED)
        self.assertIn(key, reg.failed)
        self.assertEqual(reg.candidates, {})
        self.assertTrue(any(s is State.FAILED for s in reg.modules.values()))

    def test_requeue_respects_the_twenty_percent_share(self):
        reg = CandidateRegistry()
        for i in range(6):
            reg.mark(Component(f"m{i}", "1"), State.FAILED)
        self.assertEqual(len(reg.requeue(10, lambda pair, add: True)), 2)
        self.assertEqual(len(reg.requeue(5, lambda pair, add: True)), 1)
        self.assertEqual(len(reg.requeue(4, lambda pair, add: True)), 0)

    def test_promoted_candidate_is_registered_once(self):
        reg = CandidateRegistry()
        k1, s1 = reg.register(self.verdict())
        k2, _ = reg.register(self.verdict())
        self.assertIs(s1, State.VALID_CANDIDATE)
        self.assertEqual(k1, k2)
        self.assertEqual(len(reg.candidates), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
