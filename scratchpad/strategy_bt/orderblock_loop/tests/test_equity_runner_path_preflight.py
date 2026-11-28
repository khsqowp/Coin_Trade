from pathlib import Path
import os
import unittest
from unittest.mock import patch

import search_equities as r2
import search_equities_r3 as r3
import search_equities_r4 as r4
import search_equities_r5 as r5


ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = Path("/Users/user/CODE/Coin_Trade/trading_data")
UNIVERSE = ROOT / "universe/R2.csv"
MEMBERSHIP = ROOT / "universe/R2.csv"
LEDGER = ROOT / "TRAIN_TRIALS.csv"
SPLIT = DATA_ROOT / "cache/orderblock/equity_splits_r2.json"
REPO_ESCAPE = ROOT / ".." / ".." / ".." / ".." / "outside.csv"
REPO_ONLY_SPLIT = ROOT / "universe/_outside_data_root.json"


class EquityRunnerPathPreflightTests(unittest.TestCase):
    @staticmethod
    def runner_cases(universe=UNIVERSE, membership=MEMBERSHIP, split=SPLIT,
                     ledger=LEDGER):
        cases = (
            (r2, lambda: r2.run(universe, ledger, split)),
            (r3, lambda: r3.run(universe, ledger, split)),
            (r4, lambda: r4.run(universe, membership, split, trials_path=ledger)),
            (r5, lambda: r5.run(universe, membership, split, trials_path=ledger)),
        )
        return cases

    def assert_rejected_before_file_access(self, module, invoke, env_value, message):
        with patch.dict(os.environ, {"TRADING_DATA_DIR": env_value}), \
             patch("pathlib.Path.open", side_effect=AssertionError("file opened before path gate")), \
             patch.object(module, "validate_append_target",
                          side_effect=AssertionError("append target checked before path gate")):
            with self.assertRaisesRegex(RuntimeError, message):
                invoke()

    def test_each_run_rejects_missing_env_before_append_validation_or_input_reads(self):
        for module, invoke in self.runner_cases():
            with self.subTest(runner=module.__name__):
                self.assert_rejected_before_file_access(module, invoke, "", "TRADING_DATA_DIR")

    def test_each_run_rejects_out_of_scope_input_or_output_paths_before_file_access(self):
        invalid_cases = (
            (r2, lambda: r2.run(REPO_ESCAPE, LEDGER, SPLIT)),
            (r2, lambda: r2.run(UNIVERSE, REPO_ESCAPE, SPLIT)),
            (r2, lambda: r2.run(UNIVERSE, LEDGER, REPO_ONLY_SPLIT)),
            (r3, lambda: r3.run(REPO_ESCAPE, LEDGER, SPLIT)),
            (r3, lambda: r3.run(UNIVERSE, REPO_ESCAPE, SPLIT)),
            (r3, lambda: r3.run(UNIVERSE, LEDGER, REPO_ONLY_SPLIT)),
            (r4, lambda: r4.run(REPO_ESCAPE, MEMBERSHIP, SPLIT, trials_path=LEDGER)),
            (r4, lambda: r4.run(UNIVERSE, REPO_ESCAPE, SPLIT, trials_path=LEDGER)),
            (r4, lambda: r4.run(UNIVERSE, MEMBERSHIP, REPO_ONLY_SPLIT, trials_path=LEDGER)),
            (r4, lambda: r4.run(UNIVERSE, MEMBERSHIP, SPLIT, trials_path=REPO_ESCAPE)),
            (r5, lambda: r5.run(REPO_ESCAPE, MEMBERSHIP, SPLIT, trials_path=LEDGER)),
            (r5, lambda: r5.run(UNIVERSE, REPO_ESCAPE, SPLIT, trials_path=LEDGER)),
            (r5, lambda: r5.run(UNIVERSE, MEMBERSHIP, REPO_ONLY_SPLIT, trials_path=LEDGER)),
            (r5, lambda: r5.run(UNIVERSE, MEMBERSHIP, SPLIT, trials_path=REPO_ESCAPE)),
        )
        for module, invoke in invalid_cases:
            with self.subTest(runner=module.__name__, invoke=invoke):
                self.assert_rejected_before_file_access(
                    module, invoke, str(DATA_ROOT), "research")


if __name__ == "__main__":
    unittest.main()
