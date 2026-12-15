"""Tests for z46_analysis gate logic, plus an integration check on the frozen r46 outputs when present."""
import unittest
from pathlib import Path

import z46_analysis as z

RESULTS = Path("/home/noroot/CODE/Coin_Trade/trading_data/cache/z44_20261214/aws_r46/results")
BTC = (1, 0, 0, 6, 24, 0., 4)
ETH = (1, 1, 0, 6, 24, 0., 4)
CS = (1, 2, 0, 6, 24, 0., 4)


def row(cell, part=0, **kw):
    r = dict(cell=list(cell), part=part, holm=1., p=.5, positive=True, max_share=.5,
             excess=[1., 1., 1.], base=True, **{"pass": False})
    r.update(kw)
    return r


def index(*rows):
    return {(tuple(r["cell"]), r["part"]): r for r in rows}


class GateTest(unittest.TestCase):
    def test_single_asset_balance_uses_peer_base(self):
        btc, eth = row(BTC, base=True), row(ETH, base=False)
        self.assertFalse(z.balanced(btc, index(btc, eth)))
        eth["base"] = True
        self.assertTrue(z.balanced(btc, index(btc, eth)))

    def test_cross_section_balance_needs_both_halves_positive(self):
        full = row(CS)
        h1 = row(CS, part=1, excess=[.1, .2, .3])
        h2 = row(CS, part=2, excess=[.1, -.2, .3])
        self.assertFalse(z.balanced(full, index(full, h1, h2)))
        h2["excess"] = [.1, .2, .3]
        self.assertTrue(z.balanced(full, index(full, h1, h2)))

    def test_share_gate_only_in_train(self):
        r = row(BTC, max_share=.9)
        idx = index(r, row(ETH))
        self.assertFalse(z.gate_status(r, idx, "train")["share"])
        self.assertTrue(z.gate_status(r, idx, "early")["share"])

    def test_first_fail_reports_holm_first(self):
        btc = row(BTC, holm=1.0)
        s = z.gate_status(btc, index(btc, row(ETH)), "train")
        self.assertEqual(z.first_fail(s), "holm")
        self.assertEqual(z.first_fail(dict(holm=True, positive=True, share=True, balanced=True)), "pass")

    def test_cumulative_bonferroni_caps_at_one(self):
        c = z.cumulative(1e-9)
        self.assertAlmostEqual(c[str(z.DENOMS[0])], 1e-9*z.DENOMS[0])
        self.assertEqual(z.cumulative(.5)[str(z.DENOMS[1])], 1.)
        self.assertIn(str(z.DENOMS[1]+z.EXTRA), c)


@unittest.skipUnless((RESULTS / "train_frozen.json").exists(), "frozen r46 outputs not present")
class FrozenIntegrationTest(unittest.TestCase):
    def test_recomputed_pass_matches_stored(self):
        s = z.summarize(RESULTS)
        for phase in ("train", "early"):
            self.assertEqual(s[phase]["pass_recomputed"], s[phase]["pass_stored"])
        self.assertEqual(s["train"]["full"], 11520)
        self.assertEqual(s["train"]["ledger"]["cells_counted_in_denominator"], 19203)


if __name__ == "__main__":
    unittest.main()
