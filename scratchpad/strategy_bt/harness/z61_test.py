"""Small self-checks for z61_audit.py (no npz needed for these)."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import z61_audit as z  # noqa: E402


def test_fill_closed_form():
    n = z.fill_nav(1.0, np.zeros(2), np.array([1.0, 0.0]))
    assert abs(n - 1.0 / (1.0 + z.FEE)) < 1e-12, n


def test_buy_hold_closed_form():
    d = np.array(["2017-08-17", "2017-08-18", "2017-08-19"], dtype="datetime64[D]")
    o = np.array([[1.0, 1.0], [1.0, 1.0], [2.0, 2.0]])
    c = np.array([[1.0, 1.0], [0.8, 1.0], [2.0, 2.0]])
    r = z.simulate(o, c, orders={0: np.array([1.0, 0.0])})
    n1 = 1.0 / (1.0 + z.FEE)
    assert abs(r["nav"][1] - n1 * 0.8) < 1e-12
    assert abs(r["nav"][-1] - n1 * 2.0 * (1.0 - z.FEE)) < 1e-12
    m = z.metrics(d, r["nav"], r["expo"])
    assert m["days"] == 2 and abs(m["net"] - (r["nav"][-1] - 1)) < 1e-15


def test_signal_no_lookahead():
    rng = np.random.default_rng(0)
    c = np.cumprod(1 + rng.normal(0, 0.05, 200)) * 100.0
    for kind in z.SIGNALS:
        full = z.on_series(c, kind)
        for t in range(z.WARM, len(c), 13):
            assert z.on_series(c[:t + 1], kind)[-1] == full[t], (kind, t)


def test_schedule_and_weight_caps():
    dec = z.decision_days(300)
    assert dec[0] == z.WARM and all((t - z.WARM) % z.STEP == 0 for t in dec) and max(dec) < 299
    rng = np.random.default_rng(1)
    ret = np.zeros((200, 2))
    ret[1:] = rng.normal(0, 0.01, (199, 2))
    on = np.array([[True, True]] * 200)
    w = z.weights_at(100, on, ret, 0.40, "cash")
    assert w.sum() <= 1.0 + 1e-12 and np.allclose(w[0], w[1])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
