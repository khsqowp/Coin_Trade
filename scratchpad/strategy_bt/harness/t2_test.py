"""T2 tests v2: unit, causality, guard, mutation, and timing-null validation on synthetic panels only.
No real market data is read here (synthetic windows are inside the DEV dates)."""
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import t2_core as C  # noqa: E402
import t2_grid as G  # noqa: E402

S = len(C.SYMBOLS)
N_DAYS = 34  # exactly the DEV window length (2026-10-28 .. 2026-11-30)


def synth(T=2 * 1440, seed=1, drift=0.0, sigma=0.002):
    rng = np.random.default_rng(seed)
    lr = rng.normal(drift, sigma, size=(T, S))
    c = 100 * np.exp(np.cumsum(lr, axis=0))
    o = np.vstack([c[:1], c[:-1]]) * np.exp(rng.normal(0, 1e-4, size=(T, S)))
    sc = c * np.exp(rng.normal(0, 1e-4, size=(T, S)))
    fund = np.zeros((T, S))
    fund[::480] = 1e-4
    ts = C.DEV_START_MS + np.arange(T, dtype=np.int64) * C.MS_MIN
    return dict(ts=ts, symbols=C.SYMBOLS, open=o, close=c, spot_close=sc, funding=fund)


def dev_panel(seed=0, sigma=0.002):
    """34 DEV days; all six symbols share one price path, perp open = previous close (no gaps)."""
    T = N_DAYS * C.MIN_PER_DAY
    rng = np.random.default_rng(seed)
    base = 100 * np.exp(np.cumsum(rng.normal(0, sigma, size=T)))
    c = np.repeat(base[:, None], S, axis=1)
    o = np.vstack([c[:1], c[:-1]])
    fund = np.zeros((T, S))
    ts = C.DEV_START_MS + np.arange(T, dtype=np.int64) * C.MS_MIN
    return dict(ts=ts, symbols=C.SYMBOLS, open=o, close=c, spot_close=c.copy(), funding=fund)


def day_closes(p):
    return p["close"].reshape(N_DAYS, C.MIN_PER_DAY, S)[:, -1, :]


def oracle_weights(p):
    """Future-knowing test signal: long on days that end higher, short on days that end lower.
    Used only to validate the timing test (scenario a), never as a strategy."""
    dc = day_closes(p)
    prev = np.vstack([p["close"][:1], dc[:-1]])
    sign = np.where(dc >= prev, 1.0, -1.0)
    return np.repeat(sign, C.MIN_PER_DAY, axis=0)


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
    p = synth(T=3 * 1440)
    p["ts"] = p["ts"] + (C.CONFIRM_START_MS - C.DEV_START_MS) - C.MS_DAY
    d = C.HERE / "t2_test_loader"
    d.mkdir(exist_ok=True)
    path = d / "panel.npz"
    np.savez(path, ts=p["ts"], symbols=np.array(C.SYMBOLS), open=p["open"], close=p["close"],
             spot_close=p["spot_close"], funding=p["funding"])
    try:
        got = C.load_panel(path)
        assert got["ts"].max() < C.CONFIRM_START_MS
        assert len(got["ts"]) == 1440
    finally:
        path.unlink()
        d.rmdir()


def test_constant_price_pays_only_entry_fee():
    p = synth(sigma=0.0)
    p["open"][:] = 100.0
    p["close"][:] = 100.0
    p["spot_close"][:] = 100.0
    p["funding"][:] = 0.0
    r, liq = C.bar_returns_full(np.ones((len(p["ts"]), S)), p)
    assert liq == 0
    assert math.isclose(r[0], 0.0, abs_tol=1e-15)
    assert math.isclose(r[1], -C.PERP_FEE, rel_tol=1e-12)
    assert np.allclose(r[2:], 0.0)


def test_funding_sign_long_pays():
    p = synth(sigma=0.0)
    p["open"][:] = 100.0
    p["close"][:] = 100.0
    p["funding"][:] = 0.0
    p["funding"][500] = 1e-4
    r = C.bar_returns(np.ones((len(p["ts"]), S)), p)
    assert math.isclose(r[500], -1e-4, rel_tol=1e-12)
    assert math.isclose(r[501], 0.0, abs_tol=1e-15)


def test_lag_executes_next_open():
    p = synth(sigma=0.0)
    T = len(p["ts"])
    p["open"][:] = 100.0
    p["close"][:] = 100.0
    k = 700
    p["close"][k] = 110.0
    p["open"][k + 1:] = p["close"][k:-1]
    w = np.zeros((T, S))
    w[k - 1] = 1.0
    assert C.bar_returns(w, p)[k] > 0.0


