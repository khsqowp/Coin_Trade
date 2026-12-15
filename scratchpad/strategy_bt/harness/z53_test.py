"""Z53 tests: hand-computed blend NAV, look-ahead truncation of rule positions, future-peek mutant, blend formula.
In-memory only; no real data."""
import numpy as np

from z44_z47_run import FAMILY, signals
from z52_run import make_orders, simulate
from z53_run import BTC_HALF, CASH_CELLS, blend_orders, held, portfolio_targets


def synth(seed, n=260):
    rng = np.random.default_rng(seed)
    c = np.exp(np.cumsum(rng.normal(0, .04, (n, 2)), axis=0)) * 100
    o = np.vstack([c[:1], c[:-1]]) * np.exp(rng.normal(0, .01, (n, 2)))
    return o, c


def rule_weights(o, c):
    sig_all = signals(c)
    out = {}
    for cell in FAMILY:
        name, target, fb = cell
        out[cell] = held(o, c, make_orders(c, target, 1, sig_all[name], fb))[1]
    return out


def test_hand_blend_nav():
    # Daily 50% BTC target, 1% fee. BTC +10% at close day1, flat afterwards. Hand values:
    # day1 trade 0.5 -> fee 0.005, nav_a 0.995, BTC 0.4975, cash 0.4975, close 0.54725+0.4975=1.04475.
    # day2 drift 0.4975, target 0.4975 (no trade), close 1.04475, final liquidation fee 0.01*0.54725.
    o = np.array([[100., 100.], [100., 100.], [100., 100.]])
    c = np.array([[100., 100.], [110., 100.], [110., 100.]])
    orders = blend_orders(np.tile(BTC_HALF, (3, 1)))
    nav, W = held(o, c, orders, fee=0.01)
    assert np.allclose(nav, [1., 1.04475, 1.0392775]), nav
    assert np.allclose(W[1:], BTC_HALF), W
    assert np.allclose(simulate(o, c, orders, fee=0.01)[0], nav)


def test_lookahead_truncation():
    o, c = synth(11)
    full = rule_weights(o, c)
    for t in (60, 101, 180, 255):
        part = rule_weights(o[:t + 1], c[:t + 1])
        for cell in FAMILY:
            assert np.allclose(part[cell][:t + 1], full[cell][:t + 1]), (cell, t)


def test_mutant_future_peek_detected():
    # Mutant: signals computed from tomorrow's close. Must differ from the real signal, or the truncation test is blind.
    _, c = synth(11)
    future = np.vstack([c[1:], c[-1:]])
    assert not np.array_equal(signals(c)["ma"][:121], signals(future)["ma"][:121])


def test_blend_formula():
    w = {cell: np.full((3, 2), i / 100.) for i, cell in enumerate(FAMILY)}
    tg = portfolio_targets(w, 3)
    x_s = np.mean([w[cell] for cell in CASH_CELLS], axis=0)
    assert np.allclose(tg["S"], x_s)
    assert np.allclose(tg["P0.5"], 0.5 * np.array([1., 0.]) + 0.5 * x_s)
    assert np.allclose(tg["S9+BTCfallback9"], np.mean([w[cell] for cell in FAMILY], axis=0))
    assert np.allclose(tg["BTC50/cash50"], BTC_HALF)


if __name__ == "__main__":
    test_hand_blend_nav()
    test_lookahead_truncation()
    test_mutant_future_peek_detected()
    test_blend_formula()
    print("z53 tests OK")
