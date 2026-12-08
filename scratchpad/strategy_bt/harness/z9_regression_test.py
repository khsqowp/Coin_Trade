"""Corrected Z9 fixtures for BA6 null evidence and Y4 offline AWS setup."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import FX8_test as fx
import y4_test as y4
from research_paths import require_trading_data_dir
from z3_cli import with_binding


def empirical_row(slot, mode, cost=1, lag=1):
    exceed = 0 if mode == "survivor_only" else 2
    row = fx._fx8_ba6_row(slot, mode, cost, lag, p_val=(exceed + 1) / 1001)
    row["null_stats"].update(net_exceed=exceed, sharpe_exceed=exceed)
    return row


class FX8Regression(unittest.TestCase):
    def test_survivors_do_not_relax_holm(self):
        rows = [empirical_row(slot, mode, cost, lag)
                for slot in range(3)
                for mode in ("survivor_only", "with_delisted")
                for cost, lag in fx.ba6_gates.SCENARIOS]
        result = fx.ba6_report.Analysis(fx.ba6_test.in_memory(rows)).run()
        self.assertEqual(result["candidate_count"], 0)
        self.assertEqual(len(result["multiple_testing_rejections"]), 1)
        self.assertAlmostEqual(result["multiple_testing_rejections"][0]["holm"], 18 * 3 / 1001)

    def test_null_fails_closed_on_mutations(self):
        row = empirical_row(0, "with_delisted")
        self.assertEqual(fx.ba6_gates.null_p(row), 3 / 1001)
        for name in ("net_exceed", "n_unique_sampled_shifts", "null_resolution_warning"):
            mutated = dict(row["null_stats"])
            del mutated[name]
            self.assertEqual(fx.ba6_gates.null_p(dict(row, null_stats=mutated)), 1.)
        for changes in (dict(emp_p_net=.0032), dict(n_unique_sampled_shifts=999),
                        dict(null_resolution_warning=True)):
            mutated = dict(row["null_stats"], **changes)
            self.assertEqual(fx.ba6_gates.null_p(dict(row, null_stats=mutated)), 1.)


class Y4Regression(unittest.TestCase):
    def exercise(self, apply):
        data = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        setup = y4.setup
        with TemporaryDirectory(prefix="z9_y4_", dir=data) as name:
            root = Path(name)
            # Obtain the parser fixture in this sandbox and replace the unsigned mock envelope.
            fixture = y4.SetupDryRunTests()
            with patch.object(y4.tempfile, "TemporaryDirectory",
                              return_value=type("Scratch", (), dict(name=name, cleanup=lambda _: None))()), \
                 patch.object(Path, "write_text"):
                fixture.setUp()
            self.addCleanup(fixture.doCleanups)
            fixture.approval.write_text("{}")
            args = setup.build_parser().parse_args(fixture.argv + (["--apply"] if apply else []))
            with self.assertRaisesRegex(ValueError, "outside"):
                setup.outside_checkout(args.out_dir)

            logical = Path("/") / "z9_virtual_y4" / "out"
            args.out_dir = str(logical)

            def sandbox_output(path):
                self.assertEqual(setup.outside_checkout(path), logical)
                return root / "out"

            run = with_binding(setup.run, outside_checkout=sandbox_output)
            stdout = StringIO()
            with patch.object(subprocess, "run", side_effect=AssertionError("command executed")), \
                 patch("builtins.input", return_value="yes") as prompt, redirect_stdout(stdout):
                if apply:
                    with self.assertRaisesRegex(SystemExit, "confirmation phrase mismatch"):
                        run(args)
                    prompt.assert_called_once()
                else:
                    run(args)
                    prompt.assert_not_called()
                    self.assertIn("dry run: nothing executed", stdout.getvalue())
                    self.assertIn("schedule-create", stdout.getvalue())
            out = root / "out"
            watchdog = json.loads((out / "policies/watchdog_identity_policy.json").read_text())
            self.assertIn("WatchdogLogStreams", {row.get("Sid") for row in watchdog["Statement"]})
            target = json.loads((out / "scheduler_target.json").read_text())
            self.assertEqual(set(json.loads(target["Input"])), set(y4.auth.WATCHDOG_FIELDS))
            self.assertEqual(stat.S_IMODE((out / "lambda_env.json").stat().st_mode), 0o600)

    def test_offline_render(self):
        self.exercise(False)

    def test_apply_rejects_wrong_phrase(self):
        self.exercise(True)


if __name__ == "__main__":
    unittest.main()
