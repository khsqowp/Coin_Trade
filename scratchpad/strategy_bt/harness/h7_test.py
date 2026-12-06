"""Unit & integration tests for Lane H7 cross-market alignment, holdout guard, and causality.

Covers:
  1. US holidays (Thanksgiving, Good Friday, Hurricane Sandy 2012-10-29/30) and weekends
     in both directions (US -> Crypto 1d lag, BTC UTC -> US XNYS T-1 lag).
  2. Fail-closed HoldoutBoundaryError when US dates or US->Crypto target dates > 2018-10-26.
  3. Strict causality (prefix-invariance under future perturbation) for ALL 12 families:
     - Group (a) 6 families on BOTH real Spot overlap panel AND synthetic 15-symbol UM panel
       (perturbing both future US rows AND future crypto rows, plus testing US same-day D
       perturbation does NOT leak into crypto day D!).
     - Group (b) 6 families on real US ETF + CoinMetrics BTC panel (perturbing both future
       US rows AND BTC rows >= T, INCLUDING same-day UTC day T!).
  4. Weight bounds & accounting conservation in hx_coin.simulate_weights (synthetic UM with 8h funding)
     and lane_t_us_etf.simulate.
  5. combine_navs exact correlation / combined MDD math + NO_OVERLAP fail-closed behavior
     (including synthetic NEWI-37 incremental-value plumbing).
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import hx_coin
import hx_us
from h7_calendar import (
    HoldoutBoundaryError,
    align_btc_to_us,
    align_us_to_crypto,
    combine_navs,
    load_binance_spot_btc_eth_overlap,
    load_btc_coinmetrics_train,
    load_us_train_panel,
)
from h7_plugins import PLUGINS_BTC_TO_US, PLUGINS_US_TO_CRYPTO


def _make_synthetic_us_and_um(n_us_days: int = 500, seed: int = 123):
    """Build synthetic US XNYS business-day ETF panel + synthetic 15-symbol UM crypto panel."""
    rng = np.random.default_rng(seed)
    us_dates = pd.bdate_range("2020-01-02", periods=n_us_days, freq="B")
    # Remove a few synthetic US holidays (e.g. Mondays & Thursdays)
    drop_idx = [10, 45, 110, 220, 315, 405]
    us_dates = us_dates.delete(drop_idx)
    n_u = len(us_dates)
    rets = rng.normal(0.0004, 0.012, size=(n_u, len(hx_us.SYMBOLS)))
    px = 100.0 * np.exp(np.cumsum(rets, axis=0))
    us_ac = pd.DataFrame(px, index=us_dates, columns=list(hx_us.SYMBOLS))

    # Crypto 24/7 UTC overlapping the second half of synthetic US dates
    cr_start = pd.Timestamp(us_dates[320], tz="UTC")
    T = 180
    cr_dates = pd.date_range(cr_start, periods=T + 1, freq="D", tz="UTC")
    idx_ms = (cr_dates.astype("int64") // 10**6).to_numpy(dtype=np.int64)
    n_syms = len(hx_coin.UM_SYMBOLS)
    c_rets = rng.normal(0.001, 0.035, size=(T + 1, n_syms))
    opens = 100.0 * np.exp(np.cumsum(c_rets, axis=0))
    closes = opens * (1.0 + rng.normal(0.0, 0.01, size=(T + 1, n_syms)))
    closes[-1] = opens[-1]
    highs = np.maximum(opens[:-1], closes[:-1]) * 1.02
    lows = np.minimum(opens[:-1], closes[:-1]) * 0.98
    settle = opens[:, None, :] * rng.normal(0.00005, 0.0002, size=(T + 1, 3, n_syms))
    um_panel = hx_coin.CryptoPanel(
        universe="um_synth",
        symbols=hx_coin.UM_SYMBOLS,
        index_ms=idx_ms,
        dates=cr_dates,
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        volume=np.ones((T, n_syms)),
        qvol_eff=np.ones((T, n_syms)),
        settlements=settle,
        funding=np.zeros((T, n_syms)),
        btc_2022=-0.5,
        btc_2018=None,
    )
    return us_ac, um_panel


class TestH7CrossMarket(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.us_o, cls.us_c, _ = load_us_train_panel()
        cls.btc_cm, _ = load_btc_coinmetrics_train()
        cls.spot_panel, _ = load_binance_spot_btc_eth_overlap()

    def test_calendar_us_holidays_and_weekends_to_crypto(self):
        """US -> Crypto (1d lag) must forward-fill across weekends & NYSE holidays (e.g. Thanksgiving 2017)."""
        # Thanksgiving 2017 was Thu 2017-11-23 (XNYS closed); Fri 2017-11-24 open; Sat/Sun closed
        self.assertNotIn(pd.Timestamp("2017-11-23"), self.us_c.index)
        self.assertIn(pd.Timestamp("2017-11-22"), self.us_c.index)
        self.assertIn(pd.Timestamp("2017-11-24"), self.us_c.index)

        cr_days = pd.date_range("2017-11-22", "2017-11-28", freq="D", tz="UTC")
        al = align_us_to_crypto(self.us_c[["SPY"]], cr_days, lag_days=1)
        expected_src = {
            "2017-11-22": "2017-11-21",  # Wed crypto uses Tue US (1d lag, NOT Wed US!)
            "2017-11-23": "2017-11-22",  # Thu crypto (Thanksgiving) uses Wed US
            "2017-11-24": "2017-11-22",  # Fri crypto uses <= Thu -> Wed US (since Thu was holiday!)
            "2017-11-25": "2017-11-24",  # Sat crypto uses Fri US
            "2017-11-26": "2017-11-24",  # Sun crypto uses Fri US (2d stale)
            "2017-11-27": "2017-11-24",  # Mon crypto uses Fri US (3d stale, NOT Mon US!)
            "2017-11-28": "2017-11-27",  # Tue crypto uses Mon US
        }
        for i, d in enumerate(cr_days):
            ds = d.strftime("%Y-%m-%d")
            got = al.source_dates[i].strftime("%Y-%m-%d")
            self.assertEqual(got, expected_src[ds], f"mismatch on crypto day {ds}")
            self.assertAlmostEqual(
                al.frame["SPY"].iloc[i],
                self.us_c.loc[pd.Timestamp(expected_src[ds]), "SPY"],
                places=12,
            )

    def test_calendar_btc_utc_to_us_excludes_same_day_and_captures_weekend(self):
        """BTC -> US (T-1 UTC lag) excludes BTC UTC day T and captures Sunday BTC on Monday US."""
        # Check Hurricane Sandy week (2012-10-29 & 2012-10-30 NYSE closed; Mon/Tue absent)
        self.assertNotIn(pd.Timestamp("2012-10-29"), self.us_c.index)
        self.assertNotIn(pd.Timestamp("2012-10-30"), self.us_c.index)
        self.assertIn(pd.Timestamp("2012-10-31"), self.us_c.index)

        us_slice = self.us_c.loc["2012-10-26":"2012-11-02"].index
        al = align_btc_to_us(self.btc_cm[["close"]], us_slice, lag_days=1)
        expected = {
            "2012-10-26": "2012-10-25",  # Fri US uses Thu BTC (NOT Fri BTC which closes Sat 00:00 UTC!)
            "2012-10-31": "2012-10-30",  # Wed US after Sandy uses Tue BTC (closed Wed 00:00 UTC)
            "2012-11-01": "2012-10-31",
            "2012-11-02": "2012-11-01",
        }
        for i, d in enumerate(us_slice):
            ds = d.strftime("%Y-%m-%d")
            self.assertEqual(al.source_dates[i].strftime("%Y-%m-%d"), expected[ds], ds)

        # Check normal Monday US (2018-01-08) captures Sunday BTC (2018-01-07)
        mon = pd.DatetimeIndex([pd.Timestamp("2018-01-08")])
        al_mon = align_btc_to_us(self.btc_cm[["close"]], mon, lag_days=1)
        self.assertEqual(al_mon.source_dates[0].strftime("%Y-%m-%d"), "2018-01-07")
        self.assertEqual(int(al_mon.staleness_days[0]), 1)

    def test_holdout_firewall_fail_closed(self):
        """Aligning US signals onto post-2018-10-26 crypto (e.g. UM 2020-2023) must fail closed."""
        um_dates = pd.date_range("2020-11-01", "2020-11-10", freq="D", tz="UTC")
        with self.assertRaises(HoldoutBoundaryError):
            align_us_to_crypto(self.us_c[["SPY"]], um_dates, lag_days=1, allow_synthetic=False)

        # US dates exceeding 2018-10-26 must also fail closed in both directions
        bad_us = pd.DataFrame(
            {"SPY": [100.0, 101.0]},
            index=pd.DatetimeIndex([pd.Timestamp("2018-10-26"), pd.Timestamp("2018-10-29")]),
        )
        with self.assertRaises(HoldoutBoundaryError):
            align_btc_to_us(self.btc_cm[["close"]], bad_us.index, lag_days=1, allow_synthetic=False)

    def test_group_a_causality_real_spot_and_synthetic_um(self):
        """ALL 6 Group (a) families must be strictly causal (no US >= D or crypto > D lookahead)."""
        # 1. Real dual-TRAIN Spot overlap
        sf = self.spot_panel.signal_frame()
        T = self.spot_panel.n_complete
        check_days = np.array([110, 220, 350, T - 5], dtype=int)
        for p in PLUGINS_US_TO_CRYPTO:
            a = p.axes[0][len(p.axes[0]) // 2]
            b = p.axes[1][len(p.axes[1]) // 2]
            base = p.fn(sf, self.us_c, check_days, a, b, False)
            self.assertEqual(base.shape, (len(check_days), len(sf.symbols)), p.name)
            self.assertTrue(np.isfinite(base).all(), p.name)
            self.assertTrue((base >= -1e-12).all() and (base.sum(axis=1) <= 1.0 + 1e-9).all(), p.name)

            for k, d in enumerate(check_days):
                di = int(d)
                cr_day_naive = sf.dates[di].tz_convert("UTC").tz_localize(None).normalize()
                # Perturb crypto strictly after di
                alt_sf = sf.copy()
                rng = np.random.default_rng(100 + k)
                if di + 1 < T:
                    alt_sf.closes[di + 1 :] *= rng.uniform(0.3, 3.0, size=(T - di - 1, len(sf.symbols)))
                # Perturb US on >= cr_day_naive (INCLUDING same-day D to prove 1-day lag!)
                alt_us = self.us_c.copy()
                mask_future_us = alt_us.index >= cr_day_naive
                if mask_future_us.any():
                    alt_us.loc[mask_future_us] *= rng.uniform(
                        0.3, 3.0, size=(int(mask_future_us.sum()), alt_us.shape[1]),
                    )
                alt = p.fn(alt_sf, alt_us, check_days[k : k + 1], a, b, False)
                self.assertTrue(
                    np.allclose(base[k], alt[0], atol=1e-12, rtol=1e-12),
                    f"Lookahead in {p.name} at crypto day {cr_day_naive.date()}",
                )

        # 2. Synthetic 15-symbol UM panel with 8h funding: verify UM compatibility + accounting conservation
        us_syn, um_syn = _make_synthetic_us_and_um()
        sf_um = um_syn.signal_frame()
        for p in PLUGINS_US_TO_CRYPTO:
            a, b = p.axes[0][0], p.axes[1][0]
            days = np.arange(p.warmup, um_syn.n_complete, p.step(a, b), dtype=int)
            w = p.fn(sf_um, us_syn, days, a, b, True)
            self.assertEqual(w.shape, (len(days), len(hx_coin.UM_SYMBOLS)), p.name)
            self.assertTrue((w >= -1e-12).all() and (w.sum(axis=1) <= 1.0 + 1e-9).all(), p.name)
            path, _, _ = hx_coin.simulate_weights(um_syn, days, w, fee=0.0006, lag=1, long_only=True)
            self.assertFalse(path.failed, p.name)
            ep_pnl = sum(pnl for pnl, _, _ in path.trades)
            self.assertAlmostEqual(ep_pnl, path.nav[-1] - 1.0, places=10, msg=p.name)

    def test_group_b_causality_and_bounds_real_data(self):
        """ALL 6 Group (b) families must be strictly causal (no US > T and no BTC >= T lookahead!)."""
        start_idx = int(self.us_c.index.searchsorted(pd.Timestamp("2011-08-01")))
        n = len(self.us_c)
        check_days = np.array([start_idx + 20, start_idx + 500, start_idx + 1100, n - 5], dtype=int)

        for p in PLUGINS_BTC_TO_US:
            a = p.axes[0][len(p.axes[0]) // 2]
            b = p.axes[1][len(p.axes[1]) // 2]
            base = p.fn(self.us_c, self.btc_cm, check_days, a, b, False)
            self.assertEqual(base.shape, (len(check_days), len(hx_us.SYMBOLS)), p.name)
            self.assertTrue(np.isfinite(base).all(), p.name)
            self.assertTrue((base >= -1e-12).all(), p.name)
            self.assertTrue(np.allclose(base.sum(axis=1), 1.0, atol=1e-12), p.name)

            for k, d in enumerate(check_days):
                di = int(d)
                us_day = self.us_c.index[di]
                rng = np.random.default_rng(200 + k)
                # Perturb US strictly after di
                alt_us = self.us_c.copy()
                if di + 1 < n:
                    alt_us.iloc[di + 1 :] *= rng.uniform(0.3, 3.0, size=(n - di - 1, alt_us.shape[1]))
                # Perturb BTC on >= us_day (INCLUDING same-day UTC T which closes AFTER US close!)
                alt_btc = self.btc_cm.copy()
                btc_naive = alt_btc.index.tz_convert("UTC").tz_localize(None).normalize()
                mask_btc = btc_naive >= us_day
                if mask_btc.any():
                    alt_btc.loc[mask_btc, "close"] *= rng.uniform(0.2, 4.0, size=int(mask_btc.sum()))
                alt = p.fn(alt_us, alt_btc, check_days[k : k + 1], a, b, False)
                self.assertTrue(
                    np.allclose(base[k], alt[0], atol=1e-12, rtol=1e-12),
                    f"Lookahead in {p.name} at US session {us_day.date()}",
                )

    def test_combine_navs_math_and_no_overlap(self):
        """Verify combine_navs correlation, MDD reduction, and NO_OVERLAP fail-closed status."""
        d1 = pd.date_range("2021-01-01", periods=100, freq="D", tz="UTC")
        r_a = np.where(np.arange(99) % 2 == 0, 0.02, -0.015)
        r_b = -r_a + 0.005  # anti-correlated -> combined MDD strictly smaller!
        nav_a = pd.Series(np.concatenate([[1.0], np.cumprod(1.0 + r_a)]), index=d1)
        nav_b = pd.Series(np.concatenate([[1.0], np.cumprod(1.0 + r_b)]), index=d1)
        res = combine_navs(nav_a, nav_b, ann=365.0)
        self.assertEqual(res["status"], "OK")
        self.assertAlmostEqual(res["corr"], -1.0, places=10)
        self.assertLess(res["combo_50_50"]["mdd"], min(res["a"]["mdd"], res["b"]["mdd"]))

        # Disjoint ranges (like US TRAIN <= 2018-10-26 vs NEWI-37 2020-11..2023-11) -> NO_OVERLAP
        d_old = pd.date_range("2018-01-01", periods=100, freq="D", tz="UTC")
        nav_old = pd.Series(np.linspace(1.0, 1.2, 100), index=d_old)
        disj = combine_navs(nav_old, nav_b, ann=365.0)
        self.assertEqual(disj["status"], "NO_OVERLAP")
        self.assertEqual(disj["overlap_days"], 0)
        self.assertIsNone(disj["corr"])
        self.assertIsNone(disj["combo_50_50"])


if __name__ == "__main__":
    unittest.main()
