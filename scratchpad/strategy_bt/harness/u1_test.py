"""Synthetic regression tests for bounded input, history and cost accounting."""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow as pa

import u1_data as D
from u1_run import N


class U1Tests(unittest.TestCase):
    def test_reject_cutoff_before_io(self):
        with patch.object(D, "require_td_root", side_effect=AssertionError("touched path")):
            with self.assertRaises(D.HoldoutBoundaryError):
                D.load_treasury_curve(pd.Timestamp("2018-10-27"))
            with self.assertRaises(D.HoldoutBoundaryError):
                D.load_cot_history(D.TRAIN_CUTOFF)
            with self.assertRaises(D.HoldoutBoundaryError):
                D.load_fred_macro(cutoff=pd.NaT)

    def test_reject_path_traversal(self):
        with self.assertRaises(RuntimeError):
            D.safe_data_path(D.EXPECTED_DATA_DIR / ".." / "outside.parquet")
        with patch.dict(D.os.environ, {"TRADING_DATA_DIR": ""}):
            with self.assertRaises(ValueError):
                D.require_td_root()

    def test_arrow_date_filter_and_postcondition(self):
        path = D.EXPECTED_DATA_DIR / "synthetic_u1_unwritten.parquet"
        cutoff = pd.Timestamp("2004-11-18")
        table = pa.table({"date": [cutoff], "value": [1.0]})
        with (
            patch.object(D, "_parquet_date_filter_value", return_value=cutoff),
            patch.object(D.pq, "read_table", return_value=table) as read,
            patch.object(D, "safe_data_path") as safe_path,
        ):
            safe_path.return_value.stat.return_value.st_size = 1
            frame, _ = D._read_parquet_cut(path.name, ["date", "value"], cutoff=cutoff)
            self.assertEqual(frame["value"].tolist(), [1.0])
            self.assertEqual(read.call_args.kwargs["filters"], [("date", "<=", cutoff)])
            read.return_value = pa.table({"date": [cutoff + pd.Timedelta(days=1)], "value": [2.0]})
            with self.assertRaises(D.HoldoutBoundaryError):
                D._read_parquet_cut(path.name, ["date", "value"], cutoff=cutoff)

    def test_bond_direction_splice_and_causality(self):
        idx = pd.bdate_range("1994-01-03", periods=15, name="date")
        curve = pd.DataFrame(5.0, index=idx, columns=D.TREASURY_COLS)
        curve.loc[idx[4]:, "20_yr"] = 8.0
        curve.loc[idx[:4], "20_yr"] = np.nan
        nav, qa = D.build_synthetic_bonds(curve, idx)
        self.assertEqual(qa["tlt_days_both_20_30"], 10)
        self.assertLess(abs(nav["TLT"].pct_change().iloc[4]), 0.001)
        changed = curve.copy()
        changed.loc[idx[9]:, ["7_yr", "10_yr"]] += 1.0
        changed_nav, _ = D.build_synthetic_bonds(changed, idx)
        pd.testing.assert_frame_equal(nav.iloc[:9], changed_nav.iloc[:9])
        self.assertLess(changed_nav["IEF"].pct_change().iloc[9], -0.05)

    def test_equity_join_uses_actual_open_and_has_no_backward_scaling(self):
        idx = pd.bdate_range("1993-01-27", periods=4)
        proxy = pd.DataFrame({"open": [98, 99], "close": [99, 100], "adj_close": [99, 100]}, index=idx[:2])
        etf = pd.DataFrame({"open": [50, 53], "close": [52, 54], "adj_close": [26, 27]}, index=idx[2:])
        op, cl = D.make_equity_chain(proxy, etf, idx)
        self.assertEqual(op.iloc[2], 100)
        self.assertEqual(cl.iloc[2], 104)
        self.assertEqual(cl.iloc[0], 99)

    def test_cot_release_alignment_and_frozen_nav_parity(self):
        dates = pd.bdate_range("1994-01-03", periods=12)
        table = pd.DataFrame({"as_of_date": dates[[1, 6]], "release_date": dates[[4, 9]]})
        a = D.align_cot_feature_pit(table, pd.Series([1.0, 2.0]), dates)
        b = D.align_cot_feature_pit(table, pd.Series([1.0, 999.0]), dates)
        np.testing.assert_array_equal(a[:9], b[:9])
        self.assertEqual(a[9], 2.0)
        prices = np.arange(1., 25.).reshape(12, 2)
        targets = np.array([[1., 0.], [0., 1.]])
        days = np.array([1, 6])
        for fee, lag in D.L.SCENARIOS.values():
            ref = D.L.simulate(prices, prices, days, targets, fee, lag)
            fast = N.simulate_fast(prices, prices, days, targets, fee, lag)
            np.testing.assert_allclose(ref[0], fast[0], atol=1e-12, rtol=0)
            self.assertEqual(ref[1], fast[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
