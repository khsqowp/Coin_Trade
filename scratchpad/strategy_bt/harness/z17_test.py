"""Own-lane contract and duplicate mutations, without market execution."""
import unittest

from z14_run import reason
from z17_audit import evidence_margins
from z17_design import ATR_ALIAS, declared, make_spec, validate
from z17_plan import Plan, pack_points


class Contracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.past = [declared("r3"), declared("r4")]

    def test_seven_arms(self):
        batch = make_spec({"coin": [(18, 1, 2, ("atr_stop",))]})
        self.assertEqual(validate(batch, self.past), {"coin": 7})

    def test_prior_coordinate_mutations(self):
        for prior in self.past:
            point = min(p for p in prior["coin"] if len(p[-1]) != 7 and p[0])
            with self.subTest(point=point), self.assertRaisesRegex(ValueError, "overlapping"):
                validate(make_spec({"coin": [point]}), self.past)

    def test_economic_alias_mutation(self):
        tick = 1
        variants = [(20, tick, 3, ("atr_stop",)), (20, tick, 3, ATR_ALIAS)]
        with self.assertRaisesRegex(ValueError, "overlapping"):
            validate(make_spec({"coin": variants}), self.past)

    def test_exact_duplicate_mutation(self):
        point = (18, 1, 2, ("atr_stop",))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate(make_spec({"coin": [point, point]}), self.past)

    def test_fixed_window_injection(self):
        combo = ("k2_momentum", -1, False, "atr", False, False, 0)
        with self.assertRaisesRegex(ValueError, "window"):
            Plan("coin", {"families": [combo], "points": pack_points([(0, 0, 3, 2)])}, ())

    def test_year_excess_mutation(self):
        names = ("BTC", "ALT_EW", "BTC_CASH_50_50")
        ref = dict(dates=["2021-01-01", "2021-12-31"], days=365,
                   strategy={"cagr": 0.0}, benchmark={"cagr": 0.0}, excess_cagr=0.0)
        row = dict(benchmarks=dict.fromkeys(names, ref), excess_vs_benchmark=0.0,
                   year_metrics={name: {"excess_by_year": {"2021": 0.0}} for name in names})
        self.assertEqual(evidence_margins(row, "coin"), dict.fromkeys(names, 0.0))
        row["year_metrics"]["BTC"]["excess_by_year"]["2021"] = 0.1
        with self.assertRaisesRegex(ValueError, "annual excess"):
            evidence_margins(row, "coin")

    def test_first_failure_order(self):
        self.assertEqual(reason([0., -.1, -.1, -.1, -.1], 8), "PRUNED_NO_EDGE")
        self.assertEqual(reason([1., 1., 1., 1., 1.], 5), "PRUNED_ISOLATED")
        self.assertEqual(reason([1., 1., 1., 1., 1.], 6), "KEEP")


if __name__ == "__main__":
    unittest.main()
