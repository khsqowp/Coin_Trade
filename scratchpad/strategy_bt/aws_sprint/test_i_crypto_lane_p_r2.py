"""Synthetic causality, holdout-block, QA (incl. OI<=0), and accounting tests for i_crypto_lane_p_r2.py."""

from __future__ import annotations

import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
import i_crypto_lane_p_r2 as runner


TRADING_DATA = Path("/home/noroot/CODE/Coin_Trade/trading_data")


def _write_parquet(path: Path, frame: pd.DataFrame) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False), path, compression="zstd")
    raw = path.read_bytes()
    return len(raw), sha256(raw).hexdigest()


class TestPathAndManifestGuards(unittest.TestCase):
    def setUp(self):
        self._orig_env = os.environ.get("TRADING_DATA_DIR")
        os.environ["TRADING_DATA_DIR"] = str(TRADING_DATA)
        base = TRADING_DATA / "cache" / "aws_sprint_test_lane_p_r2"
        base.mkdir(parents=True, exist_ok=True)
        self.tmpdir = Path(tempfile.mkdtemp(prefix="lane_p_r2_", dir=base))

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        if self._orig_env is None:
            os.environ.pop("TRADING_DATA_DIR", None)
        else:
            os.environ["TRADING_DATA_DIR"] = self._orig_env

    def test_input_specs_count_and_no_post_cutoff_or_holdout(self):
        raw = self.tmpdir / "raw"
        specs = list(runner.input_specs(raw))
        self.assertEqual(len(specs), 1830)
        keys = [k for _, _, _, k, _ in specs]
        self.assertEqual(len(set(keys)), 1830)
        for _, _, month, key, _ in specs:
            self.assertLessEqual(str(month), "2023-11")
            self.assertNotIn("2023-12", key)
            self.assertNotIn("2026-", key)

    def test_env_and_traversal_and_symlink_blocked(self):
        os.environ["TRADING_DATA_DIR"] = "/tmp"
        with self.assertRaises(ValueError):
            runner.data_path(self.tmpdir / "x.json")
        os.environ["TRADING_DATA_DIR"] = str(TRADING_DATA)
        with self.assertRaises((ValueError, RuntimeError)):
            runner.data_path(TRADING_DATA / ".." / "AGENTS.md")
        target = self.tmpdir / "real.txt"
        target.write_text("ok", encoding="utf-8")
        link = self.tmpdir / "link.txt"
        link.symlink_to(target)
        with self.assertRaises((ValueError, RuntimeError)):
            runner.data_path(link)

    def test_verify_inputs_rejects_mismatch_duplicate_missing_symlink(self):
        raw = self.tmpdir / "raw"
        raw.mkdir()
        k1 = "crypto/binance/um_klines_1m/BTCUSDT/2020-11.parquet"
        p1 = raw / k1
        p1.parent.mkdir(parents=True, exist_ok=True)
        p1.write_bytes(b"hello-world")
        h1 = sha256(b"hello-world").hexdigest()
        specs = [("um_klines_1m", "BTCUSDT", pd.Period("2020-11", "M"), k1, p1)]

        def write_manifest(rows):
            with (raw / "MANIFEST.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=["key", "size_bytes", "sha256"])
                w.writeheader()
                w.writerows(rows)

        write_manifest([{"key": f"raw/{k1}", "size_bytes": 11, "sha256": h1}])
        ok = runner.verify_inputs(raw, specs)
        self.assertEqual(ok[f"raw/{k1}"]["bytes"], 11)

        write_manifest([{"key": f"raw/{k1}", "size_bytes": 12, "sha256": h1}])
        with self.assertRaises(ValueError):
            runner.verify_inputs(raw, specs)

        write_manifest([{"key": f"raw/{k1}", "size_bytes": 11, "sha256": "0" * 64}])
        with self.assertRaises(ValueError):
            runner.verify_inputs(raw, specs)

        write_manifest([
            {"key": f"raw/{k1}", "size_bytes": 11, "sha256": h1},
            {"key": f"raw/{k1}", "size_bytes": 11, "sha256": h1},
        ])
        with self.assertRaises(ValueError):
            runner.verify_inputs(raw, specs)

        write_manifest([])
        with self.assertRaises(ValueError):
            runner.verify_inputs(raw, specs)

        write_manifest([{"key": f"raw/{k1}", "size_bytes": 11, "sha256": h1}])
        other = self.tmpdir / "other.bin"
        other.write_bytes(b"hello-world")
        p1.unlink()
        p1.symlink_to(other)
        with self.assertRaises(ValueError):
            runner.verify_inputs(raw, specs)


class TestQAFailClosedAndZeroOI(unittest.TestCase):
    def setUp(self):
        self._orig_env = os.environ.get("TRADING_DATA_DIR")
        os.environ["TRADING_DATA_DIR"] = str(TRADING_DATA)
        base = TRADING_DATA / "cache" / "aws_sprint_test_lane_p_r2"
        base.mkdir(parents=True, exist_ok=True)
        self.tmpdir = Path(tempfile.mkdtemp(prefix="lane_p_r2_qa_", dir=base))

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        if self._orig_env is None:
            os.environ.pop("TRADING_DATA_DIR", None)
        else:
            os.environ["TRADING_DATA_DIR"] = self._orig_env

    def test_read_um_price_qa_and_cutoff_filter(self):
        m = pd.Period("2023-11", "M")
        start, _ = runner.month_range(m)
        stop = runner.LAST_OPEN + runner.MINUTE
        ts_valid = np.arange(start, stop, runner.MINUTE, dtype=np.int64)
        ts_post = np.arange(stop, stop + 5 * runner.MINUTE, runner.MINUTE, dtype=np.int64)
        ts = np.concatenate([ts_valid, ts_post])
        df = pd.DataFrame({
            "open_time": ts,
            "open": np.concatenate([np.full(len(ts_valid), 100.0), np.full(len(ts_post), -999.0)]),
            "high": np.concatenate([np.full(len(ts_valid), 101.0), np.full(len(ts_post), -999.0)]),
            "low": np.concatenate([np.full(len(ts_valid), 99.0), np.full(len(ts_post), -999.0)]),
            "close": np.concatenate([np.full(len(ts_valid), 100.5), np.full(len(ts_post), -999.0)]),
        })
        p = self.tmpdir / "2023-11.parquet"
        _write_parquet(p, df)
        out = runner.read_um_price(p, m)
        self.assertEqual(len(out), len(ts_valid))
        self.assertEqual(int(out.index[-1]), runner.LAST_OPEN)

        df_gap = df.iloc[1:].copy()
        _write_parquet(p, df_gap)
        with self.assertRaises(ValueError):
            runner.read_um_price(p, m)

        df_bad = df.iloc[:len(ts_valid)].copy()
        df_bad.loc[df_bad.index[10], "low"] = 105.0
        _write_parquet(p, df_bad)
        with self.assertRaises(ValueError):
            runner.read_um_price(p, m)

    def test_read_mark_price_qa_and_4h_min_minutes(self):
        m = pd.Period("2023-11", "M")
        start, _ = runner.month_range(m)
        stop = runner.LAST_OPEN
        ts_all = np.arange(start, stop, runner.MINUTE, dtype=np.int64)
        keep = ts_all[: int(len(ts_all) * 0.80)]
        post = np.array([stop, stop + runner.MINUTE], dtype=np.int64)
        df = pd.DataFrame({
            "open_time": np.concatenate([keep, post]),
            "close": np.concatenate([np.full(len(keep), 100.0), np.array([-5.0, np.nan])]),
        })
        p = self.tmpdir / "mark.parquet"
        _write_parquet(p, df)
        s = runner.read_mark_price(p, m)
        self.assertEqual(len(s), len(keep))

        df_low = df.iloc[: int(len(ts_all) * 0.70)].copy()
        _write_parquet(p, df_low)
        with self.assertRaises(ValueError):
            runner.read_mark_price(p, m)

        df_align = df.iloc[:len(keep)].copy()
        df_align.loc[df_align.index[0], "open_time"] += 1000
        _write_parquet(p, df_align)
        with self.assertRaises(ValueError):
            runner.read_mark_price(p, m)

        b0 = runner.START_03
        b1 = b0 + runner.FOUR_HOURS
        idx_2bars = np.arange(b0, b0 + 2 * runner.FOUR_HOURS, runner.MINUTE, dtype=np.int64)
        mins_df = pd.DataFrame({
            "open": 100.0, "high": 100.0, "low": 99.0, "close": 100.0,
        }, index=idx_2bars)
        mins_df.loc[b0 + 50 * runner.MINUTE, "close"] = 99.5
        mark_idx = np.concatenate([
            np.arange(b0, b0 + 180 * runner.MINUTE, runner.MINUTE, dtype=np.int64),
            np.arange(b1, b1 + 179 * runner.MINUTE, runner.MINUTE, dtype=np.int64),
        ])
        mark_s = pd.Series(100.0, index=mark_idx)
        _, disloc = runner.reduce_4h_with_mark(mins_df, mark_s)
        self.assertAlmostEqual(disloc.loc[b0], -0.005, places=12)
        self.assertTrue(np.isnan(disloc.loc[b1]))

    def test_read_metrics_zero_and_negative_oi_excluded_and_qa_enforced(self):
        m = pd.Period("2023-11", "M")
        start, _ = runner.month_range(m)
        stop = runner.LAST_OPEN
        ts = np.arange(start, stop, runner.FIVE_MIN, dtype=np.int64)
        ct = [runner._ms_to_utc_str(int(t)) for t in ts]

        # Inject OI<=0 across 3 distinct 4h bars:
        # Bar 0 (rows 0..47): 48 zeros (all-zero outage bar -> invalidated, <36 valid)
        # Bar 1 (rows 48..95): 13 zeros + 35 positive -> invalidated (<36 valid, no ffill!)
        # Bar 2 (rows 96..143): 6 zeros + 2 negative + 40 positive -> affected, valid (>=36)
        oiv = np.full(len(ts), 1e6, dtype=float)
        oiv[0:48] = 0.0
        oiv[48:61] = 0.0
        oiv[96:102] = 0.0
        oiv[102:104] = -5.0
        # Also append post-cutoff garbage row at LAST_OPEN (must be ignored by Parquet filter)
        ct_post = ct + [runner._ms_to_utc_str(stop)]
        oiv_post = np.concatenate([oiv, np.array([np.nan])])

        p = self.tmpdir / "metrics.parquet"
        _write_parquet(p, pd.DataFrame({"create_time": ct_post, "sum_open_interest_value": oiv_post}))
        s, stats = runner.read_metrics(p, m)
        expected_nonpos = 48 + 13 + 6 + 2
        self.assertEqual(len(s), len(ts) - expected_nonpos)
        self.assertTrue((s > 0).all())
        self.assertEqual(stats["total_rows_read"], len(ts))
        self.assertEqual(stats["valid_positive_rows"], len(ts) - expected_nonpos)
        self.assertEqual(stats["missing_nonpositive_rows"], expected_nonpos)
        self.assertEqual(stats["zero_rows"], 48 + 13 + 6)
        self.assertEqual(stats["negative_rows"], 2)
        self.assertEqual(stats["affected_4h_bars_any_nonpositive"], 3)
        self.assertEqual(stats["invalidated_4h_bars_lt_36_valid"], 2)

        # Verify 4h oi_flush on returned series:
        # Bar 0 absent (all 0s dropped) -> NaN after reindex; Bar 1 NaN (<36); Bar 2 == 0.0 (no fake -100% drop!)
        flush = runner.reduce_4h_oi_flush(s)
        b0, b1, b2 = start, start + runner.FOUR_HOURS, start + 2 * runner.FOUR_HOURS
        self.assertNotIn(b0, flush.index)
        self.assertTrue(np.isnan(flush.loc[b1]))
        self.assertAlmostEqual(flush.loc[b2], 0.0, places=12)

        # Excess OI == 0 drops truncated-month valid (>0) ratio below 0.75 -> MUST fail closed!
        oiv_low_trunc = np.full(len(ts), 1e6, dtype=float)
        oiv_low_trunc[: int(len(ts) * 0.26) + 1] = 0.0
        _write_parquet(p, pd.DataFrame({"create_time": ct, "sum_open_interest_value": oiv_low_trunc}))
        with self.assertRaises(ValueError):
            runner.read_metrics(p, m)

        # Excess OI == 0 drops full-month valid (>0) ratio below 0.90 -> MUST fail closed!
        m_full = pd.Period("2022-03", "M")
        sf, ef = runner.month_range(m_full)
        ts_f = np.arange(sf, ef, runner.FIVE_MIN, dtype=np.int64)
        ct_f = [runner._ms_to_utc_str(int(t)) for t in ts_f]
        oiv_low_full = np.full(len(ts_f), 1e6, dtype=float)
        oiv_low_full[: int(len(ts_f) * 0.11)] = 0.0
        _write_parquet(p, pd.DataFrame({"create_time": ct_f, "sum_open_interest_value": oiv_low_full}))
        with self.assertRaises(ValueError):
            runner.read_metrics(p, m_full)

        # NaN OIV still fails closed
        oiv_nan = np.full(len(ts), 1e6)
        oiv_nan[5] = np.nan
        _write_parquet(p, pd.DataFrame({"create_time": ct, "sum_open_interest_value": oiv_nan}))
        with self.assertRaises(ValueError):
            runner.read_metrics(p, m)

        # +inf / -inf OIV still fails closed
        for bad_val in (np.inf, -np.inf):
            oiv_inf = np.full(len(ts), 1e6)
            oiv_inf[7] = bad_val
            _write_parquet(p, pd.DataFrame({"create_time": ct, "sum_open_interest_value": oiv_inf}))
            with self.assertRaises(ValueError):
                runner.read_metrics(p, m)

        # Timestamp alignment/format/monotonicity error on an OI == 0 row STILL fails closed
        ct_bad = list(ct)
        ct_bad[0] = "2023-11-01T00:00:00"
        oiv_z0 = np.full(len(ts), 1e6)
        oiv_z0[0] = 0.0
        _write_parquet(p, pd.DataFrame({"create_time": ct_bad, "sum_open_interest_value": oiv_z0}))
        with self.assertRaises(ValueError):
            runner.read_metrics(p, m)

        # Non-5min aligned timestamp on an OI == 0 row fails closed
        ct_misalign = list(ct)
        ct_misalign[1] = "2023-11-01 00:01:00"
        oiv_z1 = np.full(len(ts), 1e6)
        oiv_z1[1] = 0.0
        _write_parquet(p, pd.DataFrame({"create_time": ct_misalign, "sum_open_interest_value": oiv_z1}))
        with self.assertRaises(ValueError):
            runner.read_metrics(p, m)

        # Duplicate timestamp on an OI == 0 row fails closed
        ct_dup = list(ct)
        ct_dup[2] = ct_dup[1]
        oiv_z2 = np.full(len(ts), 1e6)
        oiv_z2[2] = 0.0
        _write_parquet(p, pd.DataFrame({"create_time": ct_dup, "sum_open_interest_value": oiv_z2}))
        with self.assertRaises(ValueError):
            runner.read_metrics(p, m)

    def test_reduce_4h_oi_flush_zero_exclusion_and_no_ffill_and_no_spurious_signal(self):
        b0 = runner.START_03
        b1 = b0 + runner.FOUR_HOURS
        b2 = b0 + 2 * runner.FOUR_HOURS
        b3 = b0 + 3 * runner.FOUR_HOURS

        # Bar 0: 48 rows = 36 positive (peak 105 -> trough 94.5 = -10%, later 110) + 12 zeros
        idx0 = np.arange(b0, b0 + 48 * runner.FIVE_MIN, runner.FIVE_MIN, dtype=np.int64)
        v0 = np.full(48, 100.0)
        v0[5] = 105.0
        v0[10] = 94.5
        v0[12] = 110.0
        v0[36:48] = 0.0

        # Bar 1: 48 rows = 35 positive + 13 zeros -> MUST be NaN (proves NO forward-fill!)
        idx1 = np.arange(b1, b1 + 48 * runner.FIVE_MIN, runner.FIVE_MIN, dtype=np.int64)
        v1 = np.full(48, 100.0)
        v1[10] = 90.0
        v1[35:48] = 0.0

        # Bar 2: 48 rows = all zeros -> MUST be NaN
        idx2 = np.arange(b2, b2 + 48 * runner.FIVE_MIN, runner.FIVE_MIN, dtype=np.int64)
        v2 = np.zeros(48, dtype=float)

        # Bar 3: 48 rows = 42 flat positive (100.0) + 6 zeros -> MUST be 0.0 (NO spurious -1.0 drop!)
        idx3 = np.arange(b3, b3 + 48 * runner.FIVE_MIN, runner.FIVE_MIN, dtype=np.int64)
        v3 = np.full(48, 100.0)
        v3[20:26] = 0.0

        s = pd.Series(
            np.concatenate([v0, v1, v2, v3]),
            index=np.concatenate([idx0, idx1, idx2, idx3]),
        )
        flush = runner.reduce_4h_oi_flush(s)
        self.assertAlmostEqual(flush.loc[b0], 94.5 / 105.0 - 1.0, places=12)
        self.assertTrue(np.isnan(flush.loc[b1]))
        self.assertTrue(np.isnan(flush.loc[b2]))
        self.assertAlmostEqual(flush.loc[b3], 0.0, places=12)

        # Verify signals_newi03 produces NO signal on NaN (b1, b2) or 0.0 (b3) bars even with deep disloc + down bar
        n_bars = 20
        n_syms = len(runner.UM_SYMBOLS)
        opens = np.full((n_bars, n_syms), 100.0)
        highs = np.full((n_bars, n_syms), 102.0)
        lows = np.full((n_bars, n_syms), 98.0)
        closes = np.full((n_bars, n_syms), 99.0)  # all down bars
        disloc = np.full((n_bars, n_syms), -0.01)  # deep negative dislocation
        oi_fl = np.zeros((n_bars, n_syms))
        oi_fl[15, 0] = flush.loc[b0]  # -10% -> valid signal!
        oi_fl[16, 0] = flush.loc[b1]  # NaN -> NO signal!
        oi_fl[17, 0] = flush.loc[b2]  # NaN -> NO signal!
        oi_fl[18, 0] = flush.loc[b3]  # 0.0 -> NO signal!
        cands, _ = runner.signals_newi03(opens, highs, lows, closes, disloc, oi_fl, 0.03, 0.001)
        self.assertEqual(cands[15], [0])
        self.assertEqual(cands[16], [])
        self.assertEqual(cands[17], [])
        self.assertEqual(cands[18], [])

        # Direct reduce_4h_oi_flush rejects NaN and non-monotonic timestamps
        with self.assertRaises(ValueError):
            runner.reduce_4h_oi_flush(pd.Series([100.0, np.nan], index=[b0, b0 + runner.FIVE_MIN]))
        with self.assertRaises(ValueError):
            runner.reduce_4h_oi_flush(pd.Series([100.0, 100.0], index=[b0 + runner.FIVE_MIN, b0]))

    def test_funding_cashflow_qa(self):
        expected = np.arange(runner.START_37 + runner.FUNDING_STEP, runner.LAST_OPEN + 1, runner.FUNDING_STEP)
        marks = pd.Series(20000.0, index=expected)
        good_df = pd.DataFrame({
            "funding_interval_hours": 8,
            "last_funding_rate": 0.0001,
        }, index=expected + 500)
        cf = runner.funding_cashflow(good_df, marks)
        self.assertEqual(len(cf), len(expected))
        self.assertAlmostEqual(cf.iloc[0], 2.0)

        bad_drift = good_df.copy()
        bad_drift.index = expected + 1001
        with self.assertRaises(ValueError):
            runner.funding_cashflow(bad_drift, marks)

        bad_int = good_df.copy()
        bad_int.iloc[0, 0] = 4
        with self.assertRaises(ValueError):
            runner.funding_cashflow(bad_int, marks)


class TestCausalityAndAccountingNEWI37(unittest.TestCase):
    def _synthetic_daily(self, n_days: int = 120, seed: int = 42):
        rng = np.random.default_rng(seed)
        n_syms = len(runner.UM_SYMBOLS)
        rets = rng.normal(0.0005, 0.02, size=(n_days + 1, n_syms))
        closes = 100.0 * np.exp(np.cumsum(rets, axis=0))
        opens = np.vstack([np.full((1, n_syms), 100.0), closes[:-1]])
        highs = np.maximum(opens, closes) * (1.0 + rng.uniform(0.001, 0.02, size=opens.shape))
        lows = np.minimum(opens, closes) * (1.0 - rng.uniform(0.001, 0.02, size=opens.shape))
        settlements = rng.normal(0.0, 0.02, size=(n_days + 1, 3, n_syms))
        return opens, highs, lows, closes, settlements

    def test_prefix_invariance_lag1_and_lag2(self):
        opens, highs, lows, closes, settlements = self._synthetic_daily(140, seed=7)
        t_cut = 100
        ex1, en1, bt1 = runner.signals_newi37(highs[:-1], lows[:-1], closes[:-1], 15, 5)
        opens_m, highs_m, lows_m, closes_m, set_m = (
            a.copy() for a in (opens, highs, lows, closes, settlements)
        )
        opens_m[t_cut + 1 :] *= 3.7
        highs_m[t_cut + 1 :] *= 4.1
        lows_m[t_cut + 1 :] *= 0.2
        closes_m[t_cut + 1 :] *= 2.9
        set_m[t_cut + 1 :] = 15.0

        ex2, en2, bt2 = runner.signals_newi37(highs_m[:-1], lows_m[:-1], closes_m[:-1], 15, 5)
        np.testing.assert_array_equal(ex1[: t_cut + 1], ex2[: t_cut + 1])
        np.testing.assert_array_equal(en1[: t_cut + 1], en2[: t_cut + 1])
        np.testing.assert_array_equal(bt1[: t_cut + 1], bt2[: t_cut + 1])

        for lag in (1, 2):
            p1 = runner.simulate_newi37(opens, closes, ex1, en1, bt1, settlements, 0.0006, lag)
            p2 = runner.simulate_newi37(opens_m, closes_m, ex2, en2, bt2, set_m, 0.0006, lag)
            self.assertFalse(p1.failed)
            self.assertEqual(p1.nav[: t_cut + 1], p2.nav[: t_cut + 1])
            f1 = [f for f in p1.fills if f[0] <= t_cut]
            f2 = [f for f in p2.fills if f[0] <= t_cut]
            self.assertEqual(f1, f2)

    def test_cluster_cap_beta_neutral_hand_accounting_and_sig_skip(self):
        n_days = 75
        n_syms = len(runner.UM_SYMBOLS)
        opens = np.full((n_days + 1, n_syms), 100.0)
        highs = np.full((n_days + 1, n_syms), 102.0)
        lows = np.full((n_days + 1, n_syms), 98.0)
        closes = np.full((n_days + 1, n_syms), 100.0)

        for d in range(1, n_days):
            btc_p = 100.0 * (1.02 if d % 2 == 0 else 0.99)
            closes[d, runner.BTC_IDX] = btc_p
            opens[d, runner.BTC_IDX] = closes[d - 1, runner.BTC_IDX]
            highs[d, runner.BTC_IDX] = max(opens[d, runner.BTC_IDX], btc_p) + 1.0
            lows[d, runner.BTC_IDX] = min(opens[d, runner.BTC_IDX], btc_p) - 1.0
            for a in range(5):
                idx = runner.ALT_INDICES[a]
                closes[d, idx] = btc_p
                opens[d, idx] = closes[d - 1, idx]
                highs[d, idx] = max(opens[d, idx], btc_p) + 1.0
                lows[d, idx] = min(opens[d, idx], btc_p) - 1.0

        t_sig = 62
        for a, bump in enumerate([120.0, 125.0, 130.0, 118.0, 122.0]):
            idx = runner.ALT_INDICES[a]
            closes[t_sig, idx] = bump
            highs[t_sig, idx] = bump + 1.0
        for a in range(5):
            idx = runner.ALT_INDICES[a]
            closes[66, idx] = 80.0
            lows[66, idx] = 79.0

        exits, entries, betas = runner.signals_newi37(highs[:-1], lows[:-1], closes[:-1], 15, 5)
        entered_62 = np.where(entries[t_sig] != 0)[0].tolist()
        self.assertEqual(entered_62, [1, 2])
        self.assertTrue(exits[66, 1] and exits[66, 2])
        self.assertEqual(entries[66, 1], 0)
        self.assertEqual(entries[66, 2], 0)

        single_en = np.zeros_like(entries)
        single_ex = np.zeros_like(exits)
        single_bt = np.full_like(betas, np.nan)
        single_en[62, 0] = 1
        single_bt[62, 0] = 1.25
        single_ex[64, 0] = True
        alt0 = runner.ALT_INDICES[0]
        opens[63, alt0], opens[63, runner.BTC_IDX] = 100.0, 200.0
        opens[65, alt0], opens[65, runner.BTC_IDX] = 110.0, 210.0
        settlements = np.zeros((n_days + 1, 3, n_syms))
        settlements[63, 1, alt0] = 0.2
        settlements[64, 0, runner.BTC_IDX] = 0.5

        fee = 0.0006
        path = runner.simulate_newi37(opens, closes, single_ex, single_en, single_bt, settlements, fee, lag=1)
        self.assertFalse(path.failed)
        self.assertEqual(len(path.trades), 1)
        _, _, kind, p_alt, q_alt, p_btc, q_btc = path.fills[0]
        self.assertEqual(kind, "entry")
        self.assertAlmostEqual(q_alt * p_alt * 1.25 + q_btc * p_btc, 0.0, places=12)

        m_alt = 1.0 / 12.0
        m_btc = 1.25 * m_alt
        m_tot = m_alt + m_btc
        exp_q_alt = m_alt / 100.0
        exp_q_btc = -1.25 * m_alt / 200.0
        exp_funding = exp_q_alt * 0.2 + exp_q_btc * 0.5
        exp_entry_fee = m_tot * fee
        exp_exit_fee = (abs(exp_q_alt) * 110.0 + abs(exp_q_btc) * 210.0) * fee
        exp_pnl = exp_q_alt * 10.0 + exp_q_btc * 10.0 - exp_funding - exp_entry_fee - exp_exit_fee
        self.assertAlmostEqual(path.trades[0][0], exp_pnl, places=12)
        self.assertAlmostEqual(path.nav[-1] - 1.0, exp_pnl, places=12)

    def test_zero_beta_negative_beta_clip_temp_neg_cash_and_nav_fail(self):
        n_days = 10
        n_syms = len(runner.UM_SYMBOLS)
        opens = np.full((n_days + 1, n_syms), 100.0)
        closes = np.full((n_days + 1, n_syms), 100.0)
        exits = np.zeros((n_days, len(runner.ALT_INDICES)), dtype=bool)
        entries = np.zeros((n_days, len(runner.ALT_INDICES)), dtype=np.int8)
        betas = np.full((n_days, len(runner.ALT_INDICES)), np.nan)
        settlements = np.zeros((n_days + 1, 3, n_syms))

        entries[1, 0] = 1
        betas[1, 0] = 0.0
        exits[3, 0] = True
        path = runner.simulate_newi37(opens, closes, exits, entries, betas, settlements, 0.0006, lag=1)
        self.assertFalse(path.failed)
        self.assertEqual(len(path.trades), 1)
        self.assertEqual(path.fills[0][6], 0.0)
        self.assertAlmostEqual(path.trades[0][1], 1.0 / 12.0, places=12)

        entries_neg = np.zeros_like(entries)
        betas_neg = np.full_like(betas, np.nan)
        entries_neg[1, 0] = 1
        betas_neg[1, 0] = -1.5
        path_neg = runner.simulate_newi37(opens, closes, exits, entries_neg, betas_neg, settlements, 0.0006, lag=1)
        self.assertFalse(path_neg.failed)
        _, _, _, p_alt, q_alt, p_btc, q_btc = path_neg.fills[0]
        self.assertGreater(q_btc, 0.0)
        self.assertAlmostEqual(q_alt * p_alt * (-1.5) + q_btc * p_btc, 0.0, places=12)

        n_clip = 70
        hi_c = np.full((n_clip, n_syms), 105.0)
        lo_c = np.full((n_clip, n_syms), 95.0)
        cl_c = np.full((n_clip, n_syms), 100.0)
        a0, a1 = runner.ALT_INDICES[0], runner.ALT_INDICES[1]
        for d in range(1, 65):
            r = 0.01 if d % 2 == 0 else -0.01
            cl_c[d, runner.BTC_IDX] = cl_c[d - 1, runner.BTC_IDX] * (1.0 + r)
            cl_c[d, a0] = cl_c[d - 1, a0] * (1.0 + 4.0 * r)
            cl_c[d, a1] = cl_c[d - 1, a1] * (1.0 - 4.0 * r)
            hi_c[d] = np.maximum(hi_c[d], cl_c[d] + 1.0)
            lo_c[d] = np.minimum(lo_c[d], cl_c[d] - 1.0)
        cl_c[62, a0] = hi_c[:62, a0].max() + 5.0
        cl_c[62, a1] = hi_c[:62, a1].max() + 5.0
        _, en_c, bt_c = runner.signals_newi37(hi_c, lo_c, cl_c, 15, 5)
        self.assertAlmostEqual(bt_c[62, 0], 2.0, places=12)
        self.assertAlmostEqual(bt_c[62, 1], -2.0, places=12)

        opens2 = opens.copy()
        closes2 = closes.copy()
        alt0 = runner.ALT_INDICES[0]
        opens2[3:, alt0] = 2000.0
        closes2[2:, alt0] = 2000.0
        settlements2 = settlements.copy()
        settlements2[2, 1, alt0] = 1200.0
        entries_skip = entries.copy()
        betas_skip = betas.copy()
        exits_skip = exits.copy()
        entries_skip[2, 1] = 1
        betas_skip[2, 1] = 1.0
        exits_skip[4, 1] = True
        path_neg_cash = runner.simulate_newi37(opens2, closes2, exits_skip, entries_skip, betas_skip, settlements2, 0.0006, lag=1)
        self.assertFalse(path_neg_cash.failed)
        self.assertEqual(len(path_neg_cash.trades), 1)
        self.assertGreater(path_neg_cash.nav[-1], 1.0)

        settlements3 = settlements.copy()
        settlements3[2, 1, alt0] = 5000.0
        path_fail = runner.simulate_newi37(opens, closes, exits, entries, betas, settlements3, 0.0006, lag=1)
        self.assertTrue(path_fail.failed)


class TestCausalityAndAccountingNEWI03(unittest.TestCase):
    def _synthetic_4h(self, n_bars: int = 80, seed: int = 11):
        rng = np.random.default_rng(seed)
        n_syms = len(runner.UM_SYMBOLS)
        bar_times = runner.START_03 + np.arange(n_bars + 1, dtype=np.int64) * runner.FOUR_HOURS
        rets = rng.normal(0.0, 0.015, size=(n_bars + 1, n_syms))
        closes = 100.0 * np.exp(np.cumsum(rets, axis=0))
        opens = np.vstack([np.full((1, n_syms), 100.0), closes[:-1]])
        highs = np.maximum(opens, closes) * 1.01
        lows = np.minimum(opens, closes) * 0.99
        disloc = rng.uniform(-0.005, 0.0, size=(n_bars, n_syms))
        flush = rng.uniform(-0.06, 0.0, size=(n_bars, n_syms))
        settlements = rng.normal(0.0, 0.01, size=(n_bars + 1, n_syms))
        return bar_times, opens, highs, lows, closes, disloc, flush, settlements

    def test_prefix_invariance_lag1_and_lag2_including_future_nan_oi(self):
        bt, op, hi, lo, cl, dis, fl, st = self._synthetic_4h(80, seed=19)
        b_cut = 50
        c1, atr1 = runner.signals_newi03(op[:-1], hi[:-1], lo[:-1], cl[:-1], dis, fl, 0.03, 0.002)
        op_m, hi_m, lo_m, cl_m, dis_m, fl_m, st_m = (
            a.copy() for a in (op, hi, lo, cl, dis, fl, st)
        )
        op_m[b_cut + 1 :] *= 2.5
        hi_m[b_cut + 1 :] *= 3.0
        lo_m[b_cut + 1 :] *= 0.3
        cl_m[b_cut + 1 :] *= 2.2
        dis_m[b_cut + 1 :] = -0.5
        fl_m[b_cut + 1 :] = np.nan  # simulate future zero-OI outage
        st_m[b_cut + 1 :] = 10.0

        c2, atr2 = runner.signals_newi03(op_m[:-1], hi_m[:-1], lo_m[:-1], cl_m[:-1], dis_m, fl_m, 0.03, 0.002)
        self.assertEqual(c1[: b_cut + 1], c2[: b_cut + 1])
        np.testing.assert_array_equal(atr1[: b_cut + 1], atr2[: b_cut + 1])
        for lag in (1, 2):
            p1 = runner.simulate_newi03(bt, op, cl, c1, atr1, st, 0.0006, lag)
            p2 = runner.simulate_newi03(bt, op_m, cl_m, c2, atr2, st_m, 0.0006, lag)
            self.assertEqual(p1.nav[: b_cut + 1], p2.nav[: b_cut + 1])
            self.assertEqual([f for f in p1.fills if f[0] <= b_cut], [f for f in p2.fills if f[0] <= b_cut])

    def test_hand_accounting_expiry_atr_stop_funding_and_caps(self):
        n_bars = 40
        n_syms = len(runner.UM_SYMBOLS)
        bt = runner.START_03 + np.arange(n_bars + 1, dtype=np.int64) * runner.FOUR_HOURS
        opens = np.full((n_bars + 1, n_syms), 100.0)
        highs = np.full((n_bars + 1, n_syms), 102.0)
        lows = np.full((n_bars + 1, n_syms), 98.0)
        closes = np.full((n_bars + 1, n_syms), 100.0)
        disloc = np.zeros((n_bars, n_syms))
        flush = np.zeros((n_bars, n_syms))
        settlements = np.zeros((n_bars + 1, n_syms))

        k_sig = 15
        for i, d_val in [(0, -0.003), (1, -0.006), (2, -0.004), (3, -0.005)]:
            closes[k_sig, i] = 99.0
            disloc[k_sig, i] = d_val
            flush[k_sig, i] = -0.045

        closes[17, 1] = 91.0
        opens[18, 1] = 90.0
        opens[19, 1] = 89.0
        opens[22, 3] = 108.0
        settlements[18, 1] = 0.1
        settlements[18, 3] = 0.2

        cands, atr14 = runner.signals_newi03(opens[:-1], highs[:-1], lows[:-1], closes[:-1], disloc, flush, 0.04, 0.002)
        self.assertEqual(cands[k_sig], [1, 3, 2, 0])

        fee = 0.0006
        path1 = runner.simulate_newi03(bt, opens, closes, cands, atr14, settlements, fee, lag=1)
        self.assertFalse(path1.failed)
        self.assertEqual(len(path1.trades), 2)
        exits_by_sym = {f[1]: (f[0], f[3]) for f in path1.fills if f[2] == "exit"}
        self.assertEqual(exits_by_sym[1], (18, 90.0))
        self.assertEqual(exits_by_sym[3], (22, 108.0))

        m = 0.25
        q = m / 100.0
        pnl1 = q * (90.0 - 100.0) - q * 0.1 - m * fee - q * 90.0 * fee
        pnl3 = q * (108.0 - 100.0) - q * 0.2 - m * fee - q * 108.0 * fee
        self.assertAlmostEqual(path1.nav[-1] - 1.0, pnl1 + pnl3, places=12)

    def test_nav_fail_and_dust_skip(self):
        n_bars = 25
        n_syms = len(runner.UM_SYMBOLS)
        bt = runner.START_03 + np.arange(n_bars + 1, dtype=np.int64) * runner.FOUR_HOURS
        opens = np.full((n_bars + 1, n_syms), 100.0)
        closes = np.full((n_bars + 1, n_syms), 100.0)
        atr14 = np.full((n_bars, n_syms), 1.0)
        cands = [[] for _ in range(n_bars)]
        cands[14] = [0]
        settlements = np.zeros((n_bars + 1, n_syms))
        settlements[16, 0] = 500.0
        path = runner.simulate_newi03(bt, opens, closes, cands, atr14, settlements, 0.0006, lag=1)
        self.assertTrue(path.failed)

        opens_d = np.full((n_bars + 1, n_syms), 100.0)
        closes_d = np.full((n_bars + 1, n_syms), 100.0)
        opens_d[16:, 0] = 1000.0
        closes_d[15:, 0] = 1000.0
        set_d = np.zeros((n_bars + 1, n_syms))
        set_d[16, 0] = 400.0
        cands_d = [[] for _ in range(n_bars)]
        cands_d[14] = [0]
        cands_d[16] = [1]
        path_d = runner.simulate_newi03(bt, opens_d, closes_d, cands_d, atr14, set_d, 0.0006, lag=1)
        self.assertFalse(path_d.failed)
        self.assertEqual([f[1] for f in path_d.fills if f[2] == "entry"], [0])

    def test_same_bar_exit_blocks_reentry_and_max_concurrent_4(self):
        n_bars = 30
        n_syms = len(runner.UM_SYMBOLS)
        bt = runner.START_03 + np.arange(n_bars + 1, dtype=np.int64) * runner.FOUR_HOURS
        opens = np.full((n_bars + 1, n_syms), 100.0)
        closes = np.full((n_bars + 1, n_syms), 100.0)
        atr14 = np.full((n_bars, n_syms), 1.0)
        settlements = np.zeros((n_bars + 1, n_syms))
        cands = [[] for _ in range(n_bars)]
        cands[14] = [0, 1, 2, 3]
        cands[15] = [2, 3, 4, 5]
        cands[16] = [4, 5]
        cands[20] = [0, 1, 4]
        path = runner.simulate_newi03(bt, opens, closes, cands, atr14, settlements, 0.0006, lag=1)
        self.assertFalse(path.failed)
        self.assertEqual(path.max_bar_entries, 2)
        self.assertEqual(path.max_concurrent, 4)
        bar17_entries = [f for f in path.fills if f[0] == 17 and f[2] == "entry"]
        self.assertEqual(bar17_entries, [])
        bar21_entries = [f[1] for f in path.fills if f[0] == 21 and f[2] == "entry"]
        self.assertEqual(bar21_entries, [4])


class TestEndToEndCLIWithZeroOIAndHoldoutIsolation(unittest.TestCase):
    def setUp(self):
        self._orig_env = os.environ.get("TRADING_DATA_DIR")
        os.environ["TRADING_DATA_DIR"] = str(TRADING_DATA)
        base = TRADING_DATA / "cache" / "aws_sprint_test_lane_p_r2"
        base.mkdir(parents=True, exist_ok=True)
        self.tmpdir = Path(tempfile.mkdtemp(prefix="lane_p_r2_e2e_", dir=base))

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        if self._orig_env is None:
            os.environ.pop("TRADING_DATA_DIR", None)
        else:
            os.environ["TRADING_DATA_DIR"] = self._orig_env

    def _build_compact_world(self, raw: Path, post_noise: float = 0.0, future_zero_oi: bool = False):
        m37 = pd.period_range("2022-09", "2022-12", freq="M")
        m03 = pd.period_range("2022-11", "2022-12", freq="M")
        start_37 = runner.month_range(m37[0])[0]
        start_03 = runner.month_range(m03[0])[0]
        last_open = int((pd.Timestamp("2022-12-03T00:00:00Z") - runner._EPOCH_UTC) // pd.Timedelta(1, "ms"))
        cutoff = last_open + 16 * 60 * runner.MINUTE

        manifest_rows = []
        rng = np.random.default_rng(12345)

        for sym_i, sym in enumerate(runner.UM_SYMBOLS):
            base_px = 50.0 + 10.0 * sym_i
            for m in m37:
                s_ms, e_ms = runner.month_range(m)
                end_write = min(e_ms, last_open + 20 * runner.MINUTE) if m == m37[-1] else e_ms
                ts = np.arange(s_ms, end_write, runner.MINUTE, dtype=np.int64)
                steps = rng.normal(0.0, 0.0005, size=len(ts))
                px = base_px * np.exp(np.cumsum(steps))
                base_px = float(px[-1])
                op = px.copy()
                hi = px * 1.002
                lo = px * 0.998
                cl = px * (1.0 + rng.normal(0.0, 0.0002, size=len(ts)))
                hi = np.maximum(hi, np.maximum(op, cl))
                lo = np.minimum(lo, np.minimum(op, cl))
                if m == m37[-1] and post_noise != 0.0:
                    post_mask = ts >= last_open + runner.MINUTE
                    op[post_mask] = post_noise
                    hi[post_mask] = post_noise
                    lo[post_mask] = post_noise
                    cl[post_mask] = post_noise
                k_p = f"crypto/binance/um_klines_1m/{sym}/{m}.parquet"
                sz, h = _write_parquet(raw / k_p, pd.DataFrame({
                    "open_time": ts, "open": op, "high": hi, "low": lo, "close": cl,
                }))
                manifest_rows.append({"key": f"raw/{k_p}", "size_bytes": sz, "sha256": h})

                f_ts = np.arange(s_ms, end_write, runner.FUNDING_STEP, dtype=np.int64)
                f_rates = np.full(len(f_ts), 0.0001, dtype=float)
                if m == m37[-1] and post_noise != 0.0:
                    f_rates[f_ts > last_open] = 9.9
                k_f = f"crypto/binance/um_fundingRate/{sym}/{m}.parquet"
                sz, h = _write_parquet(raw / k_f, pd.DataFrame({
                    "calc_time": f_ts, "funding_interval_hours": 8, "last_funding_rate": f_rates,
                }))
                manifest_rows.append({"key": f"raw/{k_f}", "size_bytes": sz, "sha256": h})

                if m in set(m03):
                    mark_cl = cl * 1.003
                    if m == m37[-1] and post_noise != 0.0:
                        mark_cl[ts >= last_open] = -999.0
                    k_mk = f"crypto/binance/um_markPriceKlines_1m/{sym}/{m}.parquet"
                    sz, h = _write_parquet(raw / k_mk, pd.DataFrame({"open_time": ts, "close": mark_cl}))
                    manifest_rows.append({"key": f"raw/{k_mk}", "size_bytes": sz, "sha256": h})

                    m_ts = np.arange(s_ms, end_write, runner.FIVE_MIN, dtype=np.int64)
                    oiv = np.full(len(m_ts), 1e7, dtype=float)
                    oiv[::17] *= 0.94
                    # Inject deterministic zero-OI outage in 2022-11 for BTCUSDT and ETHUSDT:
                    # - 48 zeros in bar 2 (rows 96..143) -> full outage bar (invalidated <36)
                    # - 14 zeros in bar 3 (rows 144..157) -> 34 positive (invalidated <36)
                    # - 4 zeros in bar 4 (rows 192..195) -> 44 positive (valid >=36)
                    # Total per affected symbol: 66 zero rows, 3 affected 4h bars, 2 invalidated 4h bars
                    if str(m) == "2022-11" and sym in ("BTCUSDT", "ETHUSDT"):
                        oiv[96:144] = 0.0
                        oiv[144:158] = 0.0
                        oiv[192:196] = 0.0
                    if future_zero_oi and str(m) == "2022-12" and sym == "BTCUSDT":
                        # Inject extra zero-OI rows inside post-cutoff (>= last_open) only
                        oiv[m_ts >= last_open] = 0.0
                    elif m == m37[-1] and post_noise != 0.0:
                        oiv[m_ts >= last_open] = np.nan
                    k_mt = f"crypto/binance/um_metrics/{sym}/{m}.parquet"
                    sz, h = _write_parquet(raw / k_mt, pd.DataFrame({
                        "create_time": [runner._ms_to_utc_str(int(t)) for t in m_ts],
                        "sum_open_interest_value": oiv,
                    }))
                    manifest_rows.append({"key": f"raw/{k_mt}", "size_bytes": sz, "sha256": h})

        for decoy_m in ("2023-12", "2026-06"):
            for kind in (runner.UM_PRICE, runner.UM_FUNDING, runner.UM_MARK, runner.UM_METRICS):
                decoy = raw / f"crypto/binance/{kind}/BTCUSDT/{decoy_m}.parquet"
                decoy.parent.mkdir(parents=True, exist_ok=True)
                decoy.write_bytes(b"NOT_A_VALID_PARQUET_MUST_NOT_OPEN")

        with (raw / "MANIFEST.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["key", "size_bytes", "sha256"])
            w.writeheader()
            w.writerows(manifest_rows)
        return m37, m03, start_37, start_03, last_open, cutoff

    def test_e2e_cli_zero_oi_counts_post_cutoff_invariance_and_no_holdout_open(self):
        raw1, raw2 = self.tmpdir / "raw1", self.tmpdir / "raw2"
        out1, out2 = self.tmpdir / "out1.json", self.tmpdir / "out2.json"
        m37, m03, s37, s03, last_open, cutoff = self._build_compact_world(raw1, post_noise=0.0)
        self._build_compact_world(raw2, post_noise=99999.0, future_zero_oi=True)

        opened = []
        orig_read = pq.read_table

        def spy_read(path, *args, **kwargs):
            opened.append(str(path))
            return orig_read(path, *args, **kwargs)

        patches = [
            mock.patch.object(runner, "MONTHS_37", m37),
            mock.patch.object(runner, "MONTHS_03", m03),
            mock.patch.object(runner, "MONTHS_03_SET", set(m03)),
            mock.patch.object(runner, "START_37", s37),
            mock.patch.object(runner, "START_03", s03),
            mock.patch.object(runner, "LAST_OPEN", last_open),
            mock.patch.object(runner, "TRAIN_CUTOFF", cutoff),
            mock.patch.object(pq, "read_table", side_effect=spy_read),
        ]
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7]:
            with mock.patch.object(sys, "argv", ["i_crypto_lane_p_r2.py", "--data-root", str(raw1), "--out", str(out1)]):
                runner.main()
            with mock.patch.object(sys, "argv", ["i_crypto_lane_p_r2.py", "--data-root", str(raw2), "--out", str(out2)]):
                runner.main()

        self.assertTrue(all("2023-12" not in p and "2026-06" not in p for p in opened))
        r1 = json.loads(out1.read_text(encoding="utf-8"))
        r2 = json.loads(out2.read_text(encoding="utf-8"))
        self.assertEqual(r1["scope"], "TRAIN_ONLY_NOT_G")
        self.assertEqual(r1["prereg_sha256"], runner.FROZEN_SHA256)
        self.assertEqual(r1["supersedes_prereg_sha256"], runner.SUPERSEDES_PREREG_SHA256)
        self.assertEqual(len(r1["cells"]), 18)
        self.assertEqual(r1["cells"], r2["cells"])
        self.assertEqual(r1["families"], r2["families"])
        self.assertEqual(r1["benchmarks"], r2["benchmarks"])
        self.assertEqual(r1["data_quality"], r2["data_quality"])

        dq = r1["data_quality"]["um_metrics_oi_nonpositive"]
        # 2 symbols (BTCUSDT, ETHUSDT) * 66 zero rows = 132
        self.assertEqual(dq["missing_nonpositive_rows"], 132)
        self.assertEqual(dq["zero_rows"], 132)
        self.assertEqual(dq["negative_rows"], 0)
        self.assertEqual(dq["total_rows_read"] - dq["valid_positive_rows"], 132)
        self.assertEqual(dq["affected_files"], 2)
        self.assertEqual(dq["total_files"], 30)  # 15 symbols * 2 months in compact world
        self.assertEqual(dq["affected_4h_bars_any_nonpositive"], 6)
        self.assertEqual(dq["invalidated_4h_bars_lt_36_valid"], 4)
        self.assertEqual(dq["total_4h_bars_nan_oi_flush"], 4)
        self.assertEqual(set(dq["by_symbol"]), set(runner.UM_SYMBOLS))
        self.assertEqual(dq["by_symbol"]["BTCUSDT"], 66)
        self.assertEqual(dq["by_symbol"]["ETHUSDT"], 66)
        self.assertEqual(dq["by_symbol"]["AAVEUSDT"], 0)
        self.assertEqual(dq["by_month"], {"2022-11": 132})

        # Frozen PREREG SHA tamper rejected
        with mock.patch.object(runner, "FROZEN_SHA256", "0" * 64):
            with mock.patch.object(sys, "argv", ["i_crypto_lane_p_r2.py", "--data-root", str(raw1), "--out", str(self.tmpdir / "out3.json")]):
                with self.assertRaises(SystemExit) as ctx:
                    runner.main()
                self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
