"""Unit & synthetic causality/parity tests for Lane C1 (c1_universe.py & c1_run.py)."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_within_trading_data
import c1_run
import c1_universe as C1
import h10_delisted_panel as h10
import hx_coin as H
import i_crypto_lane_p_r2 as lane_p
import i_crypto_lane_s as lane_s
import plugins_coin as pc1
import plugins_coin_r3 as pc3


def _make_synthetic_staggered_panel(seed: int = 42, n_comp: int = 240, n_syms: int = 9) -> h10.DynamicPanel:
    """Create a synthetic staggered-listing UM panel with BTC at col 0 and an internal 3-day gap."""
    rng = np.random.default_rng(seed)
    n_tot = n_comp + 1
    index_ms = C1.START_UM + np.arange(n_tot, dtype=np.int64) * C1.DAY
    dates = pd.to_datetime(index_ms, unit="ms", utc=True)
    symbols = (C1.BTC_SYMBOL,) + tuple(f"ALT{i}USDT" for i in range(1, n_syms))

    opens = np.full((n_tot, n_syms), np.nan, dtype=float)
    highs = np.full((n_comp, n_syms), np.nan, dtype=float)
    lows = np.full((n_comp, n_syms), np.nan, dtype=float)
    closes = np.full((n_tot, n_syms), np.nan, dtype=float)
    volume = np.full((n_comp, n_syms), np.nan, dtype=float)
    qvol_eff = np.full((n_comp, n_syms), np.nan, dtype=float)
    settlements = np.zeros((n_tot, 3, n_syms), dtype=float)
    funding = np.zeros((n_comp, n_syms), dtype=float)
    tradable = np.zeros((n_tot, n_syms), dtype=bool)
    mark_opens = np.full((n_tot, n_syms), np.nan, dtype=float)
    mark_closes = np.full((n_tot, n_syms), np.nan, dtype=float)

    list_days = [0, 0, 0, 0, 0, 0, 0, 40, 100][:n_syms]
    for col in range(n_syms):
        s0 = list_days[col]
        rets = rng.normal(0.001, 0.04, size=n_tot - s0)
        px = 100.0 * np.exp(np.cumsum(rets))
        for t in range(s0, n_tot):
            p = px[t - s0]
            # Inject 3-day internal gap on col 2 at days 140..142
            if col == 2 and 140 <= t <= 142:
                continue
            tradable[t, col] = True
            opens[t, col] = p * (1.0 + rng.uniform(-0.005, 0.005))
            closes[t, col] = opens[t, col] if t == n_comp else p * (1.0 + rng.uniform(-0.015, 0.015))
            mark_opens[t, col] = opens[t, col]
            mark_closes[t, col] = closes[t, col]
            if t < n_comp:
                hi_base = max(opens[t, col], closes[t, col])
                lo_base = min(opens[t, col], closes[t, col])
                highs[t, col] = hi_base * (1.0 + rng.uniform(0.002, 0.03))
                lows[t, col] = lo_base * (1.0 - rng.uniform(0.002, 0.03))
                v = float(rng.uniform(1e5, 5e5))
                volume[t, col] = v
                qvol_eff[t, col] = v * closes[t, col]
                rate = float(rng.uniform(-0.0002, 0.0003))
                funding[t, col] = 3.0 * rate
                settlements[t, :, col] = closes[t, col] * rate
        # Carry mark-to-market across internal gap
        last_px = np.nan
        for t in range(s0, n_tot):
            if tradable[t, col]:
                last_px = mark_closes[t, col]
            elif np.isfinite(last_px):
                mark_opens[t, col] = last_px
                mark_closes[t, col] = last_px

    panel = H.CryptoPanel(
        universe="um",
        symbols=symbols,
        index_ms=index_ms,
        dates=dates,
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        volume=volume,
        qvol_eff=qvol_eff,
        settlements=settlements,
        funding=funding,
        btc_2022=-0.64,
        btc_2018=None,
    )
    return h10.DynamicPanel(
        panel=panel,
        tradable=tradable,
        mark_opens=mark_opens,
        mark_closes=mark_closes,
        delist_day=(None,) * n_syms,
        injected=symbols,
        coin_meta={},
    )


class TestLaneC1(unittest.TestCase):
    def test_1_exact_parity_used15_spot8_all_4_candidates(self) -> None:
        panels, _ = H.load_panels(use_cache=True)
        um_p = panels["um"]
        sp_p = panels["spot"]
        dp_um = h10.wrap_base_panel(um_p)
        dp_sp = h10.wrap_base_panel(sp_p)

        # I37-05 parity vs frozen lane_p
        res37 = c1_run.run_fixed_candidate("I37-05", dp_um)
        sf_u = um_p.signal_frame()
        sig37 = lane_p.signals_newi37(sf_u.highs, sf_u.lows, sf_u.closes, 25, 10)
        for name, (fee, lag) in lane_s.SCENARIOS.items():
            ref = lane_p.score(
                lane_p.simulate_newi37(um_p.opens, um_p.closes, *sig37, um_p.settlements, fee, lag),
                um_p.dates, lane_p.ALT_SYMBOLS, um_p.btc_2022,
            )
            got = res37["scenarios"][name]
            self.assertEqual(got["trades"], ref["trades"])
            self.assertAlmostEqual(got["net_return"], ref["net_return"], places=11)
            self.assertAlmostEqual(got["mdd"], ref["mdd"], places=11)
            self.assertAlmostEqual(got["pf"], ref["pf"], places=11)

        # I06-05 parity vs frozen lane_s
        res06 = c1_run.run_fixed_candidate("I06-05", dp_um)
        sig06 = lane_s.signals_newi06(sf_u.highs, sf_u.lows, sf_u.closes, sf_u.qvol_eff, 1.25, 0.85)
        for name, (fee, lag) in lane_s.SCENARIOS.items():
            ref = lane_s.score(
                lane_s.simulate_newi06(um_p.opens, um_p.closes, *sig06, um_p.settlements, fee, lag),
                um_p.dates, um_p.symbols, um_p.btc_2022, um_p.btc_2018,
            )
            got = res06["scenarios"][name]
            self.assertEqual(got["trades"], ref["trades"])
            self.assertAlmostEqual(got["net_return"], ref["net_return"], places=11)
            self.assertAlmostEqual(got["mdd"], ref["mdd"], places=11)
            self.assertAlmostEqual(got["pf"], ref["pf"], places=11)

        # C12-08 parity vs hx_coin.simulate_weights
        res12 = c1_run.run_fixed_candidate("C12-08", dp_um)
        days12 = np.arange(105, um_p.n_complete, 5, dtype=int)
        tw12 = pc1.c12_disp_sharpe_ls(sf_u, days12, 30, 0.4)
        for name, (fee, lag) in lane_s.SCENARIOS.items():
            path_ref, _, _ = H.simulate_weights(um_p, days12, tw12, fee, lag, long_only=False)
            ref = lane_s.score(path_ref, um_p.dates, um_p.symbols, um_p.btc_2022, um_p.btc_2018)
            got = res12["scenarios"][name]
            self.assertEqual(got["trades"], ref["trades"])
            self.assertAlmostEqual(got["net_return"], ref["net_return"], places=11)
            self.assertAlmostEqual(got["mdd"], ref["mdd"], places=11)
            self.assertAlmostEqual(got["pf"], ref["pf"], places=11)

        # C28-06 parity vs hx_coin.simulate_weights
        res28 = c1_run.run_fixed_candidate("C28-06", dp_sp)
        sf_s = sp_p.signal_frame()
        days28 = np.arange(50, sp_p.n_complete, 5, dtype=int)
        tw28 = pc3.c28_spot_sharpe_dualmom_vt(sf_s, days28, 21, 0.22)
        for name, (fee, lag) in lane_s.SCENARIOS.items():
            path_ref, _, _ = H.simulate_weights(sp_p, days28, tw28, fee, lag, long_only=True)
            ref = lane_s.score(path_ref, sp_p.dates, sp_p.symbols, sp_p.btc_2022, sp_p.btc_2018)
            got = res28["scenarios"][name]
            self.assertEqual(got["trades"], ref["trades"])
            self.assertAlmostEqual(got["net_return"], ref["net_return"], places=11)
            self.assertAlmostEqual(got["mdd"], ref["mdd"], places=11)
            self.assertAlmostEqual(got["pf"], ref["pf"], places=11)

    def test_2_universe_disjointness_and_holdout_guards(self) -> None:
        uni = C1.discover_binance_universes()
        self.assertEqual(len(uni["all_um"]), 35)
        self.assertEqual(len(uni["used_um"]), 15)
        self.assertEqual(len(uni["oos_um"]), 20)
        self.assertEqual(set(uni["used_um"]) & set(uni["oos_um"]), set())
        self.assertNotIn(C1.BTC_SYMBOL, uni["oos_um"])

        self.assertEqual(len(uni["all_spot"]), 33)
        self.assertEqual(len(uni["used_spot"]), 8)
        self.assertEqual(len(uni["oos_spot"]), 25)
        self.assertEqual(set(uni["used_spot"]) & set(uni["oos_spot"]), set())
        self.assertNotIn(C1.BTC_SYMBOL, uni["oos_spot"])

        # Holdout month guard (fail-closed)
        C1.assert_train_month_allowed("2023-11")
        for bad_m in ("2023-12", "2024-01", "2026-06", "bad"):
            with self.assertRaises(ValueError):
                C1.assert_train_month_allowed(bad_m)

        # Path outside TRADING_DATA_DIR rejected
        with self.assertRaises((ValueError, RuntimeError)):
            require_within_trading_data(Path("/tmp/outside_c1_test.json"))

    def test_3_general_funding_2h_4h_8h_accounting(self) -> None:
        idx = C1.START_UM + np.arange(4, dtype=np.int64) * C1.DAY
        # Day 0: 00:00 (skipped), 08:00 (8h), 16:00 (8h)
        # Day 1: 00:00 (8h), 04:00 (4h), 08:00 (4h), 12:00 (4h), 16:00 (4h), 20:00 (4h)
        # Day 2: 00:00 (2h, missing primary mark -> uses fallback mark!), 02:00 (2h)
        h_ms = 3600 * 1000
        ts = [
            idx[0], idx[0] + 8 * h_ms, idx[0] + 16 * h_ms,
            idx[1], idx[1] + 4 * h_ms, idx[1] + 8 * h_ms, idx[1] + 12 * h_ms, idx[1] + 16 * h_ms, idx[1] + 20 * h_ms,
            idx[2] + 15, idx[2] + 2 * h_ms,
        ]
        intervals = [8, 8, 8, 8, 4, 4, 4, 4, 4, 2, 2]
        rates = [0.005, 0.001, 0.002, -0.001, -0.002, -0.003, -0.004, -0.005, -0.006, 0.004, 0.005]
        fund_df = pd.DataFrame({"funding_interval_hours": intervals, "last_funding_rate": rates}, index=np.array(ts, dtype=np.int64))
        marks = pd.Series({t // C1.MINUTE * C1.MINUTE: 100.0 for t in ts if t != idx[2] + 15})
        fb_marks = pd.Series({idx[2]: 120.0})

        settle, frate, meta = C1.aggregate_general_funding(fund_df, marks, idx, fallback_marks_by_ts=fb_marks)
        self.assertEqual(meta["fallback_mark_used"], 1)
        self.assertEqual(meta["non_8h_rows"], 7)
        # Day 0: 00:00 skipped; slot 1 = 100*0.001; slot 2 = 100*0.002
        self.assertAlmostEqual(settle[0, 0], 0.0, places=12)
        self.assertAlmostEqual(settle[0, 1], 0.1, places=12)
        self.assertAlmostEqual(settle[0, 2], 0.2, places=12)
        # Day 1: slot 0 = -0.1; slot 1 = 04+08+12 = -0.9; slot 2 = 16+20 = -1.1
        self.assertAlmostEqual(settle[1, 0], -0.1, places=12)
        self.assertAlmostEqual(settle[1, 1], -0.9, places=12)
        self.assertAlmostEqual(settle[1, 2], -1.1, places=12)
        # Day 2: slot 0 uses fallback mark 120 * 0.004 = 0.48; slot 1 uses 100 * 0.005 = 0.5
        self.assertAlmostEqual(settle[2, 0], 0.48, places=12)
        self.assertAlmostEqual(settle[2, 1], 0.50, places=12)
        self.assertAlmostEqual(frate[1], sum(rates[3:9]), places=12)

    def test_4_strict_causality_staggered_panel_all_4_candidates(self) -> None:
        dp = _make_synthetic_staggered_panel(seed=123, n_comp=240, n_syms=9)
        dp_no_btc = C1.subset_dynamic_panel(dp, dp.panel.symbols[1:])
        cut = 160

        def _perturb_after(src: h10.DynamicPanel, d_cut: int) -> h10.DynamicPanel:
            p = src.panel
            o, h, l, c = p.opens.copy(), p.highs.copy(), p.lows.copy(), p.closes.copy()
            v, qv = p.volume.copy(), p.qvol_eff.copy()
            o[d_cut + 1 :] *= 3.7
            h[d_cut + 1 :] *= 3.7
            l[d_cut + 1 :] *= 0.2
            c[d_cut + 1 :] *= 2.9
            v[d_cut + 1 :] *= 5.0
            qv[d_cut + 1 :] *= 9.0
            p2 = H.CryptoPanel(
                universe=p.universe, symbols=p.symbols, index_ms=p.index_ms, dates=p.dates,
                opens=o, highs=h, lows=l, closes=c, volume=v, qvol_eff=qv,
                settlements=p.settlements.copy(), funding=p.funding.copy(),
                btc_2022=p.btc_2022, btc_2018=p.btc_2018,
            )
            return h10.DynamicPanel(
                panel=p2, tradable=src.tradable.copy(),
                mark_opens=src.mark_opens.copy(), mark_closes=src.mark_closes.copy(),
                delist_day=src.delist_day, injected=src.injected, coin_meta=src.coin_meta,
            )

        dp_p = _perturb_after(dp, cut)
        dp_nb_p = _perturb_after(dp_no_btc, cut)

        # I37-05
        sf1, sf2 = C1.make_signal_frame(dp.panel), C1.make_signal_frame(dp_p.panel)
        ex1, en1, eb1, _, _, _, _ = C1.signals_newi37_c1(sf1, 25, 10)
        ex2, en2, eb2, _, _, _, _ = C1.signals_newi37_c1(sf2, 25, 10)
        self.assertTrue(np.array_equal(ex1[: cut + 1], ex2[: cut + 1]))
        self.assertTrue(np.array_equal(en1[: cut + 1], en2[: cut + 1]))
        self.assertTrue(np.allclose(eb1[: cut + 1], eb2[: cut + 1], equal_nan=True, atol=1e-15))

        # I06-05
        sf3, sf4 = C1.make_signal_frame(dp_no_btc.panel), C1.make_signal_frame(dp_nb_p.panel)
        ex3, en3, _ = C1.signals_newi06_c1(sf3, 1.25, 0.85)
        ex4, en4, _ = C1.signals_newi06_c1(sf4, 1.25, 0.85)
        self.assertTrue(np.array_equal(ex3[: cut + 1], ex4[: cut + 1]))
        self.assertTrue(np.array_equal(en3[: cut + 1], en4[: cut + 1]))

        # C12-08
        days12 = np.arange(105, dp_no_btc.panel.n_complete, 5, dtype=int)
        w1 = pc1.c12_disp_sharpe_ls(sf3, days12, 30, 0.4)
        w2 = pc1.c12_disp_sharpe_ls(sf4, days12, 30, 0.4)
        m12 = days12 <= cut
        self.assertTrue(np.allclose(w1[m12], w2[m12], atol=1e-15))

        # C28-06
        days28 = np.arange(50, dp_no_btc.panel.n_complete, 5, dtype=int)
        w3 = pc3.c28_spot_sharpe_dualmom_vt(sf3, days28, 21, 0.22)
        w4 = pc3.c28_spot_sharpe_dualmom_vt(sf4, days28, 21, 0.22)
        m28 = days28 <= cut
        self.assertTrue(np.allclose(w3[m28], w4[m28], atol=1e-15))

    def test_5_remap_constraints_and_synthetic_null_all_4(self) -> None:
        # Remap preserves dollar neutrality and long-only exposure
        raw_ls = np.array([1/6, 1/6, 1/6, -1/6, -1/6, -1/6, 0.0, 0.0])
        trad_all = np.ones(8, dtype=bool)
        self.assertTrue(np.allclose(c1_run._remap_unlisted_weights_row(raw_ls, trad_all, False, 5, 10), raw_ls))
        trad_sub = np.array([True, True, False, True, True, False, True, True])
        adj = c1_run._remap_unlisted_weights_row(raw_ls, trad_sub, False, 5, 10)
        self.assertAlmostEqual(float(adj.sum()), 0.0, places=12)
        self.assertAlmostEqual(float(np.abs(adj).sum()), 1.0, places=12)
        self.assertTrue((adj[~trad_sub] == 0.0).all())

        raw_lo = np.array([0.2, 0.2, 0.0, 0.2, 0.0, 0.0])
        trad_lo = np.array([True, False, True, True, True, False])
        adj_lo = c1_run._remap_unlisted_weights_row(raw_lo, trad_lo, True, 7, 11)
        self.assertTrue((adj_lo >= -1e-12).all())
        self.assertAlmostEqual(float(adj_lo.sum()), float(raw_lo.sum()), places=12)
        self.assertTrue((adj_lo[~trad_lo] == 0.0).all())

        # End-to-end synthetic 25-draw circular-shift null for all 4 candidates
        dp = _make_synthetic_staggered_panel(seed=777, n_comp=240, n_syms=9)
        dp_nb = C1.subset_dynamic_panel(dp, dp.panel.symbols[1:])
        for cid, target_dp in (("I37-05", dp), ("I06-05", dp_nb), ("C12-08", dp_nb), ("C28-06", dp_nb)):
            res = c1_run.run_fixed_candidate(cid, target_dp, scenarios={"base": lane_s.SCENARIOS["base"]})
            obs_net = res["scenarios"]["base"]["net_return"]
            obs_sh = res["scenarios"]["base"]["sharpe"]
            obs_rets = H.daily_returns(res["base_nav"]).dropna().to_numpy(dtype=float)
            aux = res["aux"]
            if aux["mode"] == "weights":
                nl = c1_run.run_circular_shift_null_weights_dynamic(
                    target_dp, aux["warmup"], aux["days"], aux["targets"], aux["long_only"],
                    obs_net, obs_sh, obs_rets, n_draws=25, seed=99,
                )
            else:
                nl = c1_run.run_circular_shift_null_state(
                    cid, target_dp, aux, obs_net, obs_sh, obs_rets, n_draws=25, seed=99,
                )
            self.assertEqual(nl["n_draws"], 25)
            self.assertEqual(nl["n_failed_draws"], 0)
            self.assertGreater(nl["emp_p_net"], 0.0)
            self.assertLessEqual(nl["emp_p_net"], 1.0)


if __name__ == "__main__":
    unittest.main()
