"""Check that r15 tests kill targeted in-memory implementation mutations."""
from io import StringIO
import inspect
from textwrap import dedent
import unittest
from unittest.mock import patch

import z28_test
from z28_factor import Blend, CloseFactor
from z28_worker import Grid

CASES = (
    ("shard_guard", z28_test, "declaration",
     ' or spec["shards"] != 256', "",
     "test_declaration_and_plan_mutations_fail"),
    ("scenario_order", Grid, "cell",
     "ARMS[arm]", "ARMS[(arm + 1) % len(ARMS)]",
     "test_grid_order_scenarios_and_representatives"),
    ("factor_sign", CloseFactor, "evaluate",
     "return -volatility", "return volatility",
     "test_factor_math_nan_zero_vol_and_blend"),
    ("blend_common_mask", Blend, "evaluate",
     "np.where(valid, factor, np.nan)", "factor",
     "test_factor_math_nan_zero_vol_and_blend"),
    ("merge_conflict", z28_test, "upsert",
     'if old[1] != "missing":', "if False:",
     "test_merge_replay_upgrade_and_conflicts"),
    ("isolation_threshold", z28_test, "neighbors",
     ">= center / 2", ">= center * 2",
     "test_analysis_momentum_and_cash_gates"),
)


def main():
    for label, owner, name, original, changed, test in CASES:
        fn = getattr(owner, name)
        source = dedent(inspect.getsource(fn))
        if source.count(original) != 1:
            raise ValueError(f"{label} mutation site is ambiguous")
        ns = dict(fn.__globals__)
        exec(compile(source.replace(original, changed), "<z28 mutation>", "exec"), ns)
        with patch.object(owner, name, ns[name]):
            suite = unittest.TestSuite((z28_test.Z28Test(test),))
            result = unittest.TextTestRunner(stream=StringIO()).run(suite)
        if len(result.failures) != 1 or result.errors:
            raise RuntimeError(f"{label} survived or failed outside an assertion: "
                               f"failures={len(result.failures)} errors={len(result.errors)}")
        print(f"{label}: killed", flush=True)


if __name__ == "__main__":
    main()
