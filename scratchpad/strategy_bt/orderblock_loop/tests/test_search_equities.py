import os
from pathlib import Path
import unittest
from unittest.mock import patch

from search_equities import _default_split_path


class SearchEquitiesPathTests(unittest.TestCase):
    def test_split_path_requires_exact_repository_data_root(self):
        expected = "/Users/user/CODE/Coin_Trade/trading_data"
        with patch.dict(os.environ, {"TRADING_DATA_DIR": expected}):
            self.assertEqual(
                _default_split_path(),
                Path(expected) / "cache/orderblock/equity_splits_r2.json",
            )
        with patch.dict(os.environ, {"TRADING_DATA_DIR": ""}):
            with self.assertRaises(RuntimeError):
                _default_split_path()


if __name__ == "__main__":
    unittest.main()
