"""Z73 unit, mutation and planted-skill tests (synthetic data only). Run: python z73_test.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import z73_run as z  # noqa: E402


def synth(n=1600, seed=1, regime=False, start="1993-02-01"):
    rng = np.random.default_rng(seed)
    dts = pd.bdate_range(start, periods=n)
    d = dts.strftime("%Y%m%d").astype(np.int64).to_numpy()
    if regime:
        state = np.zeros(n, bool)
        s = False
        for t in range(n):
            if rng.random() < (0.01 if not s else 0.02):
                s = not s
            state[t] = s
        sig = np.where(state, 0.03, 0.008)
        mu = np.where(state, -0.003, 0.002)
    else:
        sig = np.full(n, 0.01)
        mu = np.full(n, 0.0003)
    rm = mu + sig * rng.standard_normal(n)
    rf = np.full(n, 0.0001)
    F = np.column_stack([0.0002 + 0.005 * rng.standard_normal(n) for _ in range(3)])
    return dict(d=d, rm=rm, rf=rf, F=F)


def test_counts():
    specs = z.cell_specs()
    fams = [s["fam"] for s in specs]
    assert len(specs) == 38 and fams.count("a") == 18 and fams.count("b") == 8 and fams.count("c") == 12


def test_no_lookahead():
    E = synth()
    t0 = 900
    E2 = dict(E)
    rm2 = E["rm"].copy()
    rm2[t0 + 1:] += 0.05
    F2 = E["F"].copy()
    F2[t0 + 1:] += 0.05
    E2["rm"], E2["F"] = rm2, F2
    for s in z.cell_specs():
        D1, dv1 = z.decisions(s, E)
        D2, dv2 = z.decisions(s, E2)
        assert np.allclose(dv1[:t0 + 1], dv2[:t0 + 1], equal_nan=False), s["id"]


def test_future_vol_mutation_detected():
    E = synth()
    s = [x for x in z.cell_specs() if x["id"] == "a_w63_cap1_M"][0]
    _, a = z.decisions(s, E)
    _, b = z.decisions(s, E, future_vol=True)
    assert not np.allclose(a, b)


def test_samebar_mutation_detected():
    E = synth()
    s = [x for x in z.cell_specs() if x["id"] == "a_w21_cap1_M"][0]
    D, dv = z.decisions(s, E)
    assert not np.allclose(z.held_from(D, dv), z.held_from(D, dv, samebar=True))


def test_cost_mutation_raises_equity():
    E = synth()
    s = [x for x in z.cell_specs() if x["id"] == "a_w21_cap2_D"][0]
    H = z.cell_H(s, E)
    t_cost = z.mkt_total(H[:, 0], E["rm"], E["rf"], z.COST6)
    t_free = z.mkt_total(H[:, 0], E["rm"], E["rf"], 0.0)
    assert not np.allclose(t_cost, t_free)
    assert np.prod(1 + t_free) > np.prod(1 + t_cost)


def test_matched_has_same_average_exposure():
    E = synth()
    s = [x for x in z.cell_specs() if x["id"] == "c_IVOL_w63"][0]
    H = z.cell_H(s, E)
    ct, ce, mt, me, _ = z.series(s, E, H, z.COST6)
    hb = H[z.BURN:].mean(axis=0)
    assert np.allclose(mt, E["F"][z.BURN:] @ hb)


def test_null_A_and_B_preserve_multisets():
    rng = np.random.default_rng(5)
    x = rng.standard_normal(500)
    assert np.allclose(np.sort(np.roll(x, 123)), np.sort(x))
    flags = (rng.random(301) < 0.3)
    idx = z.permute_blocks(301, rng)
    assert sorted(idx.tolist()) == list(range(301))
    assert flags[idx].sum() == flags.sum()


def test_date_guard():
    path = os.path.join(z.OUT, "z73_test_fixture.csv")
    os.makedirs(z.OUT, exist_ok=True)
    with open(path, "w") as fh:
        fh.write(",Mkt-RF,SMB,HML,RF\n20181025,1,1,1,0.1\n20181026,1,1,1,0.1\n20181029,99,99,99,9\n")
    arr = z.read_french(path, ["Mkt-RF", "SMB", "HML", "RF"])
    assert arr[:, 0].max() == 20181026 and len(arr) == 2


def planted_p(E, n_paths, seed):
    s = [x for x in z.cell_specs() if x["id"] == "b_V80_L0.0"][0]
    H = z.cell_H(s, E)
    obs = z.dS_only(s, E, H)
    rng = np.random.default_rng(seed)
    nulls = []
    for _ in range(n_paths):
        j = int(rng.integers(z.MIN_SHIFT, len(E["d"]) - z.MIN_SHIFT + 1))
        nulls.append(z.dS_only(s, E, np.roll(H, j, axis=0)))
    return obs, float(np.mean(np.array(nulls) >= obs))


def test_planted_skill_detected():
    obs, p = planted_p(synth(n=6000, seed=7, regime=True), 300, seed=11)
    assert obs > 0 and p < 0.05, (obs, p)


def test_no_skill_not_detected():
    obs, p = planted_p(synth(n=4000, seed=8, regime=False), 300, seed=12)
    assert p >= 0.05, (obs, p)


if False:
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print("ok", t.__name__)
    print("ALL OK", len(tests))

def test_single_factor_cell_runs():
    E = synth()
    s = [x for x in z.cell_specs() if x["id"] == "c_HML_w63"][0]
    H = z.cell_H(s, E)
    ct, ce, mt, me, _ = z.series(s, E, H, z.COST6)
    assert np.allclose(ct, z.fac_total(H, E["F"][:, [1]], z.COST6)[z.BURN:])

if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print("ok", t.__name__)
    print("ALL OK", len(tests))
