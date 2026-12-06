"""Causality, accounting conservation, weight bounds, and frozen JSON parity tests for hx_coin."""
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

import hx_coin as H
import plugins_coin as P
import plugins_coin_r2 as P2
import plugins_coin_r3 as P3


def _perturb_after(sf: H.SignalFrame, d: int, seed: int = 7) -> H.SignalFrame:
    rng = np.random.default_rng(seed)
    T, N = sf.closes.shape
    m = T - (d + 1)
    if m <= 0:
        return sf.copy()
    alt = sf.copy()
    mult = rng.uniform(0.5, 2.0, size=(m, N))
    alt.opens[d + 1 :] *= mult
    alt.highs[d + 1 :] *= mult * rng.uniform(1.0, 1.2, size=(m, N))
    alt.lows[d + 1 :] *= mult * rng.uniform(0.8, 1.0, size=(m, N))
    alt.closes[d + 1 :] *= mult
    alt.volume[d + 1 :] *= rng.uniform(0.2, 5.0, size=(m, N))
    mask = np.isfinite(alt.qvol_eff[d + 1 :])
    alt.qvol_eff[d + 1 :][mask] *= rng.uniform(0.2, 5.0, size=int(mask.sum()))
    alt.funding[d + 1 :] += rng.normal(0.0, 0.002, size=(m, N))
    return alt


