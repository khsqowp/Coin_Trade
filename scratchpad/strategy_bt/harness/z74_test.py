"""Z74 unit and mutation tests (prereg section 9). Run: python3 z74_test.py (TRADING_DATA_DIR set)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import z67_run as z  # noqa: E402
import z68_run as z68  # noqa: E402
import z70_run as z70  # noqa: E402
import z74_run as z74  # noqa: E402


def syn(seed=1, T=400, n=3):
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0004, 0.01, size=(n, T))
    ex = rng.uniform(0.3, 1.0, size=(n, T))
    rf = np.full(T, 0.0001)
    return r, ex, rf


def test_roll_sd_matches_brute_force():
    r, _, _ = syn()
    sd = z74.roll_sd_prior(r, 63)
    for t in (63, 100, 399):
        assert np.isclose(sd[0, t], r[0, t - 63:t].std(ddof=1))
    assert np.isnan(sd[:, :63]).all()


def test_multiplier_uses_prior_rows_only():
    r, _, _ = syn()
    sd = z74.roll_sd_prior(r, 63)
    r2 = r.copy()
    r2[0, 200] += 0.5
    sd2 = z74.roll_sd_prior(r2, 63)
    assert np.isclose(sd[0, 200], sd2[0, 200])
    assert not np.isclose(sd[0, 201], sd2[0, 201])


def test_warmup_is_unscaled():
    r, ex, rf = syn()
    _, E, _ = z74.overlay(r, ex, rf, 0.0, 126, 1.5)
    assert np.allclose(E[:, :126], ex[:, :126])


def test_control_is_identity():
    r, ex, rf = syn()
    rv, E, TU = z74.variant_paths(r, ex, rf, 0.001)
    assert np.array_equal(rv[0], r) and np.array_equal(E[0], ex) and not TU[0].any()


def test_cap_one_formula_and_no_spread():
    r, ex, rf = syn()
    rv, E, _ = z74.overlay(r, ex, rf, 0.0, 63, 1.0)
    mult = E / ex
    assert np.all(mult <= 1.0 + 1e-12)
    assert np.allclose(rv, rf + mult * (r - rf))


def test_financing_spread_only_above_one():
    r, ex, rf = syn()
    rv, E, _ = z74.overlay(r, ex, rf, 0.0, 63, 1.5)
    mult = E / ex
    assert np.allclose(rv, rf + mult * (r - rf) - np.maximum(E - 1.0, 0.0) * z74.SFIN)


def test_cost_removed_mutant_changes_output():
    r, ex, rf = syn()
    a, _, _ = z74.overlay(r, ex, rf, 0.001, 63, 1.5)
    b, _, _ = z74.overlay(r, ex, rf, 0.0, 63, 1.5)
    assert not np.allclose(a, b) and np.all(a <= b + 1e-15)


def test_same_bar_mutant_detected():
    r, ex, rf = syn()
    sd = z74.roll_sd_prior(r, 63)
    sd_same = np.full_like(sd, np.nan)
    sd_same[:, :-1] = sd[:, 1:]
    real, _, _ = z74.overlay(r, ex, rf, 0.0, 63, 1.0, sd=sd)
    mut, _, _ = z74.overlay(r, ex, rf, 0.0, 63, 1.0, sd=sd_same)
    assert not np.allclose(real, mut)


def test_future_vol_mutant_detected():
    r, ex, rf = syn()
    sd = z74.roll_sd_prior(r, 63)
    sd_fut = np.full_like(sd, np.nan)
    sd_fut[:, :-64] = sd[:, 64:]
    real, _, _ = z74.overlay(r, ex, rf, 0.0, 63, 1.0, sd=sd)
    mut, _, _ = z74.overlay(r, ex, rf, 0.0, 63, 1.0, sd=sd_fut)
    assert not np.allclose(real, mut)


def test_turnover_charge_equals_cost_times_change():
    r, ex, rf = syn()
    rv0, _, _ = z74.overlay(r, ex, rf, 0.0, 63, 1.5)
    rv1, _, TU = z74.overlay(r, ex, rf, 0.002, 63, 1.5)
    assert np.allclose(rv0 - rv1, 0.002 * TU)


def test_future_ranking_invariant_and_mutant_detected():
    rng = np.random.default_rng(3)
    R = rng.normal(0.0003, 0.01, size=(400, 9))
    s = 300
    W = z70.sel_weights(np.cumprod(1.0 + R, axis=0), R, s, (1, 3))
    real_top = int(np.argmax(W[1]))
    R2 = R.copy()
    R2[s + 1:] += rng.normal(0, 0.05, size=R2[s + 1:].shape)
    assert np.array_equal(W, z70.sel_weights(np.cumprod(1.0 + R2, axis=0), R2, s, (1, 3)))
    jump = (real_top + 1) % 9
    R3 = R.copy()
    R3[s + 1, jump] += 1.0
    C3 = np.cumprod(1.0 + R3, axis=0)
    mutant_top = int(np.argmax(C3[s + 1] / C3[s - 63] - 1.0))
    assert mutant_top == jump and mutant_top != real_top

def test_null_preserves_target_multiset():
    rng = np.random.default_rng(5)
    TW = rng.random((30, 3, 4))
    TWr = z68.rot_targets(TW, [5, 7])
    for d, js in enumerate([5, 7]):
        for c in range(3):
            a = TWr[:, d * 3 + c, :]
            b = TW[:, c, :]
            assert np.allclose(np.sort(a, axis=0), np.sort(b, axis=0))


def test_benchmark_matches_requested_exposure():
    rng = np.random.default_rng(7)
    N = 1200
    rm = rng.normal(0.0004, 0.01, N)
    rf = np.full(N, 0.0001)
    Amk = np.column_stack([rm, rf])
    sig = np.arange(60, N - 1, 21)
    rb = z74.bench(Amk, sig, np.array([0.6]), 0.0)
    assert rb.shape[1] == N - 1 - sig[0]
    _, ex = z68.simulate_x(Amk, np.repeat(np.array([[[0.6, 0.4]]]), len(sig), axis=0), sig, 0.0)
    assert abs(ex.mean() - 0.6) < 2e-3


def test_u2_loader_has_no_post_cut_rows():
    px = z70.load_prices()
    assert px.index.max() <= pd.Timestamp("2018-10-26")


def run_all():
    names = [k for k in globals() if k.startswith("test_")]
    failed = []
    for k in names:
        try:
            globals()[k]()
        except AssertionError as e:
            failed.append((k, repr(e)))
    print("passed", len(names) - len(failed), "of", len(names))
    for k, e in failed:
        print("FAIL", k, e)
    return not failed


if __name__ == "__main__":
    sys.exit(0 if run_all() else 1)
