"""Synthetic contract tests and negative controls for SP1."""
from dataclasses import replace
from datetime import date, timedelta
import unittest
from unittest.mock import patch

import numpy as np
import sp1_spine as s


def make_panel(n=12, market="us"):
    dates = tuple(date(2018, 1, 1) + timedelta(days=d) for d in range(n))
    p = np.full((n, 2), 100.0)
    flags = np.ones(p.shape, dtype=bool)
    raw = s.TrainPanel(market, dates, ("A", "B"), p.copy(), p.copy(), flags.copy(),
                       np.zeros(p.shape), flags.copy())
    return s.load_synthetic(market, dates[-1], lambda _: raw)


def strategy(signal=lambda _: np.array([1., 0.])):
    return s.Strategy(
        lambda h: h.eligible[-1], signal, lambda _, value: value,
        lambda h, _: np.zeros(len(h.symbols), dtype=bool), lambda x: x, lambda x: x)


class Contract(unittest.TestCase):
    def test_loader_blocks_before_source_and_rejects_bad_axes(self):
        for market, cutoff in s.CUTOFF.items():
            def forbidden(_):
                self.fail("source was called after cutoff")
            for day in (cutoff + timedelta(days=1), s.SEALED):
                with self.assertRaises(ValueError):
                    s.load_synthetic(market, day, forbidden)
            panel = make_panel(market=market)
            dates = (*panel.dates[:-1], cutoff)
            good = replace(panel, dates=dates)
            self.assertEqual(s.load_synthetic(market, cutoff, lambda _: good).dates[-1], cutoff)
            for bad in (replace(panel, dates=panel.dates[::-1]),
                        replace(panel, closes=panel.closes[:-1]),
                        replace(panel, dates=(*panel.dates[:-1], None))):
                with self.assertRaises(ValueError):
                    s.load_synthetic(market, cutoff, lambda _: bad)

    def test_future_perturbation_and_view_isolation(self):
        panel = make_panel()
        def signal(h):
            self.assertIsNone(h.closes.base)
            self.assertFalse(hasattr(h, "opens"))
            h.eligible[:] = False
            return np.array([1., 0.]) if h.closes[-1, 0] == 100 else np.zeros(2)
        algo = strategy(signal)
        expected = algo.target(panel, 4)
        panel.closes[4:] = 300
        panel.opens[4:] = 500
        panel.eligible[4:] = False
        np.testing.assert_array_equal(expected, [1, 0])
        np.testing.assert_array_equal(algo.target(panel, 4), expected)
        self.assertTrue(panel.eligible[:4].all())

    def test_clock_and_cash_costs(self):
        panel = make_panel()
        panel.opens[1, 0] = panel.closes[1, 0] = 50
        for lag, expected in ((1, 2.), (2, 1.)):
            result = s.simulate(panel, strategy(), s.Clock(0, 20, lag), lambda _: (.01, .02))
            self.assertEqual(result["fills"], [lag])
            self.assertAlmostEqual(result["nav"][-1], expected / 1.01 * .98, places=12)
        with self.assertRaises(ValueError):
            s.Clock(0, 1, 0)

    def test_funding_long_short_and_exactly_once(self):
        panel = make_panel(market="coin")
        panel.funding[1:4, 0] = .01
        for side, final in ((1, .98), (-1, 1.02)):
            result = s.simulate(panel, strategy(lambda _: np.array([float(side), 0.])),
                                s.Clock(0, 20, 1), lambda _: (0, 0))
            self.assertAlmostEqual(result["nav"][-1], final, places=12)
        self.assertEqual(s.standard_cost("kr"), (.00065, .00245))

    def test_close_exit_precedence_and_unavailable_fill(self):
        panel = make_panel()
        panel.closes[1, 0], panel.opens[2, 0] = 80, 70
        algo = replace(strategy(), exit=s.close_barriers(.15, .15))
        result = s.simulate(panel, algo, s.Clock(0, 1, 1), lambda _: (0, 0))
        self.assertAlmostEqual(result["nav"][2], .7)
        panel.tradable[2, 0] = False
        with self.assertRaisesRegex(ValueError, "unavailable"):
            s.simulate(panel, algo, s.Clock(0, 1, 1), lambda _: (0, 0))

    def test_grid_reconciles_errors_and_ids(self):
        config = {"schema": "test", "slots": {"x": [1, 2], "y": [3, 4]}}
        permuted = {"slots": {"y": [4, 3], "x": [2, 1]}, "schema": "test"}
        self.assertEqual({c["cell_id"] for c in s.expand(config)},
                         {c["cell_id"] for c in s.expand(permuted)})
        def evaluate(cell):
            if cell["slots"]["x"] == 1:
                raise ValueError("bad parameters")
            return {}
        report = s.run(config, evaluate)
        self.assertEqual(report["cells_counted_in_denominator"], 4)
        self.assertEqual(report["research_denominator_delta"], 0)
        self.assertEqual(sum(row["status"] == "error" for row in report["rows"]), 2)
        with self.assertRaises(ValueError):
            s.run(config, evaluate, infrastructure=lambda cells, fn: iter([fn(next(cells))]))

    def test_registry_only_resolves_allowlisted_params(self):
        catalog = {"cost": {"flat": lambda fee: (fee, fee), "standard": lambda: s.standard_cost}}
        selected = s.bind_slots({"cost": {"implementation": "flat", "params": {"fee": .01}}}, catalog)
        self.assertEqual(selected["cost"], (.01, .01))
        with self.assertRaises(ValueError):
            s.bind_slots({"cost": "arbitrary.module"}, catalog)

    def test_circular_zero_and_gate_floor(self):
        p = make_panel()
        algo, clock = strategy(), s.Clock(0, 4, 1)
        regular = s.simulate(p, algo, clock, s.standard_cost)
        zero = s.simulate(p, algo, clock, s.standard_cost, shift=0)
        np.testing.assert_array_equal(regular["nav"], zero["nav"])
        self.assertEqual(regular["fills"], zero["fills"])
        result = s.circular_null(p, algo, clock, s.standard_cost, regular["nav"][-1], seed=7)
        self.assertEqual(result, {"draws": 1000, "unique_offsets": 9, "exceedances": 1000, "p": 1.})
        all_claimed = lambda _: dict.fromkeys(s.REQUIRED_GATES, True)
        report = s.assess({"null": result}, all_claimed, lambda *_: 0.,
                          denominator=4, synthetic=True)
        self.assertFalse(report["approved"])
        self.assertFalse(report["evidence"]["adjusted_null"])


