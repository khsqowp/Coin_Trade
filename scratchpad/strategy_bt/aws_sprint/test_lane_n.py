"""Synthetic CLI, isolation and temporal tests for both Lane N runners."""

from contextlib import redirect_stderr
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

import lane_n as runner
import newi24
import newi35
import newi42


class LaneNTests(unittest.TestCase):
    def test_cutoff_violation_rejected_for_every_input(self):
        dates = pd.to_datetime(["2018-10-26", "2018-10-29"]).as_unit("ns")
        for key in runner.INPUTS:
            with self.subTest(key=key):
                sink = pa.BufferOutputStream()
                pq.write_table(pa.table({"date": dates}), sink)
                with patch.dict(runner.INPUTS, {key: (0, "", 2)}):
                    with self.assertRaisesRegex(ValueError, "post-cutoff"):
                        runner.read_train(sink.getvalue(), key, [])

    def test_cboe_joint_availability_is_delayed_and_bounded(self):
        dates = pd.bdate_range("2018-01-02", periods=7)
        cboe = pd.DataFrame({"date": [dates[0], dates[0], dates[2]],
                             "index": ["VXD", "VIX", "VIX"], "close": [11., 20., 31.]})
        data = runner.available_cboe(cboe, dates, ("VXD", "VIX"))
        np.testing.assert_array_equal(data.VIX, [np.nan, 20, 20, 20, 20, np.nan, np.nan])
        with self.assertRaisesRegex(ValueError, "duplicate Cboe"):
            runner.available_cboe(pd.concat([cboe, cboe]), dates, ("VXD", "VIX"))

    def test_treasury_does_not_mix_maturity_dates(self):
        dates = pd.bdate_range("2018-01-02", periods=7)
        yields = pd.DataFrame({"date": dates[:3], "2_yr": [1., np.nan, 3.], "10_yr": [2., 4., np.nan]})
        spread = runner.available_spread(yields, dates)
        np.testing.assert_array_equal(spread, [np.nan, 1, 1, 1, 1, np.nan, np.nan])

    def test_cost_delay_and_forced_exit(self):
        opens = closes = np.ones((10, 11))
        weights = np.eye(11)[[0, 1]]
        days = [1, 6]
        for lag in (1, 2):
            with self.subTest(lag=lag):
                nav, first, reallocations, turnover = runner.simulate(opens, closes, days, weights, 0.01, lag)
                self.assertEqual(first, 1 + lag)
                self.assertEqual(reallocations, 1)
                self.assertEqual(nav[first - 1], 1)
                self.assertAlmostEqual(nav[first], 1 / 1.01)
                self.assertAlmostEqual(nav[-1], (0.99 / 1.01) ** 2)
                self.assertGreater(turnover, 0)
        self.assertEqual(runner.simulate(opens, closes, [1, 7], weights, 0.01, 2)[2], 0)

    def test_future_mutation_preserves_both_target_and_nav_prefixes(self):
        rng = np.random.default_rng(42)
        count, boundary = 300, 247
        dates = pd.bdate_range("2016-01-04", periods=count)
        days = np.arange(189, count - 2, 5)
        closes = pd.DataFrame(rng.uniform(90, 110, (count, 11)), dates, newi35.SYMBOLS)
        relative = pd.DataFrame(rng.uniform(0.5, 1.5, (count, 3)), dates)
        vix = pd.Series(rng.uniform(10, 30, count), dates)
        spread = pd.Series(rng.uniform(-1, 1, count), dates)
        revised_closes, revised_relative, revised_vix, revised_spread = (
            item.copy() for item in (closes, relative, vix, spread)
        )
        revised_closes.iloc[boundary:] *= 2
        revised_relative.iloc[boundary:] *= 2
        revised_vix.iloc[boundary:] *= 2
        revised_spread.iloc[boundary:] *= -1
        cases = [
            (newi24.targets(relative, vix, days, 42, 25),
             newi24.targets(revised_relative, revised_vix, days, 42, 25)),
            (newi42.targets(closes, vix, spread, days, 126, 25),
             newi42.targets(revised_closes, revised_vix, revised_spread, days, 126, 25)),
        ]
        for before, after in cases:
            np.testing.assert_array_equal(before[days < boundary], after[days < boundary])
            for lag in (1, 2):
                old = runner.simulate(closes.to_numpy(), closes.to_numpy(), days, before, 0.001, lag)[0]
                new = runner.simulate(revised_closes.to_numpy(), revised_closes.to_numpy(), days, after, 0.001, lag)[0]
                np.testing.assert_array_equal(old[:boundary], new[:boundary])

    def test_cli_synthetic_v3_manifest_and_all_grids(self):
        rng = np.random.default_rng(24)
        calendar = newi35.xcals.get_calendar("XNYS", start=newi35.START, end=runner.CUTOFF)
        dates = calendar.sessions_in_range(newi35.START, runner.CUTOFF)
        prices = rng.uniform(90, 110, len(dates) * 11)
        fixtures = {
            newi35.KEY: pd.DataFrame({"date": dates.repeat(11), "ticker": list(newi35.SYMBOLS) * len(dates),
                                     "open": prices, "close": prices, "adj_close": prices}),
            runner.CBOE: pd.DataFrame({"date": dates.repeat(4), "index": list(newi24.INDICES) * len(dates),
                                      "close": rng.uniform(10, 40, len(dates) * 4)}),
            runner.TREASURY: pd.DataFrame({"date": dates, "2_yr": 1., "10_yr": 2.}),
        }
        with TemporaryDirectory(dir=runner.data_path(Path("tmp"))) as temp:
            root = Path(temp) / "raw"
            specs = {}
            lines = ["key,size_bytes,sha256"]
            for key, frame in fixtures.items():
                path = root / key
                path.parent.mkdir(parents=True, exist_ok=True)
                frame.to_parquet(path, index=False)
                size, checksum = path.stat().st_size, sha256(path.read_bytes()).hexdigest()
                specs[key] = (size, checksum, len(frame))
                lines.append(f"raw/{key},{size},{checksum}")
            manifest = root / "MANIFEST.csv"
            lines.extend(f"raw/unused/{i},0,unused" for i in range(runner.MANIFEST_KEYS - len(specs)))
            manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with patch.dict(runner.INPUTS, specs):
                for family, extra, run, count in (
                    ("24", (runner.CBOE,), newi24.run, 16),
                    ("42", (runner.CBOE, runner.TREASURY), newi42.run, 12),
                ):
                    out = root.parent / f"{family}.json"
                    args = [f"newi{family}.py", "--data-root", str(root), "--out", str(out)]
                    with patch.object(sys, "argv", args):
                        runner.main(family, extra, run)
                        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                            runner.main(family, extra, run)
                        self.assertEqual(exc.exception.code, 2)
                    report = json.loads(out.read_text())
                    self.assertEqual(len(report["cells"]), count)
                    self.assertTrue(all(len(cell["paths"]) == 3 for cell in report["cells"]))
                    self.assertEqual(len(report["input_manifest"]), len(extra) + 1)
                    self.assertEqual(max(report["winner_base_daily_nav"]), "2018-10-26")
                with (root / runner.TREASURY).open("ab") as handle:
                    handle.write(b"corruption")
                runner.verify_inputs(root, (newi35.KEY, runner.CBOE))
                with self.assertRaises(ValueError):
                    runner.verify_inputs(root, (runner.TREASURY,))
                manifest.write_text("\n".join(lines[:-1] + [lines[-2]]) + "\n")
                with self.assertRaisesRegex(ValueError, "duplicate manifest"):
                    runner.verify_inputs(root, (newi35.KEY,))

    def test_invalid_environment_and_escape_rejected(self):
        with patch.dict("os.environ", {"TRADING_DATA_DIR": ""}):
            with self.assertRaises(ValueError):
                runner.data_path(Path("tmp"))
        with self.assertRaises((RuntimeError, ValueError)):
            runner.data_path(Path("../out.json"))


if __name__ == "__main__":
    unittest.main()
