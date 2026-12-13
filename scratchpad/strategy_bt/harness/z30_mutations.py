"""Check that r17 tests kill targeted in-memory implementation mutations."""
from io import StringIO
import inspect
from textwrap import dedent
import unittest
from unittest.mock import patch

import z30_test
from z30_worker import Grid

CASES = (
    ("shard_guard", z30_test, "declaration",
     ' or spec["shards"] != 256', "",
     "test_declaration_and_plan_mutations_fail"),
    ("liquidity_pin", z30_test, "declaration",
     'spec["liquidity_sha256"] != LIQUIDITY_SHA', "False",
     "test_declaration_and_plan_mutations_fail"),
    ("scenario_order", Grid, "cell",
     "ARMS[arm]", "ARMS[(arm + 1) % len(ARMS)]",
     "test_grid_order_scenarios_representatives_and_exclusions"),
    ("pit_future_leak", z30_test, "pit_liquidity_masks",
     ".rolling(window, min_periods=min(min_obs, window))",
     ".rolling(window, min_periods=min(min_obs, window), center=True)",
     "test_pit_liquidity_causality_and_nesting"),
    ("cap_bypass", z30_test, "cap_weights",
     "if cap >= 1.0 or not (w > cap).any():", "if True:",
     "test_cap_weights_waterfilling"),
    ("rebalance_bypass", z30_test, "z30_execute",
     "and (rebalance is None or rebalance[day]):", ":",
     "test_execute_parity_periodic_rebalance_cap_and_causality"),
    ("merge_conflict", z30_test, "upsert",
     'if old[1] != "missing":', "if False:",
     "test_merge_replay_upgrade_and_conflicts"),
)


def main():
    for label, owner, name, original, changed, test in CASES:
        fn = getattr(owner, name)
        source = dedent(inspect.getsource(fn))
        if source.count(original) != 1:
            raise ValueError(f"{label} mutation site is ambiguous")
        ns = dict(fn.__globals__)
        exec(compile(source.replace(original, changed), "<z30 mutation>", "exec"), ns)
        mutated = ns[fn.__name__]
        with patch.object(owner, name, mutated):
            suite = unittest.TestSuite((z30_test.Z30Test(test),))
            result = unittest.TextTestRunner(stream=StringIO()).run(suite)
        if len(result.failures) + len(result.errors) < 1 or result.errors:
            raise RuntimeError(
                f"{label} survived or failed with unexpected error: "
                f"failures={len(result.failures)} errors={len(result.errors)}"
            )
        print(f"{label}: killed", flush=True)


if __name__ == "__main__":
    main()
