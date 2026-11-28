import os
import sys
import tempfile
import unittest
from pathlib import Path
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
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory(dir=REPO_ROOT / "scratchpad"))
        self.fixture = Path(temp)
        self.root = self.fixture / "trading_data"
        self.hdd = self.fixture / "hdd-data"
        self.hdd.mkdir()
        self.root.symlink_to(self.hdd, target_is_directory=True)
        self.enterContext(patch("research_paths.TRADING_DATA_ROOT", self.root))
        self.enterContext(patch("research_paths.TRADING_DATA_TARGET", self.hdd, create=True))
        self.enterContext(patch.dict(os.environ, {"TRADING_DATA_DIR": str(self.root)}))

    def test_accepts_exact_repository_link_and_preserves_logical_path(self):
        self.assertEqual(TRADING_DATA_ROOT, REPO_ROOT / "trading_data")
        self.assertEqual(require_trading_data_dir(str(self.root)), self.root)
        child = self.root / "cache" / "new.parquet"
        self.assertEqual(require_within_trading_data(child), child)

    def test_rejects_missing_and_wrong_environment_for_both_guards(self):
        for value in (None, str(self.hdd), str(self.root) + "/"):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                require_trading_data_dir(value)
            with patch.dict(os.environ, {}, clear=True):
                if value is not None:
                    os.environ["TRADING_DATA_DIR"] = value
                with self.subTest(value=value), self.assertRaises(RuntimeError):
                    require_within_trading_data(self.root / "file")

    def test_rejects_wrong_link_target_and_plain_directory(self):
        wrong = self.fixture / "other"
        wrong.mkdir()
        self.root.rename(self.fixture / "old-link")
        self.root.symlink_to(wrong, target_is_directory=True)
        with self.assertRaises(RuntimeError):
            require_trading_data_dir(str(self.root))
        self.root.rename(self.fixture / "wrong-link")
        self.root.mkdir()
        with self.assertRaises(RuntimeError):
            require_trading_data_dir(str(self.root))

    def test_rejects_intermediate_target_alias(self):
        alias = self.fixture / "alias"
        alias.symlink_to(self.hdd, target_is_directory=True)
        self.root.rename(self.fixture / "old-link")
        self.root.symlink_to(alias, target_is_directory=True)
        with self.assertRaises(RuntimeError):
            require_trading_data_dir(str(self.root))

    def test_rejects_path_outside_logical_root(self):
        for candidate in (self.root / ".." / "outside", self.hdd / "file", Path("../outside")):
            with self.subTest(candidate=candidate), self.assertRaises(RuntimeError):
                require_within_trading_data(candidate)

    def test_rejects_nested_links_including_links_within_hdd(self):
        target = self.hdd / "real"
        target.mkdir()
        (self.hdd / "nested-link").symlink_to(target, target_is_directory=True)
        (self.hdd / "output.csv").symlink_to(target / "missing.csv")
        with self.assertRaises(RuntimeError):
            require_within_trading_data(self.root / "nested-link" / "file")
        with self.assertRaises(RuntimeError):
            create_exclusive_data_file(self.root / "output.csv")

    def test_repository_path_guard_accepts_checkout_path(self):
        candidate = REPO_ROOT / "scratchpad/example.csv"
        self.assertEqual(require_within_repository(candidate), candidate)

    def test_repository_path_guard_rejects_external_path(self):
        with self.assertRaises(RuntimeError):
            require_within_repository(REPO_ROOT.parent / "outside.csv")


if __name__ == "__main__":
    unittest.main()
