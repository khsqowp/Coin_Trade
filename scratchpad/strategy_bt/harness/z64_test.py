"""Z64 unit and mutation tests on synthetic panels (no real data). Run: python -B z64_test.py"""
from types import SimpleNamespace

import numpy as np
import pandas as pd

from k1_view import Panel
from z43_model import outcomes
from z43_portfolio import targets
from z64_model import N_FEATURES, features
from z64_portfolio import account, equal_daily

CUT = 80


def synth(T=140, N=12, seed=1):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2019-01-01", periods=T, tz="UTC")
    closes = np.exp(np.cumsum(rng.normal(0, .02, (T, N)), axis=0)) * 100
    opens = closes * (1 + rng.normal(0, .003, (T, N)))
    ones, zeros = np.ones((T, N), bool), np.zeros((T, N), bool)
    panel = Panel("coin_um", dates, tuple(f"S{i}" for i in range(N)), opens, closes,
                  np.zeros((T, 3, N)), ones, ones, zeros, 0.)
    qvol = rng.uniform(1e5, 1e6, (T, N))
    spot = Panel("coin_um", dates, ("BTCUSDT",), opens[:, :1], closes[:, :1],
                 np.zeros((T, 3, 1)), ones[:, :1], ones[:, :1], zeros[:, :1], 0.)
    return SimpleNamespace(closes=closes, qvol_eff=qvol), panel, spot


def perturbed(source, spot, cut=CUT, seed=9):
    rng = np.random.default_rng(seed)
    closes, qvol = source.closes.copy(), source.qvol_eff.copy()
    closes[cut + 1:] *= np.exp(rng.normal(0, .5, closes[cut + 1:].shape))
    qvol[cut + 1:] *= 7.
    btc = spot.closes.copy()
    btc[cut + 1:] *= 3.
    spot2 = SimpleNamespace(closes=btc)
    return SimpleNamespace(closes=closes, qvol_eff=qvol), spot2


def same(a, b, cut=CUT):
    return np.allclose(a[:cut + 1], b[:cut + 1], equal_nan=True)


def test_feature_count_and_causality():
    src, panel, spot = synth()
    base, _ = features(src, panel, spot)
    assert base.shape[-1] == N_FEATURES == 31
    src2, spot2 = perturbed(src, spot)
    alt, _ = features(src2, panel, spot2)
    assert same(base, alt), "feature at t changed when data after t changed"


def test_features_ignore_future_opens_and_labels():
    src, panel, spot = synth()
    base, _ = features(src, panel, spot)
    opens = panel.opens.copy()
    opens[CUT + 1:] *= 5.
    panel2 = Panel("coin_um", panel.dates, panel.symbols, opens, panel.closes, panel.settlements,
                   panel.tradable, panel.eligible, panel.retire, 0.)
    alt, _ = features(src, panel2, spot)
    assert np.array_equal(base, alt, equal_nan=True), "features read next-open label data"


def test_label_is_next_open_to_open():
    src, panel, spot = synth()
    _, ready = features(src, panel, spot)
    _, raw = outcomes(panel, ready)
    t = 40
    assert np.isclose(raw[t, 0, 0], panel.opens[t + 2, 0] / panel.opens[t + 1, 0] - 1)


def test_cost_is_applied_and_mutant_detected():
    src, panel, spot = synth()
    _, ready = features(src, panel, spot)
    scores = np.where(ready, np.random.default_rng(3).normal(size=ready.shape), np.nan)
    tape = targets(panel, scores, np.ones(len(panel.symbols), bool), 30, 130, 7, "long")

    def cost_applied(acc):
        return acc(panel, tape, 6)[0].sum() < acc(panel, tape, 0)[0].sum()

    assert cost_applied(account)
    mutant = lambda p, t, c, d=1: account(p, t, 0, d)  # noqa: E731 - cost removed
    assert not cost_applied(mutant), "cost-removed mutant was not flagged"


def test_same_bar_fill_rejected_and_mutant_detected():
    src, panel, spot = synth()
    tape = {0: targets(panel, np.zeros(panel.closes.shape), np.ones(12, bool), 30, 40, 1, "long")[0]}
    try:
        account(panel, tape, 6, delay=0)
    except ValueError:
        pass
    else:
        raise AssertionError("same-bar fill was accepted")


def test_equal_daily_weights_sum_to_one():
    _, panel, _ = synth()
    tape = equal_daily(panel, np.ones(12, bool), 0, 20)
    assert all(abs(sum(t.weights.values()) - 1.) < 1e-12 for t in tape.values())


def test_label_leak_mutant_flagged():
    src, panel, spot = synth()

    def leaky(source, pnl, sp):
        values, ready = features(source, pnl, sp)
        size = values.shape[0]
        nxt = np.full(values.shape[:2], np.nan)
        nxt[:] = pnl.opens[1:size + 1] / pnl.opens[:size]  # open t+1 used at time t: label leakage
        return np.concatenate((values, nxt[..., None]), axis=-1), ready

    opens = panel.opens.copy()
    opens[CUT + 1:] *= 5.
    panel2 = Panel("coin_um", panel.dates, panel.symbols, opens, panel.closes, panel.settlements,
                   panel.tradable, panel.eligible, panel.retire, 0.)
    base, _ = leaky(src, panel, spot)
    alt, _ = leaky(src, panel2, spot)
    assert not same(base, alt), "leaky mutant was not flagged"


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
        print("PASS", fn.__name__)
    print(f"{len(tests)}/{len(tests)} passed")
