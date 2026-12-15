"""Self-checks for z62_run (synthetic data only, no holdout or result files)."""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import z62_run as z  # noqa: E402
from z44_z47_run import FAMILY, signals  # noqa: E402
from z52_run import FEE, make_orders, path_metrics, simulate  # noqa: E402


def rand_prices(T, n, seed):
    rng = np.random.default_rng(seed)
    c = np.exp(np.cumsum(rng.normal(0, 0.04, (T, n, 2)), axis=0)) * 100
    o = c * np.exp(rng.normal(0, 0.01, (T, n, 2)))
    return o, c


def test_vector_engine_matches_scalar_frozen_code():
    o, c = rand_prices(400, 3, 7)
    sig_all = z.signals_vec(c)
    for name, target, fb in FAMILY:
        tgt, mask = z.orders_vec(c, target, sig_all[name], fb)
        nav, _ = z.sim_vec(o, c, tgt, mask)
        for j in range(3):
            sc = signals(c[:, j, :])
            ref, _ = simulate(o[:, j, :], c[:, j, :], make_orders(c[:, j, :], target, 1, sc[name], fb))
            assert np.abs(nav[:, j] - ref).max() < 1e-12, (name, target, fb, j)


def test_closed_form_nav_btc_buy_and_hold_with_fee():
    o = np.array([[1., 1.], [1., 1.], [2., 2.]])
    c = np.array([[1., 1.], [0.8, 1.], [2., 2.]])
    expect = [1.0, 0.8 * (1 - FEE), 2 * (1 - FEE) ** 2]
    nav_s, _ = simulate(o, c, {1: np.array([1., 0.])})
    tgt, mask = z.fixed_orders(3, 1, [1.0, 0.0])
    nav_v, _ = z.sim_vec(o[:, None, :], c[:, None, :], tgt, mask)
    assert np.allclose(nav_s, expect, rtol=0, atol=1e-12), nav_s
    assert np.allclose(nav_v[:, 0], expect, rtol=0, atol=1e-12), nav_v


def test_frozen_signals_are_causal():
    rng = np.random.default_rng(3)
    c = np.exp(np.cumsum(rng.normal(0, 0.05, (300, 2)), axis=0)) * 100

    def causal_ok(fn):
        full = fn(c)
        for t in range(45, len(c), 9):
            part = fn(c[:t + 1])
            if any(not np.array_equal(part[k][t], full[k][t]) for k in full):
                return False
        return True

    assert causal_ok(signals)


def test_mutant_future_data_rule_is_flagged():
    rng = np.random.default_rng(3)
    c = np.exp(np.cumsum(rng.normal(0, 0.05, (300, 2)), axis=0)) * 100

    def future_signals(x):
        return signals(np.vstack([x[1:], x[-1:]]))  # uses the next day's close

    def causal_ok(fn):
        full = fn(c)
        for t in range(45, len(c), 9):
            part = fn(c[:t + 1])
            if any(not np.array_equal(part[k][t], full[k][t]) for k in full):
                return False
        return True

    assert not causal_ok(future_signals), "future-data mutant must fail the look-ahead check"


def test_stationary_bootstrap_mean_block_20():
    J = z.stationary_indices(np.random.default_rng(1), 2000, 500, 200)
    assert J.min() >= 0 and J.max() < 500
    restart_rate = 1 - np.mean(J[1:] == (J[:-1] + 1) % 500)
    assert 0.045 < restart_rate < 0.055, restart_rate  # expected 1/20 = 0.05 -> mean block 20


def test_scramble_is_a_rotation_of_the_target_sequence():
    T = 10
    s = np.array([1, 4, 8])
    idx = z.scramble_idx(s, T)
    assert idx.min() >= 1 and idx.max() <= T - 1
    for k in range(3):
        assert sorted(idx[1:, k]) == list(range(1, T)), idx[:, k]


def test_pooled_path_matches_z52_path_metrics():
    rng = np.random.default_rng(5)
    navs = [np.cumprod(1 + rng.normal(0.001, 0.03, 60)), np.cumprod(1 + rng.normal(0, 0.05, 40))]
    a0 = pd.Timestamp("2020-01-01")
    c_end = a0 + pd.Timedelta(days=200)
    ref, _ = path_metrics(navs, a0, c_end)
    nav = z.pooled_nav([v[:, None] for v in navs], 200)
    cagr, mdd, cal = z.stat_vec(nav, 200)
    assert abs(float(mdd[0]) - ref["mdd"]) < 1e-12 and abs(float(cal[0]) - ref["calmar"]) < 1e-12


def test_episode_counter_on_known_path():
    close = np.array([10., 12., 6., 7., 13., 5.])
    dates = pd.date_range("2020-01-01", periods=len(close), freq="D")
    eps = z.episodes(close, dates)
    assert len(eps) == 2, eps
    assert abs(eps[0]["mdd"] - 0.5) < 1e-12 and eps[0]["recovered"] is not None
    assert abs(eps[1]["mdd"] - (1 - 5 / 13)) < 1e-12 and eps[1]["recovered"] is None


def test_synthetic_prices_reproduce_real_returns():
    o, c = rand_prices(50, 1, 11)
    g, r = z.decompose(o[:, 0, :], c[:, 0, :])
    J = np.arange(49)[:, None]  # identity resample must reproduce the real path
    o_s, c_s = z.synthetic_prices(c[:, 0, :], g, r, J)
    assert np.allclose(c_s[:, 0, :], c[:, 0, :], rtol=0, atol=1e-9)
    assert np.allclose(o_s[1:, 0, :], o[1:, 0, :], rtol=0, atol=1e-9)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
