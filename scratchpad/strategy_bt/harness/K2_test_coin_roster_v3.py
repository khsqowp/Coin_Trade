"""Synthetic K2 approval bypass checks and pinned D1 TRAIN replay."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
import tempfile
import unittest
from unittest.mock import patch

import coin_roster_v3_runner as runner
import research_paths


class HoldoutGate(unittest.TestCase):
    def setUp(self):
        root = runner.v1.trading_data_root()
        fixture = self.enterContext(tempfile.TemporaryDirectory(prefix="k2-gate-", dir=root))
        self.root = research_paths.require_within_trading_data(fixture)
        self.approvals = self.root / "approvals"
        self.token = self.approvals / runner.HOLDOUT_TOKEN
        self.enterContext(patch.object(research_paths, "require_trading_data_dir", return_value=self.root))
        self.enterContext(patch.object(runner.v1, "require_trading_data_dir", return_value=self.root))
        self.train = self.enterContext(patch.object(runner, "run_train"))
        self.enterContext(redirect_stdout(StringIO()))

    def assert_blocked(self, message, *extra):
        with redirect_stderr(StringIO()) as err:
            self.assertEqual(runner.main(["--mode", "holdout", *extra]), 2)
        self.assertIn(message, err.getvalue())
        self.train.assert_not_called()

    def test_missing_v3_token_and_legacy_token(self):
        self.approvals.mkdir()
        (self.approvals / "COIN_HOLDOUT_OK").write_bytes(b"fixture")
        self.assert_blocked("approval token missing")

    def test_valid_token_still_blocks_unfrozen_draft(self):
        self.approvals.mkdir()
        self.token.write_bytes(b"fixture")
        self.assert_blocked("unfrozen")

    def test_token_symlink_rejected(self):
        self.approvals.mkdir()
        target = self.root / "decoy"
        target.write_bytes(b"fixture")
        self.token.symlink_to(target)
        self.assert_blocked("crosses a symlink")

    def test_approval_directory_symlink_rejected(self):
        target = self.root / "decoy"
        target.mkdir()
        (target / runner.HOLDOUT_TOKEN).write_bytes(b"fixture")
        self.approvals.symlink_to(target, target_is_directory=True)
        self.assert_blocked("crosses a symlink")

    def test_token_hardlink_rejected(self):
        self.approvals.mkdir()
        target = self.root / "decoy"
        target.write_bytes(b"fixture")
        os.link(target, self.token)
        self.assert_blocked("one directory entry")

    def test_cli_path_override_rejected(self):
        with redirect_stderr(StringIO()) as err:
            with self.assertRaises(SystemExit) as stopped:
                runner.main(["--mode", "holdout", "--token-path", str(self.root / "decoy")])
        self.assertEqual(stopped.exception.code, 2)
        self.assertIn("unrecognized arguments", err.getvalue())
        self.train.assert_not_called()

    def test_environment_token_and_path_overrides_ignored(self):
        decoy = self.root / "decoy"
        decoy.write_bytes(b"fixture")
        with patch.dict(os.environ, {runner.HOLDOUT_TOKEN: "fixture", "BOARD_FILE": str(decoy)}):
            self.assert_blocked("approval token missing")

    def test_data_root_overrides_rejected_before_approval_lookup(self):
        for alternate in ("", str(self.root), str(runner.v1.EXPECTED_TRADING_DATA_DIR) + "/"):
            with self.subTest(alternate=alternate), patch.dict(os.environ, {"TRADING_DATA_DIR": alternate}), \
                    patch.object(runner, "require_within_trading_data") as check:
                self.assert_blocked("TRADING_DATA_DIR must equal")
                check.assert_not_called()

    def test_whitespace_token_rejected(self):
        self.approvals.mkdir()
        self.token.write_bytes(b" \n")
        self.assert_blocked("invalid approval token content")


class TrainReplay(unittest.TestCase):
    def test_fixed_i37_replay_matches_d1(self):
        result = runner.run_train()
        self.assertEqual(result["verified_archives"], 1831)
        self.assertEqual(result["holdout_draft_cells"], 1)
        self.assertEqual(result["grid_cells"], 0)
        self.assertEqual(result["cells_counted_in_denominator"], 0)
        self.assertEqual(tuple(result["sleeve_scores"]), ("I37-05",))
        self.assertEqual(tuple(result["annual_diagnostics"]), ("I37-05",))
        self.assertNotIn("combo", result)
        self.assertAlmostEqual(
            result["annual_diagnostics"]["I37-05"]["concentration_2021"]["dollar_share_of_pos_gains"],
            0.5654, places=4,
        )


if __name__ == "__main__":
    unittest.main()
