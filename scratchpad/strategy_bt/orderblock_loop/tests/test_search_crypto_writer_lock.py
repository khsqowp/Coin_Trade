from __future__ import annotations

import csv
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import ledger_writer_lock
import search_crypto


class SearchCryptoWriterLockTests(unittest.TestCase):
    def test_r2_writer_appends_through_canonical_lock_helper(self):
        data_root = Path(os.environ["TRADING_DATA_DIR"]).resolve(strict=True)
        temp_root = data_root / "cache/orderblock/r2_ledger_tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as directory:
            ledger = Path(directory) / "TRAIN_TRIALS.csv"
            ledger.write_text(",".join(search_crypto.FIELDS) + "\n", encoding="utf-8")
            row = {
                "definition": "displacement", "timeframe": "4h",
                "direction": "long", "deadline": 24, "reward_r": 1.5,
                "timestamp_utc": "2026-01-01T00:00:00+00:00",
                "status": "completed", "train_input_fingerprint": "a" * 64,
            }
            with patch.object(search_crypto, "CSV_PATH", ledger), \
                    patch.object(ledger_writer_lock, "LEDGER_PATH", ledger):
                search_crypto._append(row)
            with ledger.open(newline="", encoding="utf-8") as stream:
                records = list(csv.DictReader(stream))
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["round"], "R2")
        self.assertIn("train_input_fingerprint=", records[0]["notes"])


if __name__ == "__main__":
    unittest.main()