class TestHxCoin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panels, cls.qa = H.load_panels()

    def test_accounting_conservation_weights(self):
        """Sum of closed episode PnLs must equal final NAV - 1.0 under funding + fees + sign flips."""
        T, N = 12, 3
        dates = pd.date_range("2022-01-01", periods=T + 1, freq="D", tz="UTC")
        idx = (dates.astype("int64") // 10**6).to_numpy()
        rng = np.random.default_rng(42)
        rets = rng.normal(0.002, 0.03, size=(T + 1, N))
        opens = 100.0 * np.exp(np.cumsum(rets, axis=0))
        closes = opens * (1.0 + rng.normal(0.0, 0.01, size=(T + 1, N)))
        closes[-1] = opens[-1]
        highs = np.maximum(opens[:-1], closes[:-1]) * 1.01
        lows = np.minimum(opens[:-1], closes[:-1]) * 0.99
        settle = opens[:, None, :] * rng.normal(0.0001, 0.0003, size=(T + 1, 3, N))
        panel = H.CryptoPanel(
            universe="um", symbols=("A", "B", "C"), index_ms=idx, dates=dates,
            opens=opens, highs=highs, lows=lows, closes=closes,
            volume=np.ones((T, N)), qvol_eff=np.ones((T, N)),
            settlements=settle, funding=np.zeros((T, N)),
            btc_2022=-0.5, btc_2018=None,
        )
        days = np.array([0, 2, 4, 6, 8, 10])
        targets = np.array([
            [0.5, -0.5, 0.0],
            [-0.4, 0.3, 0.3],
            [0.0, 0.0, 0.0],
            [0.3, 0.3, -0.4],
            [0.6, -0.2, -0.2],
            [0.0, 0.5, -0.5],
        ])
        path, turn, frac = H.simulate_weights(panel, days, targets, fee=0.0006, lag=1, long_only=False)
        self.assertFalse(path.failed)
        total_ep_pnl = sum(p for p, _, _ in path.trades)
        self.assertAlmostEqual(total_ep_pnl, path.nav[-1] - 1.0, places=11)
        self.assertGreater(turn, 0.0)
        self.assertGreater(frac, 0.0)

    def test_causality_and_bounds_all_plugins(self):
        all_plugins = list(P.REF_PLUGINS) + list(P.PLUGINS) + list(P2.PLUGINS) + list(P3.PLUGINS)
        for p in all_plugins:
            panel = self.panels[p.universe]
            sf = panel.signal_frame()
            a = p.axes[0][len(p.axes[0]) // 2]
            b = p.axes[1][len(p.axes[1]) // 2]
            T = panel.n_complete
            check_days = np.array([
                min(T - 20, max(p.warmup + 5, T // 3)),
                min(T - 10, max(p.warmup + 20, (2 * T) // 3)),
                T - 3,
            ])

            if p.mode == "weights":
                step = int(p.step(a, b))
                days = np.arange(p.warmup, T, step, dtype=int)
                base_full = p.fn(sf, days, a, b)
                self.assertEqual(base_full.shape, (len(days), len(panel.symbols)), p.name)
                self.assertTrue(np.isfinite(base_full).all(), p.name)
                if p.long_only:
                    self.assertTrue((base_full >= -1e-12).all(), f"{p.name} negative weight")
                    self.assertTrue((base_full.sum(axis=1) <= 1.0 + 1e-9).all(), f"{p.name} sum>1")
                else:
                    self.assertTrue((np.abs(base_full).sum(axis=1) <= 1.0 + 1e-9).all(), f"{p.name} gross>1")

                base_chk = p.fn(sf, check_days, a, b)
                for k, d in enumerate(check_days):
                    alt_sf = _perturb_after(sf, int(d), seed=10 + k)
                    alt_chk = p.fn(alt_sf, check_days[k : k + 1], a, b)
                    self.assertTrue(
                        np.allclose(base_chk[k], alt_chk[0], atol=1e-12, rtol=1e-12),
                        f"Lookahead detected in {p.name} at day {int(d)}",
                    )
            elif p.mode == "um_long":
                ex0, en0 = p.fn(sf, a, b)
                for k, d in enumerate(check_days):
                    alt_sf = _perturb_after(sf, int(d), seed=20 + k)
                    ex1, en1 = p.fn(alt_sf, a, b)
                    self.assertTrue(np.array_equal(ex0[: d + 1], ex1[: d + 1]), (p.name, int(d)))
                    self.assertTrue(np.array_equal(en0[: d + 1], en1[: d + 1]), (p.name, int(d)))
            elif p.mode == "um_paired":
                ex0, en0, bt0 = p.fn(sf, a, b)
                for k, d in enumerate(check_days):
                    alt_sf = _perturb_after(sf, int(d), seed=30 + k)
                    ex1, en1, bt1 = p.fn(alt_sf, a, b)
                    self.assertTrue(np.array_equal(ex0[: d + 1], ex1[: d + 1]), (p.name, int(d)))
                    self.assertTrue(np.array_equal(en0[: d + 1], en1[: d + 1]), (p.name, int(d)))
                    self.assertTrue(np.allclose(bt0[: d + 1], bt1[: d + 1], equal_nan=True), (p.name, int(d)))

    def test_exact_parity_with_frozen_jsons(self):
        td = H._trading_data_root()
        fams = H.run_plugins(P.REF_PLUGINS, self.panels)

        pairs = [
            ("NEWI-37", td / "newi37_03_train_server_20261206.json", "I37-05"),
            ("NEWI-06", td / "newi05_06_train_server_20261206.json", "I06-05"),
        ]
        scalar_keys = (
            "status", "trades", "pf", "ev_bp", "mdd", "net_return",
            "top3_excl_ev_bp", "top3_excl_pf", "2018_relative", "2022_btc_relative",
            "max_bar_entries_observed", "max_concurrent_observed",
        )
        dict_keys = ("annual_returns", "positive_pnl_share")

        for fam_name, ref_path, anchor_id in pairs:
            ref_doc = json.loads(ref_path.read_text(encoding="utf-8"))
            ref_cells = {c["id"]: c for c in ref_doc["cells"] if c["family"] == fam_name}
            got_cells = {c["id"]: c for c in fams[fam_name]["cells"]}
            self.assertEqual(set(ref_cells), set(got_cells))
            self.assertIn(anchor_id, got_cells)

            for cid, rc in ref_cells.items():
                gc = got_cells[cid]
                self.assertEqual(gc["edge"], rc["edge"], cid)
                self.assertEqual(gc["flatness_pass"], rc["flatness_pass"], cid)
                self.assertAlmostEqual(gc["flatness"], rc["flatness"], places=12, msg=cid)
                for scen in ("base", "cost_2x", "delay_1bar"):
                    for k in scalar_keys:
                        rv, gv = rc[scen][k], gc[scen][k]
                        if isinstance(rv, float):
                            self.assertAlmostEqual(gv, rv, places=10, msg=f"{cid}.{scen}.{k}")
                        else:
                            self.assertEqual(gv, rv, msg=f"{cid}.{scen}.{k}")
                    for dk in dict_keys:
                        rd, gd = rc[scen][dk], gc[scen][dk]
                        if rd is None:
                            self.assertIsNone(gd, f"{cid}.{scen}.{dk}")
                        else:
                            self.assertEqual(set(rd), set(gd), f"{cid}.{scen}.{dk}")
                            for yk in rd:
                                self.assertAlmostEqual(gd[yk], rd[yk], places=10, msg=f"{cid}.{scen}.{dk}.{yk}")

            # Reference self-correlation must be 1.0
            if fam_name == "NEWI-37":
                self.assertAlmostEqual(got_cells["I37-05"]["corr_i37"], 1.0, places=12)
            if fam_name == "NEWI-06":
                self.assertAlmostEqual(got_cells["I06-05"]["corr_i06"], 1.0, places=12)


if __name__ == "__main__":
    unittest.main()
