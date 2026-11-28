import unittest
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from research_paths import (
    REPO_ROOT,
    TRADING_DATA_ROOT,
    create_exclusive_data_file,
    require_trading_data_dir,
    require_within_repository,
    require_within_trading_data,
)


class RequireTradingDataDirTests(unittest.TestCase):
    def test_accepts_exact_repository_data_root(self):
        self.assertEqual(REPO_ROOT, Path(__file__).resolve().parents[4])
        self.assertEqual(require_trading_data_dir(str(TRADING_DATA_ROOT)), TRADING_DATA_ROOT)

    def test_rejects_missing_environment_value(self):
        with self.assertRaises(RuntimeError):
            require_trading_data_dir(None)

    def test_rejects_other_data_root(self):
        with self.assertRaises(RuntimeError):
            require_trading_data_dir("/outside/data")

    def test_rejects_symlinked_data_root(self):
        with tempfile.TemporaryDirectory(dir=TRADING_DATA_ROOT) as temp_dir:
            link = Path(temp_dir) / "data-link"
            link.symlink_to(TRADING_DATA_ROOT, target_is_directory=True)
            with patch("research_paths.TRADING_DATA_ROOT", link):
                with self.assertRaisesRegex(RuntimeError, "must not be a symlink"):
                    require_trading_data_dir(str(link))

    def test_rejects_path_outside_trading_data_root(self):
        candidates = (
            TRADING_DATA_ROOT / ".." / "outside",
            Path("/outside/data"),
        )
        for candidate in candidates:
            with self.subTest(candidate=candidate), self.assertRaises(RuntimeError):
                require_within_trading_data(candidate)

    def test_repository_path_guard_accepts_checkout_path(self):
        candidate = REPO_ROOT / "scratchpad/example.csv"
        self.assertEqual(require_within_repository(candidate), candidate)

    def test_repository_path_guard_rejects_external_path(self):
        with self.assertRaises(RuntimeError):
            require_within_repository(REPO_ROOT.parent / "outside.csv")

    def test_exclusive_output_creation_rejects_symlink_target(self):
        with tempfile.TemporaryDirectory(dir=TRADING_DATA_ROOT) as temp_dir:
            link = Path(temp_dir) / "output.csv"
            link.symlink_to(Path(temp_dir) / "target.csv")
            with self.assertRaises(RuntimeError):
                create_exclusive_data_file(link)


if __name__ == "__main__":
    unittest.main()
