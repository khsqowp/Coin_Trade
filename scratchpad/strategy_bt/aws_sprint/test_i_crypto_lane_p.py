"""Synthetic causality, holdout-block, QA, and accounting tests for i_crypto_lane_p.py."""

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
import i_crypto_lane_p as runner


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
        base = TRADING_DATA / "cache" / "aws_sprint_test_lane_p"
        base.mkdir(parents=True, exist_ok=True)
        self.tmpdir = Path(tempfile.mkdtemp(prefix="lane_p_", dir=base))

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

        # Symlinked data file rejected
        write_manifest([{"key": f"raw/{k1}", "size_bytes": 11, "sha256": h1}])
        other = self.tmpdir / "other.bin"
        other.write_bytes(b"hello-world")
        p1.unlink()
        p1.symlink_to(other)
        with self.assertRaises(ValueError):
            runner.verify_inputs(raw, specs)


class TestQAFailClosed(unittest.TestCase):
    def setUp(self):
        self._orig_env = os.environ.get("TRADING_DATA_DIR")
        os.environ["TRADING_DATA_DIR"] = str(TRADING_DATA)
        base = TRADING_DATA / "cache" / "aws_sprint_test_lane_p"
        base.mkdir(parents=True, exist_ok=True)
        self.tmpdir = Path(tempfile.mkdtemp(prefix="lane_p_qa_", dir=base))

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
        # Valid truncated month + garbage rows after stop must pass and ignore post-stop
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

        # Missing 1 minute fails closed
        df_gap = df.iloc[1:].copy()
        _write_parquet(p, df_gap)
        with self.assertRaises(ValueError):
            runner.read_um_price(p, m)

        # Invalid OHLC (low > close) fails closed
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
        # Drop 20% of minutes (80% >= 75% truncated threshold) + add post-cutoff garbage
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

        # Below 75% coverage fails closed
        df_low = df.iloc[: int(len(ts_all) * 0.70)].copy()
        _write_parquet(p, df_low)
        with self.assertRaises(ValueError):
            runner.read_mark_price(p, m)

        # Non-minute aligned timestamp fails closed
        df_align = df.iloc[:len(keep)].copy()
        df_align.loc[df_align.index[0], "open_time"] += 1000
        _write_parquet(p, df_align)
        with self.assertRaises(ValueError):
            runner.read_mark_price(p, m)

        # reduce_4h_with_mark: bar 0 has 180 matched minutes (valid), bar 1 has 179 (NaN)
        b0 = runner.START_03
        b1 = b0 + runner.FOUR_HOURS
        idx_2bars = np.arange(b0, b0 + 2 * runner.FOUR_HOURS, runner.MINUTE, dtype=np.int64)
        mins_df = pd.DataFrame({
            "open": 100.0, "high": 100.0, "low": 99.0, "close": 100.0,
        }, index=idx_2bars)
        mins_df.loc[b0 + 50 * runner.MINUTE, "close"] = 99.5  # -0.5% vs mark 100
        mark_idx = np.concatenate([
            np.arange(b0, b0 + 180 * runner.MINUTE, runner.MINUTE, dtype=np.int64),
            np.arange(b1, b1 + 179 * runner.MINUTE, runner.MINUTE, dtype=np.int64),
        ])
        mark_s = pd.Series(100.0, index=mark_idx)
        _, disloc = runner.reduce_4h_with_mark(mins_df, mark_s)
        self.assertAlmostEqual(disloc.loc[b0], -0.005, places=12)
        self.assertTrue(np.isnan(disloc.loc[b1]))

    def test_read_metrics_qa_and_4h_oi_flush(self):
        m = pd.Period("2023-11", "M")
        start, _ = runner.month_range(m)
        stop = runner.LAST_OPEN
        ts = np.arange(start, stop, runner.FIVE_MIN, dtype=np.int64)
        ct = [runner._ms_to_utc_str(int(t)) for t in ts]
        # Add post-cutoff garbage row at LAST_OPEN
        ct_post = ct + [runner._ms_to_utc_str(stop)]
        oiv_post = np.concatenate([np.full(len(ts), 1e6), np.array([-1.0])])
        p = self.tmpdir / "metrics.parquet"
        _write_parquet(p, pd.DataFrame({"create_time": ct_post, "sum_open_interest_value": oiv_post}))
        s = runner.read_metrics(p, m)
        self.assertEqual(len(s), len(ts))

        # NaN OIV fails closed
        oiv_nan = np.full(len(ts), 1e6)
        oiv_nan[5] = np.nan
        _write_parquet(p, pd.DataFrame({"create_time": ct, "sum_open_interest_value": oiv_nan}))
        with self.assertRaises(ValueError):
            runner.read_metrics(p, m)

        # Bad timestamp format inside lexicographic filter range fails closed
        ct_bad = list(ct)
        ct_bad[0] = "2023-11-01T00:00:00"
        _write_parquet(p, pd.DataFrame({"create_time": ct_bad, "sum_open_interest_value": np.full(len(ts), 1e6)}))
        with self.assertRaises(ValueError):
            runner.read_metrics(p, m)

        # reduce_4h_oi_flush: bar 0 has 36 rows with peak 100 -> trough 94 (-6%), bar 1 has 35 rows -> NaN
        b0 = runner.START_03
        b1 = b0 + runner.FOUR_HOURS
        idx0 = np.arange(b0, b0 + 36 * runner.FIVE_MIN, runner.FIVE_MIN, dtype=np.int64)
        v0 = np.full(36, 100.0)
        v0[5] = 105.0   # earlier peak
        v0[10] = 94.5   # drop from 105 -> -10.0%
        v0[12] = 110.0  # later higher peak must not retroactively affect v0[10]
        idx1 = np.arange(b1, b1 + 35 * runner.FIVE_MIN, runner.FIVE_MIN, dtype=np.int64)
        v1 = np.full(35, 100.0)
        flush = runner.reduce_4h_oi_flush(pd.Series(np.concatenate([v0, v1]), index=np.concatenate([idx0, idx1])))
        self.assertAlmostEqual(flush.loc[b0], 94.5 / 105.0 - 1.0, places=12)
        self.assertTrue(np.isnan(flush.loc[b1]))

    def test_funding_cashflow_qa(self):
        expected = np.arange(runner.START_37 + runner.FUNDING_STEP, runner.LAST_OPEN + 1, runner.FUNDING_STEP)
        marks = pd.Series(20000.0, index=expected)
        good_df = pd.DataFrame({
            "funding_interval_hours": 8,
            "last_funding_rate": 0.0001,
        }, index=expected + 500)  # 500ms <= 1000ms allowed
        cf = runner.funding_cashflow(good_df, marks)
        self.assertEqual(len(cf), len(expected))
        self.assertAlmostEqual(cf.iloc[0], 2.0)

        # >1000ms drift fails closed
        bad_drift = good_df.copy()
        bad_drift.index = expected + 1001
        with self.assertRaises(ValueError):
            runner.funding_cashflow(bad_drift, marks)

        # Wrong funding_interval_hours fails closed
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
        # Mutate strictly after t_cut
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
        # Construct deterministic prices over 75 days (+1 final open)
        n_days = 75
        n_syms = len(runner.UM_SYMBOLS)
        opens = np.full((n_days + 1, n_syms), 100.0)
        highs = np.full((n_days + 1, n_syms), 102.0)
        lows = np.full((n_days + 1, n_syms), 98.0)
        closes = np.full((n_days + 1, n_syms), 100.0)

        # BTC oscillates deterministically so var(ret_btc) > 0; first 5 alts track BTC with beta=1.0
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

        # On day t=62, trigger simultaneous upward breakouts on 5 alts with distinct strengths
        t_sig = 62
        for a, bump in enumerate([120.0, 125.0, 130.0, 118.0, 122.0]):
            idx = runner.ALT_INDICES[a]
            closes[t_sig, idx] = bump
            highs[t_sig, idx] = bump + 1.0
        # Exit day t=66: drop below 5-day low for entered alts
        for a in range(5):
            idx = runner.ALT_INDICES[a]
            closes[66, idx] = 80.0
            lows[66, idx] = 79.0

        exits, entries, betas = runner.signals_newi37(highs[:-1], lows[:-1], closes[:-1], 15, 5)
        # Cluster cap: at most 2 entries on day 62 (alts a=2 [130] and a=1 [125] strongest!)
        entered_62 = np.where(entries[t_sig] != 0)[0].tolist()
        self.assertEqual(entered_62, [1, 2])
        self.assertEqual(int(entries[t_sig, 2]), 1)
        self.assertEqual(int(entries[t_sig, 1]), 1)
        # No same-day exit+reentry on day 66
        self.assertTrue(exits[66, 1] and exits[66, 2])
        self.assertEqual(entries[66, 1], 0)
        self.assertEqual(entries[66, 2], 0)

        # Hand-check paired accounting & BTC beta neutrality on single entry with funding
        single_en = np.zeros_like(entries)
        single_ex = np.zeros_like(exits)
        single_bt = np.full_like(betas, np.nan)
        single_en[62, 0] = 1
        single_bt[62, 0] = 1.25  # exact beta
        single_ex[64, 0] = True  # enter day 63 open, exit day 65 open
        alt0 = runner.ALT_INDICES[0]
        opens[63, alt0], opens[63, runner.BTC_IDX] = 100.0, 200.0
        opens[65, alt0], opens[65, runner.BTC_IDX] = 110.0, 210.0
        settlements = np.zeros((n_days + 1, 3, n_syms))
        settlements[63, 1, alt0] = 0.2   # 08Z funding on alt
        settlements[64, 0, runner.BTC_IDX] = 0.5  # 00Z funding on BTC

        fee = 0.0006
        path = runner.simulate_newi37(opens, closes, single_ex, single_en, single_bt, settlements, fee, lag=1)
        self.assertFalse(path.failed)
        self.assertEqual(len(path.trades), 1)
        self.assertEqual(path.max_bar_entries, 1)
        self.assertEqual(path.max_concurrent, 1)

        # Verify exact entry beta neutrality: qty_alt * open_alt * beta + qty_btc * open_btc == 0
        entry_fill = path.fills[0]
        _, _, kind, p_alt, q_alt, p_btc, q_btc = entry_fill
        self.assertEqual(kind, "entry")
        self.assertAlmostEqual(q_alt * p_alt * 1.25 + q_btc * p_btc, 0.0, places=12)

        # Hand compute PnL and verify cash identity
        m_alt = 1.0 / 12.0
        m_btc = 1.25 * m_alt
        m_tot = m_alt + m_btc
        exp_q_alt = m_alt / 100.0
        exp_q_btc = -1.25 * m_alt / 200.0
        exp_funding = exp_q_alt * 0.2 + exp_q_btc * 0.5
        exp_entry_fee = m_tot * fee
        exp_exit_fee = (abs(exp_q_alt) * 110.0 + abs(exp_q_btc) * 210.0) * fee
        exp_pnl = exp_q_alt * (110.0 - 100.0) + exp_q_btc * (210.0 - 200.0) - exp_funding - exp_entry_fee - exp_exit_fee
        self.assertAlmostEqual(path.trades[0][0], exp_pnl, places=12)
        self.assertAlmostEqual(path.trades[0][1], m_tot, places=12)
        self.assertAlmostEqual(path.nav[-1] - 1.0, exp_pnl, places=12)

        # Test BTC var==0 -> SIG_SKIP skips entries while keeping exits working
        flat_closes = closes.copy()
        flat_closes[:, runner.BTC_IDX] = 100.0
        ex_f, en_f, _ = runner.signals_newi37(highs[:-1], lows[:-1], flat_closes[:-1], 15, 5)
        self.assertEqual(int(np.count_nonzero(en_f)), 0)

        # Verify SIG_SKIP on a later day still executes EXIT for an already-open signal
        # Make BTC vary until day 62, then flat for 60 days (day 63..122 -> var_x == 0 at day 122)
        n2 = 130
        op2 = np.full((n2 + 1, n_syms), 100.0)
        hi2 = np.full((n2 + 1, n_syms), 102.0)
        lo2 = np.full((n2 + 1, n_syms), 98.0)
        cl2 = np.full((n2 + 1, n_syms), 100.0)
        for d in range(1, 63):
            btc_p = 100.0 * (1.02 if d % 2 == 0 else 0.99)
            cl2[d, runner.BTC_IDX] = btc_p
            hi2[d, runner.BTC_IDX] = btc_p + 1.0
            lo2[d, runner.BTC_IDX] = btc_p - 1.0
        # Day 62: alt 0 breaks out upward while BTC has var > 0
        a0 = runner.ALT_INDICES[0]
        cl2[62, a0] = 130.0
        hi2[62, a0] = 131.0
        # Days 63..125: BTC completely flat at 100.0 so var_x == 0 at day 124
        cl2[63:, runner.BTC_IDX] = 100.0
        # Day 124: alt 0 drops below 5-day low (exit) AND alt 1 breaks out upward (must be SIG_SKIP'd!)
        cl2[124, a0] = 80.0
        lo2[124, a0] = 79.0
        a1 = runner.ALT_INDICES[1]
        cl2[124, a1] = 150.0
        hi2[124, a1] = 151.0
        ex_s, en_s, _ = runner.signals_newi37(hi2[:-1], lo2[:-1], cl2[:-1], 15, 5)
        self.assertEqual(int(en_s[62, 0]), 1)
        self.assertTrue(ex_s[124, 0])   # EXIT still fires during SIG_SKIP!
        self.assertEqual(int(en_s[124, 1]), 0)  # New entry skipped during SIG_SKIP!

    def test_zero_beta_negative_beta_clip_temp_neg_cash_and_nav_fail(self):
        n_days = 10
        n_syms = len(runner.UM_SYMBOLS)
        opens = np.full((n_days + 1, n_syms), 100.0)
        closes = np.full((n_days + 1, n_syms), 100.0)
        exits = np.zeros((n_days, len(runner.ALT_INDICES)), dtype=bool)
        entries = np.zeros((n_days, len(runner.ALT_INDICES)), dtype=np.int8)
        betas = np.full((n_days, len(runner.ALT_INDICES)), np.nan)
        settlements = np.zeros((n_days + 1, 3, n_syms))

        # Entry with beta == 0.0 -> btc_qty == 0.0, m_tot == m_alt
        entries[1, 0] = 1
        betas[1, 0] = 0.0
        exits[3, 0] = True
        path = runner.simulate_newi37(opens, closes, exits, entries, betas, settlements, 0.0006, lag=1)
        self.assertFalse(path.failed)
        self.assertEqual(len(path.trades), 1)
        self.assertEqual(path.fills[0][6], 0.0)  # btc_qty == 0.0
        self.assertAlmostEqual(path.trades[0][1], 1.0 / 12.0, places=12)

        # Negative beta entry -> long alt (+1) paired with long BTC (-1 * negative = +)
        entries_neg = np.zeros_like(entries)
        betas_neg = np.full_like(betas, np.nan)
        entries_neg[1, 0] = 1
        betas_neg[1, 0] = -1.5
        path_neg = runner.simulate_newi37(opens, closes, exits, entries_neg, betas_neg, settlements, 0.0006, lag=1)
        self.assertFalse(path_neg.failed)
        _, _, _, p_alt, q_alt, p_btc, q_btc = path_neg.fills[0]
        self.assertGreater(q_btc, 0.0)
        self.assertAlmostEqual(q_alt * p_alt * (-1.5) + q_btc * p_btc, 0.0, places=12)

        # Beta clipping to [-2.0, +2.0] in signals_newi37
        n_clip = 70
        hi_c = np.full((n_clip, n_syms), 105.0)
        lo_c = np.full((n_clip, n_syms), 95.0)
        cl_c = np.full((n_clip, n_syms), 100.0)
        a0, a1 = runner.ALT_INDICES[0], runner.ALT_INDICES[1]
        for d in range(1, 65):
            r = 0.01 if d % 2 == 0 else -0.01
            cl_c[d, runner.BTC_IDX] = cl_c[d - 1, runner.BTC_IDX] * (1.0 + r)
            cl_c[d, a0] = cl_c[d - 1, a0] * (1.0 + 4.0 * r)   # raw beta ~ +4 -> clips to +2.0
            cl_c[d, a1] = cl_c[d - 1, a1] * (1.0 - 4.0 * r)   # raw beta ~ -4 -> clips to -2.0
            hi_c[d] = np.maximum(hi_c[d], cl_c[d] + 1.0)
            lo_c[d] = np.minimum(lo_c[d], cl_c[d] - 1.0)
        cl_c[62, a0] = hi_c[:62, a0].max() + 5.0
        cl_c[62, a1] = hi_c[:62, a1].max() + 5.0
        _, en_c, bt_c = runner.signals_newi37(hi_c, lo_c, cl_c, 15, 5)
        self.assertAlmostEqual(bt_c[62, 0], 2.0, places=12)
        self.assertAlmostEqual(bt_c[62, 1], -2.0, places=12)

        # Temporary cash < 0 with NAV > 0 allowed; subsequent entry skipped (cash <= 0) & EXIT of unfilled alt is no-op
        opens2 = opens.copy()
        closes2 = closes.copy()
        alt0 = runner.ALT_INDICES[0]
        opens2[3:, alt0] = 2000.0
        closes2[2:, alt0] = 2000.0
        settlements2 = settlements.copy()
        settlements2[2, 1, alt0] = 1200.0  # drains cash < 0 while unrealized gain keeps NAV > 0
        entries_skip = entries.copy()
        betas_skip = betas.copy()
        exits_skip = exits.copy()
        entries_skip[2, 1] = 1   # tries to enter day 3 while cash < 0 -> dust/zero skipped
        betas_skip[2, 1] = 1.0
        exits_skip[4, 1] = True  # EXIT for unfilled alt 1 -> must be no-op
        path_neg_cash = runner.simulate_newi37(opens2, closes2, exits_skip, entries_skip, betas_skip, settlements2, 0.0006, lag=1)
        self.assertFalse(path_neg_cash.failed)
        self.assertEqual(len(path_neg_cash.trades), 1)  # only alt 0 traded; alt 1 unfilled + EXIT no-op
        self.assertGreater(path_neg_cash.nav[-1], 1.0)

        # NAV <= 0 fails closed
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

    def test_prefix_invariance_lag1_and_lag2(self):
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
        fl_m[b_cut + 1 :] = -0.5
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

        # Bar 15: trigger 4 symbols (0, 1, 2, 3) with down close -> max 2 entered (ranked by min_disloc)
        k_sig = 15
        for i, d_val in [(0, -0.003), (1, -0.006), (2, -0.004), (3, -0.005)]:
            closes[k_sig, i] = 99.0  # close < open (100)
            disloc[k_sig, i] = d_val
            flush[k_sig, i] = -0.045

        # ATR14 is 4.0 (high=102, low=98), so stop_level = 100 - 2*4 = 92.0
        # Symbol 1 (strongest): hits stop on bar 17 close (91.0 < 92.0) -> exits at bar 18 open (lag=1) or bar 19 open (lag=2)
        closes[17, 1] = 91.0
        opens[18, 1] = 90.0
        opens[19, 1] = 89.0
        # Symbol 3 (2nd strongest): holds to 6-bar expiry (entry bar 16 -> expiry bar 22)
        opens[22, 3] = 108.0
        # Put funding at even bar 18 (bar_times[18] % 8h == 0)
        settlements[18, 1] = 0.1
        settlements[18, 3] = 0.2

        cands, atr14 = runner.signals_newi03(opens[:-1], highs[:-1], lows[:-1], closes[:-1], disloc, flush, 0.04, 0.002)
        self.assertEqual(cands[k_sig], [1, 3, 2, 0])

        fee = 0.0006
        path1 = runner.simulate_newi03(bt, opens, closes, cands, atr14, settlements, fee, lag=1)
        self.assertFalse(path1.failed)
        self.assertEqual(path1.max_bar_entries, 2)
        self.assertEqual(path1.max_concurrent, 2)
        self.assertEqual(len(path1.trades), 2)

        # Verify symbol 1 exited at bar 18 (stop) and symbol 3 exited at bar 22 (expiry)
        exits_by_sym = {f[1]: (f[0], f[3]) for f in path1.fills if f[2] == "exit"}
        self.assertEqual(exits_by_sym[1], (18, 90.0))
        self.assertEqual(exits_by_sym[3], (22, 108.0))

        # Exact hand PnL check (margin = 1.0 / 4 = 0.25 each, qty = 0.0025)
        m = 0.25
        q = m / 100.0
        pnl1 = q * (90.0 - 100.0) - q * 0.1 - m * fee - q * 90.0 * fee
        pnl3 = q * (108.0 - 100.0) - q * 0.2 - m * fee - q * 108.0 * fee
        self.assertAlmostEqual(path1.nav[-1] - 1.0, pnl1 + pnl3, places=12)

        # With lag=2, entry at bar 17, stop triggered at bar 17 close -> exit at bar 19 open
        path2 = runner.simulate_newi03(bt, opens, closes, cands, atr14, settlements, fee, lag=2)
        exits_by_sym2 = {f[1]: (f[0], f[3]) for f in path2.fills if f[2] == "exit"}
        self.assertEqual(exits_by_sym2[1], (19, 89.0))
        self.assertEqual(exits_by_sym2[3], (23, 100.0))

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
        # Huge positive funding drains NAV <= 0 on bar 16
        settlements[16, 0] = 500.0
        path = runner.simulate_newi03(bt, opens, closes, cands, atr14, settlements, 0.0006, lag=1)
        self.assertTrue(path.failed)

        # Dust skip: deplete cash <= 0 via funding on open pos (while price spike keeps NAV > 0), then new candidate skipped
        opens_d = np.full((n_bars + 1, n_syms), 100.0)
        closes_d = np.full((n_bars + 1, n_syms), 100.0)
        opens_d[16:, 0] = 1000.0
        closes_d[15:, 0] = 1000.0
        set_d = np.zeros((n_bars + 1, n_syms))
        set_d[16, 0] = 400.0  # drains cash < 0 while NAV > 0
        cands_d = [[] for _ in range(n_bars)]
        cands_d[14] = [0]
        cands_d[16] = [1]  # tries to enter bar 17 with cash < 0 -> available=0 <= 1e-12 dust skipped!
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
        # Bar 14 -> enter [0, 1] at bar 15 (expiry 21)
        cands[14] = [0, 1, 2, 3]
        # Bar 15 -> enter [2, 3] at bar 16 (concurrent reaches 4!)
        cands[15] = [2, 3, 4, 5]
        # Bar 16 -> already at 4 concurrent, so [4, 5] must NOT enter at bar 17
        cands[16] = [4, 5]
        # Bar 20 -> symbol 0 & 1 expire at bar 21; even though [0, 1] are in cands[20], same-bar reentry blocked!
        cands[20] = [0, 1, 4]
        path = runner.simulate_newi03(bt, opens, closes, cands, atr14, settlements, 0.0006, lag=1)
        self.assertFalse(path.failed)
        self.assertEqual(path.max_bar_entries, 2)
        self.assertEqual(path.max_concurrent, 4)
        bar17_entries = [f for f in path.fills if f[0] == 17 and f[2] == "entry"]
        self.assertEqual(bar17_entries, [])
        bar21_entries = [f[1] for f in path.fills if f[0] == 21 and f[2] == "entry"]
        self.assertEqual(bar21_entries, [4])  # 0 and 1 blocked by exited_on_bar; only 4 enters!


