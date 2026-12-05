"""Synthetic CLI, causality, accounting and holdout-block tests for Lane Q."""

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

import lane_n
import lane_q as runner
import newi23
import newi35
import newi43


class LaneQTests(unittest.TestCase):
    def test_cutoff_and_timestamp_violations_rejected_for_all_inputs(self):
        bad_cases = [
            ("post-cutoff", pd.to_datetime(["2018-10-26", "2018-10-29"]).as_unit("ns")),
            ("non-midnight", pd.to_datetime(["2018-10-25 00:00:00", "2018-10-25 12:00:00"]).as_unit("ns")),
            ("null-date", pd.to_datetime(["2018-10-25", pd.NaT]).as_unit("ns")),
        ]
        for key in lane_n.INPUTS:
            for label, dates in bad_cases:
                with self.subTest(key=key, case=label):
                    sink = pa.BufferOutputStream()
                    pq.write_table(pa.table({"date": dates}), sink)
                    with patch.dict(lane_n.INPUTS, {key: (0, "", 2)}):
                        with self.assertRaisesRegex(ValueError, "invalid or post-cutoff dates"):
                            runner.read_train(sink.getvalue(), key, [])

    def test_cboe_four_index_joint_availability_delayed_and_bounded(self):
        dates = pd.bdate_range("2018-01-02", periods=7)
        rows = []
        for idx in newi23.INDICES:
            rows.append({"date": dates[0], "index": idx, "close": 15.0})
        # On dates[2], omit VIX1Y so joint availability is broken.
        for idx in newi23.INDICES[:-1]:
            rows.append({"date": dates[2], "index": idx, "close": 25.0})
        cboe = pd.DataFrame(rows)
        aligned = runner.available_cboe(cboe, dates, newi23.INDICES)
        expected = [np.nan, 15.0, 15.0, 15.0, 15.0, np.nan, np.nan]
        for idx in newi23.INDICES:
            np.testing.assert_array_equal(aligned[idx].to_numpy(), expected)
        with self.assertRaisesRegex(ValueError, "duplicate Cboe"):
            runner.available_cboe(pd.concat([cboe, cboe]), dates, newi23.INDICES)
        bad = cboe.copy()
        bad.loc[0, "close"] = 0.0
        with self.assertRaisesRegex(ValueError, "invalid Cboe"):
            runner.available_cboe(bad, dates, newi23.INDICES)

    def test_treasury_10y_availability_and_error_checks(self):
        dates = pd.bdate_range("2018-01-02", periods=7)
        # Unsorted dates and negative finite yield must be handled cleanly.
        frame = pd.DataFrame({"date": [dates[2], dates[0], dates[1]], "10_yr": [np.nan, -0.25, np.nan]})
        y10 = runner.available_treasury_series(frame, dates, "10_yr")
        np.testing.assert_array_equal(y10.to_numpy(), [np.nan, -0.25, -0.25, -0.25, -0.25, np.nan, np.nan])
        with self.assertRaisesRegex(ValueError, "duplicate Treasury"):
            runner.available_treasury_series(pd.concat([frame, frame]), dates, "10_yr")
        with self.assertRaisesRegex(ValueError, "missing Treasury column"):
            runner.available_treasury_series(frame, dates, "2_yr")
        bad = frame.copy()
        bad.loc[1, "10_yr"] = np.inf
        with self.assertRaisesRegex(ValueError, "non-finite Treasury"):
            runner.available_treasury_series(bad, dates, "10_yr")

    def test_newi23_quadrant_boundaries_and_missing_abort(self):
        dates = pd.bdate_range("2018-01-02", periods=4)
        front = pd.Series([0.99, 1.00, 0.99, 1.00], index=dates)
        back = pd.Series([0.99, 0.99, 1.00, 1.00], index=dates)
        weights = newi23.targets(front, back, np.arange(4), 1.00, 1.00)
        np.testing.assert_allclose(weights[0], newi23.W_CALM)
        np.testing.assert_allclose(weights[1], newi23.W_FRONT_PANIC)
        np.testing.assert_allclose(weights[2], newi23.W_BACK_STRESS)
        np.testing.assert_allclose(weights[3], newi23.W_SYSTEMIC)
        np.testing.assert_allclose(weights.sum(axis=1), 1.0)
        front_nan = front.copy()
        front_nan.iloc[2] = np.nan
        with self.assertRaisesRegex(ValueError, "missing or invalid NEWI-23"):
            newi23.targets(front_nan, back, np.arange(4), 1.00, 1.00)

    def test_newi43_continuous_weights_sigmoid_stability_and_abort(self):
        dates = pd.bdate_range("2017-01-02", periods=90)
        rng = np.random.default_rng(7)
        log_vix = pd.Series(rng.normal(2.7, 0.2, len(dates)), index=dates)
        dy20 = pd.Series(rng.normal(0.0, 0.3, len(dates)), index=dates)
        days = np.array([70, 75, 80])
        weights = newi43.targets(log_vix, dy20, days, 63, 1.5)
        np.testing.assert_allclose(weights.sum(axis=1), 1.0)
        np.testing.assert_allclose(weights[:, newi43.IDX_SPY], 0.60)
        np.testing.assert_allclose(weights[:, newi43.IDX_TLT], weights[:, newi43.IDX_GLD])
        self.assertTrue((weights[:, newi43.IDX_QQQ] > 0).all() and (weights[:, newi43.IDX_QQQ] < 0.40).all())
        # Verify exact reference formula and risk-off sign direction (higher VIX/rate -> less QQQ, more TLT/GLD).
        d0 = days[0]
        lv_win = log_vix.iloc[d0 - 62:d0 + 1].to_numpy()
        dy_win = dy20.iloc[d0 - 62:d0 + 1].to_numpy()
        zv = (lv_win[-1] - lv_win.mean()) / lv_win.std(ddof=1)
        zr = (dy_win[-1] - dy_win.mean()) / dy_win.std(ddof=1)
        expected_alpha = 1.0 / (1.0 + np.exp(-1.5 * (-0.5 * (zv + zr))))
        self.assertAlmostEqual(weights[0, newi43.IDX_QQQ], 0.40 * expected_alpha, places=12)
        self.assertAlmostEqual(weights[0, newi43.IDX_TLT], 0.20 * (1.0 - expected_alpha), places=12)
        spiked_vix = log_vix.copy()
        spiked_vix.iloc[d0] += 1.0
        w_spiked_vix = newi43.targets(spiked_vix, dy20, days, 63, 1.5)
        self.assertLess(w_spiked_vix[0, newi43.IDX_QQQ], weights[0, newi43.IDX_QQQ])
        self.assertGreater(w_spiked_vix[0, newi43.IDX_TLT], weights[0, newi43.IDX_TLT])
        spiked_rate = dy20.copy()
        spiked_rate.iloc[d0] += 1.0
        w_spiked_rate = newi43.targets(log_vix, spiked_rate, days, 63, 1.5)
        self.assertLess(w_spiked_rate[0, newi43.IDX_QQQ], weights[0, newi43.IDX_QQQ])
        self.assertGreater(w_spiked_rate[0, newi43.IDX_GLD], weights[0, newi43.IDX_GLD])
        # Verify numerically stable sigmoid on extreme inputs.
        extremes = newi43._sigmoid(np.array([-1000.0, 0.0, 1000.0]))
        np.testing.assert_allclose(extremes, [0.0, 0.5, 1.0])
        # Zero std inside rolling window must abort.
        flat = pd.Series(1.0, index=dates)
        with self.assertRaisesRegex(ValueError, "missing or invalid NEWI-43"):
            newi43.targets(flat, dy20, days, 63, 1.0)
        # Missing value inside rolling window must abort.
        gapped = dy20.copy()
        gapped.iloc[40] = np.nan
        with self.assertRaisesRegex(ValueError, "missing or invalid NEWI-43"):
            newi43.targets(log_vix, gapped, days, 63, 1.0)

    def test_future_mutation_preserves_targets_and_nav_prefixes(self):
        rng = np.random.default_rng(123)
        count, boundary = 360, 310
        dates = pd.bdate_range("2016-01-04", periods=count)
        closes = pd.DataFrame(rng.uniform(90, 110, (count, 11)), dates, newi35.SYMBOLS)
        front = pd.Series(rng.uniform(0.85, 1.20, count), dates)
        back = pd.Series(rng.uniform(0.85, 1.15, count), dates)
        log_vix = pd.Series(np.log(rng.uniform(11, 35, count)), dates)
        dy20 = pd.Series(rng.normal(0.0, 0.25, count), dates)

        rev_closes = closes.copy()
        rev_front = front.copy()
        rev_back = back.copy()
        rev_log_vix = log_vix.copy()
        rev_dy20 = dy20.copy()
        rev_closes.iloc[boundary:] *= 2.5
        rev_front.iloc[boundary:] = 2.0
        rev_back.iloc[boundary:] = 2.0
        rev_log_vix.iloc[boundary:] += 3.0
        rev_dy20.iloc[boundary:] -= 5.0

        days_23 = np.arange(5, count - 2, 5)
        days_43 = np.arange(272, count - 2, 5)
        cases = [
            (days_23,
             newi23.targets(front, back, days_23, 1.00, 0.96),
             newi23.targets(rev_front, rev_back, days_23, 1.00, 0.96)),
            (days_43,
             newi43.targets(log_vix, dy20, days_43, 126, 1.5),
             newi43.targets(rev_log_vix, rev_dy20, days_43, 126, 1.5)),
        ]
        for days, before, after in cases:
            np.testing.assert_array_equal(before[days < boundary], after[days < boundary])
            for lag in (1, 2):
                old_nav = runner.simulate(closes.to_numpy(), closes.to_numpy(), days, before, 0.001, lag)[0]
                new_nav = runner.simulate(rev_closes.to_numpy(), rev_closes.to_numpy(), days, after, 0.001, lag)[0]
                np.testing.assert_array_equal(old_nav[:boundary], new_nav[:boundary])

    def test_cli_synthetic_v3_manifest_and_both_grids(self):
        rng = np.random.default_rng(43)
        calendar = newi35.xcals.get_calendar("XNYS", start=newi35.START, end=runner.CUTOFF)
        dates = calendar.sessions_in_range(newi35.START, runner.CUTOFF)
        prices = rng.uniform(90, 110, len(dates) * 11)
        cboe_rows = pd.DataFrame({
            "date": dates.repeat(len(newi23.INDICES)),
            "index": list(newi23.INDICES) * len(dates),
            "close": rng.uniform(12, 35, len(dates) * len(newi23.INDICES)),
        })
        tsy_rows = pd.DataFrame({
            "date": dates,
            "10_yr": 2.5 + np.cumsum(rng.normal(0.0, 0.05, len(dates))),
        })
        fixtures = {
            newi35.KEY: pd.DataFrame({
                "date": dates.repeat(11),
                "ticker": list(newi35.SYMBOLS) * len(dates),
                "open": prices, "close": prices, "adj_close": prices,
            }),
            runner.CBOE: cboe_rows,
            runner.TREASURY: tsy_rows,
        }
        with TemporaryDirectory(dir=runner.data_path(Path("tmp"))) as temp:
            root = Path(temp) / "raw"
            specs = {}
            lines = ["key,size_bytes,sha256"]
            for key, frame in fixtures.items():
                path = root / key
                path.parent.mkdir(parents=True, exist_ok=True)
                frame.to_parquet(path, index=False)
                size = path.stat().st_size
                checksum = sha256(path.read_bytes()).hexdigest()
                specs[key] = (size, checksum, len(frame))
                lines.append(f"raw/{key},{size},{checksum}")
            manifest = root / "MANIFEST.csv"
            lines.extend(f"raw/unused/{i},0,unused" for i in range(runner.MANIFEST_KEYS - len(specs)))
            manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with patch.dict(lane_n.INPUTS, specs):
                for family, extra, run_fn, count, axis_keys, expect_2008 in (
                    ("23", (runner.CBOE,), newi23.run, 16, ("front_threshold", "back_threshold"), False),
                    ("43", (runner.CBOE, runner.TREASURY), newi43.run, 12, ("lookback", "steepness"), True),
                ):
                    out = root.parent / f"newi{family}.json"
                    args = [f"newi{family}.py", "--data-root", str(root), "--out", str(out)]
                    with patch.object(sys, "argv", args):
                        runner.main(family, extra, run_fn)
                        # Overwrite existing output must be rejected.
                        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                            runner.main(family, extra, run_fn)
                        self.assertEqual(exc.exception.code, 2)
                    report = json.loads(out.read_text(encoding="utf-8"))
                    self.assertEqual(report["family"], f"NEWI-{family}")
                    self.assertEqual(report["scope"], "TRAIN_ONLY_NOT_G")
                    self.assertEqual(report["train_cutoff"], "2018-10-26")
                    self.assertEqual(len(report["cells"]), count)
                    self.assertTrue(all(len(cell["paths"]) == 3 for cell in report["cells"]))
                    self.assertTrue(all(axis_keys[0] in cell and axis_keys[1] in cell for cell in report["cells"]))
                    self.assertEqual(len(report["input_manifest"]), len(extra) + 1)
                    self.assertEqual(max(report["winner_base_daily_nav"]), "2018-10-26")
                    bear = report["cells"][0]["paths"]["base"]["bear_relative"]
                    self.assertIsNotNone(bear["2018"])
                    if expect_2008:
                        self.assertIsNotNone(bear["2008"])
                    else:
                        self.assertIsNone(bear["2008"])
                # Tampered file must fail verification.
                with (root / runner.TREASURY).open("ab") as handle:
                    handle.write(b"tamper")
                runner.verify_inputs(root, (newi35.KEY, runner.CBOE))
                with self.assertRaises(ValueError):
                    runner.verify_inputs(root, (runner.TREASURY,))
                # Duplicate manifest key must fail verification.
                manifest.write_text("\n".join(lines[:-1] + [lines[-2]]) + "\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "duplicate manifest"):
                    runner.verify_inputs(root, (newi35.KEY,))
                # Wrong document hash must fail check_documents.
                with patch.dict(runner.DOCUMENTS, {"23": "0" * 64}):
                    with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                        runner.check_documents("23")

    def test_raw_macro_mutation_and_delay_liquidation_boundary(self):
        rng = np.random.default_rng(77)
        count, boundary = 360, 310
        dates = pd.bdate_range("2016-01-04", periods=count)
        raw_cboe = pd.DataFrame({
            "date": dates.repeat(len(newi23.INDICES)),
            "index": list(newi23.INDICES) * count,
            "close": rng.uniform(12, 35, count * len(newi23.INDICES)),
        })
        raw_tsy = pd.DataFrame({
            "date": dates,
            "10_yr": 2.5 + np.cumsum(rng.normal(0.0, 0.05, count)),
        })
        rev_cboe = raw_cboe.copy()
        rev_cboe.loc[rev_cboe["date"] >= dates[boundary], "close"] *= 3.0
        rev_tsy = raw_tsy.copy()
        rev_tsy.loc[rev_tsy["date"] >= dates[boundary], "10_yr"] += 5.0

        days_23 = np.arange(5, count - 2, 5)
        days_43 = np.arange(272, count - 2, 5)

        pub0 = runner.available_cboe(raw_cboe, dates, newi23.INDICES)
        pub1 = runner.available_cboe(rev_cboe, dates, newi23.INDICES)
        w23_0 = newi23.targets(pub0["VIX9D"] / pub0["VIX"], pub0["VIX3M"] / pub0["VIX1Y"], days_23, 1.0, 0.96)
        w23_1 = newi23.targets(pub1["VIX9D"] / pub1["VIX"], pub1["VIX3M"] / pub1["VIX1Y"], days_23, 1.0, 0.96)
        # Because available_cboe shifts by 1 session, even day == boundary is invariant.
        np.testing.assert_array_equal(w23_0[days_23 <= boundary], w23_1[days_23 <= boundary])

        y0 = runner.available_treasury_series(raw_tsy, dates, "10_yr")
        y1 = runner.available_treasury_series(rev_tsy, dates, "10_yr")
        w43_0 = newi43.targets(np.log(pub0["VIX"]), y0.diff(20), days_43, 126, 1.5)
        w43_1 = newi43.targets(np.log(pub1["VIX"]), y1.diff(20), days_43, 126, 1.5)
        np.testing.assert_array_equal(w43_0[days_43 <= boundary], w43_1[days_43 <= boundary])

        # Delay order scheduled at or after forced liquidation (final=9) must be skipped.
        ones = np.ones((10, 11))
        eye2 = np.eye(11)[[0, 1]]
        self.assertEqual(runner.simulate(ones, ones, [1, 7], eye2, 0.001, 2)[2], 0)

    def test_invalid_environment_and_path_escape_rejected(self):
        with patch.dict("os.environ", {"TRADING_DATA_DIR": ""}):
            with self.assertRaises(ValueError):
                runner.data_path(Path("tmp"))
        with self.assertRaises((RuntimeError, ValueError)):
            runner.data_path(Path("../escape.json"))
        with TemporaryDirectory(dir=runner.data_path(Path("tmp"))) as temp:
            root = Path(temp) / "raw"
            root.mkdir()
            for bad_out in (root / "inside.json", Path(temp) / "bad.txt"):
                with patch.object(sys, "argv", ["newi23.py", "--data-root", str(root), "--out", str(bad_out)]):
                    with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                        runner.main("23", (runner.CBOE,), newi23.run)
                    self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