def test_liquidation_wipes_sleeve():
    p = synth(sigma=0.0)
    T = len(p["ts"])
    p["open"][:] = 100.0
    p["close"][:] = 100.0
    p["close"][400] = 60.0
    w = np.zeros((T, S))
    w[399:] = 3.0
    r, liq = C.bar_returns_full(w, p)
    assert liq == S
    assert math.isclose(r[400], -1.0, rel_tol=1e-12)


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
    w = G.sig_trend(G.features(p), 60, "ls") * 1.0
    base = C.bar_returns(w, p).sum()
    assert C.bar_returns(w, p, fee_mult=0.0).sum() > base
    same_bar = np.sign(p["close"] - p["open"])
    assert C.bar_returns(same_bar, p, lag=0).sum() > C.bar_returns(same_bar, p, lag=1).sum() + 1.0
    fut = np.vstack([np.sign(p["close"][1:] - p["open"][1:]), np.zeros((1, S))])
    assert C.bar_returns(fut, p, lag=1).sum() > base + 1.0
    causal = np.sign(p["close"] - p["open"])
    assert C.bar_returns(causal, p, lag=1).sum() < C.bar_returns(fut, p, lag=1).sum() - 1.0


def test_holm_monotone_and_bounded():
    p = np.array([0.001, 0.01, 0.03, 0.2])
    a = C.holm(p)
    assert np.all(a >= p - 1e-15) and np.all(a <= 1.0)
    assert np.all(np.diff(a[np.argsort(p)]) >= -1e-15)


def test_hac_se_close_to_iid_on_white_noise():
    rng = np.random.default_rng(5)
    x = rng.normal(0.0, 1.0, size=20000)
    _, se, _ = C.hac_t(x)
    assert abs(se - 1.0 / math.sqrt(len(x))) / (1.0 / math.sqrt(len(x))) < 0.05


def test_invariant_null_is_rejected():
    """Mutation (c): the v1 statistic, mean(roll(sd,k)-bd), is invariant to circular shifts and must fail."""
    rng = np.random.default_rng(9)
    sd = rng.normal(0.001, 0.01, size=N_DAYS)
    bd = rng.normal(0.0, 0.01, size=N_DAYS)
    obs = float((sd - bd).mean())
    null = np.array([float((np.roll(sd, k) - bd).mean()) for k in range(2, N_DAYS - 1)])
    try:
        C.check_sensitive(null, obs)
        raise AssertionError("invariant null accepted")
    except ValueError:
        pass


def test_timing_oracle_all_31_shifts_sensitive_and_small_p():
    """Scenario (a): future-knowing exposure. Every one of the 31 whole-day shifts must score below observed."""
    p = dev_panel(seed=21, sigma=0.002)
    bench = C.daily(C.benchmark_bar(p), p["ts"])
    w = oracle_weights(p)
    obs, null = C.timing_null(w, p, bench)
    assert len(null) == 31, len(null)
    assert np.all(null < obs), (obs, null.max())
    assert C.timing_p(w, p, bench) == 1.0 / 32.0


def test_timing_random_days_roughly_uniform():
    """Scenario (b): independent random day signs with the same average exposure: p should look uniform."""
    p_vals = []
    for seed in range(40):
        p = dev_panel(seed=100 + seed, sigma=0.002)
        bench = C.daily(C.benchmark_bar(p), p["ts"])
        rng = np.random.default_rng(seed)
        sign = np.where(rng.random(N_DAYS) < 0.5, 1.0, -1.0)
        w = np.repeat(sign, C.MIN_PER_DAY)[:, None] * np.ones((1, S))
        p_vals.append(C.timing_p(w, p, bench))
    v = np.array(p_vals)
    assert 0.3 <= v.mean() <= 0.7, v.mean()
    assert (v <= 0.05).mean() <= 0.2, (v <= 0.05).mean()


def test_block_bootstrap_detects_oracle_not_noise():
    p = dev_panel(seed=21, sigma=0.002)
    bench = C.daily(C.benchmark_bar(p), p["ts"])
    sd = C.daily(C.bar_returns(oracle_weights(p), p), p["ts"])
    assert C.block_bootstrap_p(sd, bench) < 0.01
    rng = np.random.default_rng(4)
    noise_sd = bench + rng.normal(0, 0.01, size=N_DAYS)
    assert C.block_bootstrap_p(noise_sd, bench) > 0.001


def test_finalist_checks_run_on_a_group():
    p = dev_panel(seed=31, sigma=0.002)
    bench = C.daily(C.benchmark_bar(p), p["ts"])
    g = G.groups()[0]
    out = G.finalist_checks(p, g, 1.0, (0, 1, 2, 3, 4, 5), bench)
    assert 0.0 < out["boot_p"] <= 1.0 and 0.0 < out["timing_p"] <= 1.0


def test_grid_cell_count_is_frozen_value():
    n = G.cell_count()
    assert n == 399200, n


if __name__ == "__main__":
    fns = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in fns:
        fn()
        print("ok", fn.__name__, flush=True)
    print("ALL_OK", len(fns))
