"""Unit and mutation tests for z68_run (synthetic data only; no real panel is loaded)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import z67_run as z  # noqa: E402
import z68_run as q  # noqa: E402


def synth_z(N=1200, seed=1):
    rng = np.random.default_rng(seed)
    R = rng.normal(0.0004, 0.01, size=(N, 10))
    rm = R.mean(axis=1) + rng.normal(0.0, 0.002, N)
    rf = np.full(N, 0.0001)
    return rm, rf, R


def build(rm, rf, R):
    sig = np.arange(z.BURN, len(rm) - 1, 21)
    SW, E, F = z.targets(rm, rf, R, sig)
    return sig, SW, E, F, z.cell_targets(SW, E, F), np.column_stack([R, rf])


def test_cells_and_simulator_identical():
    assert len(z.CELLS) == 144 and int((z.CD < 4).sum()) == 128
    rm, rf, R = synth_z()
    sig, SW, E, F, TW, A = build(rm, rf, R)
    r_z, _ = z.simulate(A, TW, sig)
    r_q, ex = q.simulate_x(A, TW, sig, z.COST)
    assert np.allclose(r_z, r_q, rtol=0, atol=1e-14)
    assert ex.min() >= -1e-9 and ex.max() <= 1 + 1e-9


def test_exposure_match_and_gap():
    rm, rf, R = synth_z()
    sig, SW, E, F, TW, A = build(rm, rf, R)
    r, rb, ebar, exb = q.run_block(A, TW, sig, rm, rf, z.COST)
    assert ebar.shape == (TW.shape[1],) and ((ebar >= 0) & (ebar <= 1 + 1e-9)).all()
    assert np.abs(exb - ebar).max() < 0.2, "benchmark realized exposure far from matched target"


def test_no_lookahead():
    rm, rf, R = synth_z()
    sig = np.arange(z.BURN, len(rm) - 1, 21)
    SW, E, F = z.targets(rm, rf, R, sig)
    cut = 900
    sub = sig[sig < cut - 1]
    SW2, E2, F2 = z.targets(rm[:cut], rf[:cut], R[:cut], sub)
    rm3, R3 = rm.copy(), R.copy()
    rm3[cut:] += 0.5
    R3[cut:] -= 0.5
    SW3, E3, F3 = z.targets(rm3, rf, R3, sub)
    k = len(sub)
    assert np.allclose(SW3, SW2) and np.allclose(E3, E2) and (F3 == F2).all()
    assert np.allclose(SW[:k], SW2) and (F[:k] == F2).all()


def test_cost_mutation():
    rm, rf, R = synth_z()
    sig, SW, E, F, TW, A = build(rm, rf, R)
    r_on, _ = q.simulate_x(A, TW, sig, z.COST)
    r_off, _ = q.simulate_x(A, TW, sig, 0.0)
    assert np.abs(r_on - r_off).max() > 0
    eq_on, eq_off = np.prod(1 + r_on, axis=1), np.prod(1 + r_off, axis=1)
    assert (eq_off >= eq_on - 1e-15).all() and (eq_off > eq_on).any(), "cost not applied"


def test_same_bar_fill_mutation():
    rm, rf, R = synth_z()
    sig, SW, E, F, TW, A = build(rm, rf, R)
    r_prod, _ = q.simulate_x(A, TW, sig, z.COST)
    r_mut, _ = q.simulate_x(A, TW, sig - 1, z.COST)
    n = min(r_mut.shape[1], r_prod.shape[1])
    assert not np.allclose(r_mut[:, :n], r_prod[:, :n]), "same-bar mutation not detected"


def test_future_regime_mutation():
    rm, rf, R = synth_z()
    sig, SW, E, F, TW, A = build(rm, rf, R)
    F_mut = np.concatenate([F[1:], F[-1:]], axis=0)
    TW_mut = z.cell_targets(SW, E, F_mut)
    assert not np.allclose(q.dS_block(A, TW_mut, sig, rm, rf, z.COST), q.dS_block(A, TW, sig, rm, rf, z.COST))


def test_null_counts_preserved():
    rm, rf, R = synth_z()
    sig, SW, E, F, TW, A = build(rm, rf, R)
    Fp = q.perm_flags(F, np.random.default_rng(3))
    assert (Fp.sum(axis=0) == F.sum(axis=0)).all()
    nb = F.shape[0] // q.NBLK
    assert (Fp[nb * q.NBLK:] == F[nb * q.NBLK:]).all()
    js = np.array([3, 7])
    TWr = q.rot_targets(TW, js)
    assert TWr.shape == (TW.shape[0], 2 * TW.shape[1], TW.shape[2])
    K = TW.shape[0]
    assert np.allclose(TWr[:, : TW.shape[1]], TW[(np.arange(K) + 3) % K])


def test_date_guard():
    try:
        z.assert_cut(pd.DatetimeIndex(["2018-10-29"]))
    except AssertionError:
        return
    raise SystemExit("date guard missing")


def regime_rm(N, seed, planted):
    rng = np.random.default_rng(seed)
    if planted:
        st = np.zeros(N, dtype=int)
        flips = rng.random(N) < 0.01
        for t in range(1, N):
            st[t] = 1 - st[t - 1] if flips[t] else st[t - 1]
        mu = np.where(st == 0, 0.0015, -0.0015)
    else:
        mu = np.full(N, 0.0003)
    return mu + rng.normal(0.0, 0.01, N)


def p_timing(rm, seed, B=200):
    rf = np.full(len(rm), 0.0001)
    R = np.repeat(rm[:, None], 10, axis=1)
    sig = np.arange(60, len(rm) - 1, 21)
    A = np.column_stack([R, rf])
    flag = np.array([rm[s - 20: s + 1].mean() < 0 for s in sig])
    on = (~flag).astype(float)
    TW = np.zeros((len(sig), 1, 11))
    TW[:, 0, :10] = 0.1 * on[:, None]
    TW[:, 0, 10] = 1.0 - on
    obs = q.dS_block(A, TW, sig, rm, rf, q.COST6)[0]
    nul = q.null_shift(A, TW, sig, rm, rf, B, np.random.default_rng(seed))[:, 0]
    return float((nul >= obs).mean()), float(obs)


def test_planted_skill_detected():
    p, obs = p_timing(regime_rm(6000, 11, True), 5)
    assert obs > 0 and p < 0.05, (p, obs)


def test_no_skill_not_detected():
    p, obs = p_timing(regime_rm(6000, 12, False), 5)
    assert p >= 0.05, (p, obs)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("PASS", name, flush=True)
    print("ALL PASS")
