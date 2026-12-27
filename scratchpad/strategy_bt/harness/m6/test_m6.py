"""Assert-based checks for run.py (M6). Run: venv/bin/python -B test_m6.py"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run as R


def test_xrank():
    z = R.xrank(np.array([[[3.0], [1.0], [2.0], [np.nan]]]), np.ones((1, 4), bool))[0, :, 0]
    assert np.allclose(z[:3], [0.5, -0.5, 0.0]) and np.isnan(z[3]), z
    z = R.xrank(np.array([[[1.0], [1.0], [2.0]]]), np.ones((1, 3), bool))[0, :, 0]
    assert np.allclose(z, [-0.25, -0.25, 0.5]), z  # ties averaged
    z = R.xrank(np.array([[[5.0], [np.nan], [np.nan]]]), np.ones((1, 3), bool))[0, :, 0]
    assert z[0] == 0.0 and np.isnan(z[1:]).all(), z  # one valid name -> 0
    z = R.xrank(np.array([[[1.0], [2.0], [3.0]]]), np.array([[True, False, True]]))[0, :, 0]
    assert np.isnan(z[1]) and np.allclose([z[0], z[2]], [-0.5, 0.5]), z  # mask excludes names


def test_book_and_held():
    W = R.book(np.array([[0.4, 0.1, 0.3, 0.2, 0.9, 0.0]]), np.ones((1, 6), bool), 2)
    assert W[0, 4] == 0.25 and W[0, 0] == 0.25 and W[0, 5] == -0.25 and W[0, 1] == -0.25 and W.sum() == 0
    H = R.held(np.array([[1.0], [0], [0], [0], [0]]))
    assert np.allclose(H[:, 0], [1 / 3, 1 / 3, 1 / 3, 0, 0]), H  # mean of last 3 daily targets
    assert np.allclose(R.held(np.array([[1.0], [0], [0], [0], [0]]), delay=1)[:, 0], [0, 1 / 3, 1 / 3, 1 / 3, 0])


def test_accounting():
    R.G["D"] = dict(ret=np.array([[0.1, 0.2], [0.0, 0.0]]), fund=np.array([[0.01, -0.02], [0.0, 0.0]]),
                    miss=np.array([[False, False], [True, False]]), smiss=np.array([[False, False], [True, False]]),
                    fmiss=np.zeros((2, 2), bool))
    H = np.array([[0.5, -0.5], [0.5, -0.5]])
    p = R.pnl(H)
    assert np.isclose(p["g"][0], -0.05), p["g"]
    assert np.isclose(p["f"][0], 0.015), p["f"]  # longs pay positive funding, shorts receive
    assert np.isclose(p["tu"][0], 1.0) and np.isclose(p["tu"][1], 0.0), p["tu"]
    assert np.isclose(R.net(p, 0.001)[0], -0.05 - 0.015 - 0.001)  # cost = c * sum|dw|
    assert p["miss"] == 1, p["miss"]  # held weight on a missing price is counted, contributes 0
    assert np.isclose(p["s"][1], -0.25), p["s"]  # stress: held name charged -50% once at the first missing day


def test_perm_src():
    rng = np.random.default_rng(0)
    T, N = 200, 12
    t = np.arange(T, dtype=np.int64) * R.STEP + R.ep("2021-01-01")
    e = rng.random((T, N)) < 0.7
    src = R.perm_src(t, e, 5)
    for r in range(T):
        E = np.flatnonzero(e[r])
        if E.size > 1:
            assert sorted(src[r, E]) == list(E), r  # bijection among eligible names
        assert np.all(src[r, ~e[r]] == np.flatnonzero(~e[r])), r  # ineligible names untouched
    blk = t // (7 * R.DAY)
    for r in range(T - 1):
        if blk[r] == blk[r + 1] and np.array_equal(e[r], e[r + 1]):
            assert np.array_equal(src[r], src[r + 1]), r  # key order fixed within a 7-day block
    s2 = R.perm_src(t, np.ones((T, N), bool), 5)
    assert sorted(s2[0]) == list(range(N)) and not np.array_equal(s2[0], np.arange(N))


def test_train_mask():
    H = R.HR
    assert R.train_mask(np.array([R.TRAIN_START - H, R.TRAIN_START]), 24, R.TEST_START).tolist() == [False, True]
    Rf = R.TEST_START
    assert R.train_mask(np.array([Rf - 25 * H, Rf - 21 * H]), 24, Rf).tolist() == [True, False]

def test_embargo():
    assert R.embargo_gate()["pass"], "embargo gate failed"
    z = R.synth(11, 0.02)
    t = z["t"]
    Rf = R.REFITS[2]
    for h in R.HOURS:
        fit = R.train_mask(t, h, Rf)
        assert (t[fit] + h * R.HR + R.HR).max() <= Rf
        assert not np.any(fit & (t + h * R.HR + R.HR > Rf))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(name, "ok", flush=True)
    print("ALL OK")
