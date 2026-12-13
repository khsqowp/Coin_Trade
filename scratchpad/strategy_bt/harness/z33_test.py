"""Synthetic regression and targeted mutation checks for Z33."""
import io
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import z33_signal_ic as z


def source():
    rng = np.random.default_rng(1212)
    closes = 10 * np.exp(rng.normal(0, .06, size=(85, 12)).cumsum(axis=0))
    opens = closes * rng.uniform(.9, 1.1, closes.shape)
    return SimpleNamespace(closes=closes, opens=opens,
                           tradable=np.ones_like(closes, dtype=bool),
                           eligible=np.ones_like(closes[:-1], dtype=bool),
                           volume=closes[:-1] ** 2, qvol_eff=closes[:-1] ** 3,
                           funding=rng.normal(0, .001, size=(84, 12)))


class SignalTests(unittest.TestCase):
    def test_fixed_family(self):
        self.assertEqual(len(set(z.FAMILY)), 200)
        self.assertEqual({name: len(w) for name, w in z.GRID.items()},
                         dict.fromkeys(z.GRID, 25))

    def test_forward_clock(self):
        p = source()
        p.tradable[3, 0] = False
        returns = z.forward_returns(p)
        self.assertEqual(len(returns), len(p.opens) - 3)
        self.assertAlmostEqual(returns[0, 1], p.opens[2, 1] / p.opens[1, 1] - 1)
        self.assertTrue(np.isnan(returns[1:3, 0]).all())
        before = returns.copy()
        p.opens[-1] *= 100
        np.testing.assert_equal(z.forward_returns(p), before)

    def test_score_prefix(self):
        p = source()
        before = list(z.scores(p))
        for name in ("closes", "funding", "volume", "qvol_eff"):
            getattr(p, name)[72:] *= 100
        p.eligible[72:] = False
        after = list(z.scores(p))
        for a, b in zip(before, after, strict=True):
            np.testing.assert_equal(a[:72], b[:72])

    def test_window_direction_and_gap(self):
        p = source()
        p.tradable[16, 0] = False
        p.eligible[20, 1] = False
        out = dict(zip(z.FAMILY, z.scores(p), strict=True))
        self.assertTrue(np.isnan(out["momentum", 7][20, :2]).all())
        self.assertAlmostEqual(out["reversal", 1][40, 2], 1 - p.closes[40, 2] / p.closes[39, 2])
        self.assertAlmostEqual(out["funding_carry", 3][40, 2], -p.funding[38:41, 2].mean())
        self.assertAlmostEqual(out["drawdown", 7][40, 2], p.closes[40, 2] / p.closes[34:41, 2].max() - 1)

    def test_pair_ranks_and_fm(self):
        x = np.arange(12., dtype=float)
        y = .04 - .002 * x
        y[0] = np.nan
        ic, slope, count = z.cross_section(np.tile(x, (2, 1)),
                                           np.vstack((y, np.r_[y[:9], [np.nan] * 3])))
        self.assertEqual(count.tolist(), [11, 8])
        self.assertAlmostEqual(ic[0], -1)
        self.assertAlmostEqual(slope[0], -.002 * x[1:].std())
        self.assertTrue(np.isnan(ic[1]) and np.isnan(slope[1]))
        ties, _, _ = z.cross_section(np.floor(x[None, :] / 2), x[None, :])
        self.assertAlmostEqual(ties[0], .9894548898363074)

    def test_bartlett_calendar(self):
        values = np.random.default_rng(2).normal(.1, .3, 80).cumsum()
        values[29:32] = np.nan
        residual = np.nan_to_num(values - np.nanmean(values))
        i, j = np.indices((80, 80))
        weights = np.maximum(0, 1 - abs(i - j) / 8)
        expected = 77 * np.nanmean(values) / np.sqrt(np.einsum("i,ij,j->", residual, weights, residual))
        self.assertAlmostEqual(z.newey_west(values), expected)

    def test_rm2_and_masked_sampling(self):
        tape = np.random.default_rng(51).normal(.03, .3, 60)
        self.assertEqual(z.bootstrap_ic(tape, 14, 99)["p"],
                         z.rm2_null.bootstrap_mean_null(tape, paths=99, seed=14).p)
        tape[18:28] = np.nan
        with patch.object(z.rm2_null, "_path_sums", wraps=z.rm2_null._path_sums) as spy:
            result = z.bootstrap_ic(tape, 12, 99)
        prefix, n, *_ = spy.call_args.args
        np.testing.assert_allclose(np.diff(prefix)[:n],
                                   np.nan_to_num(tape - 2 * np.nanmean(tape)))
        self.assertEqual(result["calendar_gaps"], 10)
        self.assertEqual(result["p"], (result["exceedances"] + 1) / 100)

    def test_two_holm_families(self):
        rows = [{"bootstrap": {"p": .02}}, {"bootstrap": None},
                {"bootstrap": {"p": .001}}]
        z.adjust(rows)
        self.assertEqual([r["holm_family"] for r in rows], [.04, 1, .003])
        self.assertEqual([r["holm_cumulative_baseline"] for r in rows], [1, 1, 1])
        self.assertEqual([r["holm_cumulative_conservative"] for r in rows], [1, 1, 1])

    def test_target_and_accounting(self):
        p = source()
        symbols = tuple(map(str, range(12)))
        scores = np.tile(np.arange(12.), (83, 1))
        orders = z.target_tape(scores, symbols)
        self.assertEqual(dict(orders[0].weights), {"0": -.25, "1": -.25, "10": .25, "11": .25})
        p.dates = pd.date_range("2021-01-01", periods=85, tz="UTC")
        p.symbols, p.mark_opens, p.mark_closes = symbols, np.ones((85, 12)), np.ones((85, 12))
        p.settlements = np.zeros((85, 3, 12))
        p.delist_day, p.is_delisted_symbol = (None,) * 12, (False,) * 12
        p.tradable[-1] = False
        net = z.account(p, [orders])[0]["net_total"]
        self.assertAlmostEqual(net, -2 * .0006 / 1.0006)
        tied = np.ones((1, 12))
        self.assertEqual(z.target_tape(tied, symbols)[0].gross, 0)

    def test_dates_gate(self):
        for right in ("2023-11-07", "2026-06-01"):
            with self.assertRaisesRegex(ValueError, "blocked"):
                z.evaluate(SimpleNamespace(dates=pd.date_range(end=right, periods=10, tz="UTC")))


