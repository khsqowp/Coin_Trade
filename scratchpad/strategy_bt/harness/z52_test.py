"""Z52 tests: look-ahead truncation (with a future-peeking mutant), hand-computed NAV, drawdown. In-memory only."""
import numpy as np

from z44_z47_run import FAMILY, signals
from z52_run import FEE, make_orders, maxdd, simulate


def prices(seed, n=260):
    rng = np.random.default_rng(seed)
    return np.exp(np.cumsum(rng.normal(0, .04, (n, 2)), axis=0)) * 100


def test_lookahead_truncation():
    c = prices(7)
    for name, target, fb in FAMILY:
        full_sig = signals(c)[name]
        full = make_orders(c, target, 1, full_sig, fb)
        for t in (60, 101, 180, 255):
            trunc_sig = signals(c[:t + 1])[name]
            assert np.array_equal(trunc_sig[:t + 1], full_sig[:t + 1]), (name, t)
            trunc = make_orders(c[:t + 1], target, 1, trunc_sig, fb)
            for k, w in trunc.items():
                assert k in full and np.allclose(full[k], w), (name, target, fb, t, k)


def test_mutant_future_peek_detected():
    # Mutant: decide with tomorrow's close. Truncation must expose it (guards the test itself).
    c = prices(7)
    future = np.vstack([c[1:], c[-1:]])
    mutant = signals(future)["ma"]
    real = signals(c)["ma"]
    t = 120
    assert not np.array_equal(real[:t + 1], mutant[:t + 1])


def test_hand_nav():
    # Day0 anchor. Buy BTC at day1 open (1% fee), BTC rises to 110 at close day1, falls to 99 at close day2.
    o = np.array([[100., 100.], [100., 100.], [110., 100.], [99., 100.]])
    c = np.array([[100., 100.], [110., 100.], [99., 100.], [99., 100.]])
    nav, _ = simulate(o, c, {1: np.array([1., 0.])}, fee=0.01)
    # 1*0.99 -> 0.99*1.1=1.089 -> 1.089*99/110=0.9801 -> final liquidation fee 1%: 0.9801*0.99=0.970299
    assert np.allclose(nav, [1., 1.089, 0.9801, 0.970299]), nav
    nav0, _ = simulate(o, c, {}, fee=0.01)
    assert np.allclose(nav0, 1.0)
    assert abs(FEE - 0.0006) < 1e-12


def test_maxdd():
    assert abs(maxdd([1., 1.2, 0.6, 0.9]) - 0.5) < 1e-12
    assert maxdd([1., 2., 3.]) == 0.0


if __name__ == "__main__":
    test_lookahead_truncation()
    test_mutant_future_peek_detected()
    test_hand_nav()
    test_maxdd()
    print("z52 tests OK")
