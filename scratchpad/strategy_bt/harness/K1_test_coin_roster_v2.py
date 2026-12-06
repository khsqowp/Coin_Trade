"""K1 synthetic guards and full pinned D1 TRAIN regression."""
from contextlib import redirect_stderr
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

import coin_roster_v2_runner as runner


class Guards(unittest.TestCase):
    def test_missing_token_precedes_train_io(self):
        missing = MagicMock()
        missing.lstat.side_effect = FileNotFoundError
        with patch.object(runner.v1, "require_within_trading_data", return_value=missing), \
                patch.object(runner, "run_train") as train, redirect_stderr(StringIO()) as err:
            self.assertEqual(runner.main(["--mode", "holdout"]), 2)
        train.assert_not_called()
        self.assertIn("approval token missing", err.getvalue())

    def test_approved_draft_still_blocks(self):
        with patch.object(runner.v1, "require_holdout_approval") as approved:
            with self.assertRaisesRegex(ValueError, "unfrozen"):
                runner.run_holdout()
        approved.assert_called_once_with()

    def test_wrong_env_fails_before_verification(self):
        with patch.dict(os.environ, {"TRADING_DATA_DIR": ""}), \
                patch.object(runner, "checked_file") as check:
            with self.assertRaisesRegex(RuntimeError, "must equal"):
                runner.load_train_inputs()
        check.assert_not_called()

    def test_manifest_hash_rejects_modified_bytes(self):
        fake = MagicMock()
        fake.is_file.return_value = True
        fake.open.return_value.__enter__.return_value = BytesIO(b"changed")
        rel = "external/crypto/binance_delisted/MANIFEST.csv"
        with patch.object(runner, "require_within_trading_data", return_value=fake):
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                runner.checked_file(Path("/unused"), rel)

    def test_numeric_regression_tolerance(self):
        runner.assert_d1_match({"x": [1.0 + 1e-11]}, {"x": [1.0]})
        with self.assertRaisesRegex(ValueError, r"D1.x\[0\]"):
            runner.assert_d1_match({"x": [1.0 + 1e-9]}, {"x": [1.0]})

    def test_regression_rejects_discrete_changes(self):
        with self.assertRaises(ValueError):
            runner.assert_d1_match({"trades": 1}, {"trades": True})


class TrainReplay(unittest.TestCase):
    def test_full_d1_replay_and_three_sleeve_combination(self):
        out = runner.run_train()
        self.assertEqual(out["verified_archives"], 1831)
        self.assertEqual(out["grid_cells"], 0)
        self.assertEqual(out["cells_counted_in_denominator"], 0)
        self.assertEqual(tuple(out["sleeve_scores"]), runner.SLEEVES)
        for combo in out["combo"].values():
            self.assertEqual(combo["sleeves"], list(runner.SLEEVES))
            self.assertEqual(combo["mode"], "iv")
            self.assertAlmostEqual(sum(combo["mean_weights"].values()), 1.0)
        print(json.dumps(out, allow_nan=False))


if __name__ == "__main__":
    unittest.main()
