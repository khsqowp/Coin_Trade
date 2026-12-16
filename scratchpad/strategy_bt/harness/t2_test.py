"""T2 unit, causality, guard and mutation tests on synthetic panels (no real data touched)."""
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import t2_core as C  # noqa: E402
import t2_grid as G  # noqa: E402


def synth(T=2 * 1440, seed=1, drift=0.0, sigma=0.002):
    rng = np.random.default_rng(seed)
    S = C.SYMBOLS.__len__()
    lr = rng.normal(drift, sigma, size=(T, S))
    c = 100 * np.exp(np.cumsum(lr, axis=0))
    o = np.vstack([c[:1], c[:-1]]) * np.exp(rng.normal(0, 1e-4, size=(T, S)))
    sc = c * np.exp(rng.normal(0, 1e-4, size=(T, S)))
    fund = np.zeros((T, S))
    fund[::480] = 1e-4
    ts = C.DEV_START_MS + np.arange(T, dtype=np.int64) * C.MS_MIN
    return dict(ts=ts, symbols=C.SYMBOLS, open=o, close=c, spot_close=sc, funding=fund)


def test_validate_rejects_gap_and_symbol_order():
    p = synth()
    bad = dict(p, ts=p["ts"].copy())
    bad["ts"][10] += C.MS_MIN
    try:
        C.validate(bad)
        raise AssertionError("gap accepted")
    except ValueError:
        pass
    try:
        C.validate(dict(p, symbols=tuple(reversed(C.SYMBOLS))))
        raise AssertionError("order accepted")
    except ValueError:
        pass


def test_confirm_is_locked_without_freeze():
    if not C.frozen():
        try:
            C.require_dev(C.CONFIRM_START_MS + C.MS_DAY)
            raise AssertionError("CONFIRM not refused")
        except PermissionError:
            pass


def test_loader_drops_confirm_rows():
    p = synth(T=3 * 1440)  # 3 days; put the third day at or after CONFIRM start
    p["ts"] = p["ts"] + (C.CONFIRM_START_MS - C.DEV_START_MS) - C.MS_DAY
    d = HERE / "t2_test_scratch"  # repo-internal only; no system temp directories
    d.mkdir(exist_ok=True)
    path = d / "panel.npz"
    np.savez(path, ts=p["ts"], symbols=np.array(C.SYMBOLS), open=p["open"], close=p["close"],
             spot_close=p["spot_close"], funding=p["funding"])
    try:
        got = C.load_panel(path)
        assert got["ts"].max() < C.CONFIRM_START_MS
        assert len(got["ts"]) == 1440  # only the DEV day (2026-11-30) survives; two CONFIRM days dropped
    finally:
        path.unlink()
        d.rmdir()


def test_constant_price_pays_only_entry_fee():
    p = synth(sigma=0.0)
    p["open"][:] = 100.0
    p["close"][:] = 100.0
    p["spot_close"][:] = 100.0
    p["funding"][:] = 0.0
    r, liq = C.bar_returns_full(np.ones((len(p["ts"]), 6)), p)
    assert liq == 0
    assert math.isclose(r[0], 0.0, abs_tol=1e-15)
    assert math.isclose(r[1], -C.PERP_FEE * 1.0, rel_tol=1e-12)  # full entry across 6 sleeves = 1 unit
    assert np.allclose(r[2:], 0.0)


def test_funding_sign_long_pays():
    p = synth(sigma=0.0)
    p["open"][:] = 100.0
    p["close"][:] = 100.0
    p["funding"][:] = 0.0
    p["funding"][500] = 1e-4
    r = C.bar_returns(np.ones((len(p["ts"]), 6)), p)
    # exposure 1 (decided at bar 499 close) is held during the settlement bar 500: long pays 1e-4 there
    assert math.isclose(r[500], -1e-4, rel_tol=1e-12)
    assert math.isclose(r[501], 0.0, abs_tol=1e-15)


