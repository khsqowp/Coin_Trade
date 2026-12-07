"""Mutation checks for S1 analyzers. Each seeded fault must make the synthetic suite fail."""
import io
import sys
import unittest
from unittest import mock

import s1_ablation
import s1_interaction
import s1_recompose
import s1_search
import s1_sensitivity
import s1_test
from rm3_budget import Budget as QueueBudget


def make_call(*, admit=True, dedupe=True, budget=True, admit_before_budget=False):
    """Recorder.__call__ with one guard removed per flag."""
    def call(self, cell):
        cid = s1_search.cell_id(cell)
        if dedupe and cid in self.cache:
            return self.cache[cid]
        if admit_before_budget:
            self.ledger.admit(cid)
        if budget and self.budget.max_cells is not None and self.cells >= self.budget.max_cells:
            raise s1_search.BudgetExhausted("cells")
        if admit and not admit_before_budget:
            self.ledger.admit(cid)
        result = self.evaluate(dict(cell))
        self.cells += 1
        self.cache[cid] = result
        return result
    return call


def no_refinement_box(center, radius, declared, divisor):
    return {name: [center[name]] for name in sorted(declared)}


def everything_plateau(box, scores, coords):
    names = sorted(box)
    return [{"params": {n: box[n][i] for n, i in zip(names, c)}, "excess": scores[c],
             "plateau": {"pass": True, "local_median": 0.0}} for c in coords]


def zero_misses(*args, **kwargs):
    result = s1_search.sample_audit(*args, **kwargs)
    return dict(result, misses=0, miss_rate=0.0)


def identity_agreement(staged, reference):
    return 1.0


def tolerance_ignored(modules, recorder, *, tolerance):
    return s1_ablation.ablate(modules, recorder, tolerance=1e9)


def raw_p_no_holm(p_by_id, full, effective):
    return {key: (value, value, value, value) for key, value in p_by_id.items()}


def sensitivity_no_threshold(axes, center, recorder, **kwargs):
    return s1_sensitivity.neighbor_retention(axes, center, recorder, retain=0.0, required=0.0)


def plateau_ignored(verdict):
    return s1_recompose.decide(verdict.__class__(verdict.members, verdict.cell, True,
                                                 verdict.confirmed, verdict.excess_vs_benchmark,
                                                 verdict.evidence))


def no_queue_share(slots):
    return QueueBudget(slots, 0)


MUTANTS = {
    "recorder_no_admission": [(s1_search.Recorder, "__call__", make_call(admit=False))],
    "recorder_no_dedupe": [(s1_search.Recorder, "__call__", make_call(dedupe=False))],
    "recorder_no_budget": [(s1_search.Recorder, "__call__", make_call(budget=False))],
    "recorder_admit_before_budget": [(s1_search.Recorder, "__call__",
                                      make_call(admit_before_budget=True))],
    "search_no_refinement": [(s1_search, "_box", no_refinement_box)],
    "search_plateau_bypass": [(s1_search, "_plateaus", everything_plateau)],
    "audit_zero_misses": [(s1_search, "sample_audit", zero_misses),
                          (s1_test, "sample_audit", zero_misses)],
    "agreement_always_one": [(s1_search, "agreement", identity_agreement),
                             (s1_test, "agreement", identity_agreement)],
    "ablation_tolerance_ignored": [(s1_ablation, "ablate", tolerance_ignored),
                                   (s1_test, "ablate", tolerance_ignored)],
    "interaction_no_holm": [(s1_interaction, "adjustments", raw_p_no_holm)],
    "sensitivity_no_rule": [(s1_sensitivity, "neighbor_retention", sensitivity_no_threshold),
                            (s1_test, "neighbor_retention", sensitivity_no_threshold)],
    "recompose_ignores_plateau": [(s1_recompose, "decide", plateau_ignored),
                                  (s1_test, "decide", plateau_ignored)],
    "queue_no_reserved_share": [(s1_recompose, "QueueBudget", no_queue_share)],
}


def run_suite():
    suite = unittest.TestLoader().loadTestsFromModule(s1_test)
    result = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
    return result.wasSuccessful(), len(result.failures) + len(result.errors)


def main():
    clean_ok, _ = run_suite()
    print(f"control (no mutation) passes: {clean_ok}")
    detected = 0
    for name, patches in MUTANTS.items():
        managers = [mock.patch.object(target, attr, replacement)
                    for target, attr, replacement in patches]
        for manager in managers:
            manager.start()
        try:
            ok, failing = run_suite()
        finally:
            for manager in reversed(managers):
                manager.stop()
        detected += not ok
        print(f"{name}: {'DETECTED' if not ok else 'MISSED'} ({failing} failing tests)")
    print(f"mutants detected: {detected}/{len(MUTANTS)}")
    return 0 if clean_ok and detected == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
