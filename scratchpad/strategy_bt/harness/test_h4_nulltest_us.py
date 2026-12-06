"""Tests for Lane H4 nulltest_us.py (parity, circular-shift invariants, DSR/Holm math, path guards)."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import shutil
import sys
import unittest

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import nulltest_us as N  # noqa: E402

DATA_DIR = Path(os.environ["TRADING_DATA_DIR"])


class TestNulltestUS(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.adj_o, cls.adj_c, cls.cboe_df, _ = N.load_all_inputs()

    def test_exact_parity_with_saved_jsons_and_fast_simulator(self) -> None:
        cache: dict[str, dict] = {}
        for spec in N.CANDIDATES:
            op, cl, dates, days, targets = N.build_candidate_schedule(
                spec, self.adj_o, self.adj_c, self.cboe_df,
            )
            nav_ref, first_ref, _, turn_ref = N.L.simulate(op, cl, days, targets, N.BASE_FEE, N.BASE_LAG)
            nav_fast, first_fast, turn_fast = N.simulate_fast(op, cl, days, targets, N.BASE_FEE, N.BASE_LAG)
            self.assertEqual(first_ref, first_fast, spec.name)
            np.testing.assert_allclose(nav_fast, nav_ref, rtol=0.0, atol=1e-12, err_msg=spec.name)
            self.assertAlmostEqual(turn_fast, turn_ref, places=12, msg=spec.name)

            if spec.source not in cache:
                cache[spec.source] = json.loads((DATA_DIR / spec.source).read_text())
            src = cache[spec.source]
            if "families" in src:
                fam = src["families"][spec.family]
                cell = next(c for c in fam["cells"] if c["id"] == spec.cell_id)
                winner_nav = fam["winner_base_daily_nav"] if fam["winner"]["id"] == spec.cell_id else None
            else:
                cell = next(c for c in src["cells"] if c["id"] == spec.cell_id)
                winner_nav = src["winner_base_daily_nav"] if src["winner"]["id"] == spec.cell_id else None

            base = cell["paths"]["base"]
            start = int(days[0])
            summ = N.L.summarize(nav_ref[start:], dates[start:])
            self.assertAlmostEqual(summ["net_return"], base["net_return"], places=10, msg=spec.name)
            self.assertAlmostEqual(summ["max_drawdown"], base["max_drawdown"], places=10, msg=spec.name)
            self.assertEqual(dates[first_ref].date().isoformat(), base["first_fill"], spec.name)
            if winner_nav is not None:
                got_dates = [d.date().isoformat() for d in dates[start:]]
                self.assertEqual(got_dates, list(winner_nav.keys()), spec.name)
                np.testing.assert_allclose(
                    nav_ref[start:], list(winner_nav.values()), rtol=0.0, atol=1e-10, err_msg=spec.name,
                )

    def test_circular_shift_invariants_and_constant_portfolio_null(self) -> None:
        spec = N.CANDIDATES[0]
        op, cl, dates, days, targets = N.build_candidate_schedule(
            spec, self.adj_o, self.adj_c, self.cboe_df,
        )
        start = int(days[0])
        span = (len(op) - 1 - N.BASE_LAG) - start
        d0, t0 = N.circular_shift_schedule(days, targets, start, span, 0)
        np.testing.assert_array_equal(d0, days)
        np.testing.assert_array_equal(t0, targets)

        for k in (1, 17, 500, span - 1):
            dk, tk = N.circular_shift_schedule(days, targets, start, span, k)
            self.assertEqual(int(dk[0]), start)
            self.assertTrue(np.all(np.diff(dk) > 0))
            self.assertTrue(np.all(dk < start + span))
            self.assertTrue(np.all(tk >= -1e-15))
            np.testing.assert_allclose(tk.sum(axis=1), 1.0, rtol=0.0, atol=1e-12)

        # Constant-weight strategy must have zero timing edge under circular shift
        const_w = np.tile(N.hx_us.vec(SPY=0.6, IEF=0.4), (len(days), 1))
        nav_c, _, turn_c = N.simulate_fast(op, cl, days, const_w)
        r_c = N.nav_to_daily_returns(nav_c, start)
        sr_c = float(np.mean(r_c) / np.std(r_c, ddof=1) * math.sqrt(252.0))
        res_c = N.run_circular_shift_null(op, cl, days, const_w, sr_c, float(nav_c[-1] - 1.0), turn_c, 25, 12345)
        self.assertLess(res_c["null_sharpe_std"], 0.01)
        self.assertGreater(res_c["p_emp_sharpe"], 0.05)

    def test_dsr_and_bonferroni_holm_math(self) -> None:
        # Gaussian (skew=0, kurt=3): SE = sqrt((1 + 0.5 * sr^2) / (T - 1))
        t_obs = 2521
        sr_d = 1.0 / math.sqrt(252.0)
        d1 = N.compute_dsr(sr_d, t_obs, 0.0, 3.0, n_trials=1)
        expected_se = math.sqrt((1.0 + 0.5 * sr_d * sr_d) / (t_obs - 1.0))
        self.assertAlmostEqual(d1["sr_star_ann"], 0.0, places=12)
        self.assertAlmostEqual(d1["z_dsr"], sr_d / expected_se, places=12)

        d100 = N.compute_dsr(sr_d, t_obs, 0.0, 3.0, n_trials=100)
        d2500 = N.compute_dsr(sr_d, t_obs, 0.0, 3.0, n_trials=2500)
        self.assertGreater(d100["sr_star_ann"], 0.0)
        self.assertGreater(d2500["sr_star_ann"], d100["sr_star_ann"])
        self.assertLess(d2500["dsr"], d100["dsr"])

        # Bonferroni / Holm step-down embedded in N=100
        adj = N.bonferroni_holm_adjust({"a": 0.0001, "b": 0.0004, "c": 0.01}, n_trials=100)
        self.assertAlmostEqual(adj["a"]["p_bonf"], 0.01, places=12)
        self.assertAlmostEqual(adj["a"]["p_holm"], 0.01, places=12)
        self.assertTrue(adj["a"]["pass_holm_05"])
        self.assertAlmostEqual(adj["b"]["p_bonf"], 0.04, places=12)
        self.assertAlmostEqual(adj["b"]["p_holm"], 0.0004 * 99, places=12)
        self.assertAlmostEqual(adj["c"]["p_bonf"], 1.0, places=12)
        self.assertAlmostEqual(adj["c"]["p_holm"], min(1.0, 0.01 * 98), places=12)
        self.assertFalse(adj["c"]["pass_holm_05"])

    def test_path_guard_and_smoke_suite(self) -> None:
        with self.assertRaises((ValueError, RuntimeError)):
            N.save_nav_csv(Path("/tmp/illegal_outside.csv"), ["2010-01-04"], [1.0])

        tmp_dir = N.L.data_path(Path("cache/h4_test_tmp"))
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir)
        try:
            res = N.run_suite(
                candidates=(N.CANDIDATES[0],),
                n_circ=12,
                n_rand=12,
                n_boot=40,
                nav_dir=tmp_dir,
                workers=1,
            )
            self.assertEqual(res["cells_counted_in_denominator"], 0)
            self.assertEqual(res["cells_re_evaluated"], 1)
            self.assertIn("x01_credit", res["candidates"])
            csv_path = tmp_dir / "us_x01_credit.csv"
            self.assertTrue(csv_path.is_file())
            df = pd.read_csv(csv_path)
            self.assertEqual(list(df.columns), ["date", "nav"])
            self.assertAlmostEqual(float(df["nav"].iloc[0]), 1.0, places=10)
            self.assertEqual(df["date"].iloc[-1], "2018-10-26")
        finally:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)


if __name__ == "__main__":
    unittest.main(verbosity=2)