class TestEndToEndCLIAndHoldoutIsolation(unittest.TestCase):
    def setUp(self):
        self._orig_env = os.environ.get("TRADING_DATA_DIR")
        os.environ["TRADING_DATA_DIR"] = str(TRADING_DATA)
        base = TRADING_DATA / "cache" / "aws_sprint_test_lane_p"
        base.mkdir(parents=True, exist_ok=True)
        self.tmpdir = Path(tempfile.mkdtemp(prefix="lane_p_e2e_", dir=base))

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        if self._orig_env is None:
            os.environ.pop("TRADING_DATA_DIR", None)
        else:
            os.environ["TRADING_DATA_DIR"] = self._orig_env

    def _build_compact_world(self, raw: Path, post_noise: float = 0.0):
        # Compact 4-month synthetic world (2022-09..2022-12, cutoff 2022-12-03T16:00Z, last_open 2022-12-03T00:00Z)
        # Uses 2022 year so 2022_btc_relative is exercised end-to-end!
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
                # Write extra post-cutoff minutes in 2022-12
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

                # Funding 8h grid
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
                    mark_cl = cl * 1.003  # creates negative last-vs-mark dislocation
                    if m == m37[-1] and post_noise != 0.0:
                        mark_cl[ts >= last_open] = -999.0
                    k_mk = f"crypto/binance/um_markPriceKlines_1m/{sym}/{m}.parquet"
                    sz, h = _write_parquet(raw / k_mk, pd.DataFrame({"open_time": ts, "close": mark_cl}))
                    manifest_rows.append({"key": f"raw/{k_mk}", "size_bytes": sz, "sha256": h})

                    m_ts = np.arange(s_ms, end_write, runner.FIVE_MIN, dtype=np.int64)
                    oiv = np.full(len(m_ts), 1e7, dtype=float)
                    # Inject periodic 5% OI drop inside 4h bars
                    oiv[::17] *= 0.94
                    if m == m37[-1] and post_noise != 0.0:
                        oiv[m_ts >= last_open] = -999.0
                    k_mt = f"crypto/binance/um_metrics/{sym}/{m}.parquet"
                    sz, h = _write_parquet(raw / k_mt, pd.DataFrame({
                        "create_time": [runner._ms_to_utc_str(int(t)) for t in m_ts],
                        "sum_open_interest_value": oiv,
                    }))
                    manifest_rows.append({"key": f"raw/{k_mt}", "size_bytes": sz, "sha256": h})

        # Add decoy post-cutoff & holdout files that must NEVER be opened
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

    def test_e2e_cli_and_post_cutoff_invariance_and_no_holdout_open(self):
        raw1, raw2 = self.tmpdir / "raw1", self.tmpdir / "raw2"
        out1, out2 = self.tmpdir / "out1.json", self.tmpdir / "out2.json"
        m37, m03, s37, s03, last_open, cutoff = self._build_compact_world(raw1, post_noise=0.0)
        self._build_compact_world(raw2, post_noise=99999.0)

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
            with mock.patch.object(sys, "argv", ["i_crypto_lane_p.py", "--data-root", str(raw1), "--out", str(out1)]):
                runner.main()
            with mock.patch.object(sys, "argv", ["i_crypto_lane_p.py", "--data-root", str(raw2), "--out", str(out2)]):
                runner.main()

        self.assertTrue(all("2023-12" not in p and "2026-06" not in p for p in opened))
        r1 = json.loads(out1.read_text(encoding="utf-8"))
        r2 = json.loads(out2.read_text(encoding="utf-8"))
        self.assertEqual(r1["scope"], "TRAIN_ONLY_NOT_G")
        self.assertEqual(r1["prereg_sha256"], runner.FROZEN_SHA256)
        self.assertEqual(len(r1["cells"]), 18)
        self.assertEqual(r1["cells"], r2["cells"])
        self.assertEqual(r1["families"], r2["families"])
        self.assertEqual(r1["benchmarks"], r2["benchmarks"])
        self.assertNotEqual(r1["benchmarks"]["newi37_btc_um_2022"], r1["benchmarks"]["newi03_btc_um_2022"])  # 2022-09..12 vs 2022-11..12 in compact world
        self.assertEqual(set(r1["families"]), {"NEWI-37", "NEWI-03"})
        # Verify top3_excl and flatness summary fields present
        for cell in r1["cells"]:
            for sc in ("base", "cost_2x", "delay_1bar"):
                self.assertIn("max_bar_entries_observed", cell[sc])
                self.assertIn("max_concurrent_observed", cell[sc])
                self.assertIn("top3_excl_ev_bp", cell[sc])
            self.assertIn("flatness", cell)
            self.assertIn("edge", cell)

        # Frozen PREREG SHA tamper rejected
        with mock.patch.object(runner, "FROZEN_SHA256", "0" * 64):
            with mock.patch.object(sys, "argv", ["i_crypto_lane_p.py", "--data-root", str(raw1), "--out", str(self.tmpdir / "out3.json")]):
                with self.assertRaises(SystemExit) as ctx:
                    runner.main()
                self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
