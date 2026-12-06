"""Tests for Lane H6 US ETF combo & regime diagnostics (causality, parity, clustering, path guards)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import h6_us_combo as H6
import lane_t_us_etf as L


class H6Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.td = Path(os.environ["TRADING_DATA_DIR"])
        cls.adj_o, cls.adj_c, cls.cboe_df, cls.qa = H6.load_us_and_cboe_panels()
        cls.pmap = H6._plugin_map()
        cls.sleeves = {
            s.name: H6.generate_sleeve(s, cls.adj_o, cls.adj_c, cboe_df=cls.cboe_df, plugins=cls.pmap)
            for s in H6.SLEEVE_SPECS
        }

    def test_exact_parity_with_existing_jsons(self) -> None:
        # 1. Lane U frozen JSON daily NAV parity (NEWG-US-03 & NEWG-US-04)
        for name, fn in (
            ("NEWG_US03", "u_newg_us03_train_server_20261206.json"),
            ("NEWG_US04", "u_newg_us04_train_server_20261206.json"),
        ):
            ref = json.loads((self.td / fn).read_text())
            ref_s = pd.Series(ref["winner_base_daily_nav"], dtype=float)
            ref_s.index = pd.to_datetime(ref_s.index)
            got = self.sleeves[name].nav_paths["base"]
            self.assertEqual(len(got), len(ref_s))
            self.assertLess(float((got - ref_s).abs().max()), 1e-12, msg=f"NAV mismatch for {name}")

        # 2. H1/H3/X01 JSON net_return & mdd parity (base + cost_2x)
        checks = [
            ("X01_31", "hx_us_x01_09_20261206.json", "US-CREDIT-SWITCH-X", "X01-31"),
            ("X01_32", "hx_us_x01_09_20261206.json", "US-CREDIT-SWITCH-X", "X01-32"),
            ("B01X_18", "hx_us_h1_r2_20261206.json", "US-VOL-RATIO-REGIME-X", "B01X-18"),
            ("B11XX_28", "hx_us_h1_r3_20261206.json", "US-GOLD-FX-PROXY-XX", "B11XX-28"),
            ("B25X_15", "hx_us_h1_r3_20261206.json", "US-PURE-CORR-REGIME-X", "B25X-15"),
            ("B27_26_SPY", "hx_us_h1_r3_20261206.json", "US-VOL-RATIO-SPYONLY", "B27-26"),
            ("B28_20_SPY", "hx_us_h1_r3_20261206.json", "US-GOLD-FX-SPYONLY", "B28-20"),
            ("LOWDUR_315", "hx_us_h3_r3_20261206.json", "H3-LOWDUR-CADENCE", "H3J-14"),
            ("PUREIEF_315", "hx_us_h3_r3_20261206.json", "H3-PUREIEF-CADENCE", "H3K-14"),
        ]
        cache: dict[str, dict] = {}
        for name, fn, fam, cid in checks:
            if fn not in cache:
                cache[fn] = json.loads((self.td / fn).read_text())
            cell = next(c for c in cache[fn]["families"][fam]["cells"] if c["id"] == cid)
            for sc in ("base", "cost_2x"):
                nav = self.sleeves[name].nav_paths[sc]
                got_net = float(nav.iloc[-1] - 1.0)
                arr = nav.to_numpy(dtype=float)
                got_mdd = float((1.0 - arr / np.maximum.accumulate(arr)).max())
                self.assertAlmostEqual(got_net, cell["paths"][sc]["net_return"], places=12, msg=f"{name} {sc} net")
                self.assertAlmostEqual(got_mdd, cell["paths"][sc]["max_drawdown"], places=12, msg=f"{name} {sc} mdd")

    def test_combo_causality_and_weight_invariants(self) -> None:
        cutoff_idx = 1200
        # Perturb all ETF prices strictly after cutoff_idx with asset-specific asymmetric shocks
        pert_o = self.adj_o.copy()
        pert_c = self.adj_c.copy()
        multipliers = np.linspace(0.65, 1.55, len(H6.SYMBOLS))
        pert_o.iloc[cutoff_idx + 1:] = pert_o.iloc[cutoff_idx + 1:] * multipliers
        pert_c.iloc[cutoff_idx + 1:] = pert_c.iloc[cutoff_idx + 1:] * multipliers

        needed = {s for c in H6.COMBO_SPECS for s in c.sleeves}
        pert_sleeves = {
            spec.name: H6.generate_sleeve(spec, pert_o, pert_c, cboe_df=self.cboe_df, plugins=self.pmap)
            for spec in H6.SLEEVE_SPECS
            if spec.name in needed
        }

        for cspec in H6.COMBO_SPECS:
            orig_list = [self.sleeves[s] for s in cspec.sleeves]
            pert_list = [pert_sleeves[s] for s in cspec.sleeves]
            d1, w1, a1 = H6.build_combo_targets(orig_list, cspec.scheme, H6.COMBO_START_IDX, H6.INVVOL_WIN)
            d2, w2, a2 = H6.build_combo_targets(pert_list, cspec.scheme, H6.COMBO_START_IDX, H6.INVVOL_WIN)
            np.testing.assert_array_equal(d1, d2)
            # Invariants across full span
            self.assertTrue(np.isfinite(w1).all() and (w1 >= -1e-15).all())
            np.testing.assert_allclose(w1.sum(axis=1), 1.0, rtol=0.0, atol=1e-12)
            np.testing.assert_allclose(a1.sum(axis=1), 1.0, rtol=0.0, atol=1e-12)
            # Strict causality: every signal day <= cutoff_idx must be identical
            mask = d1 <= cutoff_idx
            self.assertGreater(int(mask.sum()), 50)
            np.testing.assert_allclose(w1[mask], w2[mask], rtol=0.0, atol=1e-15, err_msg=f"weights leak in {cspec.id}")
            np.testing.assert_allclose(a1[mask], a2[mask], rtol=0.0, atol=1e-15, err_msg=f"alpha leak in {cspec.id}")

    def test_clustering_bridge_behavior(self) -> None:
        df = pd.DataFrame(
            [
                [1.00, 0.80, 0.60, 0.30],
                [0.80, 1.00, 0.75, 0.35],
                [0.60, 0.75, 1.00, 0.40],
                [0.30, 0.35, 0.40, 1.00],
            ],
            index=["A", "B", "C", "D"],
            columns=["A", "B", "C", "D"],
        )
        single = H6.connected_clusters(df, 0.70)
        complete = H6.complete_linkage_clusters(df, 0.70)
        self.assertEqual(single, [["A", "B", "C"], ["D"]])
        self.assertEqual(complete, [["A", "B"], ["C"], ["D"]])

    def test_anchored_period_chaining_no_gap(self) -> None:
        spy = self.adj_c["SPY"] / self.adj_c["SPY"].iloc[0]
        nav = self.sleeves["LOWDUR_315"].nav_paths["base"]
        m08 = H6.period_metrics(nav, spy, "2008-01-01", "2008-12-31")
        mex = H6.period_metrics(nav, spy, "2009-01-01", "2018-10-26")
        mboth = H6.period_metrics(nav, spy, "2008-01-01", "2018-10-26")
        chained = (1.0 + m08["net_return"]) * (1.0 + mex["net_return"]) - 1.0
        self.assertAlmostEqual(chained, mboth["net_return"], places=12)

    def test_path_guard_rejects_outside_trading_data(self) -> None:
        with self.assertRaises((ValueError, RuntimeError, SystemExit)):
            H6._atomic_write_text(Path("/tmp/h6_illegal_test.json"), "{}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
