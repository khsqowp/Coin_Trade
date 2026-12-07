"""BA2 tests for survivor_only / with_delisted loaders, PIT liquidity filter, and SURVIVORSHIP_FLAG."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest
from unittest import mock

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from ba2_eval import compare_survivorship_pair, evaluate_cell
from ba2_loaders import (
    COIN_TRAIN_CUTOFF,
    US_TRAIN_CUTOFF,
    assert_train_dates_coin,
    assert_train_dates_us,
    compute_pit_liquidity_mask,
    load_coin_universe,
    load_us_etf_universe,
    make_synthetic_coin_panel,
    slice_coin_panel_prefix,
    trading_data_root,
)
from ba2_registry import make_cell_spec


class TestBA2SurvivorshipAndPIT(unittest.TestCase):
    def test_real_loaders_survivor_vs_delisted_and_cutoffs(self) -> None:
        surv = load_coin_universe("survivor_only", min_qvol_usd=1_000_000.0)
        delist = load_coin_universe("with_delisted", min_qvol_usd=1_000_000.0)
        us = load_us_etf_universe("survivor_only")

        # Identical UTC calendar across both coin modes
        self.assertTrue(surv.dates.equals(delist.dates))
        self.assertEqual(surv.n_complete, delist.n_complete)
        self.assertLessEqual(surv.dates.max(), pd.Timestamp(COIN_TRAIN_CUTOFF, tz="UTC"))
        self.assertLessEqual(us.dates.max(), pd.Timestamp(US_TRAIN_CUTOFF))

        # Survivor count vs Delisted cohort presence
        self.assertEqual(surv.n_symbols, 35)
        self.assertEqual(sum(surv.is_delisted_symbol), 0)
        self.assertEqual(delist.n_symbols, 54)
        self.assertEqual(sum(delist.is_delisted_symbol), 19)
        self.assertGreaterEqual(int(np.isfinite(delist.spot_closes).any(axis=0).sum()), 40)

        # Provenance & scope labels
        self.assertEqual(surv.scope_label, "TRAIN_ONLY_NOT_G")
        self.assertFalse(surv.g_eligible)
        self.assertFalse(us.delisted_panel_available)
        self.assertFalse(us.g_eligible)
        self.assertIn("binance_delisted/MANIFEST.csv", delist.provenance["delisted_manifest"]["binance_delisted_manifest"])

    def test_holdout_sealed_and_path_guards_fail_closed(self) -> None:
        with self.assertRaises(ValueError):
            assert_train_dates_coin(pd.date_range("2023-11-05", "2023-11-07", tz="UTC"))
        with self.assertRaises(ValueError):
            assert_train_dates_coin(pd.date_range("2026-06-01", "2026-06-02", tz="UTC"))
        with self.assertRaises(ValueError):
            assert_train_dates_us(pd.date_range("2018-10-25", "2018-10-29"))
        with self.assertRaises(ValueError):
            assert_train_dates_us(pd.date_range("2026-06-01", "2026-06-02"))
        with self.assertRaises(ValueError):
            load_coin_universe("invalid_mode")
        with mock.patch.dict(os.environ, {"TRADING_DATA_DIR": "/tmp/forbidden_path"}):
            with self.assertRaises(Exception):
                trading_data_root()
        with mock.patch.dict(os.environ, {"TRADING_DATA_DIR": ""}):
            with self.assertRaises(Exception):
                trading_data_root()

    def test_pit_liquidity_filter_is_strictly_causal(self) -> None:
        rng = np.random.default_rng(77)
        T, N = 120, 8
        closes = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.02, size=(T, N)), axis=0))
        qvol = rng.uniform(500_000.0, 5_000_000.0, size=(T, N))
        tradable = np.ones((T, N), dtype=bool)
        # Make col 1 illiquid early, then suddenly explode in volume after day 60
        qvol[:61, 1] = 100_000.0
        qvol[61:, 1] = 500_000_000.0
        # Make col 2 halt permanently after day 70
        tradable[71:, 2] = False
        qvol[71:, 2] = np.nan

        full_mask = compute_pit_liquidity_mask(qvol, closes, tradable, min_qvol_usd=1_000_000.0)
        # Col 1 must NOT be eligible on day 60 despite huge spike on day 61+
        self.assertFalse(bool(full_mask[60, 1]))
        # Col 2 must NOT be eligible after halt
        self.assertFalse(bool(full_mask[71:, 2].any()))

        # Prefix truncation bit-for-bit equality
        for d in (25, 60, 75, 110):
            trunc_mask = compute_pit_liquidity_mask(
                qvol[: d + 1], closes[: d + 1], tradable[: d + 1], min_qvol_usd=1_000_000.0
            )
            self.assertTrue(np.array_equal(full_mask[: d + 1], trunc_mask), f"PIT mask leak at day {d}")

            # Future perturbation invariance
            q_alt = qvol.copy()
            q_alt[d + 1 :] = 1e12
            alt_mask = compute_pit_liquidity_mask(q_alt, closes, tradable, min_qvol_usd=1_000_000.0)
            self.assertTrue(np.array_equal(full_mask[: d + 1], alt_mask[: d + 1]), f"PIT future leak at day {d}")

        # SA2 step-change test: catches centered-window mutation on trailing 21d median
        q_step = np.full((42, 1), 100_000.0)
        q_step[21:, 0] = 10_000_000.0
        c_step = np.full((42, 1), 100.0)
        t_step = np.ones((42, 1), dtype=bool)
        m_step = compute_pit_liquidity_mask(q_step, c_step, t_step, min_qvol_usd=1_000_000.0, window=21, min_obs_7d=6)
        self.assertFalse(bool(m_step[21, 0]), "Centered-window lookahead leaked at index 21")
        self.assertTrue(bool(m_step[31, 0]), "Trailing 21d median should pass at index 31")

        # Verify slice_coin_panel_prefix preserves eligible[:d+1]
        syn = make_synthetic_coin_panel(n_days=140, mode="with_delisted", seed=12)
        d_cut = 90
        syn_cut = slice_coin_panel_prefix(syn, d_cut)
        self.assertTrue(np.array_equal(syn.eligible[: d_cut + 1], syn_cut.eligible))

    def test_survivorship_flag_detection_synthetic_collapse(self) -> None:
        """Paired survivor_only vs with_delisted run must trigger SURVIVORSHIP_FLAG on delisted collapses."""
        p_surv = make_synthetic_coin_panel(n_days=160, n_survivors=8, n_delisted=4, seed=42, mode="survivor_only")
        p_del = make_synthetic_coin_panel(n_days=160, n_survivors=8, n_delisted=4, seed=42, mode="with_delisted")

        # M6 guarantee: both panels share bit-identical survivor prices, volumes, funding, and PIT mask
        self.assertEqual(p_surv.symbols, p_del.symbols[:8])
        self.assertTrue(np.array_equal(p_surv.opens, p_del.opens[:, :8]))
        self.assertTrue(np.array_equal(p_surv.closes, p_del.closes[:, :8]))
        self.assertTrue(np.array_equal(p_surv.funding, p_del.funding[:, :8]))
        self.assertTrue(np.array_equal(p_surv.eligible, p_del.eligible[:, :8]))

        # Short-reversal buys recent steep losers -> catches falling delisted coins and suffers forced exits!
        params = {"lb": 2, "k": 3, "rebal_step": 1, "vol_norm": False}
        c_surv = make_cell_spec(
            market="coin", plugin="ba2_coin_short_reversal", universe_mode="survivor_only",
            params=params, cost_mult=1.0, lag=1, min_qvol_usd=1_000_000.0, delist_haircut=0.30,
        )
        c_del = make_cell_spec(
            market="coin", plugin="ba2_coin_short_reversal", universe_mode="with_delisted",
            params=params, cost_mult=1.0, lag=1, min_qvol_usd=1_000_000.0, delist_haircut=0.30,
        )
        self.assertEqual(c_surv.pair_key, c_del.pair_key)
        self.assertNotEqual(c_surv.cell_id, c_del.cell_id)

        r_surv = evaluate_cell(c_surv, p_surv, n_null_shifts=0, run_oos_checks=False)
        r_del = evaluate_cell(c_del, p_del, n_null_shifts=0, run_oos_checks=False)
        pair = compare_survivorship_pair(r_surv, r_del)

        self.assertTrue(pair["SURVIVORSHIP_FLAG"], f"Expected SURVIVORSHIP_FLAG=True, got {pair}")
        self.assertGreater(pair["forced_delist_exits"], 0)
        self.assertFalse(pair["survivor_g_eligible"])
        self.assertEqual(pair["survivor_scope_label"], "TRAIN_ONLY_NOT_G")
        self.assertEqual(r_surv["survivorship_warning"], "SURVIVOR_ONLY_EXPLORATORY_ONLY")

        # Negative control: identical metrics -> SURVIVORSHIP_FLAG must be False
        fake_del = dict(r_surv)
        fake_del["universe_mode"] = "with_delisted"
        fake_del["cell_id"] = c_del.cell_id
        fake_del["metrics"] = dict(r_surv["metrics"], forced_delist_exits=0)
        pair_clean = compare_survivorship_pair(r_surv, fake_del)
        self.assertFalse(pair_clean["SURVIVORSHIP_FLAG"])
        self.assertEqual(pair_clean["flag_reasons"], [])


if __name__ == "__main__":
    unittest.main()
