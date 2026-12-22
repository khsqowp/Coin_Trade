"""Coin L1 self-tests: engine closed form, causality, bootstrap/Holm sanity, synthetic oracle and null.
Run: python3 coin_l1_test.py   (exit 0 only if all checks pass)
"""
import sys

import numpy as np

import coin_l1_core as C
import coin_l1_run as R


def synth(seed, planted, T=1400, persist=0.99, vol=0.03, mu=0.0015):
    rng = np.random.default_rng(seed)
    reg = np.zeros(T, int)  # 0 sideways, 1 bull, 2 bear
    for t in range(1, T):
        reg[t] = reg[t - 1] if rng.random() < persist else rng.integers(0, 3)
    drift = np.array([0.0, mu, -mu])[reg] if planted else np.zeros(T)
    ret = drift + vol * rng.standard_normal(T)
    close = np.empty(T)
    open_ = np.empty(T)
    prev = 100.0
    for t in range(T):
        open_[t] = prev * np.exp(0.3 * ret[t])
        close[t] = open_[t] * np.exp(0.7 * ret[t])
        prev = close[t]
    fund = 0.00025 + 0.0002 * rng.standard_normal(T)
    return {"close": close[:, None].repeat(7, 1) * np.linspace(1, 1.2, 7)[None, :],
            "open": open_[:, None].repeat(7, 1) * np.linspace(1, 1.2, 7)[None, :],
            "fund": fund}


def synth_D(seed, planted):
    S = synth(seed, planted)
    S["lab"] = C.labels(S["close"][:, 0])
    return S


def check_engine():
    rng = np.random.default_rng(1)
    T = 300
    close = 100 * np.exp(np.cumsum(0.01 * rng.standard_normal(T)))
    open_ = close * np.exp(0.002 * rng.standard_normal(T))
    k0 = 10
    H = C.held(np.ones(T), k0, 0)
    r = C.engine(H, close, open_, k0, c=C.COST, fin=0.0)
    got = np.prod(1 + r)
    want = (1 - C.COST) ** 2 * close[-1] / open_[k0]
    assert abs(got - want) < 1e-9, (got, want)
    return "engine closed form ok (%.3e)" % abs(got - want)


def check_causality(seed=7):
    rng = np.random.default_rng(seed)
    T = 1200
    close = 100 * np.exp(np.cumsum(0.02 * rng.standard_normal(T)))
    open_ = close * np.exp(0.003 * rng.standard_normal(T))
    fund = 0.0002 + 0.0001 * rng.standard_normal(T)
    D = {"close": close, "open": open_, "fund": fund, "lab": C.labels(close)}
    T0 = 800
    close2, fund2 = close.copy(), fund.copy()
    close2[T0 + 1:] *= np.exp(rng.standard_normal(T - T0 - 1) * 0.5)
    fund2[T0 + 1:] = 9.0
    D2 = {"close": close2, "open": open_, "fund": fund2, "lab": C.labels(close2)}
    for fam, name, p in C.cells():
        w1 = C.weights(p, D)
        w2 = C.weights(p, D2)
        assert np.array_equal(w1[:T0 + 1], w2[:T0 + 1]), name
    return "causality ok (16 cells)"


def check_holm_boot():
    p = np.array([0.01, 0.02, 0.5, 0.04])
    adj = C.holm(p)
    assert np.allclose(adj, [0.04, 0.06, 0.5, 0.08]), adj
    d = np.random.default_rng(3).standard_normal(500) * 0.01 + 0.0
    idx = C.stationary_idx(500, 300, 1 / 20, np.random.default_rng(4))
    assert idx.min() >= 0 and idx.max() < 500
    return "holm and stationary bootstrap ok"


def oracle_and_null(n_seeds=50):
    planted_cell = "H4_Lb2.0_Lr0.0"
    k0, k2 = 220, 220 + (1400 - 220) // 2
    cl = C.cells()
    hits = 0
    fp = 0
    for s in range(n_seeds):
        D = synth_D(1000 + s, planted=True)
        rows = R.evaluate(D, k0, k2, cl)
        hits += next(r for r in rows if r["cell"] == planted_cell)["p_holm"] <= 0.05
        D0 = synth_D(5000 + s, planted=False)
        rows0 = R.evaluate(D0, k0, k2, cl)
        fp += any(r["p_holm"] <= 0.05 for r in rows0)
    return hits / n_seeds, fp / n_seeds


def main():
    msgs = [check_engine(), check_causality(), check_holm_boot()]
    rate_hit, rate_fp = oracle_and_null()
    msgs.append(f"oracle planted H4_Lb2.0_Lr0.0 Holm<=0.05 rate={rate_hit:.2f} (need >=0.80)")
    msgs.append(f"null any-cell Holm<=0.05 rate={rate_fp:.2f} (need <=0.10)")
    for m in msgs:
        print(m)
    ok = rate_hit >= 0.80 and rate_fp <= 0.10
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
