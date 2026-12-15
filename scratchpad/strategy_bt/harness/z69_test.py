"""Z69 unit and mutation tests (prereg section 10). Run: TRADING_DATA_DIR=... python -m pytest z69_test.py"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("TRADING_DATA_DIR", "/home/noroot/CODE/Coin_Trade/trading_data")
os.environ.setdefault("FF_FILE", "/home/noroot/CODE/Coin_Trade/trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402
import z67_run as z  # noqa: E402
import z69_run as g  # noqa: E402

rng_global = np.random.default_rng(7)


def synth(n_days, n_ind, seed):
    r = np.random.default_rng(seed)
    rm = r.normal(0.0004, 0.01, n_days)
    rf = np.full(n_days, 0.0001)
    R = rm[:, None] * 0.8 + r.normal(0.0002, 0.01, (n_days, n_ind))
    return rm, rf, R


def sig_grid(n_days):
    return np.arange(z.BURN, n_days - 1, 21)


def test_cell_list_matches_z67_grid():
    assert len(g.PREREG_CELLS) == 13 and len(set(g.PREREG_CELLS)) == 13
    for name in g.PREREG_CELLS:
        assert name in z.CELL_NAMES, name
    assert all(s in ("MOM1_L6", "MOM1_L12", "MOM3_L6", "MOM3_L12") for s in [n.split("|")[2] for n in g.PREREG_CELLS])


def test_identical_count_targets_equal_z67_on_10_industries():
    rm, rf, R = synth(1400, 10, 1)
    sig = sig_grid(len(rm))
    SW1, E1, F1 = z.targets(rm, rf, R, sig)
    SW2, E2, F2 = g.targets_k(rm, rf, R, sig, (1, 3))
    assert np.array_equal(SW1, SW2) and np.array_equal(E1, E2) and np.array_equal(F1, F2)


def test_proportional_mapping_counts():
    rm, rf, R = synth(1400, 49, 2)
    C = np.cumprod(1.0 + R, axis=0)
    W = g.sel_weights_k(C, R, 900, g.KS_PROP)
    assert (W[3] > 0).sum() == 5 and np.allclose(W[3][W[3] > 0], 1 / 5)
    assert (W[6] > 0).sum() == 15 and np.allclose(W[6][W[6] > 0], 1 / 15)


def test_no_lookahead_in_targets():
    rm, rf, R = synth(1400, 49, 3)
    sig = sig_grid(len(rm))
    SW1, E1, F1 = g.targets_k(rm, rf, R, sig, g.KS_PROP)
    cut = sig[5] + 1
    rm2, R2 = rm.copy(), R.copy()
    rm2[cut:] = rng_global.normal(0, 0.05, len(rm) - cut)
    R2[cut:] = rng_global.normal(0, 0.05, (len(rm) - cut, R.shape[1]))
    SW2, E2, F2 = g.targets_k(rm2, rf, R2, sig, g.KS_PROP)
    assert np.array_equal(SW1[:6], SW2[:6]) and np.array_equal(E1[:6], E2[:6]) and np.array_equal(F1[:6], F2[:6])
    assert not np.array_equal(SW1[6:], SW2[6:])


def _simulate_same_bar(A, TW, sig_idx, cost):
    """Mutant: weights applied from the signal-day return (same-bar fill)."""
    N = A.shape[0]
    K, cells = TW.shape[0], TW.shape[1]
    s0 = int(sig_idx[0])
    out = np.zeros((cells, N - 1 - s0))
    w_prev = np.zeros((cells, A.shape[1]))
    w_prev[:, -1] = 1.0
    for k in range(K):
        s = int(sig_idx[k])
        end = int(sig_idx[k + 1]) if k + 1 < K else N - 1
        wk = TW[k]
        diff = np.abs(wk - w_prev).sum(axis=1)
        if end <= s:
            w_prev = wk
            continue
        G = np.cumprod(1.0 + A[s: end], axis=0)
        Gw = G @ wk.T
        prev = np.vstack([np.ones((1, cells)), Gw[:-1]])
        r = Gw / prev - 1.0
        r[0] = (1.0 - cost * diff) * Gw[0] - 1.0
        out[:, s - s0: end - s0] = r.T
        w_prev = wk * G[-1] / Gw[-1][:, None]
    return out


def _targets_for(seed):
    rm, rf, R = synth(2000, 49, seed)
    sig = sig_grid(len(rm))
    SW, E, F = g.targets_k(rm, rf, R, sig, g.KS_PROP)
    TW = z.cell_targets(SW, E, F, g.D13, g.C13, g.S13, g.V13)
    A = np.column_stack([R, rf])
    return A, TW, sig


def test_cost_mutation_changes_output():
    A, TW, sig = _targets_for(4)
    r6, tr = z.simulate(A, TW, sig, 0.0006)
    r0, _ = z.simulate(A, TW, sig, 0.0)
    assert not np.allclose(r6, r0)
    eq6, eq0 = np.prod(1 + r6, axis=1), np.prod(1 + r0, axis=1)
    traded = tr > 0
    assert (eq0[traded] > eq6[traded]).all()


def test_same_bar_fill_mutation_changes_output():
    A, TW, sig = _targets_for(5)
    r_ok, _ = z.simulate(A, TW, sig, 0.0006)
    r_bad = _simulate_same_bar(A, TW, sig, 0.0006)
    assert r_ok.shape == r_bad.shape and not np.allclose(r_ok, r_bad)


def test_future_ranking_leak_mutation_changes_weights():
    rm, rf, R = synth(1400, 49, 6)
    C = np.cumprod(1.0 + R, axis=0)
    diffs = 0
    for s in range(600, 1200, 21):
        W = g.sel_weights_k(C, R, s, g.KS_PROP)
        r = C[s + 1] / C[s + 1 - 21 * 12] - 1.0
        leak = np.zeros(R.shape[1])
        leak[np.argsort(-r)[:5]] = 1 / 5
        diffs += int(not np.array_equal(W[3], leak))
    assert diffs > 0


def test_null_shift_preserves_multiset():
    A, TW, sig = _targets_for(8)
    K = TW.shape[0]
    for j in (3, 17, K - 4):
        R_ = g.z68.rot_targets(TW, [j])
        for c in range(TW.shape[1]):
            a = np.sort(TW[:, c, :], axis=0)
            b = np.sort(R_[:, c, :], axis=0)
            assert np.array_equal(a, b)


def test_date_guard_and_panel_width():
    panel, cols = g.load_panel49()
    assert len(cols) == 49
    assert panel.index.max() <= z.pd.Timestamp(z.CUT)
    assert panel.index.min() >= z.pd.Timestamp("1969-07-01")
    assert z.pd.Timestamp("1971-03-11") not in panel.index
    assert g.MISSING == ["19710311"]
