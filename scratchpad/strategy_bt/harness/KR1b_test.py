"""Synthetic path, causality and execution tests for KR1b."""
import json
import os
from pathlib import Path
import unittest

from KR1_audit import require_trading_data_dir, require_within_trading_data
from KR1b_engine import BUY, SELL, schedule, simulate, targets
from KR1b_panel import Panel, factor_values, marks, np, pd
from KR1b_run import CELLS, random_entries, summary, timing


def fixture(n=100):
    rng = np.random.default_rng(8)
    dates = pd.bdate_range("2015-05-01", periods=n)
    opens = 5000 * np.cumprod(1 + rng.uniform(-.01, .01, (n, 3)), axis=0)
    close = opens * rng.uniform(.995, 1.005, opens.shape)
    previous = np.vstack([np.full((1, 3), np.nan), close[:-1]])
    zeros = np.zeros(opens.shape, bool)
    return Panel(dates, pd.Index(["a", "b", "c"]), opens, close, previous, opens * 100000,
                 ~zeros, zeros.copy(), zeros.copy(), pd.Series(dtype=float), {})


class Tests(unittest.TestCase):
    def test_causal_factors(self):
        p = fixture()
        signals = np.arange(65, 80)
        over, intra, _, _, event = marks(p, "limit")
        before = dict(factor_values(p, over, intra, event, signals))
        p.open[80:] *= 3
        p.close[80:] *= .1
        over, intra, _, _, event = marks(p, "limit")
        after = dict(factor_values(p, over, intra, event, signals))
        self.assertEqual(len(before), 15)
        for name in before:
            np.testing.assert_array_equal(before[name], after[name])

    def test_execution_cost_and_delay(self):
        p = fixture(10)
        p.open[:] = p.close[:] = p.previous[:] = 5000
        signal, fill = schedule(p.dates, 0, 10, "W-FRI", delay=1)
        np.testing.assert_array_equal(fill - signal, 2)
        ret, audit = simulate(p, marks(p, "limit"), 0, 10, fill, [np.array([0])] * len(fill), [0])
        self.assertAlmostEqual(np.prod(1 + ret), (1 - SELL) / (1 + BUY))
        self.assertEqual(audit["buys"], 1)
        self.assertTrue((ret[:fill[0]] == 0).all())

    def test_zero_open_and_terminal(self):
        p = fixture(7)
        p.open[:] = p.close[:] = p.previous[:] = 5000
        p.open[2, 1] = 0
        p.valid[2, 1] = False
        p.terminal[5, 0] = p.distressed[5, 0] = True
        market = marks(p, "limit")
        for loss in (0., .5, 1.):
            ret, audit = simulate(p, market, 0, 7, [2], [np.array([0, 1])], [0], loss)
            self.assertEqual(audit["buys"], 1)
            self.assertEqual(audit["terminal_positions"], 1)
            self.assertAlmostEqual(np.prod(1 + ret), .5 - .5*BUY + .5*(1-loss)*(1-SELL))

    def test_event_timing(self):
        p = fixture()
        p.open[:] = p.close[:] = p.previous[:] = 5000
        p.open[2, 0] = p.close[2, 0] = 6200
        p.open[-2, 0] = p.close[-2, 0] = 6200
        p.close[-2, 1] = 10000
        over, intra, fill, eligible, event = marks(p, "limit")
        self.assertTrue(event[2, 0])
        self.assertFalse(fill[2, 0])
        self.assertFalse(event[-2, 0])
        self.assertTrue(fill[-2, 1])  # A close-only event cannot cancel an open fill.
        self.assertFalse(eligible[-2, 1])
        self.assertEqual(float(over[-2, 1] * intra[-2, 1]), 1)

    def test_rotation_preserves_accounting(self):
        p = fixture(30)
        sig, fill = schedule(p.dates, 0, len(p.dates), "W-FRI")
        market = marks(p, "limit")
        book = [np.array([i % 3]) for i in range(len(sig))]
        base, _ = simulate(p, market, 0, 30, fill, book, [0, 1])
        rotated, _ = simulate(p, market, 0, 30, fill, book[-1:] + book[:-1], [0])
        np.testing.assert_array_equal(base[:, 1], rotated[:, 0])
        result = timing(p, market, 0, 30, fill, book, summary(base[:, 0]), np.random.default_rng(20))
        self.assertEqual(result["draws"], 1000)
        self.assertEqual(result["possible_offsets"], len(book)-1)
        self.assertEqual(CELLS, 480)

    def test_sparse_replay_matches_dense_with_events(self):
        p = fixture(90)
        p.valid[15:21, 1] = False
        p.open[15:21, 1] = 0
        p.terminal[30, 0] = p.distressed[30, 0] = True
        p.open[35, 2] *= 3
        p.close[35, 2] *= 3
        _, fill = schedule(p.dates, 0, len(p.dates), "W-FRI")
        market = marks(p, "limit")
        book = [np.array([i % 3, (i+1) % 3]) for i in range(len(fill))]
        offsets = [0, 1, 3, 5]
        batch, _ = simulate(p, market, 0, len(p.dates), fill, book, offsets)
        for i, shift in enumerate(offsets):
            singleton, _ = simulate(p, market, 0, len(p.dates), fill, book, [shift])
            np.testing.assert_allclose(batch[:, i], singleton[:, 0], rtol=0, atol=1e-14)

    def test_top_decile(self):
        score = np.array([[1., 2., 3.]])
        book = targets(score, np.ones_like(score, bool), np.ones(3, bool))
        np.testing.assert_array_equal(book[0], [2])

    def test_single_path_statistics_are_json_scalars(self):
        stat = summary(np.array([0., -.02, .03]))
        self.assertEqual(json.loads(json.dumps(stat, allow_nan=False)), stat)
        self.assertIsInstance(stat["sharpe"], float)

    def test_paths_fail_closed(self):
        with self.assertRaises(RuntimeError):
            require_trading_data_dir(None)
        with self.assertRaises(RuntimeError):
            require_within_trading_data(Path("../KR1b_not_allowed.json"))
        require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))

    def test_random_entries_draw_count(self):
        p = fixture(30)
        sig, fill = schedule(p.dates, 0, len(p.dates), "W-FRI")
        market = marks(p, "limit")
        book = [np.array([0])] * len(sig)
        ret, _ = simulate(p, market, 0, 30, fill, book, [0])
        result = random_entries(p, market, 0, 30, sig, fill, book,
                                summary(ret[:, 0]), np.random.default_rng(20))
        self.assertEqual(result["draws"], 200)
        self.assertTrue(0 < result["p_net"] <= 1)



if __name__ == "__main__":
    unittest.main()
