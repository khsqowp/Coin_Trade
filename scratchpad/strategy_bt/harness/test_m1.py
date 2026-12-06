"""Causality, PIT-lag, holdout-guard, and weight-validity tests for Lane M1 plugins.

Verifies for EVERY M1 plugin:
  1. ETF price causality: perturbing ETF prices at rows > d does not alter weights at day d.
  2. External PIT lag=1 causality: perturbing raw Treasury / Cboe / VX futures at dates >= dates[d]
     (including same-day `d`!) does NOT alter weights at day `d`.
  3. External PIT lag=2 causality: perturbing raw FRED H.15 (BAA10Y, AAA10Y, DFII10, T10YIE, DFF)
     at dates >= dates[d - 1] (including `d - 1` and `d`!) does NOT alter weights at day `d`.
  4. Holdout guard: dates > 2018-10-26 are rejected fail-closed.
  5. Path guard: paths outside TRADING_DATA_DIR are rejected fail-closed.
  6. Valid portfolio weights (sum == 1, >= 0, finite) across representative grid points.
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

import hx_us  # noqa: E402
import m1_data  # noqa: E402
import m1_plugins  # noqa: E402


def _all_plugins():
    plugs = list(m1_plugins.PLUGINS_R1)
    if hasattr(m1_plugins, "PLUGINS_R2"):
        plugs.extend(m1_plugins.PLUGINS_R2)
    return plugs


def _perturb_raw_after(raw: m1_data.M1ExternalRaw, cut_lag1: pd.Timestamp, cut_lag2: pd.Timestamp, seed: int) -> m1_data.M1ExternalRaw:
    rng = np.random.default_rng(seed)

    def _p(df: pd.DataFrame, cut: pd.Timestamp, additive: bool = True) -> pd.DataFrame:
        out = df.copy()
        mask = out.index >= cut
        n_m = int(mask.sum())
        if n_m > 0:
            if additive:
                out.loc[mask] = out.loc[mask] + rng.uniform(-5.0, 5.0, size=(n_m, out.shape[1]))
            else:
                out.loc[mask] = out.loc[mask] * rng.uniform(0.3, 3.0, size=(n_m, out.shape[1]))
        return out

    return m1_data.M1ExternalRaw(
        treasury=_p(raw.treasury, cut_lag1, additive=True),
        fred_h15=_p(raw.fred_h15, cut_lag2, additive=True),
        fred_cboe=_p(raw.fred_cboe, cut_lag1, additive=False),
        cboe_index=_p(raw.cboe_index, cut_lag1, additive=False),
        vx_futures=_p(raw.vx_futures, cut_lag1, additive=False),
        provenance=raw.provenance,
    )


class TestLaneM1(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _, _, cls.ao, cls.ac, _ = hx_us.load_panel()
        cls.raw = m1_data.load_external_raw()
        cls.feat = m1_data.build_pit_features(cls.raw, cls.ac.index)

    def test_holdout_and_path_guards(self) -> None:
        bad_dates = pd.DatetimeIndex([pd.Timestamp("2018-10-26"), pd.Timestamp("2018-10-27")])
        with self.assertRaises(ValueError):
            m1_data.align_pit_frame(self.raw.treasury, bad_dates, pit_lag=1)
        with self.assertRaises(ValueError):
            m1_data.align_pit_frame(self.raw.treasury, self.ac.index, pit_lag=0)
        with self.assertRaises((ValueError, RuntimeError)):
            m1_data.L.data_path(Path("/tmp/illegal_m1_out.json"))

    def test_no_revised_series_loaded(self) -> None:
        loaded = set(self.raw.fred_h15.columns) | set(self.raw.fred_cboe.columns)
        overlap = loaded & set(m1_data.EXCLUDED_REVISED_FRED)
        self.assertEqual(overlap, set(), f"revised/excluded FRED series loaded: {overlap}")

    def test_pit_and_etf_causality_all_plugins(self) -> None:
        n = len(self.ac)
        dates = self.ac.index
        plugins = _all_plugins()
        self.assertGreaterEqual(len(plugins), 12)

        for p in plugins:
            a = p.axes[0][len(p.axes[0]) // 2]
            b = p.axes[1][len(p.axes[1]) // 2]
            # Pick 3 decision days spanning early, middle, late inside plugin's active window
            lo = p.warmup + 5
            hi = n - 20
            test_days = np.array([lo, (lo + hi) // 2, hi], dtype=int)
            base_w = p.weights(self.ac, self.ao, self.feat, test_days, a, b)

            # Weight validity
            self.assertEqual(base_w.shape, (len(test_days), len(hx_us.SYMBOLS)), p.name)
            self.assertTrue(np.isfinite(base_w).all(), p.name)
            self.assertTrue((base_w >= -1e-12).all(), p.name)
            self.assertTrue(np.allclose(base_w.sum(axis=1), 1.0, atol=1e-12), p.name)

            for k, d in enumerate(test_days):
                # 1. Perturb ETF prices strictly after d
                rng = np.random.default_rng(100 + int(d))
                noisy_ac = self.ac.copy()
                noisy_ao = self.ao.copy()
                noisy_ac.iloc[d + 1:] *= rng.uniform(0.5, 2.0, size=(n - d - 1, self.ac.shape[1]))
                noisy_ao.iloc[d + 1:] *= rng.uniform(0.5, 2.0, size=(n - d - 1, self.ao.shape[1]))
                alt_etf = p.weights(noisy_ac, noisy_ao, self.feat, test_days[k:k + 1], a, b)
                self.assertTrue(
                    np.allclose(base_w[k], alt_etf[0], atol=1e-12),
                    f"ETF lookahead in {p.name} at d={int(d)}",
                )

                # 2. Perturb external data at >= dates[d] (lag=1) AND FRED H.15 at >= dates[d-1] (lag=2)!
                cut1 = dates[d]
                cut2 = dates[d - 1]
                noisy_raw = _perturb_raw_after(self.raw, cut_lag1=cut1, cut_lag2=cut2, seed=200 + int(d))
                noisy_feat = m1_data.build_pit_features(noisy_raw, dates)
                alt_ext = p.weights(self.ac, self.ao, noisy_feat, test_days[k:k + 1], a, b)
                self.assertTrue(
                    np.allclose(base_w[k], alt_ext[0], atol=1e-12),
                    f"PIT external lookahead in {p.name} at d={int(d)} ({dates[d].date()})",
                )

    def test_pit_lag_exact_boundary_sensitivity(self) -> None:
        """Sanity check: row d of feat actually reflects dates[d - pit_lag], not dates[d - pit_lag + 1]."""
        d = 1000
        dates = self.ac.index
        # Perturb raw treasury ONLY on dates[d - 1] -> MUST change feat.iloc[d]["yc_10_3m"]
        mod_tr = self.raw.treasury.copy()
        idx_pos = mod_tr.index.get_indexer([dates[d - 1]], method="pad")[0]
        mod_tr.iloc[idx_pos, mod_tr.columns.get_loc("10_yr")] += 3.0
        raw2 = m1_data.M1ExternalRaw(
            treasury=mod_tr,
            fred_h15=self.raw.fred_h15,
            fred_cboe=self.raw.fred_cboe,
            cboe_index=self.raw.cboe_index,
            vx_futures=self.raw.vx_futures,
            provenance=self.raw.provenance,
        )
        feat2 = m1_data.build_pit_features(raw2, dates)
        self.assertAlmostEqual(
            float(feat2["yc_10_3m"].iloc[d] - self.feat["yc_10_3m"].iloc[d]), 3.0, places=9,
        )
        # Perturb raw FRED H.15 ONLY on dates[d - 2] -> MUST change feat.iloc[d]["baa10y"]
        mod_h15 = self.raw.fred_h15.copy()
        idx_h = mod_h15.index.get_indexer([dates[d - 2]], method="pad")[0]
        mod_h15.iloc[idx_h, mod_h15.columns.get_loc("BAA10Y")] += 2.5
        raw3 = m1_data.M1ExternalRaw(
            treasury=self.raw.treasury,
            fred_h15=mod_h15,
            fred_cboe=self.raw.fred_cboe,
            cboe_index=self.raw.cboe_index,
            vx_futures=self.raw.vx_futures,
            provenance=self.raw.provenance,
        )
        feat3 = m1_data.build_pit_features(raw3, dates)
        self.assertAlmostEqual(
            float(feat3["baa10y"].iloc[d] - self.feat["baa10y"].iloc[d]), 2.5, places=9,
        )


if __name__ == "__main__":
    unittest.main()
