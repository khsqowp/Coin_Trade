"""In-memory tests of the evaluator shared by TRAIN and future holdout."""
from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import K5_runner
import K5_engine as engine
import K5_eval as evaluator


def fixture(n=80, names=13):
    rng = np.random.default_rng(5)
    shape = n, names
    market = rng.normal(0, .02, (n, 1))
    px = 100 * np.exp(np.cumsum(market + rng.normal(0, .01, shape), axis=0))
    q = np.full(shape, 40e6)
    rate = rng.normal(0, .003, shape)
    return engine.Panel(("BTCUSDT", *(f"ALT{j:02}" for j in range(names - 1))),
                        pd.date_range("2023-01-01", periods=n, tz="UTC"),
                        px, px, q > 0, q > 0, px, px, q, rate, rate * px,
                        np.zeros(shape), np.zeros(shape, bool), np.full(shape, np.nan))


class EngineTest(unittest.TestCase):
    def test_future_mutation_and_future_delisted_member(self):
        p = fixture()
        events = p.end_event.copy()
        events[55, 1] = True
        q = p.quote.copy()
        q[55:, 1] = np.nan
        q[55:, 2] = 1
        closes = p.closes.copy()
        closes[55:] *= 10
        rates = p.rate.copy()
        rates[55:] += .5
        changed = replace(p, end_event=events, quote=q, closes=closes, rate=rates)
        left = engine.signals(p, 20e6)
        right = engine.signals(changed, 20e6)
        for a, b in zip(left, right, strict=True):
            np.testing.assert_allclose(a[:55], b[:55])
        self.assertTrue(right[2][54, 1])
        self.assertFalse(right[2][55, 1])
        a, ret_a = evaluator.pair(p, left, 0, 55)
        b, ret_b = evaluator.pair(changed, right, 0, 55)
        self.assertEqual(a["strategy"], b["strategy"])
        np.testing.assert_array_equal(ret_a, ret_b)

    def test_gap_recovers(self):
        p = fixture()
        ok = p.open_ok.copy()
        ok[40:43, 1] = False
        q = p.quote.copy()
        q[40:43, 1] = np.nan
        view = replace(p, open_ok=ok, close_ok=ok, quote=q)
        self.assertTrue(engine.signals(view, 20e6)[2][75, 1])
        days = np.array([38, 44])
        w = np.array([[[0, 1]], [[0, 0]]], dtype=float)
        tiny = fixture(names=2)
        tiny = replace(tiny, open_ok=ok[:, :2], close_ok=ok[:, :2], quote=q[:, :2])
        out = engine.simulate(tiny, days, w, 39, 50)
        self.assertFalse(out.bad[0])
        self.assertEqual(out.exits.sum(), 0)

    def test_cash_flow_and_exit(self):
        p = fixture(7, 3)
        px = np.full((7, 3), 100.)
        midnight = np.zeros_like(px)
        midnight[2, 1:] = [2, 4]
        event = p.end_event.copy()
        event[3, 1] = True
        p = replace(p, opens=px, closes=px, mark_open=px, mark_close=px, midnight=midnight,
                    end_event=event)
        w = np.array([[[0, .5, -.5]], [[0, .5, -.5]]])
        out = engine.simulate(p, np.array([0, 3]), w, 0, 7, fee=.01, extra=.02)
        self.assertEqual(out.nav[0, 0], 1.)
        self.assertAlmostEqual(out.nav[1, 0], 1 / 1.02)
        self.assertAlmostEqual(out.carry[2, 0], .01 / 1.02)
        self.assertEqual(out.exits[3, 0], 1)
        self.assertLess(out.nav[3, 0], .86)
        self.assertFalse(out.bad[0])
        self.assertAlmostEqual(sum(pnl for pnl, _ in out.trades), out.nav[-1, 0] - 1)
        official = np.where(event, 90., np.nan)
        better = engine.simulate(replace(p, settlement=official), np.array([0, 3]), w, 0, 7)
        self.assertGreater(better.nav[3, 0], out.nav[3, 0])

    def test_open_insolvency_and_terminal_gap(self):
        p = fixture(6, 2)
        px = np.full((6, 2), 100.)
        op = px.copy()
        op[2, 1] = 220
        p = replace(p, closes=px, opens=op, midnight=np.zeros_like(px))
        w = np.array([[[0., -1.]]])
        run = engine.simulate(p, np.array([0]), w, 0, 6)
        self.assertTrue(run.failed[0])
        self.assertEqual(run.nav[2, 0], 0)
        ok = p.close_ok.copy()
        ok[-1, 1] = False
        run = engine.simulate(replace(p, opens=px, close_ok=ok), np.array([0]), -w, 0, 6)
        self.assertTrue(run.unresolved[0])

    def test_input_contract_and_access(self):
        p = fixture()
        q = p.quote.copy()
        q[-1, 1] = 0
        with self.assertRaises(ValueError):
            engine.validate(replace(p, quote=q), strict_funding=True)
        with self.assertRaises(ValueError):
            engine.validate(replace(p, midnight=p.midnight * 0), strict_funding=True)
        with patch("builtins.open", side_effect=AssertionError("unexpected I/O")):
            with self.assertRaises(PermissionError):
                K5_runner.run_holdout()

    def test_synthetic_holdout_uses_shared_engine(self):
        p = fixture()
        result = evaluator.evaluate(p, 20e6, holdout=True)
        self.assertFalse(result["gates"]["2024_2025"])
        self.assertEqual(result["null"]["shift"]["draws"], 1000)
        self.assertEqual(result["null"]["shift"]["distinct"], 78)
        self.assertGreater(result["null"]["shift"]["p"]["net"], .001)

    def test_holdout_gate_and_settlement_mutations(self):
        p = fixture()
        original = evaluator.evaluate(p, 20e6, holdout=True)
        edits = (
            ("haircut=.30", "haircut=0"),
            ("share <= .70 and ex > 0", "share <= 1. and ex >= 0"),
            ("return {k: (v *", "return {k: 0.001 + 0 * (v *"),
        )
        for old, new in edits:
            with self.subTest(mutation=old):
                source = Path(engine.__file__).read_text()
                self.assertEqual(source.count(old), 1)
                ns = vars(engine).copy()
                exec(compile(source.replace(old, new), engine.__file__, "exec"), ns)
                if old.startswith("return"):
                    with patch.object(evaluator, "nulls", ns["nulls"]):
                        changed = evaluator.evaluate(p, 20e6, holdout=True)
                    self.assertNotEqual(original["null"]["shift"]["p"], changed["null"]["shift"]["p"])
                    self.assertTrue(changed["gates"]["shift"])
                elif old.startswith("share"):
                    dates = pd.DatetimeIndex(["2021-12-31", "2022-01-01"])
                    ret = np.array([.8, .05])
                    self.assertFalse(engine.concentration(ret, dates)["gate"])
                    self.assertTrue(ns["concentration"](ret, dates)["gate"])
                else:
                    panel = fixture(7, 2)
                    event = panel.end_event.copy()
                    event[3, 1] = True
                    panel = replace(panel, end_event=event)
                    args = panel, np.array([0]), np.array([[[0., 1.]]]), 0, 7
                    self.assertGreater(ns["simulate"](*args).nav[3, 0], engine.simulate(*args).nav[3, 0])

    def test_actual_engine_mutations(self):
        p = fixture()
        inp = engine.signals(p, 20e6)
        base, _ = evaluator.pair(p, inp, 0, len(p.dates))
        edits = [
            (engine, "return portfolio(score, beta, eligible", "return -portfolio(score, beta, eligible"),
            (engine, "funding = -qty", "funding = qty"),
            (engine, "return fee * abs", "return 0 * fee * abs"),
            (engine, "lag=1, extra=0, haircut=.30", "lag=0, extra=0, haircut=.30"),
            (engine, "& ~np.maximum.accumulate(p.end_event, axis=0) & members", "& members"),
            (evaluator, "block = bootstrap(ret)", "block = .0001"),
        ]
        for module, old, new in edits:
            with self.subTest(mutation=old):
                source = Path(module.__file__).read_text()
                self.assertEqual(source.count(old), 1)
                namespace = vars(module).copy()
                exec(compile(source.replace(old, new), module.__file__, "exec"), namespace)
                if module is evaluator:
                    original = evaluator.evaluate(p, 20e6, holdout=True)
                    mutant = namespace["evaluate"](p, 20e6, holdout=True)
                    self.assertNotEqual(original["block_p"], mutant["block_p"])
                elif old.startswith("&"):
                    events = p.end_event.copy()
                    events[45, 1] = True
                    view = replace(p, end_event=events)
                    self.assertFalse(engine.signals(view, 20e6)[2][45, 1])
                    self.assertTrue(namespace["signals"](view, 20e6)[2][45, 1])
                else:
                    with patch.object(evaluator, "simulate", namespace["simulate"]), patch.object(
                            evaluator, "targets", namespace["targets"]):
                        mutant, _ = evaluator.pair(p, inp, 0, len(p.dates))
                    self.assertNotAlmostEqual(base["strategy"]["net"], mutant["strategy"]["net"])


if __name__ == "__main__":
    unittest.main()
