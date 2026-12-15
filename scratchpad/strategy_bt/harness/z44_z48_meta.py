"""Z48 meta-analysis on reported pre-sample p values only (no new strategy evaluation).

Run with --test for checks, with no arguments for the summary.
"""
import math
import sys
import unittest
from statistics import NormalDist

N = NormalDist()
# (family size K, reported raw one-sided minimum pre-sample p). Z44: minimum of the report table
# column 확증 p (130 rows, 64 hypotheses). Z47: 사전 표본 보정 전 p=0.0180 (Holm 0.3059).
# Z34, Z36, Z39, Z41, Z43 report no pre-sample minimum p and are excluded (unknown, not 1).
REPORTED = {37: (64, .54880), 40: (18, .73115), 44: (64, .90486), 47: (18, .0180)}
HOLM_DENOMS = (4327751, 5205418)
COST_ONE_WAY = .0006


def combine(ps):
    """Fisher and equal-weight Stouffer (one-sided) for independent p values."""
    if len(ps) < 2 or any(not 0 < p <= 1 for p in ps):
        raise ValueError("invalid family p")
    x = -math.fsum(map(math.log, ps))
    fisher = math.exp(-x) * sum(x**j / math.factorial(j) for j in range(len(ps)))
    z = -math.inf if 1 in ps else -math.fsum(N.inv_cdf(p) for p in ps) / math.sqrt(len(ps))
    return 2 * x, fisher, z, N.cdf(-z)


def power(m):
    """Annual-Sharpe MDE at 80% power, one-sided 5% with Bonferroni step .05/m."""
    q = -N.inv_cdf(.05 / m) + N.inv_cdf(.8)
    return [q * math.sqrt(365 / n) for n in (304, 1094)], [math.ceil(365 * (q / s) ** 2) for s in (.5, 1, 2)]


def turnover(edge, cost=COST_ONE_WAY):
    """Annual one-way turnover (multiples of NAV) at which annual edge equals cost."""
    return edge / cost


class Checks(unittest.TestCase):
    def test_midpoint(self):
        x, p, z, q = combine([.5, .5])
        self.assertAlmostEqual(p, .25 * (1 + math.log(4)))
        self.assertEqual((z, q), (0, .5))
        self.assertAlmostEqual(x, 2 * math.log(4))

    def test_limits(self):
        self.assertEqual(combine([1, 1]), (0, 1, -math.inf, 1))
        for invalid in ([.1], [0, .5], [.1, 1.1], [.2, math.nan]):
            with self.assertRaises(ValueError):
                combine(invalid)

    def test_units(self):
        self.assertAlmostEqual(turnover(.06), 100)
        self.assertAlmostEqual(power(1)[0][0], 2.7246, delta=.002)
        self.assertEqual(len(REPORTED), 4)

    def test_mutants(self):
        # Mutants: sign flip, 252-day basis, round-trip cost, Holm denominator ignored.
        self.assertGreater(combine([.1, .1])[2], 0)
        self.assertLess(combine([.9, .9])[2], 0)
        self.assertNotAlmostEqual(power(1)[0][0] * math.sqrt(252 / 365), power(1)[0][0], places=3)
        self.assertNotAlmostEqual(turnover(.06, .0012), turnover(.06))
        self.assertGreater(power(4327751)[0][0], power(1)[0][0])


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        unittest.main(argv=sys.argv[:1])
    elif len(sys.argv) == 1:
        raw = [p for _, p in REPORTED.values()]
        adj = [min(1., k * p) for k, p in REPORTED.values()]
        print("raw", combine(raw))
        print("holm_adjusted", adj)
        for m in (1, 7, 58, 64, 72, 20000) + HOLM_DENOMS:
            print(m, .05 / m, *power(m))
        print("turnover", [turnover(e) for e in (.01, .05, .1)])
    else:
        raise SystemExit("unexpected arguments")
