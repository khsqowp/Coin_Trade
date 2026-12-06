"""Synthetic A10 regression and accounting tests."""

import csv
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

import a10_defensive_sleeves as a10


def synthetic_panel():
    dates = pd.bdate_range(a10.lane_t.START, a10.lane_t.CUTOFF)
    t = np.arange(len(dates), dtype=float)
    columns = a10.lane_t.SYMBOLS
    moves = [0.0002 + 0.013 * np.sin(t / (k + 3) + k) for k in range(len(columns))]
    closes = pd.DataFrame(100 * np.exp(np.cumsum(moves, axis=1).T), index=dates, columns=columns)
    opens = closes * (1 + 0.002 * np.cos(t / 5))[:, None]
    log_vix = pd.Series(3 + 0.2 * np.sin(t / 7), index=dates)
    dy20 = pd.Series(0.2 * np.cos(t / 33), index=dates)
    return opens, closes, log_vix, dy20


class A10Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic_panel()
        cls.result = a10.evaluate(*cls.data)

    def setup_workspace(self):
        root = a10.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        tmp = TemporaryDirectory(prefix=".a10_test_", dir=root)
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def synthetic_manifest(self, raw):
        pins = {}
        rows = []
        for key in a10.KEYS:
            content = f"synthetic {key}".encode()
            path = raw / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            digest = sha256(content).hexdigest()
            pins[key] = (len(content), digest, 0)
            rows.append((f"raw/{key}", len(content), digest))
        with (raw / "MANIFEST.csv").open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(("key", "size_bytes", "sha256"))
            writer.writerows(rows)
        return pins

    def test_frozen_contract(self):
        a10.verify_contract()
        with patch.object(a10, "PREREG_SHA", "bad"):
            with self.assertRaisesRegex(ValueError, "preregistration SHA"):
                a10.verify_contract()
        with patch.object(a10, "DEPENDENCIES", {"newi43.py": "bad"}):
            with self.assertRaisesRegex(ValueError, "dependency SHA"):
                a10.verify_contract()

    def test_combinations_and_trade_accounting(self):
        opens, closes, *_ = self.data
        result = self.result
        first = a10.FIRST_SIGNAL
        spy = a10.lane_t.SPY_IDX
        self.assertEqual(len(result["cells"]), 6)
        self.assertEqual(result["dates"][0], closes.index[first].date().isoformat())
        self.assertEqual(result["dates"][-1], "2018-10-26")
        orders = a10.sleeve_orders(closes, *self.data[2:])
        for name, (fee, lag) in a10.lane_t.SCENARIOS.items():
            with self.subTest(scenario=name):
                fill = first + lag
                prices = opens.iloc[:, spy]
                benchmark = result["benchmarks"][name]["daily_nav"]
                self.assertEqual(benchmark[:lag], [1.0] * lag)
                units = 1 / ((1 + fee) * prices.iloc[fill])
                self.assertAlmostEqual(benchmark[lag], units * closes.iloc[fill, spy])
                self.assertAlmostEqual(benchmark[-1], units * prices.iloc[-1] * (1 - fee))
                self.assertEqual(result["executions"][name]["first_fill"], result["dates"][lag])
                first_marks = [target[0] @ (closes.iloc[fill] / opens.iloc[fill]) / (1 + fee)
                               for _, target in orders]
                for cell, weights in zip(result["cells"], a10.SETTINGS, strict=True):
                    path = cell["paths"][name]
                    np.testing.assert_allclose(path["daily_nav"][:lag], 1)
                    self.assertAlmostEqual(path["daily_nav"][lag], np.dot(weights, first_marks))
                    self.assertAlmostEqual(path["net_return"], path["daily_nav"][-1] - 1)
                    for year in (2008, 2018):
                        self.assertAlmostEqual(
                            path["bear_relative"][year],
                            path["annual_return"][year] - result["benchmarks"][name]["annual_return"][year],
                        )
        self.assertNotEqual(result["cells"][0]["paths"]["base"]["daily_nav"],
                            result["cells"][0]["paths"]["cost_2x"]["daily_nav"])

    def test_prefix_invariance(self):
        opens, closes, vix, rates = (series.copy() for series in self.data)
        pivot = 800
        opens.iloc[pivot:, 0] *= 1.02
        closes.iloc[pivot:, a10.lane_t.SPY_IDX] *= 0.94
        vix.iloc[pivot:] += 0.21
        rates.iloc[pivot:] += 0.25
        altered = a10.evaluate(opens, closes, vix, rates)
        prefix = pivot - a10.FIRST_SIGNAL
        for before, after in zip(self.result["cells"], altered["cells"], strict=True):
            for name in before["paths"]:
                original_nav = before["paths"][name]["daily_nav"]
                changed_nav = after["paths"][name]["daily_nav"]
                np.testing.assert_array_equal(original_nav[:prefix], changed_nav[:prefix])
                self.assertNotEqual(original_nav[prefix:], changed_nav[prefix:])

    def test_half_year_and_defense_conditions(self):
        dates = pd.to_datetime(["2007-12-31", "2008-06-30", "2008-12-31", "2018-10-26"])
        benchmark = a10.path_summary(np.array([1.0, 1.2, 0.7, 1.1]), dates)
        improved = a10.compare(np.array([1.0, 1.1, 0.9, 1.5]), dates, benchmark)
        self.assertTrue(improved["defense_diagnostic_pass"])
        self.assertEqual(list(improved["half_year_positive_gain_share"]),
                         ["2007-H2", "2008-H1", "2008-H2", "2018-H2"])
        self.assertAlmostEqual(improved["max_half_year_positive_gain_share"], 6 / 7)
        self.assertFalse(a10.compare(np.array([1.0, 1.1, 0.9, 1.15]), dates,
                                     benchmark)["defense_diagnostic_pass"])

    def test_missing_and_zero_variance_signal(self):
        opens, closes, vix, rates = self.data
        missing = vix.copy()
        missing.iloc[200] = np.nan
        for values in (missing, vix * 0):
            with self.subTest(values=values.iloc[200]):
                with self.assertRaisesRegex(ValueError, "invalid NEWI-43 signal"):
                    a10.evaluate(opens, closes, values, rates)

    def test_physical_cutoff_and_bad_prices(self):
        panel = pd.DataFrame({"date": pd.to_datetime(["2018-10-26", "2018-10-29"]),
                              "ticker": ["SPY", "SPY"], "open": [1., 1.],
                              "close": [1., 1.], "adj_close": [1., 1.]})
        panel["date"] = panel["date"].astype("datetime64[ns]")
        buffer = pa.BufferOutputStream()
        pq.write_table(pa.Table.from_pandas(panel, preserve_index=False), buffer)
        with patch.object(a10.lane_t, "PANEL_ROWS", len(panel)):
            with self.assertRaisesRegex(ValueError, "post-cutoff"):
                a10.lane_t.read_train_panel(buffer.getvalue().to_pybytes())
        panel.loc[0, "open"] = 0
        with self.assertRaisesRegex(ValueError, "invalid ETF price"):
            a10.lane_t.aligned_prices(panel)

    def test_cli_manifest_and_no_overwrite(self):
        root = self.setup_workspace()
        raw = root / "raw"
        out = root / "a10_result.json"
        pins = self.synthetic_manifest(raw)
        with patch.object(a10, "INPUTS", pins), patch.object(
                a10, "load_inputs", return_value=(*self.data, {"synthetic": True})):
            args = ["--data-root", str(raw), "--out", str(out)]
            a10.main(args)
            original = out.read_bytes()
            report = json.loads(original)
            self.assertEqual(report["denominator_reserved"], 6)
            self.assertEqual(report["scope"], "TRAIN_ONLY_NOT_G")
            self.assertEqual(len(report["input_manifest"]), 3)
            self.assertEqual(sum(len(cell["paths"]) for cell in report["cells"]), 18)
            self.assertEqual(report["prereg_sha256"], a10.PREREG_SHA)
            with self.assertRaises(SystemExit):
                a10.main(args)
            self.assertEqual(out.read_bytes(), original)
            (raw / a10.KEYS[0]).write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "SHA mismatch"):
                a10.verify_inputs(raw)
            manifest = raw / "MANIFEST.csv"
            with manifest.open("a") as handle:
                handle.write(manifest.read_text().splitlines()[1] + "\n")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                a10.verify_inputs(raw)

    def test_path_guards(self):
        root = self.setup_workspace()
        path = root / "a10_link"
        path.symlink_to(root)
        with self.assertRaisesRegex(RuntimeError, "symlink"):
            a10.verify_inputs(path)
        with self.assertRaisesRegex(RuntimeError, "parent traversal"):
            a10.verify_inputs(root / "..")
        with patch.dict(os.environ, {"TRADING_DATA_DIR": ""}):
            with self.assertRaisesRegex(RuntimeError, "exactly equal"):
                a10.verify_inputs(root)


if __name__ == "__main__":
    unittest.main()
