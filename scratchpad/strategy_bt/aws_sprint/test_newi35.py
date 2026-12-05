"""Synthetic checks only. Scratch files use the canonical trading_data root."""

import csv
import contextlib
import io
import json
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import newi35 as runner


class Newi35Tests(unittest.TestCase):
    def test_future_changes_preserve_earlier_signals_fills_and_nav(self):
        rng = np.random.default_rng(35)
        close = pd.DataFrame(100 * np.exp(rng.normal(0.001, 0.01, (350, 11)).cumsum(axis=0)))
        op = close.to_numpy().copy()
        targets = runner.target_weights(close)
        nav, fills = runner.simulate(op, close.to_numpy(), targets, 0.05, 10, 0.0006, 2)
        changed = close.copy()
        changed.iloc[260:] *= 2
        revised = runner.target_weights(changed)
        other_nav, other_fills = runner.simulate(
            changed.to_numpy(), changed.to_numpy(), revised, 0.05, 10, 0.0006, 2,
        )
        np.testing.assert_array_equal(targets[:260], revised[:260])
        np.testing.assert_array_equal(nav[:260], other_nav[:260])
        self.assertEqual([f for f in fills if f[0] < 260], [f for f in other_fills if f[0] < 260])

    def test_next_open_delay_minimum_gap_and_cost(self):
        op = close = np.ones((165, 11))
        targets = np.zeros_like(close)
        targets[126, 0] = 1
        targets[127:, 1] = 1
        for lag in (1, 2):
            with self.subTest(lag=lag):
                nav, fills = runner.simulate(op, close, targets, 0.05, 10, 0.01, lag)
                self.assertEqual([index for index, _ in fills], [126 + lag, 136 + lag, 164])
                self.assertAlmostEqual(nav[126 + lag], 1 / 1.01)
                self.assertAlmostEqual(nav[-1], (1 / 1.01) * (0.99 / 1.01) * 0.99)
                self.assertAlmostEqual(fills[1][1], 1 + 0.99 / 1.01)
                self.assertEqual(fills[-1][1], 1)

    def test_manifest_count_pin_and_no_other_input(self):
        with tempfile.TemporaryDirectory(dir=runner.data_path(Path("tmp"))) as temp:
            root = Path(temp)
            panel = root / runner.KEY
            panel.parent.mkdir(parents=True)
            panel.write_bytes(b"synthetic")
            checksum = sha256(b"synthetic").hexdigest()
            with (root / "MANIFEST.csv").open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["key", "size_bytes", "sha256"])
                writer.writerow(["raw/" + runner.KEY, 9, checksum])
                writer.writerow(["raw/nonapproved.parquet", 10, "unused"])
            with patch.multiple(runner, PANEL_SHA=checksum, PANEL_BYTES=9, MANIFEST_KEYS=2):
                snapshot, _ = runner.verify_panel(root)
                panel.write_bytes(b"corrupted")
                self.assertEqual(snapshot, b"synthetic")
                with self.assertRaisesRegex(ValueError, "pinned size or SHA"):
                    runner.verify_panel(root)
            with self.assertRaisesRegex(ValueError, "v2 key count"):
                runner.verify_panel(root)

    def test_cutoff_row_causes_hard_failure(self):
        with tempfile.TemporaryDirectory(dir=runner.data_path(Path("tmp"))) as temp:
            path = Path(temp) / "synthetic.parquet"
            fixture = pd.DataFrame({
                "date": pd.to_datetime(["2018-10-26", "2018-10-29"]).as_unit("ns"),
                "ticker": ["SPY", "SPY"], "open": [1., 999.],
                "close": [1., 999.], "adj_close": [1., 999.],
            })
            fixture.to_parquet(path, index=False)
            with patch.object(runner, "PANEL_ROWS", 2):
                with self.assertRaisesRegex(ValueError, "post-cutoff"):
                    runner.read_panel(path.read_bytes())
            fixture.iloc[:1].to_parquet(path, index=False)
            with patch.object(runner, "PANEL_ROWS", 1):
                self.assertEqual(runner.read_panel(path.read_bytes())["close"].tolist(), [1.])

    def test_synthetic_cli_outputs_all_cells(self):
        rng = np.random.default_rng(123)
        calendar = runner.xcals.get_calendar("XNYS", start=runner.START, end=runner.CUTOFF)
        sessions = calendar.sessions_in_range(runner.START, runner.CUTOFF)
        prices = 100 * np.exp(rng.normal(0.0002, 0.01, (len(sessions), 11)).cumsum(axis=0))
        frame = pd.DataFrame({
            "date": sessions.repeat(11), "ticker": list(runner.SYMBOLS) * len(sessions),
            "open": prices.ravel(), "close": prices.ravel(), "adj_close": prices.ravel(),
        })
        with tempfile.TemporaryDirectory(dir=runner.data_path(Path("tmp"))) as temp:
            root = Path(temp) / "raw"
            path = root / runner.KEY
            path.parent.mkdir(parents=True)
            frame.to_parquet(path, index=False)
            checksum = runner.digest(path)
            size = path.stat().st_size
            (root / "MANIFEST.csv").write_text(
                f"key,size_bytes,sha256\nraw/{runner.KEY},{size},{checksum}\n", encoding="utf-8",
            )
            out = root.parent / "out.json"
            args = ["newi35.py", "--data-root", str(root), "--out", str(out)]
            with patch.multiple(runner, PANEL_ROWS=len(frame), PANEL_SHA=checksum,
                                PANEL_BYTES=size, MANIFEST_KEYS=1), patch.object(sys, "argv", args):
                runner.main()
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                    runner.main()
                self.assertEqual(exc.exception.code, 2)
            report = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(report["scope"], "TRAIN_ONLY_NOT_G")
        self.assertEqual(len(report["cells"]), 12)
        self.assertTrue(all(len(cell["paths"]) == 3 for cell in report["cells"]))
        self.assertEqual(report["train_cutoff"], "2018-10-26")


if __name__ == "__main__":
    unittest.main()
