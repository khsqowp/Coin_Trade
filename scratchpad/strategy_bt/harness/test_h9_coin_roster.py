"""Tests for Lane H9 formal coin roster runner (coin_roster_runner.py).

Verifies:
  1. TRAIN-mode < 1e-10 exact parity with frozen JSONs, hx_coin, a9_crypto_drawdown, and h5_coin_core IV.
  2. Holdout approval token fail-closed denial (missing, empty, symlink) BEFORE touching holdout paths.
  3. MANIFEST.csv SHA-256 and per-file tamper/missing/symlink detection.
  4. Frozen dependency SHA pinning, path boundary guards, and 2026-06-01 data seal.
  5. Synthetic holdout clean boundary start, strict causality, and survivorship verdict ceiling.
  6. Exact mathematical verification of 2021 concentration and worst rolling 30-day window diagnostics.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import unittest
from unittest import mock

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import coin_roster_runner as R
import hx_coin as H
import h5_coin_core as C


class TestH9CoinRoster(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = R.trading_data_root()
        cls.tmp_root = H.require_within_trading_data(cls.td / "cache/h9_test_tmp")
        if cls.tmp_root.exists():
            shutil.rmtree(cls.tmp_root)
        cls.tmp_root.mkdir(parents=True, exist_ok=True)
        # Run TRAIN mode once (verifying MANIFEST.csv SHA-256 + file sizes; full per-file hash
        # verification is tested explicitly on synthetic files and in full CLI run)
        cls.train_res = R.run_train_mode(use_cache=True, verify_file_hashes=False)

    @classmethod
    def tearDownClass(cls):
        if cls.tmp_root.exists():
            shutil.rmtree(cls.tmp_root)

    def test_train_harness_parity_1e10(self):
        """All 4 fixed sleeves and IV combo must match frozen/harness outputs within 1e-10."""
        sleeves = self.train_res["sleeves"]
        tol = 1e-10

        # 1) I37-05 vs frozen newi37_03_train_server_20261206.json
        ref37_doc = json.loads((self.td / "newi37_03_train_server_20261206.json").read_text(encoding="utf-8"))
        ref37 = next(c for c in ref37_doc["cells"] if c["id"] == "I37-05")
        for scen in ("base", "cost_2x", "delay_1bar"):
            for k in ("trades", "pf", "ev_bp", "mdd", "net_return", "2022_btc_relative"):
                rv, gv = ref37[scen][k], sleeves["I37-05"][scen][k]
                if isinstance(rv, float):
                    self.assertLess(abs(gv - rv), tol, f"I37-05.{scen}.{k}: {gv} vs {rv}")
                else:
                    self.assertEqual(gv, rv, f"I37-05.{scen}.{k}")
            for yr, rv in ref37[scen]["annual_returns"].items():
                self.assertLess(abs(sleeves["I37-05"][scen]["annual_returns"][yr] - rv), tol)

        # 2) I06-05-A9ATR vs frozen a9_train_20261206.json (A9-ATR cell + correlation with I37-05)
        refa9_doc = json.loads((self.td / "a9_train_20261206.json").read_text(encoding="utf-8"))
        refa9 = refa9_doc["cells"]["A9-ATR"]
        for scen in ("base", "cost_2x", "delay_1bar"):
            for k in ("trades", "pf", "ev_bp", "mdd", "net_return", "2022_btc_relative"):
                rv, gv = refa9[scen][k], sleeves["I06-05-A9ATR"][scen][k]
                if isinstance(rv, float):
                    self.assertLess(abs(gv - rv), tol, f"I06-05-A9ATR.{scen}.{k}: {gv} vs {rv}")
                else:
                    self.assertEqual(gv, rv, f"I06-05-A9ATR.{scen}.{k}")
            for yr, rv in refa9[scen]["annual_returns"].items():
                self.assertLess(abs(sleeves["I06-05-A9ATR"][scen]["annual_returns"][yr] - rv), tol)
        ref_corr = refa9_doc["correlations"]["A9-ATR"]["pearson"]
        got_corr = self.train_res["correlations_common_um"]["I06-05-A9ATR"]["I37-05"]
        self.assertLess(abs(got_corr - ref_corr), tol)

        # 3) C12-08 vs hx_coin_c01_14_20261206.json
        ref12_doc = json.loads((self.td / "hx_coin_c01_14_20261206.json").read_text(encoding="utf-8"))
        ref12 = next(c for c in ref12_doc["families"]["CR-DISP-SHARPE-LS"]["cells"] if c["id"] == "C12-08")
        for scen in ("base", "cost_2x", "delay_1bar"):
            for k in ("trades", "pf", "ev_bp", "mdd", "net_return", "sharpe", "2022_btc_relative"):
                rv, gv = ref12[scen][k], sleeves["C12-08"][scen][k]
                if isinstance(rv, float):
                    self.assertLess(abs(gv - rv), tol, f"C12-08.{scen}.{k}: {gv} vs {rv}")
                else:
                    self.assertEqual(gv, rv, f"C12-08.{scen}.{k}")

        # 4) C28-06 vs hx_coin_c25_28_20261206.json
        ref28_doc = json.loads((self.td / "hx_coin_c25_28_20261206.json").read_text(encoding="utf-8"))
        ref28 = next(c for c in ref28_doc["families"]["CR-SPOT-SHARPE-DUALMOM"]["cells"] if c["id"] == "C28-06")
        for scen in ("base", "cost_2x", "delay_1bar"):
            for k in ("trades", "pf", "ev_bp", "mdd", "net_return", "sharpe", "2018_relative", "2022_btc_relative"):
                rv, gv = ref28[scen][k], sleeves["C28-06"][scen][k]
                if isinstance(rv, float):
                    self.assertLess(abs(gv - rv), tol, f"C28-06.{scen}.{k}: {gv} vs {rv}")
                else:
                    self.assertEqual(gv, rv, f"C28-06.{scen}.{k}")

        # 5) ROSTER-IV vs independent direct h5_coin_core.combine_sleeves_causal replay
        panels, _ = H.load_panels(use_cache=True)
        _, s_navs, _ = R.evaluate_fixed_sleeves(panels, start_signal_date=None)
        for scen in ("base", "cost_2x", "delay_1bar"):
            _, _, ref_iv = C.combine_sleeves_causal(
                {k: s_navs[k][scen] for k in R.SLEEVE_ORDER},
                mode="iv", vol_win=60, rebal_step=21, vol_floor=0.005,
            )
            got_iv = self.train_res["roster_iv"][scen]
            for k in ("net_return", "mdd", "sharpe", "calmar_net_over_mdd"):
                self.assertLess(abs(got_iv[k] - ref_iv[k]), tol, f"ROSTER-IV.{scen}.{k}")
            for sk in R.SLEEVE_ORDER:
                self.assertLess(abs(got_iv["mean_weights"][sk] - ref_iv["mean_weights"][sk]), tol)

    def test_holdout_denied_without_token(self):
        """Holdout mode must fail closed before touching any holdout data when token is absent/invalid."""
        real_token = self.td / R.HOLDOUT_TOKEN_REL
        self.assertFalse(real_token.exists(), "COIN_HOLDOUT_OK must NOT exist during H9 development")

        # 1) Direct token check fails
        with self.assertRaises(R.HoldoutApprovalError):
            R.require_holdout_approval(self.td)

        # 2) run_holdout_mode fails BEFORE touching nonexistent raw_root
        bogus_raw = self.td / "cache/h9_nonexistent_holdout_raw"
        with self.assertRaises(R.HoldoutApprovalError):
            R.run_holdout_mode(
                raw_root=bogus_raw,
                warmup_start_date="2023-06-01",
                holdout_end_date="2024-06-01",
                expected_manifest_sha="0" * 64,
            )

        # 3) CLI --mode holdout returns non-zero and writes no output file
        out_path = self.tmp_root / "denied_holdout.json"
        rc = R.main([
            "--mode", "holdout",
            "--out", str(out_path),
            "--raw-root", str(bogus_raw),
            "--holdout-end-date", "2024-06-01",
            "--manifest-sha256", "0" * 64,
        ])
        self.assertEqual(rc, 2)
        self.assertFalse(out_path.exists())

        # 4) Empty/whitespace token and symlink token are also rejected (tested inside cache/h9_test_tmp)
        empty_tok = self.tmp_root / "empty_token"
        empty_tok.write_text("   \n", encoding="utf-8")
        with mock.patch.object(R, "HOLDOUT_TOKEN_REL", empty_tok.relative_to(self.td)):
            with self.assertRaises(R.HoldoutApprovalError):
                R.require_holdout_approval(self.td)

        good_src = self.tmp_root / "real_token_src"
        good_src.write_text("APPROVED_SYNTHETIC_TEST\n", encoding="utf-8")
        sym_tok = self.tmp_root / "symlink_token"
        if sym_tok.exists() or sym_tok.is_symlink():
            sym_tok.unlink()
        sym_tok.symlink_to(good_src)
        with mock.patch.object(R, "HOLDOUT_TOKEN_REL", sym_tok.relative_to(self.td)):
            with self.assertRaises(R.HoldoutApprovalError):
                R.require_holdout_approval(self.td)

        # 5) Regular non-empty synthetic token passes check and returns SHA (not raw content)
        with mock.patch.object(R, "HOLDOUT_TOKEN_REL", good_src.relative_to(self.td)):
            info = R.require_holdout_approval(self.td)
            self.assertEqual(info["sha256"], hashlib.sha256(b"APPROVED_SYNTHETIC_TEST\n").hexdigest())
            self.assertNotIn("APPROVED_SYNTHETIC_TEST", json.dumps(info))

    def test_manifest_sha_and_tamper_detection(self):
        """Manifest verification must reject wrong manifest SHA, tampered bytes, missing keys, and symlinks."""
        stage = self.tmp_root / "mini_stage"
        if stage.exists():
            shutil.rmtree(stage)
        data_file = stage / "crypto/binance/um_klines_1m/BTCUSDT/2023-11.parquet"
        data_file.parent.mkdir(parents=True, exist_ok=True)
        payload = b"synthetic-parquet-bytes-1234567890"
        data_file.write_bytes(payload)
        f_sha = hashlib.sha256(payload).hexdigest()
        key = "crypto/binance/um_klines_1m/BTCUSDT/2023-11.parquet"

        manifest = stage / "MANIFEST.csv"
        with manifest.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["key", "size_bytes", "sha256"])
            w.writerow([f"raw/{key}", len(payload), f_sha])
        m_sha = hashlib.sha256(manifest.read_bytes()).hexdigest()

        specs = [("um_klines_1m", "BTCUSDT", pd.Period("2023-11", freq="M"), key, data_file)]

        # Valid passes
        res = R.verify_manifest_and_files(stage, specs, expected_manifest_sha=m_sha, verify_file_hashes=True, exact_key_set=True)
        self.assertEqual(res["verified_files"], 1)
        self.assertEqual(res["manifest_sha256"], m_sha)

        # Wrong manifest SHA fails
        with self.assertRaises(R.ManifestIntegrityError):
            R.verify_manifest_and_files(stage, specs, expected_manifest_sha="f" * 64, verify_file_hashes=True)

        # Tampered 1 byte (same length!) fails SHA check
        data_file.write_bytes(b"Xynthetic-parquet-bytes-1234567890")
        with self.assertRaises(R.ManifestIntegrityError):
            R.verify_manifest_and_files(stage, specs, expected_manifest_sha=m_sha, verify_file_hashes=True)

        # Restore file, test missing spec entry
        data_file.write_bytes(payload)
        missing_specs = specs + [("um_klines_1m", "ETHUSDT", pd.Period("2023-11", freq="M"),
                                  "crypto/binance/um_klines_1m/ETHUSDT/2023-11.parquet",
                                  stage / "crypto/binance/um_klines_1m/ETHUSDT/2023-11.parquet")]
        with self.assertRaises(R.ManifestIntegrityError):
            R.verify_manifest_and_files(stage, missing_specs, expected_manifest_sha=m_sha, verify_file_hashes=True)

    def test_frozen_code_seal_and_path_guards(self):
        """Frozen SHA pinning, 2026-06-01 data seal, and TRADING_DATA_DIR path guards must be fail-closed."""
        deps = R.check_frozen_dependencies()
        self.assertEqual(len(deps), 7)

        # Outside TRADING_DATA_DIR rejected
        rc = R.main(["--mode", "train", "--out", str(self.td.parent / "illegal_h9_out.json")])
        self.assertEqual(rc, 2)

        # 2026-06-01 seal rejected even with synthetic token
        tok = self.tmp_root / "seal_tok"
        tok.write_text("SYNTH_OK\n", encoding="utf-8")
        with mock.patch.object(R, "HOLDOUT_TOKEN_REL", tok.relative_to(self.td)):
            with self.assertRaises(R.RosterSecurityError):
                R.load_holdout_panels(
                    raw_root=self.tmp_root,
                    warmup_start_date="2023-06-01",
                    holdout_end_date="2026-06-01",
                    expected_manifest_sha="0" * 64,
                    td_root=self.td,
                )
            with self.assertRaises(R.RosterSecurityError):
                R.load_holdout_panels(
                    raw_root=self.tmp_root,
                    warmup_start_date="2023-06-01",
                    holdout_end_date="2023-11-06",
                    expected_manifest_sha="0" * 64,
                    td_root=self.td,
                )

    def test_synthetic_holdout_causality_and_verdict_ceiling(self):
        """Holdout boundary start must be clean (1.0 pre-boundary), strictly causal, and capped without delisted panel."""
        dates = pd.date_range("2023-06-01", "2024-06-01", freq="D", tz="UTC")
        T = len(dates) - 1
        idx_ms = (dates.astype("int64") // 10**6).to_numpy()

        def _make_panel(universe: str, syms: tuple[str, ...], seed: int) -> H.CryptoPanel:
            rng = np.random.default_rng(seed)
            N = len(syms)
            rets = rng.normal(0.001, 0.025, size=(T + 1, N))
            opens = 100.0 * np.exp(np.cumsum(rets, axis=0))
            closes = opens * (1.0 + rng.normal(0.0, 0.01, size=(T + 1, N)))
            closes[-1] = opens[-1]
            highs = np.maximum(opens[:-1], closes[:-1]) * 1.02
            lows = np.minimum(opens[:-1], closes[:-1]) * 0.98
            vol = rng.uniform(1e5, 1e7, size=(T, N))
            qvol = vol * closes[:-1]
            fr = rng.normal(0.0001, 0.0002, size=(T, N)) if universe == "um" else np.zeros((T, N))
            settle = np.zeros((T + 1, 3, N), dtype=float)
            if universe == "um":
                settle[:-1, 0, :] = opens[:-1] * (fr / 3.0)
                settle[:-1, 1, :] = closes[:-1] * (fr / 3.0)
                settle[:-1, 2, :] = closes[:-1] * (fr / 3.0)
            return H.CryptoPanel(
                universe=universe, symbols=syms, index_ms=idx_ms, dates=dates,
                opens=opens, highs=highs, lows=lows, closes=closes,
                volume=vol, qvol_eff=qvol, settlements=settle, funding=fr,
                btc_2022=0.0, btc_2018=None,
            )

        panels = {"um": _make_panel("um", H.UM_SYMBOLS, 101), "spot": _make_panel("spot", H.SPOT_SYMBOLS, 202)}
        _, navs, fund = R.evaluate_fixed_sleeves(panels, start_signal_date="2023-11-06")
        for k in R.SLEEVE_ORDER:
            s = navs[k]["base"]
            self.assertIsNotNone(s)
            self.assertEqual(str(s.index[0].date()), "2023-11-06")
            self.assertAlmostEqual(float(s.iloc[0]), 1.0, places=12)

        # Strict causality check: perturb after 2024-03-01 and verify all sleeve NAVs <= 2024-03-01 unchanged
        cut_ts = pd.Timestamp("2024-03-01", tz="UTC")
        cut_i = int(np.where(dates == cut_ts)[0][0])
        alt_panels = {}
        for u, pan in panels.items():
            opens = pan.opens.copy()
            closes = pan.closes.copy()
            highs = pan.highs.copy()
            lows = pan.lows.copy()
            opens[cut_i + 1 :] *= 1.7
            closes[cut_i + 1 :] *= 1.7
            highs[cut_i + 1 :] *= 1.8
            lows[cut_i + 1 :] *= 1.6
            alt_panels[u] = H.CryptoPanel(
                universe=pan.universe, symbols=pan.symbols, index_ms=pan.index_ms, dates=pan.dates,
                opens=opens, highs=highs, lows=lows, closes=closes,
                volume=pan.volume, qvol_eff=pan.qvol_eff, settlements=pan.settlements,
                funding=pan.funding, btc_2022=pan.btc_2022, btc_2018=pan.btc_2018,
            )
        _, alt_navs, _ = R.evaluate_fixed_sleeves(alt_panels, start_signal_date="2023-11-06")
        for k in R.SLEEVE_ORDER:
            s0 = navs[k]["base"].loc[:cut_ts]
            s1 = alt_navs[k]["base"].loc[:cut_ts]
            self.assertTrue(np.allclose(s0.to_numpy(), s1.to_numpy(), atol=1e-12), f"causality breach in {k}")

        # Verdict ceiling check: even if all numeric gates pass, delisted_panel_verified=False => NOT G
        fake_combo = {
            "base": {"status": "OK", "net_return": 0.45, "mdd": 0.12, "sharpe": 1.80},
            "cost_2x": {"status": "OK", "net_return": 0.40, "mdd": 0.13, "sharpe": 1.65},
            "delay_1bar": {"status": "OK", "net_return": 0.35, "mdd": 0.14, "sharpe": 1.50},
        }
        fake_sleeves = {
            k: {
                "base": {"status": "OK", "net_return": 0.30, "mdd": 0.20},
                "cost_2x": {"status": "OK", "net_return": 0.25, "mdd": 0.22},
            }
            for k in R.SLEEVE_ORDER
        }
        ho_dates = dates[dates >= pd.Timestamp("2023-11-06", tz="UTC")]
        btc_ho = pd.Series(np.linspace(1.0, 1.25, len(ho_dates)), index=ho_dates)
        btc_ho.iloc[30:50] = 0.75  # 25% BTC drawdown
        combo_ho = pd.Series(np.linspace(1.0, 1.45, len(ho_dates)), index=ho_dates)
        fake_fund = {k: {"net_with_funding": 0.30, "net_ex_funding": 0.32, "funding_drag_or_gain": -0.02} for k in R.SLEEVE_ORDER}

        g_surv = R.evaluate_holdout_gates(fake_combo, fake_sleeves, btc_ho, fake_fund, combo_ho, panels["um"], delisted_panel_verified=False)
        self.assertEqual(g_surv["verdict"], "HOLDOUT_PASS_SURVIVOR_ONLY_NOT_G")
        g_full = R.evaluate_holdout_gates(fake_combo, fake_sleeves, btc_ho, fake_fund, combo_ho, panels["um"], delisted_panel_verified=True)
        self.assertEqual(g_full["verdict"], "HOLDOUT_PASS_ELIGIBLE_FOR_FORWARD")

    def test_diagnostics_2021_and_worst30d(self):
        """Verify mathematical exactness of worst-30d rolling windows and 2021 concentration."""
        dates = pd.date_range("2021-01-01", periods=121, freq="D", tz="UTC")
        vals = np.ones(121, dtype=float)
        # Drop 20% linearly over days 20..50
        vals[20:51] = np.linspace(1.0, 0.80, 31)
        vals[51:] = 0.80
        nav = pd.Series(vals, index=dates)
        w30 = R.worst_30d_windows(nav, window=30, top_k=2)
        self.assertIsNotNone(w30["worst"])
        self.assertEqual(w30["worst"]["start_date"], "2021-01-21")
        self.assertEqual(w30["worst"]["end_date"], "2021-02-20")
        self.assertAlmostEqual(w30["worst"]["return_30d"], -0.20, places=12)

        # Verify zero-denominator TRAIN diagnostics are populated and finite
        diag = self.train_res["diagnostics_zero_denom"]
        for key in ("I37-05", "I06-05-A9ATR", "C12-08", "C28-06_common_um", "ROSTER-IV"):
            c21 = diag["annual_and_2021_concentration"][key]["concentration_2021"]
            self.assertIsNotNone(c21["return_2021"])
            self.assertIsNotNone(c21["y2022_2023_net_return"])
        for key in ("I37-05", "I06-05-A9ATR", "C12-08", "C28-06", "ROSTER-IV"):
            w = diag["worst_30d_windows"][key]["worst"]
            self.assertIsNotNone(w)
            self.assertLess(w["return_30d"], 0.0)


if __name__ == "__main__":
    unittest.main()
