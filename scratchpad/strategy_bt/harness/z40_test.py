"""Synthetic Z40 regression checks with targeted mutant counterexamples."""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from k1_view import Panel
from z37_test import synthetic
from z40_eval import DENOMINATORS, KEYS, REFERENCES, SCENARIOS, account, adjust, references
from z40_run import completed_ledger, ledger_plan
from z40_signals import FAMILY, market_regression, scores
from z37_portfolio import PROFILES, symbol_groups, target_book


def fixture(days=393):
    source, panel, _, _ = synthetic(days)
    active = np.ones((days, 1), dtype=bool)
    spot = Panel(panel.market, panel.dates, ("BTCUSDT",), panel.opens[:, :1], panel.closes[:, :1],
                 np.zeros((days, 3, 1)), active, active, ~active)
    source.funding = np.random.default_rng(47).normal(0, .001, source.funding.shape)
    return source, panel, spot


def row():
    summary = {"net": .1, **{f"excess_{name}": .01 for name in REFERENCES}}
    performance = {key: summary.copy() for key in ("all", "time_first", "time_second")}
    performance.update(years={"2021": summary.copy(), "2022": summary.copy()},
                       positive_year_share=.55, active_targets=2)
    return {"p": .00005, "scenarios": {f"{cost}/{delay}/{group}": {
        key: value.copy() if isinstance(value, dict) else value for key, value in performance.items()
    } for cost, delay, group in SCENARIOS}}


class Z40Tests(unittest.TestCase):
    def test_frozen_family_and_ledger(self):
        self.assertEqual(len(set(FAMILY)), 18)
        self.assertEqual(len(set(KEYS)), 136)
        self.assertEqual(DENOMINATORS, (4328023, 5205690))
        ledger, entries = ledger_plan("train", {})
        _, early = ledger_plan("presample", {})
        self.assertTrue({a.cell_id for a in entries.values()}.isdisjoint(a.cell_id for a in early.values()))
        payload = completed_ledger(ledger, entries, {key: "DATA_INSUFFICIENT" for key in KEYS})
        self.assertEqual(payload["rows"][0]["failure_codes"][0], "DATA_SAMPLE")

    def test_all_factor_prefixes(self):
        source, _, spot = fixture()
        close = spot.closes[:-1, 0].copy()
        raw = scores(source, close)
        for field in ("closes", "funding", "qvol_eff"):
            getattr(source, field)[380:] *= 7
        close[380:] *= 11
        changed = scores(source, close)
        for key in FAMILY:
            np.testing.assert_array_equal(raw[key][:380], changed[key][:380], err_msg=str(key))
        self.assertFalse(np.array_equal(raw["price", 7][:380], np.roll(changed["price", 7], -1, axis=0)[:380],
                                        equal_nan=True))

    def test_market_beta_and_residual(self):
        market = np.array([.01, -.02, .03, .03, -.01, .04])
        ret = pd.DataFrame({"a": 2 * market + .01, "b": market + np.array([0, 0, .02, 0, 0, .01])})
        beta, residual = market_regression(ret, market, len(market))
        self.assertAlmostEqual(beta.a.iloc[-1], 2.)
        self.assertAlmostEqual(residual.a.iloc[-1], 0., places=8)
        self.assertGreater(residual.b.iloc[-1], 0.)
        self.assertGreater(ret.a.std(), residual.a.iloc[-1])

    def test_max_price_and_funding_directions(self):
        source, _, spot = fixture()
        source.closes[:, 0] = 100 * 1.2 ** np.arange(len(source.closes))
        source.closes[:, 1] = 10 * 1.01 ** np.arange(len(source.closes))
        source.funding[:, 0] = np.arange(len(source.funding)) / 1000
        source.funding[:, 1] = 0.
        out = scores(source, spot.closes[:-1, 0])
        for key in (("max", 14), ("funding_level", 28), ("funding_change", 7)):
            self.assertLess(out[key][-1, 0], out[key][-1, 1])
        self.assertGreater(out["price", 7][-1, 0], out["price", 7][-1, 1])

    def test_no_shortened_high_window(self):
        source, _, spot = fixture(307)
        grid = scores(source, spot.closes[:-1, 0])
        self.assertTrue(np.isnan(grid["high52", 364]).all())
        self.assertTrue(np.isfinite(grid["price", 28][-1]).all())

    def test_weekly_hysteresis_and_delay(self):
        _, panel, _ = fixture(30)
        values = np.tile(np.arange(24, dtype=float), (29, 1))
        values[7:, 23] = 16.5
        mask = np.ones(24, dtype=bool)
        book, _ = target_book(values, panel, mask, 0, 7, PROFILES[1])
        self.assertEqual(list(book), [0, 7, 14, 21])
        self.assertIn(panel.symbols[23], book[7].weights)
        self.assertAlmostEqual(sum(book[0].weights.values()), 0.)
        self.assertAlmostEqual(sum(abs(x) for x in book[0].weights.values()), 1.)
        base = account(panel, 6).run([book]).nav[0]
        delayed = account(panel, 6, 2).run([book]).nav[0]
        self.assertNotEqual(base[1], 1.)
        self.assertEqual(delayed[1], 1.)

    def test_cash_weight(self):
        _, panel, spot = fixture(40)
        matched = references(panel, spot, symbol_groups(panel.symbols), 0, 6)["full"]
        btc = np.exp(np.cumsum(matched["btc"]))
        cash = np.exp(np.cumsum(matched["btc_cash"]))
        # K1 targets post-fee weights. Entry wealth is 1 / (1 + weight * fee).
        fee = .0006
        expected = (.5 + .5 * btc * (1 + fee)) / (1 + .5 * fee)
        np.testing.assert_allclose(cash, expected, atol=1e-12, rtol=0)

    def test_worst_benchmark_and_split_mutants(self):
        baseline = row()
        adjust([baseline])
        self.assertTrue(baseline["sample_pass"])
        for label, period, metric in (
            ("6/1/full", "time_second", "excess_btc_cash"),
            ("6/1/symbol_1", "all", "excess_equal"),
            ("12/1/full", "all", "excess_btc"),
            ("6/2/full", "all", "excess_equal"),
        ):
            with self.subTest(label=label, period=period, metric=metric):
                changed = row()
                changed["scenarios"][label][period][metric] = 0.
                adjust([changed])
                self.assertFalse(changed["sample_pass"])
                with patch("z40_eval.beats", return_value=True):
                    adjust([changed])
                self.assertTrue(changed["sample_pass"])

    def test_concentration_and_holm_mutants(self):
        changed = row()
        changed["scenarios"]["6/1/full"]["positive_year_share"] = .9
        adjust([changed])
        self.assertFalse(changed["sample_pass"])
        changed["scenarios"]["6/1/full"]["positive_year_share"] = .7
        changed["p"] = .01
        adjust([changed])
        self.assertFalse(changed["sample_pass"])
        self.assertLess(changed["p"], .05)


if __name__ == "__main__":
    unittest.main()
