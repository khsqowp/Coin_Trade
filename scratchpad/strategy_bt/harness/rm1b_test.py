"""RM1B tests: frozen-simulator parity, regime determinism, and re-score bookkeeping.

Run: TRADING_DATA_DIR=... .venv/bin/python -B scratchpad/strategy_bt/harness/rm1b_test.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import rm1b_nav as N
import rm1b_rescore as S
import rm1_rescore as R
from rm1_benchmark import BenchmarkSuite
from rm1_regime import label_regimes
from rm1b_nav import MANIFEST, OUTPUTS

PATHS = None


def paths():
    global PATHS
    if PATHS is None:
        PATHS = N.build_paths()
    return PATHS


def on_disk(key):
    return pd.read_csv(Path(os.environ["TRADING_DATA_DIR"]) / OUTPUTS[key])


class FrozenSimulatorParity(unittest.TestCase):
    """CSV paths must equal the frozen simulator's daily NAV on every TRAIN session."""

    def test_us_paths_match_simulator_exactly(self):
        for key, sim_key in (("us_60_40", "us_60_40"), ("us_etf_ew", "us_etf_ew")):
            sim_nav = paths()[sim_key]["nav"]
            csv = on_disk(key)
            self.assertEqual(len(csv), len(sim_nav))
            np.testing.assert_allclose(csv["nav"].to_numpy(), sim_nav.to_numpy(), rtol=0, atol=1e-10)

    def test_us_summary_metrics_match_simulator(self):
        for key in ("us_60_40", "us_etf_ew"):
            item = paths()[key]
            recomputed = N._recompute(item["nav"], 252)
            for metric in ("net_return", "sharpe", "mdd"):
                self.assertAlmostEqual(recomputed[metric], item["sim_metrics"][metric], delta=1e-9, msg=metric)

    def test_coin_alt_paths_match_simulator_before_liquidation_row(self):
        sim = paths()["coin_alt_ew"]
        csv = on_disk("coin_alt_ew")
        self.assertEqual(len(csv), 1095)
        self.assertEqual(csv["date"].iloc[-1], "2023-10-31")
        self.assertFalse(sim["failed"])
        np.testing.assert_allclose(csv["nav"].to_numpy(), sim["nav"].to_numpy(), rtol=0, atol=1e-10)

    def test_coin_summary_gap_is_terminal_liquidation_only(self):
        # Simulator metrics include the 2023-11-01 liquidation row, which is outside TRAIN.
        sim_net = paths()["coin_alt_ew"]["sim_metrics"]["net_return"]
        csv_net = N._recompute(paths()["coin_alt_ew"]["nav"], 365)["net_return"]
        self.assertTrue(0 < (1 + csv_net) / (1 + sim_net) - 1 < 0.005)

    def test_manifest_hash_tamper_is_rejected(self):
        manifest = json.loads(S._read_rel(MANIFEST))
        manifest["series"]["us_60_40"]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            S.load_rm1b("us_60_40", manifest)


class RegimeDeterminism(unittest.TestCase):
    def test_labels_repeatable_and_causal_on_real_series(self):
        btc = R.load_nav("hx_nav/coin_btc_spot.csv", "coin")
        spy = R.load_nav("hx_nav/us_spy.csv", "us")
        for nav, market in ((btc, "coin"), (spy, "us")):
            full = label_regimes(nav, market)
            pd.testing.assert_series_equal(full, label_regimes(nav.copy(), market))
            for cut in (len(nav) // 3, len(nav) // 2, len(nav) - 200):
                truncated = nav.iloc[:cut + 1].copy()
                truncated.iloc[-1] *= 1000  # future-only perturbation at the cut
                pd.testing.assert_series_equal(full.iloc[:cut], label_regimes(truncated, market).iloc[:cut])


class ScoringBookkeeping(unittest.TestCase):
    def test_flip_years_detects_single_year_dependence(self):
        idx = pd.date_range("2019-01-01", periods=730, freq="D")
        diff = pd.Series(0.0, index=idx)
        diff[idx.year == 2019] = 0.01
        diff[idx.year == 2020] = -0.001
        self.assertEqual(S.year_flips(diff), [2019])
        balanced = pd.Series(np.r_[np.full(365, .001), np.full(365, .001)], index=idx)
        self.assertEqual(S.year_flips(balanced), [])

    def test_paired_replication_matches_benchmark_suite(self):
        btc = R.load_nav("hx_nav/coin_btc_spot.csv", "coin")
        alt_nav = pd.read_csv(Path(os.environ["TRADING_DATA_DIR"]) / OUTPUTS["coin_alt_ew"])
        alt_nav = pd.Series(alt_nav["nav"].to_numpy(), index=pd.to_datetime(alt_nav["date"]))
        labels = label_regimes(btc, "coin")
        cand = R.cr3_funding_nav(json.loads(R.read_pinned("CR3_results_20261206.json")))
        suite = BenchmarkSuite("coin", {"ALT_EW": alt_nav}, gross_btc=btc)
        res = suite.score(cand, labels)
        for name in ("ALT_EW", "BTC", "BTC_CASH_50_50"):
            diff = S.paired_log_excess(suite, name, cand)
            self.assertAlmostEqual(float(np.expm1(diff.sum())),
                                   res[name]["groups"]["all"]["relative_return"], places=9, msg=name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
