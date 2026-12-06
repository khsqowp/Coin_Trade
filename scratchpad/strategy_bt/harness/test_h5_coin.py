"""Unit, parity, accounting, leave-out, causality, and path-guard tests for Lane H5."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import hx_coin as H
import plugins_coin as P1
import plugins_coin_r3 as P3
import h5_coin_core as C


class TestH5Coin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panels, _ = H.load_panels(use_cache=True)
        cls.plugins = {p.name: p for p in list(P1.REF_PLUGINS) + list(P1.PLUGINS) + list(P3.PLUGINS)}

    def test_fast_sim_exact_parity_synthetic_and_real(self):
        # 1) Synthetic with fees, 8h funding, sign flips
        T, N = 40, 4
        dates = pd.date_range("2022-01-01", periods=T + 1, freq="D", tz="UTC")
        idx = (dates.astype("int64") // 10**6).to_numpy()
        rng = np.random.default_rng(123)
        opens = 100.0 * np.exp(np.cumsum(rng.normal(0.001, 0.03, size=(T + 1, N)), axis=0))
        closes = opens * (1.0 + rng.normal(0.0, 0.01, size=(T + 1, N)))
        closes[-1] = opens[-1]
        highs = np.maximum(opens[:-1], closes[:-1]) * 1.01
        lows = np.minimum(opens[:-1], closes[:-1]) * 0.99
        settle = opens[:, None, :] * rng.normal(0.0001, 0.0004, size=(T + 1, 3, N))
        panel = H.CryptoPanel(
            universe="um", symbols=("A", "B", "C", "D"), index_ms=idx, dates=dates,
            opens=opens, highs=highs, lows=lows, closes=closes,
            volume=np.ones((T, N)), qvol_eff=np.ones((T, N)),
            settlements=settle, funding=np.zeros((T, N)),
            btc_2022=-0.5, btc_2018=None,
        )
        days = np.arange(0, T, 4, dtype=int)
        raw_w = rng.normal(0.0, 1.0, size=(len(days), N))
        targets = raw_w / np.maximum(1.0, np.abs(raw_w).sum(axis=1, keepdims=True))

        path, _, _ = H.simulate_weights(panel, days, targets, fee=0.0006, lag=1, long_only=False)
        sc = H.lane_s.score(path, panel.dates, panel.symbols, -0.5, None)
        ns = H.nav_series(path, panel.dates)
        sh_ref = H.daily_sharpe(ns)

        failed, net_f, sh_f, mdd_f = C.simulate_weights_fast(
            panel.opens, panel.closes, panel.settlements, days, targets, fee=0.0006, lag=1
        )
        self.assertFalse(failed)
        self.assertAlmostEqual(net_f, sc["net_return"], places=12)
        self.assertAlmostEqual(mdd_f, sc["mdd"], places=12)
        self.assertAlmostEqual(sh_f, sh_ref, places=12)

        # 2) Real strategies: C28-06 (Spot) and C12-08 (UM with 8h funding)
        for fname, a, b in (("CR-SPOT-SHARPE-DUALMOM", 21, 0.22), ("CR-DISP-SHARPE-LS", 30, 0.4)):
            plug = self.plugins[fname]
            pan = self.panels[plug.universe]
            sf = pan.signal_frame()
            days_r = np.arange(plug.warmup, pan.n_complete, int(plug.step(a, b)), dtype=int)
            targ_r = plug.fn(sf, days_r, a, b)
            path_r, _, _ = H.simulate_weights(pan, days_r, targ_r, *H.SCENARIOS["base"], long_only=plug.long_only)
            sc_r = H.lane_s.score(path_r, pan.dates, pan.symbols, pan.btc_2022, pan.btc_2018)
            sh_r = H.daily_sharpe(H.nav_series(path_r, pan.dates))
            f_r, net_r, sh_fast, mdd_r = C.simulate_weights_fast(
                pan.opens, pan.closes, pan.settlements, days_r, targ_r, *H.SCENARIOS["base"]
            )
            self.assertFalse(f_r)
            self.assertAlmostEqual(net_r, sc_r["net_return"], places=11, msg=fname)
            self.assertAlmostEqual(mdd_r, sc_r["mdd"], places=11, msg=fname)
            self.assertAlmostEqual(sh_fast, sh_r, places=11, msg=fname)

    def test_circular_shift_null_and_dsr_bounds(self):
        plug = self.plugins["CR-SPOT-SHARPE-DUALMOM"]
        pan = self.panels["spot"]
        sf = pan.signal_frame()
        days = np.arange(plug.warmup, pan.n_complete, int(plug.step(21, 0.22)), dtype=int)
        targets = plug.fn(sf, days, 21, 0.22)
        path, _, _ = H.simulate_weights(pan, days, targets, *H.SCENARIOS["base"], long_only=True)
        ns = H.nav_series(path, pan.dates)
        dr = H.daily_returns(ns).dropna().to_numpy(dtype=float)

        s1, n1, sh1 = C.run_circular_shift_null_weights(
            pan, plug.warmup, days, targets, float(ns.iloc[-1] - 1.0), H.daily_sharpe(ns), dr,
            {"h2": 399, "cum": 6863}, n_draws=30, seed=777,
        )
        s2, n2, sh2 = C.run_circular_shift_null_weights(
            pan, plug.warmup, days, targets, float(ns.iloc[-1] - 1.0), H.daily_sharpe(ns), dr,
            {"h2": 399, "cum": 6863}, n_draws=30, seed=777,
        )
        self.assertTrue(np.array_equal(n1, n2))
        self.assertTrue(np.array_equal(sh1, sh2))
        self.assertEqual(s1["n_draws"], 30)
        self.assertGreaterEqual(s1["emp_p_net"], 1.0 / 31.0 - 1e-12)
        self.assertLessEqual(s1["emp_p_net"], 1.0)
        dsr_h2 = s1["multi_testing"]["h2"]["dsr"]
        dsr_cum = s1["multi_testing"]["cum"]["dsr"]
        self.assertGreaterEqual(dsr_h2, dsr_cum)  # larger denominator => stricter (lower) DSR

    def test_leaveout_drops_symbols_and_conserves_pnl(self):
        um = self.panels["um"]
        drop3 = {"RUNEUSDT", "UNIUSDT", "AAVEUSDT"}

        # 1) Weight plugin (C12-08)
        sc_w, _, path_w = C.eval_single_cell(self.plugins["CR-DISP-SHARPE-LS"], um, 30, 0.4, drop_symbols=drop3)
        sub_syms = tuple(s for s in um.symbols if s not in drop3)
        dec_w = C.symbol_contribution_breakdown(path_w, sub_syms)
        self.assertAlmostEqual(dec_w["total_episode_pnl"], sc_w["base"]["net_return"], places=11)
        self.assertTrue(drop3.isdisjoint(set(sub_syms)))

        # 2) Frozen NEWI-06 (I06-05) leave-out
        sc_06, _, path_06 = C.eval_single_cell(self.plugins["NEWI-06"], um, 1.25, 0.85, drop_symbols=drop3)
        dec_06 = C.symbol_contribution_breakdown(path_06, um.symbols)
        for row in dec_06["by_symbol"]:
            if row["symbol"] in drop3:
                self.assertEqual(row["trades"], 0)
                self.assertAlmostEqual(row["pnl"], 0.0, places=12)
        self.assertAlmostEqual(dec_06["total_episode_pnl"], sc_06["base"]["net_return"], places=11)

        # 3) Frozen NEWI-37 (I37-05) leave-out
        sc_37, _, path_37 = C.eval_single_cell(self.plugins["NEWI-37"], um, 25, 10, drop_symbols=drop3)
        dec_37 = C.symbol_contribution_breakdown(path_37, H.ALT_SYMBOLS)
        for row in dec_37["by_symbol"]:
            if row["symbol"] in drop3:
                self.assertEqual(row["trades"], 0)
                self.assertAlmostEqual(row["pnl"], 0.0, places=12)
        self.assertAlmostEqual(dec_37["total_episode_pnl"], sc_37["base"]["net_return"], places=11)

        # 4) Dropping BTCUSDT on a Spot weights plugin (does not use btc_idx)
        sp = self.panels["spot"]
        sc_sp, _, path_sp = C.eval_single_cell(
            self.plugins["CR-SPOT-SHARPE-DUALMOM"], sp, 21, 0.22, drop_symbols={"BTCUSDT"}
        )
        sp_sub_syms = tuple(s for s in sp.symbols if s != "BTCUSDT")
        dec_sp = C.symbol_contribution_breakdown(path_sp, sp_sub_syms)
        self.assertAlmostEqual(dec_sp["total_episode_pnl"], sc_sp["base"]["net_return"], places=11)
        self.assertNotIn("BTCUSDT", sp_sub_syms)

    def test_combo_strict_causality(self):
        rng = np.random.default_rng(99)
        dates = pd.date_range("2021-01-01", periods=300, freq="D", tz="UTC")
        s1 = pd.Series(np.exp(np.cumsum(rng.normal(0.001, 0.02, 300))), index=dates)
        s2 = pd.Series(np.exp(np.cumsum(rng.normal(0.0005, 0.01, 300))), index=dates)
        s3 = pd.Series(np.exp(np.cumsum(rng.normal(0.0008, 0.03, 300))), index=dates)

        cutoff_i = 180
        s1_alt, s2_alt, s3_alt = s1.copy(), s2.copy(), s3.copy()
        s1_alt.iloc[cutoff_i + 1 :] *= np.linspace(1.0, 2.5, len(dates) - cutoff_i - 1)
        s2_alt.iloc[cutoff_i + 1 :] *= np.linspace(1.0, 0.4, len(dates) - cutoff_i - 1)
        s3_alt.iloc[cutoff_i + 1 :] *= np.linspace(1.0, 3.0, len(dates) - cutoff_i - 1)

        for mode in ("ew", "iv"):
            nav0, w0, _ = C.combine_sleeves_causal({"A": s1, "B": s2, "C": s3}, mode=mode, vol_win=60, rebal_step=21)
            nav1, w1, _ = C.combine_sleeves_causal({"A": s1_alt, "B": s2_alt, "C": s3_alt}, mode=mode, vol_win=60, rebal_step=21)
            self.assertTrue(np.allclose(nav0.iloc[: cutoff_i + 1], nav1.iloc[: cutoff_i + 1], atol=1e-12), mode)
            self.assertTrue(np.allclose(w0.iloc[:cutoff_i], w1.iloc[:cutoff_i], atol=1e-12), mode)
            # Weights must sum to 1 and be non-negative
            self.assertTrue(np.allclose(w0.sum(axis=1), 1.0, atol=1e-12), mode)
            self.assertTrue((w0.to_numpy() >= -1e-12).all(), mode)

    def test_nav_export_guards(self):
        td = H._trading_data_root()
        bad_dates = pd.date_range("2023-11-05", periods=3, freq="D", tz="UTC")
        bad_nav = pd.Series([1.0, 1.01, 1.02], index=bad_dates)
        # Exceeds 2023-11-06 cutoff
        with self.assertRaises(ValueError):
            C.export_nav_csv(bad_nav, td / "cache/h5_test_bad.csv", cutoff_date="2023-11-06")
        # Outside TRADING_DATA_DIR (rejected fail-closed before any I/O)
        good_dates = pd.date_range("2023-11-01", periods=3, freq="D", tz="UTC")
        good_nav = pd.Series([1.0, 1.01, 1.02], index=good_dates)
        with self.assertRaises((ValueError, RuntimeError)):
            C.export_nav_csv(good_nav, td.parent / "outside_h5_bad.csv")


if __name__ == "__main__":
    unittest.main()
