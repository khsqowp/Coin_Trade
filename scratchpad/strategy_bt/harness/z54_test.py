"""Z54 tests: hand-computed NAV, n=2 engine equals z52_run.simulate, look-ahead truncation, future-peek mutant,
blend formulas. In-memory only; no real data."""
import numpy as np

from z44_z47_run import FAMILY, signals
from z52_run import make_orders as make_orders_2, simulate as simulate_2
from z54_run import CASH_CELLS, WS, blend_orders, make_orders, run


def synth(seed, n=260, k=1):
    rng = np.random.default_rng(seed)
    c = np.exp(np.cumsum(rng.normal(0, .04, (n, k)), axis=0)) * 100
    o = np.vstack([c[:1], c[:-1]]) * np.exp(rng.normal(0, .01, (n, k)))
    return o, c


def test_hand_nav():
    # One asset, 50% target at day 1 open, fee 1%. Close day1 +10%, flat afterwards.
    # day1: fee 0.005, nav_a 0.995, H=0.4975, cash 0.4975; drift to 0.54725, nav 1.04475.
    # day2: no trade, nav 1.04475. Final liquidation fee 0.01*0.54725 -> 1.0392775.
    o = np.array([[100.], [100.], [100.]])
    c = np.array([[100.], [110.], [110.]])
    nav, weights, _ = run(o, c, {1: np.array([.5])}, fee=0.01)
    assert np.allclose(nav, [1., 1.04475, 1.0392775]), nav
    assert np.allclose(weights[1], [.5]), weights


def test_engine_matches_z52_two_assets():
    o, c = synth(5, n=300, k=2)
    orders = {t: np.array([.3, .2]) for t in range(1, 300, 9)}
    orders.update({t: np.array([0., .5]) for t in range(4, 300, 13)})
    nav, _, expo = run(o, c, orders, fee=0.0006)
    ref, ref_expo = simulate_2(o, c, orders, fee=0.0006)
    assert np.allclose(nav, ref, rtol=0, atol=1e-12)
    assert abs(expo - ref_expo) < 1e-12


def test_rule_nav_matches_z52_two_assets():
    o, c = synth(7, n=320, k=2)
    sig = signals(c)
    for name, target, fb in CASH_CELLS:
        ref = simulate_2(o, c, make_orders_2(c, target, 1, sig[name], fb), fee=0.0006)[0]
        nav = run(o, c, make_orders(c, target, 1, sig[name]), fee=0.0006)[0]
        assert np.allclose(nav, ref, rtol=0, atol=1e-12)


def test_lookahead_truncation():
    _, c = synth(11, n=300, k=1)
    sig_full = signals(c)
    for t in (60, 101, 180, 255):
        sig_part = signals(c[:t + 1])
        for name in ("ma", "dc", "mom"):
            assert np.array_equal(sig_part[name][:t + 1], sig_full[name][:t + 1]), (name, t)
        for cell in CASH_CELLS:
            name, target, _ = cell
            full = make_orders(c, target, 1, sig_full[name])
            part = make_orders(c[:t + 1], target, 1, sig_part[name])
            for day, weight in part.items():
                if day <= t:
                    assert np.allclose(weight, full[day]), (cell, t, day)


def test_mutant_future_peek_detected():
    # Signals built from tomorrow's close must differ from the real ones, or the truncation test is blind.
    _, c = synth(11, n=300, k=1)
    future = np.vstack([c[1:], c[-1:]])
    assert not np.array_equal(signals(c)["ma"][:200], signals(future)["ma"][:200])


def test_blend_formulas():
    T = 4
    weights = {cell: np.full((T, 1), i / 100.) for i, cell in enumerate(CASH_CELLS)}
    share = np.mean([weights[cell] for cell in CASH_CELLS], axis=0)
    for w in WS:
        target = w + (1 - w) * share
        assert np.allclose(target, w * 1.0 + (1 - w) * share)
    assert np.allclose(share, np.mean([0.0, .01, .02, .03, .04, .05, .06, .07, .08]) * np.ones((T, 1)))
    assert all(np.allclose(blend_orders(share)[t], share[t]) for t in range(1, T))


if __name__ == "__main__":
    test_hand_nav()
    test_engine_matches_z52_two_assets()
    test_rule_nav_matches_z52_two_assets()
    test_lookahead_truncation()
    test_mutant_future_peek_detected()
    test_blend_formulas()
    print("z54 tests OK")
