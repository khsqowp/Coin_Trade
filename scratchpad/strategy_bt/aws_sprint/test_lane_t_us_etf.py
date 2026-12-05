"""Synthetic CLI, causality, accounting, QA and security tests for Lane T."""

from contextlib import redirect_stderr
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import lane_t_us_etf as runner


def _make_synthetic_prices(dates: pd.DatetimeIndex, seed: int = 7):
    rng = np.random.default_rng(seed)
    n, m = len(dates), len(runner.SYMBOLS)
    log_rets = rng.normal(0.0003, 0.012, (n, m))
    adj_c = 100.0 * np.exp(np.cumsum(log_rets, axis=0))
    raw_c = adj_c * 1.15
    raw_o = raw_c * np.exp(rng.normal(0.0, 0.004, (n, m)))
    adj_o = raw_o * (adj_c / raw_c)
    cols = list(runner.SYMBOLS)
    return (
        pd.DataFrame(raw_o, index=dates, columns=cols),
        pd.DataFrame(raw_c, index=dates, columns=cols),
        pd.DataFrame(adj_o, index=dates, columns=cols),
        pd.DataFrame(adj_c, index=dates, columns=cols),
    )


class LaneTTests(unittest.TestCase):
    def test_waterfill_cap_uncapped_single_and_cascading(self):
        # Uncapped: raw [1, 1, 1, 1] -> [0.25]*4 under cap 0.40
        w0 = runner.waterfill_cap(np.array([1.0, 1.0, 1.0, 1.0]), 0.40)
        np.testing.assert_allclose(w0, [0.25, 0.25, 0.25, 0.25], atol=1e-12)
        # Single bucket capped: raw [10, 1, 1, 1], cap 0.40 -> [0.40, 0.20, 0.20, 0.20]
        w1 = runner.waterfill_cap(np.array([10.0, 1.0, 1.0, 1.0]), 0.40)
        np.testing.assert_allclose(w1, [0.40, 0.20, 0.20, 0.20], atol=1e-12)
        # Cascading 2-bucket cap: raw [100, 10, 1, 1], cap 0.40 -> [0.40, 0.40, 0.10, 0.10]
        w2 = runner.waterfill_cap(np.array([100.0, 10.0, 1.0, 1.0]), 0.40)
        np.testing.assert_allclose(w2, [0.40, 0.40, 0.10, 0.10], atol=1e-12)
        # Infeasible cap must fail
        with self.assertRaisesRegex(ValueError, "infeasible"):
            runner.waterfill_cap(np.array([1.0, 1.0, 1.0, 1.0]), 0.20)

    def test_newi36_exact_formula_cap_and_unused_zero(self):
        dates = pd.bdate_range("2015-01-02", periods=300)
        _, _, _, adj_c = _make_synthetic_prices(dates, seed=11)
        days = np.array([260, 270])
        cap = 0.40
        w = runner.targets_newi36(adj_c, days, trend_lookback=126, bucket_cap=cap)
        np.testing.assert_allclose(w.sum(axis=1), 1.0, atol=1e-12)
        # Unused 5 approved ETFs must stay strictly 0
        used = {s for b in runner.NEWI36_BUCKETS for s in b}
        for i, sym in enumerate(runner.SYMBOLS):
            if sym not in used:
                np.testing.assert_array_equal(w[:, i], 0.0)
        # Bucket sums must respect cap
        for b_idx in runner.NEWI36_BUCKET_IDX:
            self.assertTrue((w[:, b_idx].sum(axis=1) <= cap + 1e-12).all())
        # Independent hand verification on days[0]
        t = days[0]
        cl = adj_c.to_numpy(dtype=float)
        ret = cl[1:] / cl[:-1] - 1.0
        win = ret[t - 63:t]  # ret[s] corresponds to cl[s+1]/cl[s]-1, so t-62..t is ret[t-63:t]
        raw_scores, us = [], []
        for idx in runner.NEWI36_BUCKET_IDX:
            vols = np.std(win[:, idx], axis=0, ddof=1)
            u = (1.0 / vols) / (1.0 / vols).sum()
            us.append(u)
            sb = float(np.std(win[:, idx] @ u, ddof=1))
            mb = float(u @ (cl[t, idx] / cl[t - 126, idx] - 1.0))
            raw_scores.append((1.5 if mb > 0 else 0.5) / sb)
        bw = runner.waterfill_cap(np.array(raw_scores), cap)
        expected = np.zeros(len(runner.SYMBOLS))
        for b_i, idx in enumerate(runner.NEWI36_BUCKET_IDX):
            expected[list(idx)] = bw[b_i] * us[b_i]
        np.testing.assert_allclose(w[0], expected, atol=1e-12)
        # Flat series (vol == 0) must fail closed
        flat_c = adj_c.copy()
        flat_c["GLD"] = 100.0
        with self.assertRaisesRegex(ValueError, "NEWI-36"):
            runner.targets_newi36(flat_c, days, 126, 0.40)

    def test_newi09_exact_midrank_percentile_softmax_and_abort(self):
        dates = pd.bdate_range("2015-01-02", periods=340)
        _, _, _, adj_c = _make_synthetic_prices(dates, seed=19)
        days = np.array([311, 321])
        w = runner.targets_newi09(adj_c, days, vol_window=20, tau=4.0)
        np.testing.assert_allclose(w.sum(axis=1), 1.0, atol=1e-12)
        self.assertTrue((w > 0).all())
        # Independent reference calculation for days[0]
        t = days[0]
        rv = adj_c.pct_change(fill_method=None).rolling(20).std(ddof=1).to_numpy()
        win = rv[t - 251:t + 1]
        cur = win[-1]
        pct = ((win < cur).sum(axis=0) + 0.5 * (win == cur).sum(axis=0)) / 252.0
        z = -4.0 * pct
        z -= z.max()
        expected = np.exp(z) / np.exp(z).sum()
        np.testing.assert_allclose(w[0], expected, atol=1e-12)
        # Higher tau must increase concentration (higher max weight)
        w_low = runner.targets_newi09(adj_c, days, vol_window=20, tau=1.0)
        self.assertGreater(w[0].max(), w_low[0].max())
        # Constant asset (vol == 0) must abort
        flat_c = adj_c.copy()
        flat_c["SPY"] = 50.0
        with self.assertRaisesRegex(ValueError, "NEWI-09"):
            runner.targets_newi09(flat_c, days, vol_window=20, tau=2.0)

    def test_newi12_exact_onid_tiebreak_and_corporate_action_invariance(self):
        dates = pd.bdate_range("2016-01-04", periods=100)
        raw_o, raw_c, _, adj_c = _make_synthetic_prices(dates, seed=29)
        days = np.array([60, 75])
        w = runner.targets_newi12(raw_o, raw_c, adj_c, days, lookback=30)
        np.testing.assert_allclose(w.sum(axis=1), 1.0, atol=1e-12)
        for row in w:
            self.assertEqual(int((row > 0).sum()), 3)
            np.testing.assert_allclose(row[row > 0], 1.0 / 3.0, atol=1e-12)
        # Independent verification on days[0]
        t = days[0]
        r_tot = np.log(adj_c.to_numpy()[1:] / adj_c.to_numpy()[:-1])
        r_id = np.log(raw_c.to_numpy()[1:] / raw_o.to_numpy()[1:])
        spread = r_tot - 2.0 * r_id
        # days[0]=60 -> indices s=31..60 in price -> indices 30..59 in r_tot
        score = spread[t - 30:t].sum(axis=0)
        top3 = np.argsort(-score, kind="stable")[:3]
        expected = np.zeros(len(runner.SYMBOLS))
        expected[top3] = 1.0 / 3.0
        np.testing.assert_allclose(w[0], expected, atol=1e-12)
        # Deterministic alphabetical tie-break when all 11 scores are identical
        ones = pd.DataFrame(100.0, index=dates, columns=list(runner.SYMBOLS))
        w_tie = runner.targets_newi12(ones, ones, ones, np.array([60]), lookback=20)
        expected_tie = np.zeros(len(runner.SYMBOLS))
        expected_tie[:3] = 1.0 / 3.0  # DIA, EEM, EFA
        np.testing.assert_allclose(w_tie[0], expected_tie, atol=1e-12)
        # Corporate-action invariance: future split/dividend adjustment on [:u] leaves signals < u invariant
        u = 80
        raw_o_ca, raw_c_ca, adj_c_ca = raw_o.copy(), raw_c.copy(), adj_c.copy()
        adj_c_ca.iloc[:u] *= 0.85  # backward dividend adjustment factor
        raw_o_ca.iloc[:u] *= 2.0   # 2-for-1 split affecting raw open/close equally
        raw_c_ca.iloc[:u] *= 2.0
        w_ca = runner.targets_newi12(raw_o_ca, raw_c_ca, adj_c_ca, days, lookback=30)
        np.testing.assert_allclose(w, w_ca, atol=1e-14)

    def test_future_mutation_preserves_targets_and_nav_prefixes_all_three_families(self):
        count, boundary = 400, 355
        dates = pd.bdate_range("2015-01-02", periods=count)
        raw_o, raw_c, adj_o, adj_c = _make_synthetic_prices(dates, seed=41)
        rev_ro, rev_rc, rev_ao, rev_ac = raw_o.copy(), raw_c.copy(), adj_o.copy(), adj_c.copy()
        rev_ro.iloc[boundary:] *= 2.3
        rev_rc.iloc[boundary:] *= 2.7
        rev_ac.iloc[boundary:] *= 2.7
        rev_ao.iloc[boundary:] = rev_ro.iloc[boundary:] * (rev_ac.iloc[boundary:] / rev_rc.iloc[boundary:])

        days36 = np.arange(252, count - 2, 10)
        days09 = np.arange(311, count - 2, 10)
        days12 = np.arange(60, count - 2, 15)
        cases = [
            ("NEWI-36", days36,
             runner.targets_newi36(adj_c, days36, 126, 0.45),
             runner.targets_newi36(rev_ac, days36, 126, 0.45)),
            ("NEWI-09", days09,
             runner.targets_newi09(adj_c, days09, 20, 4.0),
             runner.targets_newi09(rev_ac, days09, 20, 4.0)),
            ("NEWI-12", days12,
             runner.targets_newi12(raw_o, raw_c, adj_c, days12, 30),
             runner.targets_newi12(rev_ro, rev_rc, rev_ac, days12, 30)),
        ]
        op0, cl0 = adj_o.to_numpy(), adj_c.to_numpy()
        op1, cl1 = rev_ao.to_numpy(), rev_ac.to_numpy()
        for name, days, w0, w1 in cases:
            with self.subTest(family=name):
                np.testing.assert_array_equal(w0[days < boundary], w1[days < boundary])
                for lag in (1, 2):
                    nav0 = runner.simulate(op0, cl0, days, w0, 0.001, lag)[0]
                    nav1 = runner.simulate(op1, cl1, days, w1, 0.001, lag)[0]
                    np.testing.assert_array_equal(nav0[:boundary], nav1[:boundary])

    def test_accounting_rebalance_delay_boundary_and_negative_gain_summary(self):
        # Verify fixed-point deductive cost equation directly
        current = np.array([0.7, 0.3] + [0.0] * 9)
        target = np.array([0.2, 0.8] + [0.0] * 9)
        fee = 0.002
        desired, traded = runner.rebalance(current, target, fee)
        self.assertAlmostEqual(
            desired.sum(), current.sum() - fee * np.abs(desired - current).sum(), places=12,
        )
        self.assertAlmostEqual(traded, np.abs(desired - current).sum() / current.sum(), places=12)
        np.testing.assert_allclose(desired / desired.sum(), target, atol=1e-12)
        # Delay order scheduled at or after forced liquidation (final=9) must be skipped
        ones = np.ones((10, len(runner.SYMBOLS)))
        eye2 = np.eye(len(runner.SYMBOLS))[[0, 1]]
        _, first, reallocs, _ = runner.simulate(ones, ones, np.array([1, 7]), eye2, 0.001, lag=2)
        self.assertEqual(first, 3)
        self.assertEqual(reallocs, 0)
        # Strictly declining NAV yields None for annual positive gain share (no NaN)
        dates = pd.bdate_range("2017-01-02", periods=300)
        declining = np.linspace(1.0, 0.7, len(dates))
        summary = runner.summarize(declining, dates)
        self.assertIsNone(summary["annual_positive_gain_share"])
        self.assertIsNone(summary["max_annual_positive_gain_share"])

    def test_cutoff_timestamp_price_and_zero_vol_qa_fail_closed(self):
        bad_dates = [
            ("post-cutoff", pd.to_datetime(["2018-10-26", "2018-10-29"]).as_unit("ns")),
            ("non-midnight", pd.to_datetime(["2018-10-25 00:00:00", "2018-10-25 12:00:00"]).as_unit("ns")),
            ("null-date", pd.to_datetime(["2018-10-25", pd.NaT]).as_unit("ns")),
        ]
        for label, dates in bad_dates:
            with self.subTest(case=label):
                sink = pa.BufferOutputStream()
                tbl = pa.table({
                    "date": dates, "ticker": ["SPY", "SPY"],
                    "open": [1.0, 1.0], "close": [1.0, 1.0], "adj_close": [1.0, 1.0],
                })
                pq.write_table(tbl, sink)
                with patch.object(runner, "PANEL_ROWS", 2):
                    with self.assertRaisesRegex(ValueError, "post-cutoff|null"):
                        runner.read_train_panel(sink.getvalue().to_pybytes())
        # Non-positive / NaN / inf / duplicate price checks
        cal = runner.xcals.get_calendar("XNYS", start=runner.START, end=runner.CUTOFF)
        sessions = cal.sessions_in_range(runner.START, runner.CUTOFF)
        rng = np.random.default_rng(55)
        n = len(sessions) * len(runner.SYMBOLS)
        base_prices = rng.uniform(50.0, 150.0, n)
        base_df = pd.DataFrame({
            "date": sessions.repeat(len(runner.SYMBOLS)),
            "ticker": list(runner.SYMBOLS) * len(sessions),
            "open": base_prices, "close": base_prices, "adj_close": base_prices,
        })
        for col, val in (("open", 0.0), ("close", -1.0), ("adj_close", np.nan), ("open", np.inf)):
            bad = base_df.copy()
            bad.loc[5, col] = val
            with self.assertRaisesRegex(ValueError, "invalid ETF price"):
                runner.aligned_prices(bad)
        # Constant price series triggers zero_vol_windows fail-closed
        const_df = base_df.copy()
        const_df.loc[const_df["ticker"] == "GLD", ["open", "close", "adj_close"]] = 100.0
        with self.assertRaisesRegex(ValueError, "volatility window"):
            runner.aligned_prices(const_df)

    def test_cli_end_to_end_synthetic_manifest_symlink_and_guards(self):
        cal = runner.xcals.get_calendar("XNYS", start=runner.START, end=runner.CUTOFF)
        dates = cal.sessions_in_range(runner.START, runner.CUTOFF)
        raw_o, raw_c, _, adj_c = _make_synthetic_prices(dates, seed=99)
        panel = pd.DataFrame({
            "date": np.repeat(dates.to_numpy(), len(runner.SYMBOLS)),
            "ticker": list(runner.SYMBOLS) * len(dates),
            "open": raw_o.to_numpy().ravel(),
            "close": raw_c.to_numpy().ravel(),
            "adj_close": adj_c.to_numpy().ravel(),
        })
        tmp_parent = runner.data_path(Path("tmp"))
        tmp_parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=tmp_parent) as temp:
            root = Path(temp) / "raw"
            p_path = root / runner.KEY
            p_path.parent.mkdir(parents=True, exist_ok=True)
            panel.to_parquet(p_path, index=False)
            size = p_path.stat().st_size
            checksum = sha256(p_path.read_bytes()).hexdigest()
            manifest = root / "MANIFEST.csv"
            manifest.write_text(
                f"key,size_bytes,sha256\nraw/{runner.KEY},{size},{checksum}\n",
                encoding="utf-8",
            )
            out = Path(temp) / "lane_t_out.json"
            with patch.object(runner, "PANEL_BYTES", size), \
                    patch.object(runner, "PANEL_SHA", checksum), \
                    patch.object(runner, "PANEL_ROWS", len(panel)):
                runner.main(["--data-root", str(root), "--out", str(out)])
                # Overwrite existing output rejected
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                    runner.main(["--data-root", str(root), "--out", str(out)])
                self.assertEqual(exc.exception.code, 2)
                report = json.loads(out.read_text(encoding="utf-8"))
                self.assertEqual(report["lane"], "T")
                self.assertEqual(report["scope"], "TRAIN_ONLY_NOT_G")
                self.assertEqual(report["prereg_sha256"], runner.FROZEN_SHA)
                self.assertEqual(report["denominator_reserved"], 44)
                self.assertEqual(report["data_quality"]["null_or_nonpositive_prices"], 0)
                self.assertTrue(all(v == 0 for v in report["data_quality"]["zero_vol_windows"].values()))
                for fam, count in (("NEWI-36", 12), ("NEWI-09", 16), ("NEWI-12", 16)):
                    fobj = report["families"][fam]
                    self.assertEqual(fobj["settings"], count)
                    self.assertEqual(len(fobj["cells"]), count)
                    self.assertEqual(max(fobj["winner_base_daily_nav"]), "2018-10-26")
                    bear = fobj["cells"][0]["paths"]["base"]["bear_relative"]
                    self.assertIsNotNone(bear["2008"])
                    self.assertIsNotNone(bear["2018"])
                # Symlink parquet rejected by both data_path guard and read_regular O_NOFOLLOW
                real_copy = Path(temp) / "real.parquet"
                p_path.rename(real_copy)
                os.symlink(real_copy, p_path)
                with self.assertRaises((OSError, RuntimeError, ValueError)):
                    runner.verify_inputs(root)
                with self.assertRaises(OSError):
                    runner.read_regular(p_path, size)
                p_path.unlink()
                real_copy.rename(p_path)
                # Duplicate manifest key rejected
                manifest.write_text(
                    f"key,size_bytes,sha256\nraw/{runner.KEY},{size},{checksum}\n"
                    f"raw/{runner.KEY},{size},{checksum}\n",
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(ValueError, "duplicate manifest"):
                    runner.verify_inputs(root)
                # Tampered parquet rejected
                manifest.write_text(
                    f"key,size_bytes,sha256\nraw/{runner.KEY},{size},{checksum}\n",
                    encoding="utf-8",
                )
                with p_path.open("ab") as handle:
                    handle.write(b"x")
                with self.assertRaises(ValueError):
                    runner.verify_inputs(root)
            # Wrong PREREG SHA rejected
            with patch.object(runner, "FROZEN_SHA", "0" * 64):
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    runner.check_frozen_prereg()
            # Path escapes and invalid TRADING_DATA_DIR rejected
            with patch.dict("os.environ", {"TRADING_DATA_DIR": ""}):
                with self.assertRaises(ValueError):
                    runner.data_path(Path("tmp"))
            with self.assertRaises((RuntimeError, ValueError)):
                runner.data_path(Path("../escape.json"))
            for bad_out in (root / "inside.json", Path(temp) / "bad.txt"):
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                    runner.main(["--data-root", str(root), "--out", str(bad_out)])
                self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
