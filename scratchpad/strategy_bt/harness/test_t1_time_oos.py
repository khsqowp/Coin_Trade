"""Lane T1 unit, causality, parity, short-funding accounting, delisting, and guard tests."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import c1_universe as C1
import h10_delisted_panel as h10
import hx_coin as H
import i_crypto_lane_s as lane_s
import plugins_coin as pc1
import plugins_coin_r3 as pc3
import t1_data as T1
import t1_run as T1R


def _make_synth_panel(n_comp: int = 160, n_syms: int = 8, delist_col: int | None = None, delist_day: int | None = None) -> h10.DynamicPanel:
    rng = np.random.default_rng(20261206)
    start_ms = int(pd.Timestamp("2019-01-01T00:00:00Z").value // 10**6)
    index_ms = np.arange(start_ms, start_ms + (n_comp + 1) * T1.DAY, T1.DAY, dtype=np.int64)
    dates = pd.to_datetime(index_ms, unit="ms", utc=True)
    syms = ("BTCUSDT",) + tuple(f"ALT{i}USDT" for i in range(1, n_syms))

    # Build clean OHLC paths with trends so signals trigger
    rets = rng.normal(0.001, 0.03, size=(n_comp + 1, n_syms))
    rets[70:100, 1] += 0.025
    rets[95:125, 2] -= 0.025
    opens = 100.0 * np.exp(np.cumsum(rets, axis=0))
    closes = opens * np.exp(rng.normal(0.0, 0.01, size=(n_comp + 1, n_syms)))
    closes[-1] = opens[-1]
    highs = np.maximum(opens[:-1], closes[:-1]) * 1.015
    lows = np.minimum(opens[:-1], closes[:-1]) * 0.985
    volume = np.full((n_comp, n_syms), 1e5, dtype=float)
    qvol = volume * closes[:-1]
    settlements = np.zeros((n_comp + 1, 3, n_syms), dtype=float)
    funding = np.zeros((n_comp, n_syms), dtype=float)
    tradable = np.ones((n_comp + 1, n_syms), dtype=bool)
    mark_opens = opens.copy()
    mark_closes = closes.copy()
    ddays: list[int | None] = [None] * n_syms

    if delist_col is not None and delist_day is not None:
        tradable[delist_day + 1 :, delist_col] = False
        opens[delist_day + 1 :, delist_col] = np.nan
        closes[delist_day + 1 :, delist_col] = np.nan
        highs[delist_day + 1 :, delist_col] = np.nan
        lows[delist_day + 1 :, delist_col] = np.nan
        volume[delist_day + 1 :, delist_col] = np.nan
        qvol[delist_day + 1 :, delist_col] = np.nan
        mark_opens[delist_day + 1 :, delist_col] = np.nan
        mark_closes[delist_day + 1 :, delist_col] = np.nan
        ddays[delist_col] = delist_day

    panel = H.CryptoPanel(
        universe="spot", symbols=syms, index_ms=index_ms, dates=dates,
        opens=opens, highs=highs, lows=lows, closes=closes,
        volume=volume, qvol_eff=qvol, settlements=settlements, funding=funding,
        btc_2022=0.0, btc_2018=None,
    )
    return h10.DynamicPanel(
        panel=panel, tradable=tradable, mark_opens=mark_opens, mark_closes=mark_closes,
        delist_day=tuple(ddays), injected=(), coin_meta={},
    )


class TestT1TimeOOS(unittest.TestCase):
    def test_1_holdout_and_path_guards_fail_closed(self) -> None:
        with self.assertRaises(ValueError):
            T1.assert_train_month_allowed("2023-12")
        with self.assertRaises(ValueError):
            T1.assert_train_month_allowed("2024-01")
        T1.assert_train_month_allowed("2023-11")
        with self.assertRaises(ValueError):
            T1.build_real_um_2020_panel(
                ("BTCUSDT",), end_open_ms=T1.LAST_OPEN + T1.DAY, use_cache=False,
            )
        # Reject deprecated/external output path
        with self.assertRaises(Exception):
            T1R.save_nav_csv(Path("/tmp/t1_forbidden_out.csv"), pd.Series([1.0], index=[pd.Timestamp("2020-01-01", tz="UTC")]))

    def test_2_frozen_nav_parity_within_csv_rounding(self) -> None:
        panels = T1R.load_frozen_panels()
        spot8_dp = h10.wrap_base_panel(panels["spot"])
        um15_dp = h10.wrap_base_panel(panels["um"])

        for cid, dp, ref_fn in (
            ("C28-06", spot8_dp, "coin_c28_06.csv"),
            ("I37-05", um15_dp, "coin_i37_05.csv"),
            ("C12-08", um15_dp, "coin_c12_08.csv"),
        ):
            res = T1R.run_fixed_candidate_t1(cid, dp, 0.0, scenarios={"base": T1R.SCENARIOS["base"]})
            ref = T1R.load_existing_nav_csv(ref_fn)
            chk = T1R.nav_parity_check(res["base_nav"], ref)
            self.assertLess(chk["max_abs_nav_err"], T1R.NAV_CSV_ATOL, f"{cid} parity err={chk['max_abs_nav_err']}")

        # Slice SPOT8 to 2018-07-01..2020-10-31 and check exact prefix parity for C28-06
        spot8_oos = T1.slice_dynamic_panel_time(spot8_dp, T1.START_SPOT_2018, T1.OOS_END_OPEN)
        res_oos = T1R.run_fixed_candidate_t1("C28-06", spot8_oos, 0.0, scenarios={"base": T1R.SCENARIOS["base"]})
        ref_c28 = T1R.load_existing_nav_csv("coin_c28_06.csv")
        chk_prefix = T1R.nav_parity_check(res_oos["base_nav"].iloc[:-1], ref_c28)
        self.assertLess(chk_prefix["max_abs_nav_err"], T1R.NAV_CSV_ATOL)

    def test_3_conservative_short_funding_exact_accounting(self) -> None:
        # Constant-price panel: holding a 50% short + 50% long for D days at 3bp/day on short leg ONLY
        # must deduct strictly positive cost on short leg, 0 on long-only C28, and reconcile trades == nav - 1.
        dp = _make_synth_panel(n_comp=160, n_syms=8)
        # C28-06 is long-only -> 0bp and 3bp short funding must be IDENTICAL
        r28_0 = T1R.run_fixed_candidate_t1("C28-06", dp, 0.0, scenarios={"base": T1R.SCENARIOS["base"]})
        r28_3 = T1R.run_fixed_candidate_t1("C28-06", dp, 3.0, scenarios={"base": T1R.SCENARIOS["base"]})
        np.testing.assert_allclose(r28_0["base_nav"].to_numpy(), r28_3["base_nav"].to_numpy(), atol=1e-12, rtol=0.0)

        # C12-08 & I37-05 have short legs -> 3bp conservative short funding must strictly reduce final NAV
        # AND sum(trade pnls) must reconcile with final NAV - 1.0!
        for cid in ("C12-08", "I37-05"):
            r0 = T1R.run_fixed_candidate_t1(cid, dp, 0.0, scenarios={"base": T1R.SCENARIOS["base"]})
            r3 = T1R.run_fixed_candidate_t1(cid, dp, 3.0, scenarios={"base": T1R.SCENARIOS["base"]})
            n0 = float(r0["base_nav"].iloc[-1])
            n3 = float(r3["base_nav"].iloc[-1])
            self.assertLess(n3, n0, f"{cid}: 3bp conservative short funding must reduce NAV ({n3} vs {n0})")
            pnl_sum_3 = sum(p for p, _, _ in r3["base_path"].trades)
            self.assertAlmostEqual(pnl_sum_3, n3 - 1.0, places=9, msg=f"{cid} trade PnL vs NAV mismatch")

    def test_4_strict_causality_all_three_candidates(self) -> None:
        dp = _make_synth_panel(n_comp=160, n_syms=8, delist_col=3, delist_day=130)
        cut = 120
        sf_orig = C1.make_signal_frame(dp.panel)
        sf_mut = sf_orig.copy()
        # Perturb all OHLCV strictly after cut
        sf_mut.opens[cut + 1 :] *= 1.9
        sf_mut.highs[cut + 1 :] *= 1.9
        sf_mut.lows[cut + 1 :] *= 0.5
        sf_mut.closes[cut + 1 :] *= 1.9

        # I37-05
        ex0, en0, eb0, _, _, _, _ = T1.signals_newi37_t1(sf_orig, dp.delist_day, 25, 10)
        ex1, en1, eb1, _, _, _, _ = T1.signals_newi37_t1(sf_mut, dp.delist_day, 25, 10)
        np.testing.assert_array_equal(ex0[: cut + 1], ex1[: cut + 1])
        np.testing.assert_array_equal(en0[: cut + 1], en1[: cut + 1])
        np.testing.assert_allclose(np.nan_to_num(eb0[: cut + 1]), np.nan_to_num(eb1[: cut + 1]), atol=1e-15)

        # C12-08 & C28-06
        for days_arr, fn, args in (
            (np.arange(105, 160, 5, dtype=int), pc1.c12_disp_sharpe_ls, (30, 0.4)),
            (np.arange(50, 160, 5, dtype=int), pc3.c28_spot_sharpe_dualmom_vt, (21, 0.22)),
        ):
            w0 = fn(sf_orig, days_arr, *args)
            w1 = fn(sf_mut, days_arr, *args)
            pre = days_arr <= cut
            np.testing.assert_allclose(w0[pre], w1[pre], atol=1e-15)

    def test_5_delist_forced_liquidation_and_slot_release(self) -> None:
        # Verify a delisting coin triggers forced liquidation and releases its I37 slot after delist_day
        dp = _make_synth_panel(n_comp=160, n_syms=8, delist_col=1, delist_day=90)
        sf = C1.make_signal_frame(dp.panel)
        ex, en, eb, alt_idx, _, in_sig_hist, _ = T1.signals_newi37_t1(sf, dp.delist_day, 25, 10)
        # ALT1 is alt slot 0 (col 1). After delist_day=90, in_sig_hist[:, 0] must become 0!
        self.assertTrue(np.all(in_sig_hist[91:, 0] == 0), "I37 signal slot did not release after delisting")
        path, events = T1.simulate_newi37_t1(dp, ex, en, eb, alt_idx, 0.0006, 1, short_funding_bps_day=3.0)
        self.assertFalse(path.failed)
        # Trade PnL must reconcile with NAV even with delist liquidation + 3bp short funding
        self.assertAlmostEqual(sum(p for p, _, _ in path.trades), path.nav[-1] - 1.0, places=9)

    def test_7_nav_export_preserves_initial_and_terminal_rows(self) -> None:
        idx = pd.date_range("2020-10-30", periods=3, tz="UTC")
        nav = pd.Series([1.0, 1.01, 0.98], index=idx)
        with tempfile.TemporaryDirectory(dir=T1.trading_data_root() / "cache") as directory:
            path = Path(directory) / "nav.csv"
            metadata = T1R.save_nav_csv(path, nav)
            frame = pd.read_csv(path)
            self.assertEqual(metadata["rows"], 3)
            np.testing.assert_allclose(frame["nav"], nav)
            np.testing.assert_allclose(frame["daily_ret"], [np.nan, 0.01, np.nan])

    def test_6_circular_shift_null_smoke_and_stitch_consistency(self) -> None:
        dp = _make_synth_panel(n_comp=160, n_syms=8, delist_col=2, delist_day=125)
        for cid in ("I37-05", "C12-08", "C28-06"):
            fbps = 0.0 if cid == "C28-06" else 3.0
            res = T1R.run_fixed_candidate_t1(cid, dp, fbps, scenarios={"base": T1R.SCENARIOS["base"]})
            obs_net = float(res["scenarios"]["base"]["net_return"])
            obs_sh = res["scenarios"]["base"]["sharpe"]
            obs_rets = H.daily_returns(res["base_nav"]).dropna().to_numpy(dtype=float)
            if cid == "I37-05":
                nres = T1R.run_null_i37_t1(dp, res["aux"], fbps, obs_net, obs_sh, obs_rets, n_draws=20, seed=42)
            else:
                nres = T1R.run_null_weights_t1(
                    dp, res["aux"]["warmup"], res["aux"]["days"], res["aux"]["targets"],
                    res["aux"]["long_only"], fbps, obs_net, obs_sh, obs_rets, n_draws=20, seed=42,
                )
            self.assertEqual(nres["n_draws"], 20)
            self.assertEqual(nres["n_failed_draws"], 0)
            self.assertTrue(0.0 < nres["emp_p_net"] <= 1.0)

        # Verify stitch_navs chains returns cleanly
        idx1 = pd.date_range("2020-10-28", "2020-11-01", freq="D", tz="UTC")
        idx2 = pd.date_range("2020-11-01", "2020-11-05", freq="D", tz="UTC")
        s1 = pd.Series([1.0, 1.02, 1.04, 1.06, 1.05], index=idx1)
        s2 = pd.Series([1.0, 1.01, 1.03, 1.02, 1.05], index=idx2)
        st = T1R.stitch_navs(s1, s2)
        # Product of daily returns <= 2020-10-31 (1.06) * returns >= 2020-11-01 (1.05) = 1.113
        self.assertAlmostEqual(float(st.iloc[-1]), 1.06 * 1.05, places=10)
        self.assertAlmostEqual(float(H.daily_returns(st).iloc[-1]), 1.02 / 1.03 - 1, places=10)


if __name__ == "__main__":
    unittest.main()
