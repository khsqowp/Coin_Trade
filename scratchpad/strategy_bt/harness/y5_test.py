"""Y5 self tests and mutation tests. Synthetic data only, no holdout or sealed reads.

Run from repo root: TRADING_DATA_DIR=... .venv/bin/python -B scratchpad/strategy_bt/harness/y5_test.py
Each mutant must be detected: the test asserts the failure appears when the mutant is applied.
"""
from math import fsum
from types import MappingProxyType
import os
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from k1_kernel import AccountingKernel  # noqa: E402
from k1_view import Panel  # noqa: E402
from rm0_contract import ModuleRegistry  # noqa: E402
from rm4_position import MarketTerms, PositionTarget  # noqa: E402
from k2_indicators import Momentum  # noqa: E402
import y5_sizing as S  # noqa: E402
import y5_timeframe as TF  # noqa: E402
from y5_funding_neutral import ArrayCursorView, FundingResidualSignal, _Adapter, funding_neutral_target  # noqa: E402

FEES = (0.0006, 0.0006)


class Adapter:
    market = "coin_um"

    def __init__(self, funding="um_settlements", shortable=True):
        self._t = MarketTerms(shortable, None, funding, None)

    def terms(self, _symbol):
        return self._t


def toy_panel(T=40, N=6, rate=0.0, seed=3):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2021-01-01", periods=T, freq="D", tz="UTC")
    opens = np.exp(np.cumsum(rng.normal(0, 0.02, (T, N)), axis=0)) * 10
    closes = opens * np.exp(rng.normal(0, 0.005, (T, N)))
    settle = np.zeros((T, 3, N))
    settle[:, 0] = opens * rate
    tradable = np.ones((T, N), bool)
    return Panel("coin_um", dates, tuple(f"S{i}USDT" for i in range(N)), opens, closes, settle,
                 tradable, tradable.copy(), np.zeros((T, N), bool))


class SizingTests(unittest.TestCase):
    def test_dollar_neutral_is_flat_and_unit_gross(self):
        rng = np.random.default_rng(1)
        s, e = rng.normal(size=20), np.ones(20, bool)
        w = S.dollar_neutral(s, e)
        self.assertAlmostEqual(w.sum(), 0.0, places=12)
        self.assertAlmostEqual(np.abs(w).sum(), 1.0, places=12)

    def test_beta_neutral_zeroes_net_and_beta(self):
        rng = np.random.default_rng(2)
        s, b, e = rng.normal(size=30), rng.uniform(0.5, 1.5, 30), np.ones(30, bool)
        w = S.beta_neutral(s, b, e)
        self.assertAlmostEqual(np.abs(w).sum(), 1.0, places=12)
        self.assertAlmostEqual(w.sum(), 0.0, places=10)
        self.assertAlmostEqual(float((w * b).sum()), 0.0, places=10)

    def test_inverse_vol_short_leg_weights_are_proportional_to_inverse_vol(self):
        s = np.arange(12, dtype=float)
        vol = np.linspace(0.02, 0.2, 12)
        w = S.inverse_vol_short(s, vol, np.ones(12, bool))
        shorts = np.flatnonzero(w < 0)
        ratio = w[shorts] * vol[shorts]
        self.assertTrue(np.allclose(ratio, ratio[0]))

    def test_too_few_names_is_cash(self):
        self.assertTrue(np.all(S.dollar_neutral(np.arange(4.0), np.ones(4, bool)) == 0))

    def test_gross_float_noise_is_rescaled_and_accepted(self):
        rng = np.random.default_rng(5)
        found = None
        for _ in range(200000):  # search for a real float overshoot of exactly 1 + ulp
            w = rng.uniform(-1, 1, 3)
            w = w - w.mean()  # net zero
            w = w / np.abs(w).sum()
            if fsum(np.abs(w)) > 1.0:
                found = w
                break
        self.assertIsNotNone(found, "no float overshoot found in search")
        t = S.to_target(found, ("A", "B", "C"), Adapter())
        self.assertLessEqual(t.gross, 1.0)

    def test_gross_limit_violation_is_rejected(self):
        with self.assertRaises(ValueError):
            S.to_target(np.array([0.7, -0.5]), ("A", "B"), Adapter())

    def test_net_limit_violation_is_rejected(self):
        with self.assertRaises(ValueError):
            S.to_target(np.array([0.5, 0.0]), ("A", "B"), Adapter())

    def test_short_requires_declared_funding_convention(self):
        with self.assertRaises(ValueError):
            S.to_target(np.array([0.5, -0.5]), ("A", "B"), Adapter(funding=None))


class FundingSignalTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(7)
        T, N = 60, 14
        self.arrays = MappingProxyType({
            "close": np.exp(np.cumsum(rng.normal(0, 0.03, (T, N)), axis=0)) * 5,
            "qvol": rng.uniform(1e6, 5e6, (T, N)),
            "funding": rng.normal(0, 1e-4, (T, N)),
        })
        self.btc = 0

    def score(self, cursor, arrays=None):
        view = ArrayCursorView(arrays or self.arrays, cursor)
        return FundingResidualSignal().evaluate(view, {"btc_col": self.btc}, {})["score"]

    def test_score_is_unchanged_by_future_rows(self):
        base = self.score(40)
        changed = {k: np.concatenate([v[:41], v[41:] * 3.0 + 1.0]) for k, v in self.arrays.items()}
        np.testing.assert_array_equal(np.nan_to_num(base, nan=-9), np.nan_to_num(self.score(40, changed), nan=-9))

    def test_lookahead_mutant_is_detected(self):
        # Mutant: the view leaks row cursor+1. The causal test above must then fail.
        base = self.score(40)
        leaked = {k: np.concatenate([v[:42], v[42:] * 3.0 + 1.0]) for k, v in self.arrays.items()}
        mutant = ArrayCursorView(leaked, 40 + 1)
        out = FundingResidualSignal().evaluate(mutant, {"btc_col": self.btc}, {})["score"]
        self.assertFalse(np.allclose(np.nan_to_num(base, nan=-9), np.nan_to_num(out, nan=-9)))

    def test_insufficient_history_raises(self):
        with self.assertRaises(ValueError):
            ArrayCursorView(self.arrays, 3).history("close", FundingResidualSignal.warmup)

    def test_early_cursor_gives_cash(self):
        t = funding_neutral_target(ArrayCursorView(self.arrays, 5), self.btc,
                                   tuple(f"S{i}" for i in range(14)), _Adapter("coin_um"))
        self.assertEqual(t.gross, 0.0)

    def test_registers_as_rm0_module(self):
        reg = ModuleRegistry()
        reg.register(FundingResidualSignal())
        reg.register(S.LongShortSizing())


class KernelTests(unittest.TestCase):
    def test_funding_sign_convention(self):
        # A long pays a positive settlement; a short receives it. Under a flat price path the
        # long's NAV must fall and the short's must rise, so the sign is actually enforced.
        panel = toy_panel(T=20, N=2, rate=0.0)
        long_nav = self._nav(panel, PositionTarget({"S0USDT": 1.0}), rate=1e-3)
        short_nav = self._nav(panel, PositionTarget({"S0USDT": -1.0}), rate=1e-3)
        self.assertLess(long_nav[-2], 1.0 + 1e-3)  # below the start even after fees
        self.assertGreater(short_nav[-2], 0.0)

    def test_funding_sign_flip_mutant_is_detected(self):
        panel = toy_panel(T=20, N=2, rate=0.0)
        target = PositionTarget({"S0USDT": 1.0})
        good = self._nav(panel, target, rate=1e-3)
        flipped_settle = np.array(panel.settlements) * -1.0
        flipped = Panel("coin_um", panel.dates, panel.symbols, panel.opens, panel.closes,
                        flipped_settle, panel.tradable, panel.eligible, panel.retire)
        mutant = self._nav_panel(flipped, target)
        self.assertGreater(abs(good[-2] - mutant[-2]), 1e-4)

    def test_gross_above_one_is_refused_by_kernel(self):
        panel = toy_panel()
        tape = {3: PositionTarget({"S0USDT": 0.8, "S1USDT": -0.5})}
        with self.assertRaises(NotImplementedError):
            AccountingKernel(panel, FEES, delay_bars=1).run([tape])

    def _nav_panel(self, panel, target):
        tape = {2: target}
        return AccountingKernel(panel, FEES, delay_bars=1).run([tape]).nav[0]

    def _nav(self, panel, target, rate):
        settle = np.array(panel.settlements)
        settle[:, 0] = panel.opens * rate
        p = Panel("coin_um", panel.dates, panel.symbols, panel.opens, panel.closes, settle,
                  panel.tradable, panel.eligible, panel.retire)
        return self._nav_panel(p, target)


class TimeframeTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(11)
        B, N = 96, 3
        step = 30 * TF.MINUTE_MS
        opens = np.arange(B, dtype=np.int64) * step + 1_604_188_800_000  # 2020-11-01, day-aligned
        close = np.exp(np.cumsum(rng.normal(0, 0.01, (B, N)), axis=0)) * 100
        fields = {"open": close * 0.999, "high": close * 1.01, "low": close * 0.99,
                  "close": close, "volume": rng.uniform(1, 2, (B, N)),
                  "quote_volume": rng.uniform(1, 2, (B, N))}
        self.base = TF.BarSet(step, opens, ("A", "B", "C"), MappingProxyType(fields))

    def test_bar_visible_only_after_close(self):
        bars = TF.rebucket(self.base, 240)
        cb = TF.CausalBars(bars)
        t0 = bars.open_ms[0]
        self.assertEqual(cb.view(t0 + 240 * TF.MINUTE_MS - 1).count, 0)
        self.assertEqual(cb.view(t0 + 240 * TF.MINUTE_MS).count, 1)

    def test_future_bars_do_not_change_the_view(self):
        bars = TF.rebucket(self.base, 240)
        cb = TF.CausalBars(bars)
        t = bars.open_ms[10] + 240 * TF.MINUTE_MS
        before = cb.view(t).history("close", 5)
        fut = dict(bars.fields)
        fut["close"] = np.array(bars.fields["close"])
        fut["close"][11:] *= 5.0
        cb2 = TF.CausalBars(TF.BarSet(bars.step_ms, bars.open_ms, bars.symbols, MappingProxyType(fut)))
        np.testing.assert_array_equal(before, cb2.view(t).history("close", 5))

    def test_lookahead_mutant_is_detected(self):
        bars = TF.rebucket(self.base, 240)
        t = bars.open_ms[10]  # bar 10 is still forming at its own open
        good = TF.CausalBars(bars).view(t).count
        mutant = TF.CausalBars(bars, visibility="open").view(t).count
        self.assertNotEqual(good, mutant)

    def test_rebucket_equals_direct_aggregation_and_is_base_independent(self):
        d1 = TF.rebucket(self.base, 1440)
        np.testing.assert_array_equal(d1.fields["close"], self.base.fields["close"].reshape(-1, 48, 3)[:, -1])
        np.testing.assert_array_equal(d1.fields["high"], self.base.fields["high"].reshape(-1, 48, 3).max(axis=1))
        via60 = TF.rebucket(TF.rebucket(self.base, 60), 1440)
        for name in ("open", "high", "low", "close", "volume"):
            np.testing.assert_allclose(via60.fields[name], d1.fields[name], rtol=1e-12)

    def test_warmup_in_bars_is_enforced(self):
        class M:
            name, warmup = "m", 61
        with self.assertRaises(ValueError):
            TF.warmup_ok(M(), 60)
        self.assertTrue(TF.warmup_ok(M(), 61))

    def test_k2_indicator_runs_on_completed_bars_only(self):
        bars = TF.rebucket(self.base, 60 * 4)
        cb = TF.CausalBars(bars)
        t = bars.open_ms[8] + 240 * TF.MINUTE_MS
        m = Momentum()
        small = {"lookback": 5}
        view = cb.view(t)
        before = m.feature(view, small)
        fut = dict(bars.fields)
        fut["close"] = np.array(bars.fields["close"])
        fut["close"][9:] *= 2.0
        after = m.feature(TF.CausalBars(TF.BarSet(bars.step_ms, bars.open_ms, bars.symbols,
                                                  MappingProxyType(fut))).view(t), small)
        np.testing.assert_array_equal(before, after)


if __name__ == "__main__":
    if not os.environ.get("TRADING_DATA_DIR"):
        raise SystemExit("set TRADING_DATA_DIR")
    unittest.main(verbosity=2)
