"""Z70 unit and mutation tests (prereg section 10). Run: TRADING_DATA_DIR=... python z70_test.py"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("TRADING_DATA_DIR", "/home/noroot/CODE/Coin_Trade/trading_data")
os.environ.setdefault("FF_FILE", "/home/noroot/CODE/Coin_Trade/trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import z67_run as z  # noqa: E402
import z68_run as z68  # noqa: E402
import z70_run as g  # noqa: E402


def synth(seed=7):
    D = pd.bdate_range("1998-12-23", "2010-06-30")
    rng = np.random.default_rng(seed)
    n = len(D)
    rm = rng.normal(0.0003, 0.01, n)
    R = rm[:, None] * 0.8 + rng.normal(0.0002, 0.01, (n, 9))
    rf = np.full(n, 0.00005)
    t200 = rng.random(n) < 0.3
    dd = rng.random(n) < 0.2
    F = np.column_stack([t200, np.zeros(n, dtype=bool), dd, t200 & dd])
    return D, R, rm, rf, F


def tw_for(D, R, rf, F):
    sig = g.decisions(D)
    SW, E, Fd = g.targets(R, F, sig)
    return sig, z.cell_targets(SW, E, Fd, g.D11, g.C11, g.S11, g.V11), np.column_stack([R, rf])


def test_universe_and_mapping():
    assert len(g.SECTORS) == 9 and "XLRE" not in g.SECTORS and "XLC" not in g.SECTORS
    assert g.KS == (1, 3)


def test_cells_round_trip():
    assert len(g.PREREG_CELLS) == 11
    assert [z.cell_name(*p) for p in g.PC] == g.PREREG_CELLS


def test_real_panel_date_guard():
    px = g.load_prices()
    assert px.index.max() <= pd.Timestamp(z.CUT)
    assert px.index.min() <= pd.Timestamp(g.START)
    assert all(px[t].notna().any() for t in g.SECTORS)


def test_no_lookahead():
    D, R, rm, rf, F = synth()
    s = int(g.decisions(D)[10])
    R2, F2 = R.copy(), F.copy()
    R2[s + 1:] = R2[s + 1:] * 3.0 + 0.01
    F2[s + 1:] = ~F2[s + 1:]
    a = g.targets(R, F, [s])
    b = g.targets(R2, F2, [s])
    assert all(np.array_equal(x, y) for x, y in zip(a, b))


def test_cost_mutation_changes_output():
    D, R, rm, rf, F = synth()
    sig, TW, A = tw_for(D, R, rf, F)
    r0, tr = z.simulate(A, TW, sig, 0.0)
    r1, _ = z.simulate(A, TW, sig, g.COST_BASE)
    assert not np.allclose(r0, r1)
    traded = tr > 0
    assert np.all(r0.sum(axis=1)[traded] > r1.sum(axis=1)[traded])


def test_same_bar_mutation_detected():
    D, R, rm, rf, F = synth()
    sig, TW, A = tw_for(D, R, rf, F)
    base, _ = z.simulate(A, TW, sig, g.COST_BASE)
    same_bar = np.vstack([A[:1], A[:-1]])
    mut, _ = z.simulate(same_bar, TW, sig, g.COST_BASE)
    assert not np.allclose(base, mut)


def test_future_ranking_leak_detected():
    D, R, rm, rf, F = synth()
    s = int(g.decisions(D)[10])
    R3 = R.copy()
    R3[s + 1, 0] += 0.5
    C_causal = np.cumprod(1.0 + R, axis=0)
    C_leak = np.cumprod(1.0 + R3, axis=0)
    causal_top = np.argmax(C_causal[s] / C_causal[s - 252] - 1.0)
    leak_top = np.argmax(C_leak[s + 1] / C_leak[s - 252] - 1.0)
    assert leak_top == 0 and causal_top != leak_top
    assert not np.allclose(g.sel_weights(C_causal, R, s, g.KS), g.sel_weights(C_leak, R3, s + 1, g.KS))


def test_null_preserves_multiset():
    D, R, rm, rf, F = synth()
    sig, TW, A = tw_for(D, R, rf, F)
    K, C = TW.shape[0], TW.shape[1]
    rot = z68.rot_targets(TW, [5, 17])
    for d in range(2):
        block = rot[:, d * C: (d + 1) * C, :].reshape(K, -1)
        ref = TW.reshape(K, -1)
        assert [r.tobytes() for r in sorted(block, key=lambda v: v.tobytes())] == [r.tobytes() for r in sorted(ref, key=lambda v: v.tobytes())]


def test_era_truncation_invariant():
    D, R, rm, rf, F = synth()
    A = np.column_stack([R, rf])
    sig_all = g.decisions(D)
    SW, E, Fd = g.targets(R, F, sig_all)
    TW = z.cell_targets(SW, E, Fd, g.D11, g.C11, g.S11, g.V11)
    e1 = g.era_cut(D)
    rows, m, sig = g.era_inputs("E1", sig_all, e1)
    base = g.observe("E1", A[rows], rm[rows], rf[rows], D[rows], TW[m], sig)["dS"]
    A2 = A.copy()
    A2[e1 + 1:] = A2[e1 + 1:] * 5.0 + 0.02
    alt = g.observe("E1", A2[rows], rm[rows], rf[rows], D[rows], TW[m], sig)["dS"]
    assert np.allclose(base, alt)


def test_analyse_smoke():
    D, R, rm, rf, F = synth()
    res = g.analyse(D, R, rm, rf, F, 20)
    assert res["verdict"] in {"SUPPORTIVE", "INCONCLUSIVE", "CONTRADICTING"}
    assert len(res["p_c"]) == 11 and res["eras"]["E1"]["n_eval"] > 0 and res["eras"]["E2"]["n_eval"] > 0


if __name__ == "__main__":
    fns = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("PASS", fn.__name__, flush=True)
    print("ALL", len(fns), "PASS")
