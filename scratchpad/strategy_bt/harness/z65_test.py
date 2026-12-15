"""Z65 unit, causality and mutation tests (synthetic data only; no holdout or real rows)."""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import z65_run as R  # noqa: E402


def synth(seed=0, n=200):
    rng = np.random.default_rng(seed)
    idx = pd.period_range("1990-01", periods=n, freq="M")
    ind = pd.DataFrame(rng.normal(0.006, 0.05, size=(n, 10)), index=idx, columns=[f"I{j}" for j in range(10)])
    return ind, ind.mean(axis=1)


def causal(fn, ind, ew, i, seed=1):
    """True if fn(ind, ew, i) ignores every month after i."""
    base = fn(ind, ew, i)
    rng = np.random.default_rng(seed)
    p_ind = ind.copy()
    p_ind.iloc[i + 1:] = rng.normal(0, 0.2, size=(len(ind) - i - 1, ind.shape[1]))
    p_ew = p_ind.mean(axis=1)
    return bool(np.allclose(base, fn(p_ind, p_ew, i)))


def test_compounding():
    d = pd.DataFrame({"x": [0.1, 0.1, -0.5]}, index=pd.to_datetime(["2000-01-03", "2000-01-04", "2000-02-01"]))
    m = R.monthly_compound(d)
    assert abs(m.iloc[0, 0] - (1.1 * 1.1 - 1)) < 1e-12 and abs(m.iloc[1, 0] + 0.5) < 1e-12


def test_weights_sum_and_cash():
    ind, ew = synth()
    for name, k, L in R.CANDIDATES:
        w = R.target_weights(name, k, L, ind, ew, 150)
        assert w.min() >= 0 and w.sum() <= 1 + 1e-12, (name, k, L)
        if name == "B" and not R.regime_up(ew, 150):
            assert w.sum() == 0


def test_causal_real_strategies():
    ind, ew = synth()
    for name, k, L in R.CANDIDATES:
        fn = lambda a, b, i, n=name, kk=k, LL=L: R.target_weights(n, kk, LL, a, b, i)
        assert causal(fn, ind, ew, 150), (name, k, L)


def test_mutant_future_regime_detected():
    ind, ew = synth()
    fut = lambda a, b, i: float(b.iloc[i + 1:i + 13].sum() > 0)  # uses future months
    assert not causal(fut, ind, ew, 150)


def test_mutant_same_bar_detected():
    ind, ew = synth()
    def same_bar(a, b, i):
        mom = np.prod(1 + a.iloc[i - 2:i + 2].values, axis=0) - 1  # includes month i+1
        w = np.zeros(10); w[np.argmax(mom)] = 1.0
        return w
    assert not causal(same_bar, ind, ew, 150)


def test_cost_mutant_detected():
    ind, ew = synth()
    months = ind.index[60:120]
    with_cost, turn = R.simulate("A", 1, 3, ind, ew, months)
    no_cost, _ = R.simulate("A", 1, 3, ind, ew, months, cost_bps=0.0)
    assert turn > 0 and R.cagr(with_cost) < R.cagr(no_cost)


def test_train_guard_and_stats():
    try:
        R.assert_train(pd.to_datetime(["2018-10-27"]))
        raise AssertionError("guard did not fire")
    except AssertionError as e:
        assert "guard" in str(e).lower() or "breach" in str(e).lower()
    assert R.holm([0.01, 0.04, 0.5]) == [0.03, 0.08, 0.5]
    x = np.random.default_rng(3).normal(0.2, 1, 400)
    t, p = R.nw_t_one_sided(x)
    assert t > 0 and p < 0.05


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
