"""Tests for Lane H10 delisted/collapsed crypto panel diagnostic."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import h10_delisted_panel as H10
import hx_coin as H
import i_crypto_lane_p_r2 as lane_p
import i_crypto_lane_s as lane_s
import plugins_coin as pc1
import plugins_coin_r3 as pc3


def _make_synthetic_dynamic_panel(n_days: int = 160, seed: int = 7) -> H10.DynamicPanel:
    """Create a synthetic 10-coin panel where coin 8 lists late (day 20), has a 1-day gap (day 60),
    and delists at day 95; coin 9 rallies hard then crashes -95% before delisting at day 120."""
    rng = np.random.default_rng(seed)
    n_syms = 10
    syms = ("BTCUSDT",) + tuple(f"ALT{i}USDT" for i in range(1, n_syms))
    start_ms = 1604188800000
    idx_ms = start_ms + np.arange(n_days + 1, dtype=np.int64) * lane_s.DAY
    dates = pd.to_datetime(idx_ms, unit="ms", utc=True)

    rets = rng.normal(0.001, 0.03, size=(n_days + 1, n_syms))
    # Coin 9 rallies strongly days 30..85 so momentum/breakout longs it, then crashes before delist day 110
    rets[30:85, 9] = 0.04
    rets[85:111, 9] = -0.10
    closes = 100.0 * np.exp(np.cumsum(rets, axis=0))
    opens = closes * np.exp(rng.normal(0.0, 0.005, size=(n_days + 1, n_syms)))
    closes[-1] = opens[-1]
    highs = np.maximum(opens[:-1], closes[:-1]) * (1.0 + rng.uniform(0.005, 0.03, size=(n_days, n_syms)))
    lows = np.minimum(opens[:-1], closes[:-1]) * (1.0 - rng.uniform(0.005, 0.03, size=(n_days, n_syms)))
    volume = rng.uniform(1e4, 5e4, size=(n_days, n_syms))
    qvol_eff = volume * closes[:-1]
    settlements = np.zeros((n_days + 1, 3, n_syms), dtype=float)
    funding = np.zeros((n_days, n_syms), dtype=float)

    tradable = np.ones((n_days + 1, n_syms), dtype=bool)
    mark_opens = opens.copy()
    mark_closes = closes.copy()

    # Coin 8: lists day 20, missing internal day 60, delists day 95
    tradable[:20, 8] = False
    tradable[60, 8] = False
    tradable[96:, 8] = False
    # Coin 9: lists day 10, delists day 110
    tradable[:10, 9] = False
    tradable[111:, 9] = False

    for col in (8, 9):
        for p in range(n_days + 1):
            if not tradable[p, col]:
                opens[p, col] = np.nan
                closes[p, col] = np.nan
                if p < n_days:
                    highs[p, col] = np.nan
                    lows[p, col] = np.nan
                    volume[p, col] = np.nan
                    qvol_eff[p, col] = np.nan
        # Carry mark price ONLY on internal missing day 60 for coin 8
        mark_opens[:20, 8] = np.nan
        mark_closes[:20, 8] = np.nan
        mark_opens[60, 8] = mark_closes[59, 8]
        mark_closes[60, 8] = mark_closes[59, 8]
        mark_opens[96:, 8] = np.nan
        mark_closes[96:, 8] = np.nan
        mark_opens[:10, 9] = np.nan
        mark_closes[:10, 9] = np.nan
        mark_opens[111:, 9] = np.nan
        mark_closes[111:, 9] = np.nan

    delist_day = tuple([None] * 8 + [95, 110])
    panel = H.CryptoPanel(
        universe="um", symbols=syms, index_ms=idx_ms, dates=dates,
        opens=opens, highs=highs, lows=lows, closes=closes,
        volume=volume, qvol_eff=qvol_eff, settlements=settlements, funding=funding,
        btc_2022=-0.5, btc_2018=None,
    )
    return H10.DynamicPanel(
        panel=panel, tradable=tradable, mark_opens=mark_opens, mark_closes=mark_closes,
        delist_day=delist_day, injected=("ALT8USDT", "ALT9USDT"), coin_meta={},
    )


class TestH10DelistedPanel(unittest.TestCase):
    def test_1_exact_baseline_parity(self):
        """Dynamic simulators must match frozen hx_coin / lane_p / lane_s to <1e-11 on base panels."""
        panels, _ = H.load_panels(use_cache=True)
        um, sp = panels["um"], panels["spot"]
        um_dp = H10.wrap_base_panel(um)
        sp_dp = H10.wrap_base_panel(sp)

        # C12-08
        r_c12 = H10.evaluate_candidate("C12-08", um_dp)
        days12 = np.arange(105, um.n_complete, 5, dtype=int)
        t12 = pc1.c12_disp_sharpe_ls(um.signal_frame(), days12, 30, 0.4)
        for name, (fee, lag) in H.SCENARIOS.items():
            ref_path, _, _ = H.simulate_weights(um, days12, t12, fee, lag, long_only=False)
            ref_sc = lane_s.score(ref_path, um.dates, um.symbols, um.btc_2022, um.btc_2018)
            self.assertAlmostEqual(r_c12[name]["net_return"], ref_sc["net_return"], places=11)
            self.assertAlmostEqual(r_c12[name]["mdd"], ref_sc["mdd"], places=11)
            self.assertEqual(r_c12[name]["trades"], ref_sc["trades"])

        # C28-06
        r_c28 = H10.evaluate_candidate("C28-06", sp_dp)
        days28 = np.arange(50, sp.n_complete, 5, dtype=int)
        t28 = pc3.c28_spot_sharpe_dualmom_vt(sp.signal_frame(), days28, 21, 0.22)
        for name, (fee, lag) in H.SCENARIOS.items():
            ref_path, _, _ = H.simulate_weights(sp, days28, t28, fee, lag, long_only=True)
            ref_sc = lane_s.score(ref_path, sp.dates, sp.symbols, sp.btc_2022, sp.btc_2018)
            self.assertAlmostEqual(r_c28[name]["net_return"], ref_sc["net_return"], places=11)
            self.assertAlmostEqual(r_c28[name]["mdd"], ref_sc["mdd"], places=11)
            self.assertEqual(r_c28[name]["trades"], ref_sc["trades"])

        # I37-05
        r_i37 = H10.evaluate_candidate("I37-05", um_dp)
        sf_um = um.signal_frame()
        sig37 = lane_p.signals_newi37(sf_um.highs, sf_um.lows, sf_um.closes, 25, 10)
        for name, (fee, lag) in H.SCENARIOS.items():
            ref_path = lane_p.simulate_newi37(um.opens, um.closes, *sig37, um.settlements, fee, lag)
            ref_sc = lane_p.score(ref_path, um.dates, H.ALT_SYMBOLS, um.btc_2022)
            self.assertAlmostEqual(r_i37[name]["net_return"], ref_sc["net_return"], places=11)
            self.assertAlmostEqual(r_i37[name]["mdd"], ref_sc["mdd"], places=11)
            self.assertEqual(r_i37[name]["trades"], ref_sc["trades"])

        # I06-05
        r_i06 = H10.evaluate_candidate("I06-05", um_dp)
        sig06 = lane_s.signals_newi06(sf_um.highs, sf_um.lows, sf_um.closes, sf_um.qvol_eff, 1.25, 0.85)
        for name, (fee, lag) in H.SCENARIOS.items():
            ref_path = lane_s.simulate_newi06(um.opens, um.closes, *sig06, um.settlements, fee, lag)
            ref_sc = lane_s.score(ref_path, um.dates, um.symbols, um.btc_2022, um.btc_2018)
            self.assertAlmostEqual(r_i06[name]["net_return"], ref_sc["net_return"], places=11)
            self.assertAlmostEqual(r_i06[name]["mdd"], ref_sc["mdd"], places=11)
            self.assertEqual(r_i06[name]["trades"], ref_sc["trades"])

    def test_2_accounting_conservation_and_delist_haircut(self):
        """Episode PnL sum must equal final NAV - 1.0 even with forced delisting & haircut."""
        dp = _make_synthetic_dynamic_panel(n_days=160)
        # Force holding coin 9 long right through delist day 110
        days = np.array([40, 105], dtype=int)
        targets = np.zeros((2, 10), dtype=float)
        targets[0, 9] = 0.5
        targets[1, 9] = 0.5

        navs = {}
        for hc in (0.0, 0.5, 1.0):
            path, _, _, ev = H10.simulate_weights_dynamic(
                dp, days, targets, fee=0.0006, lag=1, long_only=True, delist_long_haircut=hc,
            )
            self.assertFalse(path.failed)
            self.assertEqual(len(ev), 1)
            self.assertEqual(ev[0]["symbol"], "ALT9USDT")
            self.assertEqual(ev[0]["day"], 110)
            ep_sum = sum(p for p, _, _ in path.trades)
            self.assertAlmostEqual(ep_sum, path.nav[-1] - 1.0, places=10)
            navs[hc] = path.nav[-1]
        self.assertGreater(navs[0.0], navs[0.5])
        self.assertGreater(navs[0.5], navs[1.0])

        # Also check I37-05 and I06-05 accounting conservation on synthetic panel
        sf = dp.panel.signal_frame()
        ex37, en37, b37, alt_idx, _ = H10.signals_newi37_dynamic(sf, 15, 5)
        p37, _ = H10.simulate_newi37_dynamic(dp, ex37, en37, b37, alt_idx, 0.0006, 1, 0.5)
        self.assertFalse(p37.failed)
        self.assertAlmostEqual(sum(p for p, _, _ in p37.trades), p37.nav[-1] - 1.0, places=10)

        ex06, en06 = H10.signals_newi06_dynamic(sf, 0.8, 2.0)
        p06, _ = H10.simulate_newi06_dynamic(dp, ex06, en06, 0.0006, 1, 0.5)
        self.assertFalse(p06.failed)
        self.assertAlmostEqual(sum(p for p, _, _ in p06.trades), p06.nav[-1] - 1.0, places=10)

    def test_3_causality_with_dynamic_delisting(self):
        """Perturbing all rows > d must not alter any signals at <= d."""
        dp = _make_synthetic_dynamic_panel(n_days=160)
        sf1 = dp.panel.signal_frame()
        sf2 = sf1.copy()
        d_cut = 80
        sf2.opens[d_cut + 1:] *= 3.7
        sf2.highs[d_cut + 1:] *= 4.1
        sf2.lows[d_cut + 1:] *= 0.2
        sf2.closes[d_cut + 1:] *= 2.9
        sf2.qvol_eff[d_cut + 1:] *= 9.0

        days = np.arange(35, d_cut + 1, 5, dtype=int)
        w12_1 = pc1.c12_disp_sharpe_ls(sf1, days, 20, 0.4)
        w12_2 = pc1.c12_disp_sharpe_ls(sf2, days, 20, 0.4)
        np.testing.assert_allclose(w12_1, w12_2, atol=1e-12)

        w28_1 = pc3.c28_spot_sharpe_dualmom_vt(sf1, days, 21, 0.22)
        w28_2 = pc3.c28_spot_sharpe_dualmom_vt(sf2, days, 21, 0.22)
        np.testing.assert_allclose(w28_1, w28_2, atol=1e-12)

        ex37_1, en37_1, b37_1, _, _ = H10.signals_newi37_dynamic(sf1, 15, 5)
        ex37_2, en37_2, b37_2, _, _ = H10.signals_newi37_dynamic(sf2, 15, 5)
        np.testing.assert_array_equal(ex37_1[: d_cut + 1], ex37_2[: d_cut + 1])
        np.testing.assert_array_equal(en37_1[: d_cut + 1], en37_2[: d_cut + 1])
        np.testing.assert_allclose(b37_1[: d_cut + 1], b37_2[: d_cut + 1], equal_nan=True)

        ex06_1, en06_1 = H10.signals_newi06_dynamic(sf1, 1.0, 1.5)
        ex06_2, en06_2 = H10.signals_newi06_dynamic(sf2, 1.0, 1.5)
        np.testing.assert_array_equal(ex06_1[: d_cut + 1], ex06_2[: d_cut + 1])
        np.testing.assert_array_equal(en06_1[: d_cut + 1], en06_2[: d_cut + 1])

    def test_4_strict_cutoff_breaks_before_post_cutoff_and_path_guard(self):
        """Kraken reader must stop BEFORE parsing post-cutoff OHLCV and enforce TRADING_DATA_DIR."""
        td = Path(os.environ["TRADING_DATA_DIR"])
        tmp_dir = td / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=tmp_dir, suffix=".zip", delete=False) as tf:
            zpath = Path(tf.name)
        try:
            ts_ok = H10.CUTOFF_SEC - 86400
            ts_cut = H10.CUTOFF_SEC
            ts_post = H10.CUTOFF_SEC + 86400
            # Post-cutoff row has non-numeric garbage in OHLC; if parser reads it, float() raises!
            csv_body = (
                f"{ts_ok},10,11,9,10.5,100,5\n"
                f"{ts_cut},10.5,12,10,11,120,6\n"
                f"{ts_post},CORRUPT,CORRUPT,CORRUPT,CORRUPT,CORRUPT,0\n"
            )
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("TESTUSD_1440.csv", csv_body)
            df = H10.read_kraken_daily_strict_train(zpath, "TESTUSD")
            self.assertEqual(len(df), 2)
            self.assertEqual(int(df["ts"].max()), ts_cut)
        finally:
            if zpath.exists():
                zpath.unlink()

        # Path outside TRADING_DATA_DIR must fail closed
        with self.assertRaises(Exception):
            H10.require_within_trading_data(Path("/tmp/outside_h10_test.json"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