class MutationTests(unittest.TestCase):
    def test_mutations(self):
        text = Path(z.__file__).read_text()
        cases = (
            ("observed[2:] / observed[1:-1]", "observed[2:] / observed[:-2]", "test_forward_clock"),
            ("change.rolling(w)", "change.shift(-1).rolling(w)", "test_score_prefix"),
            ("score = -funding.rolling(w)", "score = funding.rolling(w)", "test_window_direction_and_gap"),
            ("MIN_ASSETS = 10", "MIN_ASSETS = 5", "test_pair_ranks_and_fm"),
            ("1 - k / (lag + 1)", "1", "test_bartlett_calendar"),
            ("tape - 2 * mean", "tape - mean", "test_rm2_and_masked_sampling"),
            ("holm_adjust(p, total)", "holm_adjust(p, len(p))", "test_two_holm_families"),
            ("(COIN_FEE, COIN_FEE)", "(0., 0.)", "test_target_and_accounting"),
        )
        for old, new, check in cases:
            with self.subTest(check=check):
                self.assertEqual(text.count(old), 1)
                namespace = {"__file__": z.__file__, "__name__": "z33_mutation"}
                exec(compile(text.replace(old, new), z.__file__, "exec"), namespace)
                patched = {key: value for key, value in namespace.items()
                           if hasattr(z, key) and not key.startswith("__")}
                with patch.multiple(z, **patched):
                    outcome = unittest.TextTestRunner(stream=io.StringIO()).run(SignalTests(check))
                self.assertEqual(len(outcome.failures), 1)
                self.assertFalse(outcome.errors)
        print(f"Mutations detected: {len(cases)}/{len(cases)}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
