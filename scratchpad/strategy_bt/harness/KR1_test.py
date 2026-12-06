"""Synthetic tests for the KR1 data gate."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from KR1_audit import CUTOFF, attach_returns, audit_prices, load_prices, main


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame({
            "code": ["A", "A", "A", "B"],
            "date": pd.to_datetime(["2018-10-22", "2018-10-23", "2018-10-24", "2018-10-22"]),
            "open": [100, 50, 0, 900],
            "close": [100, 50, 50, 900],
            "volume": [100, 100, 0, 100],
            "change": [np.nan, -.5, 0., np.nan],
        })

    def test_raw_return_flags_unrepaired_break_and_suspension(self):
        report = audit_prices(attach_returns(self.frame))
        self.assertEqual(report["matches_abs_1e_10"], 2)
        self.assertEqual(report["abs_return_ge_40pct"], 1)
        self.assertEqual(report["suspects_corrected_to_within_30pct_by_change"], 0)
        self.assertEqual(report["unusable_open"], 1)

    def test_independent_field_detected(self):
        self.frame.loc[1, "change"] = .01
        report = audit_prices(attach_returns(self.frame))
        self.assertEqual(report["suspects_corrected_to_within_30pct_by_change"], 1)

    def test_prefix_invariance(self):
        future = self.frame.iloc[[0]].assign(date=CUTOFF, close=100000)
        extended = attach_returns(pd.concat([future, self.frame], ignore_index=True))
        pd.testing.assert_frame_equal(
            attach_returns(self.frame).reset_index(drop=True),
            extended[extended.date < CUTOFF].reset_index(drop=True),
        )

    def test_reader_rejects_cutoff_leak(self):
        late = self.frame.assign(date=CUTOFF + pd.Timedelta(days=1))
        with patch("KR1_audit.pq.read_table") as reader:
            reader.return_value.to_pandas.return_value = late
            with self.assertRaisesRegex(ValueError, "TRAIN boundary"):
                load_prices("daily_stocks_current")
        self.assertEqual(reader.call_args.kwargs["filters"], [("date", "<=", CUTOFF)])

    def test_wrong_env_fails_before_io(self):
        with patch.dict(os.environ, {"TRADING_DATA_DIR": ""}), patch("KR1_audit.run") as run:
            with self.assertRaisesRegex(RuntimeError, "TRADING_DATA_DIR"):
                main()
        run.assert_not_called()

    def test_output_traversal_fails_before_io(self):
        with patch("sys.argv", ["KR1_audit", "--out", str(Path("..") / "KR1_audit.json")]):
            with patch("KR1_audit.run") as run:
                with self.assertRaisesRegex(RuntimeError, "parent traversal"):
                    main()
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
