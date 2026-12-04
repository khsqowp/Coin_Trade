from datetime import date, timedelta
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import us_foreignlead_v1 as strategy


class TestForeignLead(unittest.TestCase):
    def setUp(self):
        self.opens = {"SPY": [10.] * 40, "IEF": [100.] * 40}
        self.closes = {asset: prices.copy() for asset, prices in self.opens.items()}

    def test_open_fill_and_two_cost_legs_per_trade(self):
        self.opens["SPY"][29] = 11.
        self.opens["IEF"][30] = 110.
        run = strategy.simulate(("SPY", "IEF"), self.opens, self.closes)
        self.assertEqual([symbol for symbol, _ in run.trades], ["SPY", "IEF"])
        self.assertAlmostEqual(run.trades[0][1], .098)
        self.assertAlmostEqual(run.net, 1.098 ** 2 - 1)
        self.assertAlmostEqual(run.nav[1], .999)
        double = strategy.simulate(("SPY", "IEF"), self.opens, self.closes, fee=.002)
        self.assertAlmostEqual(double.net, 1.096 ** 2 - 1)

    def test_unusable_total_return_execution_is_not_an_exception_to_null(self):
        target = ("SPY", "SPY", "IEF")
        observed = strategy.simulate(target, self.opens, self.closes)
        self.opens["IEF"][28] = 0.
        rotated = ("IEF", "SPY", "SPY")
        self.assertIsNone(strategy.safe_net(rotated, self.opens, self.closes, fee=.001))
        report = strategy.null_result([rotated], target, observed, self.opens, self.closes, required=1)
        self.assertEqual(report["reasons"], {"invalid": 1})
        self.assertEqual(report["valid"], 0)

    def test_arithmetic_metric_failure_preserves_base_return(self):
        days = (date(2008, 12, 31), date(2009, 1, 2), date(2009, 1, 5))
        run = strategy.Run([1., 1e-310, 1e308, 2.], [], {})
        result = strategy.performance(run, days)
        self.assertEqual(result["net"], 1.)
        self.assertIsNone(result["sharpe"])
        self.assertIsNone(result["annual"]["2009"]["net"])
        self.assertFalse(strategy.compare_to_spy({"base": result}, result)["spy_2018"])

    def test_order_decision_uses_prior_close_through_delay(self):
        pairs = {26: (.5, 0), 27: (0, 0), 28: (.6, 0)}
        self.assertEqual(strategy.target_plan(pairs, .1, 31), ("SPY", "IEF"))
        self.assertEqual(strategy.target_plan(pairs, .1, 31, delay=1), ("IEF", "SPY"))
        pairs[28] = (.99, -.99)
        self.assertEqual(strategy.target_plan(pairs, .1, 31)[:1], ("SPY",))

    def test_future_returns_cannot_change_past_target(self):
        returns = {
            "SPY": [None] + [((i * i) % 19) / 100 for i in range(1, 40)],
            "EFA": [None] + [((i * 11) % 17) / 100 for i in range(1, 40)],
        }
        before = strategy.lag_pairs(returns, 25, 40)
        returns["SPY"][28:] = [99.] * 12
        after = strategy.lag_pairs(returns, 25, 40)
        self.assertEqual(before[27], after[27])

    def test_skip_invalidates_signals(self):
        constant = [None] + [0.] * 39
        with self.assertRaisesRegex(strategy.InvalidRun, "SIG_SKIP"):
            strategy.lag_pairs({"SPY": constant, "EFA": constant}, 25, 40)

    def test_null_rejects_cost_change_and_counts_duplicates(self):
        target = ("SPY", "SPY", "IEF", "IEF", "SPY")
        rotated = target[-2:] + target[:-2]
        same_cost = ("SPY", "IEF", "IEF", "SPY", "SPY")
        run = strategy.simulate(target, self.opens, self.closes)
        report = strategy.null_result(
            [target, rotated, rotated, same_cost], target, run,
            self.opens, self.closes, required=2,
        )
        self.assertEqual(report["valid"], 1)
        self.assertEqual(report["attempts"], 4)
        self.assertEqual(report["reasons"], {"identity": 1, "exposure_or_cost": 1, "duplicate": 1})
        self.assertIsNone(report["p95"])

    def test_shuffled_runs_preserve_exact_exposure(self):
        targets = ("SPY", "IEF", "SPY", "SPY", "IEF", "IEF", "SPY")
        actual = strategy.simulate(targets, self.opens, self.closes)
        for alternate in strategy.random_plans(targets, Random(4), 10):
            run = strategy.simulate(alternate, self.opens, self.closes)
            self.assertEqual(run.exposure_signature(), actual.exposure_signature())

    def test_path_and_cutoff_rejected_before_read(self):
        with patch.object(strategy, "require_trading_data_dir", return_value=Path("/synthetic")), \
             patch.object(strategy, "require_within_trading_data") as guard:
            with self.assertRaisesRegex(ValueError, "fixed input"):
                strategy.load_inputs(Path("/synthetic") / strategy.PANEL,
                                     end_ms=strategy.TRAIN_END_MS + 1)
            with self.assertRaisesRegex(ValueError, "fixed input"):
                strategy.load_inputs(Path("/synthetic/unapproved.parquet"),
                                     end_ms=strategy.TRAIN_END_MS)
            guard.assert_not_called()

    def test_metadata_dates_and_duplicates_are_rejected(self):
        day = date(2002, 7, 30)
        rows = [{"ticker": s, "date": day} for s in strategy.SYMBOLS]
        self.assertEqual(strategy.check_metadata(rows, (day,)), (day,))
        with self.assertRaisesRegex(strategy.InvalidRun, "calendar mismatch"):
            strategy.check_metadata(rows + rows[:1], (day,))
        with self.assertRaisesRegex(strategy.InvalidRun, "out-of-TRAIN"):
            strategy.check_metadata(rows + [{"ticker": "SPY", "date": date(2018, 10, 27)}], (day,))

    def test_efa_split_is_required_and_no_repricing(self):
        day = strategy.EFA_SPLIT
        prior = day - timedelta(days=1)
        days = (prior, day)
        good = {prior: strategy.RawBar(100, 100), day: strategy.RawBar(99, 101, 0, 3)}
        strategy.check_bars(days, {"EFA": good})
        with self.assertRaisesRegex(strategy.InvalidRun, "EFA split"):
            strategy.check_bars(days, {"EFA": good | {day: strategy.RawBar(99, 101)}})

    def test_benchmark_same_period_and_nav(self):
        run = strategy.simulate(("SPY", "SPY"), self.opens, self.closes)
        days = tuple(date(2008, 1, 2) + timedelta(days=i) for i in range(3))
        stats = strategy.performance(run, days)
        self.assertAlmostEqual(stats["annual"]["2008"]["net"], -.002)
        self.assertAlmostEqual(stats["mdd"], .002)
        self.assertEqual(strategy.compare_to_spy({"base": stats}, stats)["spy_return"], True)

    def test_benchmark_close_failure_preserves_valid_strategy_cells(self):
        days = tuple(strategy.EFA_SPLIT + timedelta(days=i - 15) for i in range(55))
        rng = Random(2)
        raw = {symbol: {day: strategy.RawBar(price, price)
                        for day, price in zip(days, (100 + rng.uniform(-3, 3) for _ in days))}
               for symbol in strategy.SYMBOLS}
        raw["EFA"][strategy.EFA_SPLIT] = strategy.RawBar(100, 100, 0, 3)
        normal = strategy.run_family(days, raw)
        self.assertTrue(all(row["base"] is not None for row in normal["rows"]))

        raw["SPY"][days[-1]] = strategy.RawBar(.1, .1)
        strategy.check_bars(days, raw)
        result = strategy.run_family(days, raw)
        self.assertIsNone(result["benchmark"])
        self.assertEqual(result["benchmark_reason"], "nonpositive or nonfinite closing NAV")
        self.assertIsNone(result["winner"])
        self.assertFalse(result["train_comparison_pass"])
        valid = [i for i, row in enumerate(result["rows"], 1) if row["base"] is not None]
        self.assertEqual(valid, [4, 7])
        for i in valid:
            self.assertEqual(result["rows"][i - 1]["base"], normal["rows"][i - 1]["base"])
            self.assertTrue(all(value is None for value in
                                result["rows"][i - 1]["spy_comparison"].values()))

    def test_winner_unscored_null_no_fallback_and_missing_base_stops(self):
        sample = dict(count=210, profit_factor=1.8, expectancy_bps=50,
                      wilson_lower_95=.6, breakeven_win_rate=.4)
        base = dict(net=.5, mdd=.2, annual={}, annual_peak_share=.2)
        rows = [dict(setting=setting, id=str(i), base=base | {"net": .4},
                     exposure=1., trades=sample, cost_2x=.1, delay_1=.1,
                     random={"passes": True}, circular={"passes": True})
                for i, setting in enumerate(strategy.GRID)]
        rows[4].update(base=base, circular={"passes": False})
        winner, gates = strategy.pick_winner(rows, base | {"mdd": .3})
        self.assertEqual(winner, "4")
        self.assertFalse(gates["circular"])
        self.assertTrue(gates["flatness"])
        winner, gates = strategy.pick_winner(rows, None)
        self.assertEqual(winner, "4")
        self.assertTrue(gates["flatness"])
        self.assertTrue(all(gates[key] is None for key in
                            ("spy_return", "spy_mdd", "spy_2008", "spy_2018")))
        rows[8]["base"] = None
        self.assertEqual(strategy.pick_winner(rows, base), (None, {}))


if __name__ == "__main__":
    unittest.main()
