"""Check that Z31 (r18) tests kill targeted in-memory implementation mutations."""
from io import StringIO
import inspect
from textwrap import dedent
import unittest
from unittest.mock import patch

import z31_analysis
import z31_merge
import z31_run
import z31_test
import z31_worker

CASES = (
    ("shard_guard", z31_run, "declaration",
     ' or spec["shards"] != SHARDS', "",
     "test_declaration_plan_and_grid_validation"),
    ("arm_order", z31_worker.Grid, "cell",
     "ARMS[arm]", "ARMS[(arm + 1) % len(ARMS)]",
     "test_declaration_plan_and_grid_validation"),
    ("cutoff_guard", z31_worker.Evaluator, "__init__",
     "if last_date > TRAIN_CUTOFF:", "if False:",
     "test_evaluator_cutoff_guard"),
    ("plateau_gate_ratio", z31_analysis, "_select_for_rule",
     "if passed / len(nbrs) < 0.70:", "if False:",
     "test_funnel_zero_leakage_plateau_and_gates"),
    ("bear_2022_gate", z31_analysis, "evaluate_funnel",
     'wf1_ev["eval_btc_excess_return"] >= 0.0', 'wf1_ev["eval_btc_excess_return"] >= -9.0',
     "test_funnel_zero_leakage_plateau_and_gates"),
    ("merge_conflict", z31_merge, "upsert",
     'if old[1] != "missing":', "if False:",
     "test_merge_replay_upgrade_and_conflicts"),
    ("holm_threshold", z31_analysis, "holm",
     "0.05 / (denominator - offset)", "0.05",
     "test_funnel_zero_leakage_plateau_and_gates"),
)


def main():
    for label, owner, name, original, changed, test_name in CASES:
        fn = getattr(owner, name)
        source = dedent(inspect.getsource(fn))
        if source.count(original) != 1:
            raise ValueError(f"{label} mutation site is ambiguous")
        ns = dict(fn.__globals__)
        exec(compile(source.replace(original, changed), "<z31 mutation>", "exec"), ns)
        patched_fn = ns[name]
        # Patch both the owning module/class and any direct reference imported into z31_test.
        with patch.object(owner, name, patched_fn):
            ctx = (
                patch.object(z31_test, name, patched_fn)
                if hasattr(z31_test, name) and getattr(z31_test, name) is fn
                else patch.object(owner, name, patched_fn)
            )
            with ctx:
                suite = unittest.TestSuite((z31_test.Z31Test(test_name),))
                result = unittest.TextTestRunner(stream=StringIO()).run(suite)
        if len(result.failures) + len(result.errors) != 1:
            raise RuntimeError(
                f"{label} survived or had unexpected outcome: "
                f"failures={len(result.failures)} errors={len(result.errors)}"
            )
        print(f"{label}: killed", flush=True)


if __name__ == "__main__":
    main()
