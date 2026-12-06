"""Unit and strict PIT causality tests for Lane M2 (CFTC COT US ETF strategies).

Verifies:
  1. Exact PIT publication rule: Tuesday as-of -> Friday close -> Monday open fill.
     Perturbing Tuesday T's COT numbers MUST NOT change weights on Wed T+1 or Thu T+2.
  2. Oct 2013 US federal shutdown catch-up delay enforcement.
  3. Holdout boundary (> 2018-10-26) and TRADING_DATA_DIR path fail-closed guards.
  4. Full causality across ALL M2 plugins under simultaneous future ETF price perturbation
     (iloc[d+1:]) AND future COT perturbation (release_date > dates[d]).
  5. Portfolio weight invariants: finite, non-negative, exact sum == 1.0.
  6. Exact parity between nulltest_us.simulate_fast and frozen lane_t_us_etf.simulate.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import hx_us
import lane_t_us_etf as L
import m2_cot_data as C
import m2_plugins as P
import nulltest_us as NU


def _perturb_cot_after_session(
    cot_tables: dict[str, pd.DataFrame],
    session_date: pd.Timestamp,
    seed: int = 123,
) -> dict[str, pd.DataFrame]:
    """Scramble all COT rows whose release_date > session_date (including unpublished Tuesday rows!)."""
    rng = np.random.default_rng(seed)
    out: dict[str, pd.DataFrame] = {}
    cols = ("spec_net", "comm_net", "small_net", "spec_ratio", "comm_spec_div")
    for alias, df in cot_tables.items():
        alt = df.copy()
        mask = alt["release_date"] > session_date
        if mask.any():
            n_m = int(mask.sum())
            for col in cols:
                alt.loc[mask, col] = rng.uniform(-0.95, 0.95, size=n_m)
            alt.loc[mask, "oi"] = rng.uniform(1e4, 1e7, size=n_m)
        out[alias] = alt
    return out


class TestM2CotPIT(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.ao, cls.ac, _ = hx_us.load_panel()
        cls.cot_fut = C.get_cot_weekly("futures_only")

    def test_release_date_rules_and_shutdown(self):
        # Normal Tuesday -> Friday (+3d), executes Monday open (lag=1)
        self.assertEqual(C.cot_release_date(pd.Timestamp("2018-10-16")), pd.Timestamp("2018-10-19"))
        # Holiday Monday -> Friday (+4d)
        self.assertEqual(C.cot_release_date(pd.Timestamp("2017-07-03")), pd.Timestamp("2017-07-07"))
        # Holiday Wednesday -> next Monday (+5d)
        self.assertEqual(C.cot_release_date(pd.Timestamp("2007-01-03")), pd.Timestamp("2007-01-08"))
        # Oct 2013 shutdown catch-up
        self.assertEqual(C.cot_release_date(pd.Timestamp("2013-10-01")), pd.Timestamp("2013-10-25"))
        self.assertEqual(C.cot_release_date(pd.Timestamp("2013-10-15")), pd.Timestamp("2013-11-01"))
        # Extra lag shift
        self.assertEqual(C.cot_release_date(pd.Timestamp("2018-10-16"), extra_lag_days=7), pd.Timestamp("2018-10-26"))

    def test_tuesday_invisible_on_wed_thu_visible_on_fri(self):
        # Pick a normal week: Tue 2016-06-14 -> Fri 2016-06-17 release -> Mon 2016-06-20 fill
        tue = pd.Timestamp("2016-06-14")
        wed = pd.Timestamp("2016-06-15")
        thu = pd.Timestamp("2016-06-16")
        fri = pd.Timestamp("2016-06-17")
        df_es = self.cot_fut["ES"]
        row_tue = df_es.loc[df_es["as_of_date"] == tue]
        self.assertEqual(len(row_tue), 1)
        self.assertEqual(row_tue["release_date"].iloc[0], fri)

        # Modify Tue 2016-06-14 value massively; Wed & Thu MUST remain unchanged, Fri MUST change
        alt_df = df_es.copy()
        alt_df.loc[alt_df["as_of_date"] == tue, "spec_net"] = -0.999999
        probe_dates = pd.DatetimeIndex([wed, thu, fri])
        base_vals = C.align_table_feature(df_es, df_es["spec_net"], probe_dates)
        alt_vals = C.align_table_feature(alt_df, alt_df["spec_net"], probe_dates)
        self.assertAlmostEqual(base_vals[0], alt_vals[0], places=15)  # Wed unchanged
        self.assertAlmostEqual(base_vals[1], alt_vals[1], places=15)  # Thu unchanged
        self.assertNotAlmostEqual(base_vals[2], alt_vals[2], places=4)  # Fri reflects Tue release

        # Good Friday 2016-03-25 (NYSE closed; Thu 2016-03-24 is last session of week)
        # Tue 2016-03-22 has release_date Fri 2016-03-25 -> MUST be invisible on Thu 2016-03-24!
        tue_gf = pd.Timestamp("2016-03-22")
        thu_gf = pd.Timestamp("2016-03-24")
        mon_gf = pd.Timestamp("2016-03-28")
        self.assertIn(thu_gf, self.ac.index)
        self.assertNotIn(pd.Timestamp("2016-03-25"), self.ac.index)
        self.assertIn(mon_gf, self.ac.index)
        alt_gf = df_es.copy()
        alt_gf.loc[alt_gf["as_of_date"] == tue_gf, "spec_net"] = 0.888888
        gf_dates = pd.DatetimeIndex([thu_gf, mon_gf])
        b_gf = C.align_table_feature(df_es, df_es["spec_net"], gf_dates)
        a_gf = C.align_table_feature(alt_gf, alt_gf["spec_net"], gf_dates)
        self.assertAlmostEqual(b_gf[0], a_gf[0], places=15)  # Thu before Good Friday unchanged
        self.assertNotAlmostEqual(b_gf[1], a_gf[1], places=4)  # Mon after Good Friday updated

    def test_holdout_and_path_guards(self):
        with self.assertRaises(C.HoldoutBoundaryError):
            C.load_cot_weekly(cutoff=pd.Timestamp("2018-10-27"))
        with self.assertRaises(C.HoldoutBoundaryError):
            bad_sess = pd.DatetimeIndex([pd.Timestamp("2018-10-26"), pd.Timestamp("2018-10-29")])
            C.align_table_feature(self.cot_fut["ES"], self.cot_fut["ES"]["spec_net"], bad_sess)
        with self.assertRaises((ValueError, RuntimeError)):
            L.data_path(Path("/tmp/illegal_m2_out.json"))
        # Confirm loaded data strictly <= TRAIN_CUTOFF
        for alias, df in self.cot_fut.items():
            self.assertLessEqual(df["as_of_date"].max(), C.TRAIN_CUTOFF, alias)

    def test_all_plugins_pit_causality_and_weight_invariants(self):
        ac, ao = self.ac, self.ao
        n = len(ac)
        # Include mid-week (Wed/Thu) days where Tuesday COT exists in raw file but is NOT yet released!
        probe_dates = [
            pd.Timestamp("2007-08-15"),  # Wednesday
            pd.Timestamp("2008-10-16"),  # Thursday during GFC
            pd.Timestamp("2013-10-16"),  # Wednesday during Oct 2013 shutdown
            pd.Timestamp("2016-03-24"),  # Thursday before Good Friday
            pd.Timestamp("2018-06-15"),  # Friday
        ]
        probe_days = np.array([ac.index.get_loc(dt) for dt in probe_dates], dtype=int)
        cot_by_kind = {"futures_only": self.cot_fut}

        for p in P.ALL_PLUGINS:
            if p.cot_kind not in cot_by_kind:
                cot_by_kind[p.cot_kind] = C.get_cot_weekly(p.cot_kind)
            cot_base = cot_by_kind[p.cot_kind]
            a = p.axes[0][len(p.axes[0]) // 2]
            b = p.axes[1][len(p.axes[1]) // 2]

            # 1) Full schedule weight invariants
            full_days = C.friday_signal_days(ac.index, p.warmup, p.cadence_weeks(a, b))
            full_w = p.weights(ac, ao, full_days, a, b, cot=cot_base)
            self.assertEqual(full_w.shape, (len(full_days), len(L.SYMBOLS)), p.name)
            self.assertTrue(np.isfinite(full_w).all(), p.name)
            self.assertTrue((full_w >= -1e-12).all(), p.name)
            self.assertTrue(np.allclose(full_w.sum(axis=1), 1.0, atol=1e-12), p.name)

            # 2) Strict PIT causality at every probe day (both future prices AND future/unreleased COT)
            base_w = p.weights(ac, ao, probe_days, a, b, cot=cot_base)
            for k, d in enumerate(probe_days):
                dt = ac.index[d]
                rng = np.random.default_rng(77 + k)
                ac_noisy = ac.copy()
                ao_noisy = ao.copy()
                ac_noisy.iloc[d + 1:] *= rng.uniform(0.5, 2.0, size=(n - d - 1, ac.shape[1]))
                ao_noisy.iloc[d + 1:] *= rng.uniform(0.5, 2.0, size=(n - d - 1, ao.shape[1]))
                cot_noisy = _perturb_cot_after_session(cot_base, dt, seed=99 + k)

                # Perturbed full-length inputs
                alt_w = p.weights(ac_noisy, ao_noisy, probe_days[k:k + 1], a, b, cot=cot_noisy)
                self.assertTrue(
                    np.allclose(base_w[k], alt_w[0], rtol=0.0, atol=1e-12),
                    f"PIT leakage (perturbed) in {p.name} at {dt.date()}",
                )
                # Truncated ETF + truncated COT (rows with release_date <= dt only)
                cot_trunc = {al: df.loc[df["release_date"] <= dt].reset_index(drop=True) for al, df in cot_base.items()}
                trunc_w = p.weights(ac.iloc[:d + 1], ao.iloc[:d + 1], np.array([d]), a, b, cot=cot_trunc)
                self.assertTrue(
                    np.allclose(base_w[k], trunc_w[0], rtol=0.0, atol=1e-12),
                    f"PIT leakage (truncated) in {p.name} at {dt.date()}",
                )

    def test_simulate_fast_matches_frozen_lane_t(self):
        p = P.PLUGINS_R1[0]
        a, b = p.axes[0][1], p.axes[1][1]
        days = C.friday_signal_days(self.ac.index, p.warmup, p.cadence_weeks(a, b))
        targets = p.weights(self.ac, self.ao, days, a, b, cot=self.cot_fut)
        op, cl = self.ao.to_numpy(float), self.ac.to_numpy(float)
        nav_l, first_l, _, turn_l = L.simulate(op, cl, days, targets, NU.BASE_FEE, NU.BASE_LAG)
        nav_f, first_f, turn_f = NU.simulate_fast(op, cl, days, targets, NU.BASE_FEE, NU.BASE_LAG)
        self.assertEqual(first_l, first_f)
        self.assertTrue(np.allclose(nav_l, nav_f, rtol=0.0, atol=1e-12))
        self.assertAlmostEqual(turn_l, turn_f, places=12)


if __name__ == "__main__":
    unittest.main()
