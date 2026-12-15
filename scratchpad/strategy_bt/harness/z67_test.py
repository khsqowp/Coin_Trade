"""Unit tests for z67_run.py: no look-ahead, date guard, cell count, and three mutation checks (synthetic data only)."""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import z67_run as z  # noqa: E402


def synth(N=1200, seed=1):
    rng = np.random.default_rng(seed)
    R = rng.normal(0.0004, 0.01, size=(N, 10))
    rm = R.mean(axis=1) + rng.normal(0.0, 0.002, N)
    rf = np.full(N, 0.0001)
    return rm, rf, R


def run(rm, rf, R, sig=None, cost=z.COST, shift=0, flag_next=False):
    if sig is None:
        sig = np.arange(z.BURN, len(rm) - 1, 21)
    SW, E, F = z.targets(rm, rf, R, sig)
    if flag_next:
        F = F[np.minimum(np.arange(len(sig)) + 1, len(sig) - 1)]
    TW = z.cell_targets(SW, E, F)
    r, tr = z.simulate(np.column_stack([R, rf]), TW, sig - shift, cost=cost)
    return r, tr


def test_no_lookahead():
    rm, rf, R = synth()
    sig = np.arange(z.BURN, len(rm) - 1, 21)
    SW, E, F = z.targets(rm, rf, R, sig)
    cut = 900
    sub = sig[sig < cut - 1]
    k = len(sub)
    SW2, E2, F2 = z.targets(rm[:cut], rf[:cut], R[:cut], sub)
    assert np.allclose(SW[:k], SW2) and np.allclose(E[:k], E2) and (F[:k] == F2).all()
    rm3, R3 = rm.copy(), R.copy()
    rm3[cut:] += 0.5
    R3[cut:] -= 0.5
    SW3, E3, F3 = z.targets(rm3, rf, R3, sub)
    assert np.allclose(SW3, SW2) and np.allclose(E3, E2) and (F3 == F2).all()


def test_cost_mutation_changes_output():
    rm, rf, R = synth()
    r_on, tr = run(rm, rf, R)
    r_off, _ = run(rm, rf, R, cost=0.0)
    assert np.abs(r_on - r_off).max() > 0
    eq_on, eq_off = (1 + r_on).prod(axis=1), (1 + r_off).prod(axis=1)
    assert (eq_on[tr > 0] < eq_off[tr > 0]).all(), "cost not applied"


def test_same_bar_fill_mutation_changes_output():
    rm, rf, R = synth()
    r_prod, _ = run(rm, rf, R)
    r_mut, _ = run(rm, rf, R, shift=1)
    assert not np.allclose(r_mut[:, 0], r_prod[:, 0]), "same-bar mutation not detected"


def test_future_regime_mutation_changes_output():
    rm, rf, R = synth()
    r_prod, _ = run(rm, rf, R)
    r_mut, _ = run(rm, rf, R, flag_next=True)
    assert not np.allclose(r_mut, r_prod), "future-regime mutation not detected"


def test_burn_and_cell_count():
    assert z.BURN >= 524 and len(z.CELLS) == 144 and len(z.CELLS) <= 150
    assert sum(1 for c in z.CELLS if c[0] < 4) == 128


def test_date_guard():
    try:
        z.assert_cut(pd.DatetimeIndex(["2018-10-29"]))
    except AssertionError:
        return
    raise SystemExit("date guard missing")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("PASS", name)
    print("ALL PASS")
