"""Synthetic unit checks and mutations of Z37 decision/accounting contracts."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd

from k1_kernel import AccountingKernel
from k1_view import Panel
from rm4_position import PositionTarget
from z37_portfolio import FAMILY, PROFILES, benchmarks, smooth, symbol_groups, target_book
from z37_run import PHASE_CELLS, adjust, plan, stable


def synthetic(days=64):
    rng = np.random.default_rng(7)
    symbols = ("BTCUSDT", *(f"COIN{i:02d}" for i in range(23)))
    n = len(symbols)
    dates = pd.date_range("2019-01-01", periods=days, tz="UTC")
    closes = 100 * np.exp(rng.normal(0, .015, (days, n)).cumsum(axis=0))
    opens = closes * np.exp(rng.normal(0, .002, (days, n)))
    tradable = np.ones((days, n), dtype=bool)
    funding = np.full((days, 3, n), .01)
    panel = Panel("coin_um", dates, symbols, opens, closes, funding, tradable, tradable, ~tradable)
    source = SimpleNamespace(closes=closes, opens=opens, tradable=tradable, eligible=tradable[:-1],
                             volume=rng.uniform(1e6, 1e7, (days - 1, n)),
                             qvol_eff=rng.uniform(1e7, 1e8, (days - 1, n)),
                             funding=funding[:-1].sum(axis=1))
    return source, panel, 0, {}


def replay_fixture():
    score = np.tile(np.arange(24, dtype=float), (63, 1))
    score[1:, 23] = -1.
    score[1:, 21] = 16.5
    panel = synthetic()[1]
    return score, panel


def fake_rows():
    def record(excess):
        return {"net": .10, "excess_btc": excess, "excess_equal": .02}

    return [{"key": [*signal, period, profile.name, cost], "p": .00005,
             "groups": {group: {time: record(.01) for time in ("all", "time_first", "time_second")}
                        for group in ("full", "symbol_0", "symbol_1")}}
            for signal, period, profile, cost in FAMILY]


class Z37Tests(unittest.TestCase):
    def test_ledger(self):
        ledger = plan("train", {"fake": "pin"})
        self.assertEqual(len(FAMILY), 64)
        self.assertEqual(PHASE_CELLS, 200)
        self.assertEqual(len({row["cell_id"] for row in ledger["rows"]}), 200)
        self.assertNotEqual(ledger["rows"][0]["cell_id"],
                            plan("presample", {"fake": "pin"})["rows"][0]["cell_id"])

    def test_prefix_and_smooth_mutation(self):
        scores, panel = replay_fixture()
        actual = smooth(scores, 3)
        changed = scores.copy()
        changed[10:] += 1000.
        np.testing.assert_array_equal(actual[:10], smooth(changed, 3)[:10])
        self.assertFalse(np.array_equal(actual[:10], smooth(np.roll(changed, -1, axis=0), 3)[:10]))
        allow = np.ones(24, bool)
        first, _ = target_book(actual, panel, allow, 0, 3, PROFILES[0])
        second, _ = target_book(smooth(changed, 3), panel, allow, 0, 3, PROFILES[0])
        self.assertEqual(first[9].weights, second[9].weights)

    def test_cadence_and_hold_mutation(self):
        scores, panel = replay_fixture()
        allowed = np.ones(24, bool)
        normal, _ = target_book(scores, panel, allowed, 0, 1, PROFILES[0])
        no_hold, _ = target_book(scores, panel, allowed, 0, 1, replace(PROFILES[0], hold=0))
        last = panel.symbols[-1]
        self.assertIn(last, normal[1].weights)
        self.assertNotIn(last, normal[3].weights)
        self.assertNotIn(last, no_hold[1].weights)
        weekly, _ = target_book(scores, panel, allowed, 0, 7, PROFILES[0])
        self.assertEqual(tuple(weekly), tuple(range(0, 62, 7)))

    def test_hysteresis_mutation(self):
        scores, panel = replay_fixture()
        allow = np.ones(24, bool)
        normal, _ = target_book(scores, panel, allow, 0, 1, PROFILES[0])
        narrow, _ = target_book(scores, panel, allow, 0, 1, replace(PROFILES[0], keep=.20))
        self.assertIn(panel.symbols[21], normal[3].weights)
        self.assertNotIn(panel.symbols[21], narrow[3].weights)

    def test_neutrality_and_universe(self):
        scores, panel = replay_fixture()
        groups = symbol_groups(panel.symbols)
        self.assertFalse(np.any(groups["symbol_0"] & groups["symbol_1"]))
        self.assertTrue(np.all(groups["symbol_0"] | groups["symbol_1"]))
        allowed = groups["symbol_1"]
        orders, turnover = target_book(scores, panel, allowed, 0, 3, PROFILES[1])
        for target in orders.values():
            self.assertTrue(set(target.weights) <= set(np.asarray(panel.symbols)[allowed]))
            self.assertAlmostEqual(sum(target.weights.values()), 0.)
        self.assertGreater(turnover, 0.)
        btc, equal = benchmarks(panel, allowed, 0)
        self.assertEqual(btc[0].weights, {"BTCUSDT": 1.})
        self.assertTrue(set(equal[0].weights) <= set(np.asarray(panel.symbols)[allowed]))

    def test_next_open_and_friction_mutations(self):
        panel = synthetic()[1]
        tape = {2: PositionTarget({"BTCUSDT": 1.})}
        base = AccountingKernel(panel, (.0006,) * 2).run([tape])
        early = AccountingKernel(panel, (.0006,) * 2).run([{1: tape[2]}])
        without_funding = AccountingKernel(replace(panel, settlements=np.zeros_like(panel.settlements)),
                                           (.0006,) * 2).run([tape])
        without_fees = AccountingKernel(panel, (0., 0.)).run([tape])
        self.assertEqual(base.nav[0, 2], 1.)
        self.assertNotEqual(base.nav[0, 2], early.nav[0, 2])
        self.assertLess(base.nav[0, -1], without_funding.nav[0, -1])
        self.assertLess(base.nav[0, -1], without_fees.nav[0, -1])

    def test_missing_and_ties(self):
        scores, panel = replay_fixture()
        allowed = np.ones(24, bool)
        scores[0] = 0.
        scores[1, :20] = np.nan
        orders, _ = target_book(scores, panel, allowed, 0, 1, PROFILES[1])
        self.assertEqual(orders[0].weights, {})
        self.assertEqual(orders[1].weights, {})

    def test_both_benchmarks_splits_and_stress_mutations(self):
        rows = fake_rows()
        adjust(rows)
        self.assertTrue(all(row["pass"] and min(row["holm_cumulative"]) > .05 for row in rows))
        base, stress = rows[:2]
        stress["groups"]["symbol_0"]["all"]["excess_equal"] = -.001
        self.assertFalse(stable(stress))
        adjust(rows)
        self.assertFalse(base["pass"])
        self.assertFalse(stress["pass"])
        fresh = fake_rows()
        fresh[0]["groups"]["full"]["time_second"]["excess_btc"] = -.001
        adjust(fresh)
        self.assertFalse(fresh[0]["pass"])


if __name__ == "__main__":
    unittest.main()