def test_lag_executes_next_open():
    p = synth(sigma=0.0)
    T = len(p["ts"])
    p["open"][:] = 100.0
    p["close"][:] = 100.0
    k = 700
    p["close"][k] = 110.0  # big intrabar rise in bar k
    p["open"][k + 1:] = p["close"][k:-1]
    w = np.zeros((T, 6))
    w[k - 1] = 1.0  # decided on close of bar k-1: should earn bar k move
    r = C.bar_returns(w, p)
    assert r[k] > 0.0


def test_liquidation_wipes_sleeve():
    p = synth(sigma=0.0)
    T = len(p["ts"])
    p["open"][:] = 100.0
    p["close"][:] = 100.0
    p["open"][400] = 100.0
    p["close"][400] = 60.0  # -40% intrabar against long leverage 3x
    w = np.zeros((T, 6))
    w[399:] = 3.0
    r, liq = C.bar_returns_full(w, p)
    assert liq == 6  # every sleeve is liquidated by the -40% bar
    assert math.isclose(r[400], -1.0, rel_tol=1e-12)  # six sleeves of -1/6 each


def test_causality_of_all_families():
    """Signal at bar m must not change if future bars are removed (truncation invariance)."""
    p = synth(T=2 * 1440, seed=7, sigma=0.003)
    f_full = G.features(p)
    rng = np.random.default_rng(3)
    picked = {}
    for g in G.groups():
        picked.setdefault(g["fam"], []).append(g)
    for fam, gs in picked.items():
        for g in [gs[i] for i in rng.choice(len(gs), size=min(2, len(gs)), replace=False)]:
            s_full = G.unit_signal(f_full, g)
            m = 1000
            q = {k: (v[:m] if isinstance(v, np.ndarray) else v) for k, v in p.items() if k != "symbols"}
            q["symbols"] = p["symbols"]
            s_cut = G.unit_signal(G.features(q), g)
            assert np.allclose(s_full[:m], s_cut, equal_nan=True), (fam, g["p"], g["h"])


def test_mutations_change_results_in_expected_direction():
    p = synth(T=2 * 1440, seed=11, sigma=0.003)
    T = len(p["ts"])
    w = G.sig_trend(G.features(p), 60, "ls") * 1.0
    base = C.bar_returns(w, p).sum()
    no_cost = C.bar_returns(w, p, fee_mult=0.0).sum()
    assert no_cost > base  # cost removal must raise returns
    # same-bar mutation: decision uses close_k and earns bar k's open-to-close move -> must inflate
    same_bar = np.sign(p["close"] - p["open"])
    assert C.bar_returns(same_bar, p, lag=0).sum() > C.bar_returns(same_bar, p, lag=1).sum() + 1.0
    # future-leak mutation: decision at k sees close_{k+1} vs open_{k+1}, which lag-1 execution earns
    fut = np.vstack([np.sign(p["close"][1:] - p["open"][1:]), np.zeros((1, 6))])
    assert C.bar_returns(fut, p, lag=1).sum() > base + 1.0
    # the causal version of the same rule (decision through close_k, earn bar k+1) must not inflate
    causal = np.sign(p["close"] - p["open"])
    assert C.bar_returns(causal, p, lag=1).sum() < C.bar_returns(fut, p, lag=1).sum() - 1.0


def test_holm_monotone_and_bounded():
    p = np.array([0.001, 0.01, 0.03, 0.2])
    a = C.holm(p)
    assert np.all(a >= p - 1e-15) and np.all(a <= 1.0)
    assert np.all(np.diff(a[np.argsort(p)]) >= -1e-15)


def test_grid_cell_count_is_frozen_value():
    n = G.cell_count()
    assert n == 399200, n


if __name__ == "__main__":
    fns = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in fns:
        fn()
        print("ok", fn.__name__, flush=True)
    print("ALL_OK", len(fns))