class Mutations(unittest.TestCase):
    def check_rejected(self, test, **changes):
        with patch.multiple(s, **changes), self.assertRaises(AssertionError):
            test()

    def test_future_row_injection(self):
        original = s.prefix
        self.check_rejected(Contract().test_future_perturbation_and_view_isolation,
                            prefix=lambda p, end: original(p, end + 1))

    def test_zero_delay(self):
        with patch.object(s.Clock, "fill", lambda self, t: t):
            with self.assertRaises(AssertionError):
                Contract().test_clock_and_cash_costs()

    def test_funding_sign_inversion(self):
        original = s.funding_cash
        self.check_rejected(Contract().test_funding_long_short_and_exactly_once,
                            funding_cash=lambda n, r: -original(n, r))

    def test_cost_omission(self):
        self.check_rejected(Contract().test_clock_and_cash_costs,
                            turnover_cost=lambda _delta, _fees: 0.)

    def test_dropped_error_cells(self):
        original = s.serial
        def drop(cells, evaluate):
            return (row for row in original(cells, evaluate) if row["status"] != "error")
        # Simulate an infrastructure that silently drops error rows.
        with self.assertRaisesRegex(ValueError, "lost"):
            s.run({"slots": {"x": [1]}}, lambda _: 1 / 0, infrastructure=drop)


if __name__ == "__main__":
    unittest.main(verbosity=2)
