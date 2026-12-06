"""Arithmetic and point-in-time checks using generated arrays only."""
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from ir1_compare import compare_nav
from ir1_data import DAY, DAYS, MINUTE, aggregate, read_month
from ir1_settlement import event_values
from ir1_model import account, features, residualize, targets


def toy(days=80, symbols=12):
    rng = np.random.default_rng(30)
    close = 100 * np.exp(rng.normal(0, .02, (days, symbols)).cumsum(axis=0))
    return dict(close=close, open=close.copy(), high=close * 1.01,
                volume=rng.uniform(10, 90, close.shape), rate=rng.normal(0, .001, close.shape),
                events=np.full_like(close, 3), minutes=np.full_like(close, 1440),
                first_minute=np.zeros_like(close), delist=np.zeros_like(close),
                mid_cash=np.zeros_like(close), day_cash=np.zeros_like(close),
                mid_rate=np.zeros_like(close), day_rate=np.zeros_like(close))


class IndependentAudit(unittest.TestCase):
    def test_signal_prefix_and_beta(self):
        for signal in ("funding", "drawdown"):
            p = toy()
            score, controls, beta, mask = features(p, 0, signal)
            fit = residualize(score, controls, beta, mask)
            p["close"][55:] *= 17
            p["high"][55:] *= 19
            p["rate"][55:] *= -12
            p["volume"][55:] = 0
            other, ctl, b, m = features(p, 0, signal)
            np.testing.assert_allclose(fit[:55], residualize(other, ctl, b, m)[:55])
            np.testing.assert_allclose(beta[:55], b[:55])
            r = pd.DataFrame(p["close"][:55]).pct_change().to_numpy()[27:55]
            self.assertAlmostEqual(beta[54, 1], np.cov(r[:, 0], r[:, 1])[0, 1] / np.var(r[:, 0], ddof=1))
            self.assertFalse(np.allclose(beta[55], b[55], equal_nan=True))

    def test_neutral_projection(self):
        rng = np.random.default_rng(4)
        raw, beta = rng.normal(size=(2, 4, 15))
        for full in (False, True):
            w = targets(raw, beta, np.ones_like(raw, dtype=bool), all_names=full)
            np.testing.assert_allclose(w.sum(-1), 0, atol=1e-14)
            np.testing.assert_allclose((w * beta).sum(-1), 0, atol=1e-14)
            np.testing.assert_allclose(np.abs(w).sum(-1), 1, atol=1e-14)

    def test_next_open_and_midnight_funding(self):
        p = toy(4, 1)
        p["open"][:] = [[10], [20], [30], [40]]
        p["close"][:] = [[19], [22], [35], [41]]
        p["mid_cash"][1:3] = [[2], [3]]
        p["day_cash"][1] = 2
        orders = np.array([[[1.], [0.], [np.nan], [np.nan]]])
        nav, audit = account(p, orders, fee=.01, details=True)
        np.testing.assert_allclose(nav[:, 0], [1, 1, .99, 1.225, 1.225])
        np.testing.assert_allclose(audit[:, 0, 2], [0, 0, -.15, 0])
        np.testing.assert_allclose(audit[:, 0, 3], [0, -.1, 0, 0])
        delayed, _ = account(p, orders, delay=1)
        self.assertEqual(delayed[2, 0], 1)

    def test_missing_open_and_forced_exit(self):
        p = toy(5, 1)
        p["open"][:] = 10
        p["close"][:] = 10
        p["open"][2] = np.nan
        p["close"][2] = np.nan
        p["close"][3] = 8
        p["delist"][3] = 1
        orders = np.array([[[1.], [0.], [np.nan], [np.nan], [np.nan]]])
        nav, audit = account(p, orders, fee=.01, details=True)
        np.testing.assert_allclose(nav[:, 0], [1, 1, .99, .99, .782, .782])
        np.testing.assert_allclose(np.diff(nav[:, 0]), audit[:, 0].sum(axis=1))

    def test_premium_2350_and_funding_price_no_future(self):
        idx = [0, 480 * MINUTE, 1430 * MINUTE, 1431 * MINUTE, DAY]
        t = pd.DataFrame(dict(open=[1, 2, 3, 4, 5], high=[1, 2, 3, 4, 5],
                              close=[1, 2, 3, 4, 5], quote_volume=1), index=idx)
        f = pd.DataFrame(dict(last_funding_rate=[.1, .2]), index=[480 * MINUTE + 10, DAY])
        daily = aggregate(t, f, t)
        self.assertEqual(daily.loc[0, "premium"], 3)
        self.assertEqual(daily.loc[0, "day_cash"], .2)
        self.assertEqual(daily.loc[1, "mid_cash"], 1.)
        t.loc[1431 * MINUTE, "close"] = 500
        self.assertEqual(aggregate(t, f, t).loc[0, "premium"], 3)

    def test_terminal_and_off_schedule_settlement(self):
        idx = [0, 240 * MINUTE, 480 * MINUTE]
        t = pd.DataFrame(dict(open=[10., 11., 12.], close=[10., 11., 12.]), index=idx)
        f = pd.DataFrame(dict(last_funding_rate=[.1, .1, .1]),
                         index=[0, 240 * MINUTE, 960 * MINUTE])
        day = event_values(t, f, t, pd.Timestamp("1970-01-01")).iloc[0]
        self.assertAlmostEqual(day["day_8h"], 1.2)
        self.assertAlmostEqual(day["day_causal"], 1.1)
        self.assertEqual(day["post_terminal"], 1)

    def test_merge_reference_final_close(self):
        ref = np.zeros(len(DAYS) + 1)
        ref[10], ref[-2], ref[-1] = .05, .10, -.01
        ret = np.r_[ref[:-2], 1.10 * .99 - 1]
        ir = [dict(date=str(d.date()), nav=n, **{"return": r})
              for d, n, r in zip(DAYS, np.cumprod(1 + ret), ret)]
        self.assertAlmostEqual(compare_nav(ir, ref)["daily_mae_bp"], 0.)

    def test_month_boundary_rejected_before_path_resolution(self):
        with self.assertRaisesRegex(ValueError, "outside IR1 window"):
            read_month(Path("/outside"), "BTCUSDT", "2023-11", "um_klines_1m", False)


if __name__ == "__main__":
    unittest.main()
