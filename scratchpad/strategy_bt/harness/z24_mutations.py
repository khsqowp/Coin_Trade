"""Check that r11 tests kill targeted in-memory implementation mutations."""
from io import StringIO
import inspect
from textwrap import dedent
import unittest
from unittest.mock import patch

import z24_test
from z24_worker import Grid


CASES = (
    ("shard_guard", z24_test, "declaration",
     ' or spec["shards"] != 256', '',
     "test_declaration_mutations_fail"),
    ("scenario_order", Grid, "cell",
     "ARMS[arm]", "ARMS[(arm+1) % len(ARMS)]",
     "test_grid_order_and_all_seven_scenarios"),
    ("nearest_keep", z24_test, "overlay_support",
     "== min(distances)", "== max(distances)",
     "test_keep_support_requires_prior_local_keep"),
    ("merge_conflict", z24_test, "upsert",
     'if old[1] != "missing":', 'if False:',
     "test_merge_replay_and_mutations"),
    ("scenario_identity", z24_test, "prior_coordinates",
     "2*tick, s, q", "tick if cell.get('overlay_source') else 2*tick, s, q",
     "test_legacy_economics_canonicalize_units_and_aliases"),
)


def main():
    for label, owner, name, original, changed, test in CASES:
        fn = getattr(owner, name)
        source = dedent(inspect.getsource(fn))
        if source.count(original) != 1:
            raise ValueError(f"{label} mutation site is ambiguous")
        ns = dict(fn.__globals__)
        exec(compile(source.replace(original, changed), "<z24 mutation>", "exec"), ns)
        with patch.object(owner, name, ns[name]):
            suite = unittest.TestSuite((z24_test.Z24Test(test),))
            result = unittest.TextTestRunner(stream=StringIO()).run(suite)
        if len(result.failures) != 1 or result.errors:
            raise RuntimeError(f"{label} survived or failed outside an assertion")
        print(f"{label}: killed", flush=True)


if __name__ == "__main__":
    main()
