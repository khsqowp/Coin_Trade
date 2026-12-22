#!/usr/bin/env python3
"""Synthetic oracle, null, causality and guard tests for us_l2_eval.py (PREREG_US_L2_20261222 section 8)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import us_l2_eval as ev  # noqa: E402


def synth(T=4000, seed=1, planted=True):
    rng = np.random.default_rng(seed)
    regime = (np.arange(T - 1) // 250) % 2  # 0 = bull block, 1 = bear block
    mu = np.where(regime == 0, 0.0005, -0.001) if planted else np.zeros(T - 1)
    r = mu + 0.01 * rng.standard_normal(T - 1)
    spy = np.concatenate([[1.0], np.cumprod(1.0 + r)])
    ief = np.concatenate([[1.0], np.cumprod(1.0 + 0.0002 + 0.003 * rng.standard_normal(T - 1))])
    rf = np.full(T, 0.0001)
    dates = pd.bdate_range("2002-08-01", periods=T)
    return ev.make_panel(dates, spy, spy, ief, rf), regime


def test_guard_and_grid():
    try:
        ev.guard(["2018-10-25", "2018-10-29"])
        raise AssertionError("guard did not reject a post-cut row")
    except RuntimeError:
        pass
    ev.guard(["2018-10-25", "2018-10-26"])
    grid = ev.build_grid()
    ids = [ev.cell_id(c) for c in grid]
    assert len(grid) == 64 and len(set(ids)) == 64, len(grid)


def test_return_timing_and_cost():
    rx = np.array([0.01, -0.02, 0.03])
    rf = np.array([0.001, 0.001, 0.001])
    assert np.allclose(ev.port_ret(np.ones(3), rx, rf, 0.0005)[0], rx)
    assert np.allclose(ev.port_ret(np.zeros(3), rx, rf, 0.0005)[0], rf)
    rp = ev.port_ret(np.array([1.0, 0.0, 0.0]), rx, rf, 0.0005)[0]
    assert np.isclose(rp[1], 0.001 - 0.0005) and np.isclose(rp[0], 0.01)  # switch at k=1 costs 5 bp
    assert np.isclose(rp[2], 0.001)


def test_oracle_planted_edge_recovered():
    pan, regime = synth(planted=True, seed=1)
    w = (regime == 0).astype(float)  # perfect planted state, known at close k
    res = ev.evaluate_cell(w, pan, "SPY", "IEF", np.random.default_rng(7), ndraw=2000)
    assert res["d"] > 0 and res["p_circ"] < 0.05, res
    assert abs(res["mdd"]) <= 0.75 * abs(res["mdd_bh"]), res
    print("oracle", {k: round(res[k], 4) for k in ["d", "p_circ", "cagr", "cagr_bh", "mdd", "mdd_bh"]})


def test_null_family_stays_null():
    pan, _ = synth(planted=False, seed=2)
    rng = np.random.default_rng(3)
    T = len(pan["dates"])
    out = []
    for c in ev.build_grid():
        w = np.ones(T - 1)
        state, k = 1.0, 0
        while k < T - 1:  # random block states with no information about prices
            L = int(rng.integers(20, 121))
            w[k:k + L] = state
            state = 1.0 - state
            k += L
        r = ev.evaluate_cell(w, pan, c["X"], c["F"], np.random.default_rng(11 + len(out)), ndraw=2000)
        r["cell"] = ev.cell_id(c)
        out.append(r)
    adj = ev.holm(np.array([r["p_circ"] for r in out]))
    print("null min raw p", round(min(r["p_circ"] for r in out), 4), "min holm", round(float(adj.min()), 4))
    assert adj.min() >= 0.05, adj.min()


def test_causality():
    pan, _ = synth(planted=True, seed=4)
    t0 = 1800
    rng = np.random.default_rng(5)
    pan2 = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in pan.items()}
    shock = np.exp(0.05 * rng.standard_normal(len(pan["dates"]) - t0 - 1))
    for key in ["SPY", "QQQ", "IEF"]:
        pan2[key][t0 + 1:] = pan2[key][t0 + 1:] * shock
    pan2["RF"][t0 + 1:] = 0.0002
    changed = 0
    for c in ev.build_grid():
        w1 = ev.cell_weights(pan, c)
        w2 = ev.cell_weights(pan2, c)
        assert np.array_equal(w1[:t0 + 1], w2[:t0 + 1]), ev.cell_id(c)
        changed += int(not np.array_equal(w1[t0 + 1:], w2[t0 + 1:]))
    assert changed > 0, "perturbation had no effect, test is vacuous"
    print("causality ok; cells whose post-cut weights changed:", changed, "of", len(ev.build_grid()))


if __name__ == "__main__":
    test_guard_and_grid()
    test_return_timing_and_cost()
    test_oracle_planted_edge_recovered()
    test_causality()
    test_null_family_stays_null()
    print("ALL US_L2 TESTS PASSED")
