#!/usr/bin/env python3
"""Pre-real-data tests for us_l2_r2_eval.py (synthetic only). Exit 1 on any failure."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import us_l2_r2_eval as E  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f" {detail}" if detail else ""), flush=True)
    if not ok:
        FAILS.append(name)


def bdays(n, start="2003-01-01"):
    return pd.bdate_range(start, periods=n)


def regime_panel(seed: int, n: int = 3800, planted: bool = True):
    rng = np.random.default_rng(seed)
    dates = bdays(n)
    regime = np.zeros(n, int)
    if planted:
        # 300 bull sessions then 120 bear sessions, repeating
        pat = np.array([0] * 300 + [1] * 120)
        regime = np.resize(pat, n)
    if planted:
        drift = np.where(regime == 1, -0.0010, 0.0005)
        noise = 0.01
    else:
        drift = np.full(n, 0.0005)
        noise = 0.01
    spy = 100 * np.exp(np.cumsum(drift + rng.normal(0, noise, n)))
    ief = 50 * np.exp(np.cumsum(np.full(n, 0.00015) + rng.normal(0, 0.003, n)))
    return E.build_panel(dates, spy, ief), regime


def null_panel(seed: int, n: int = 3800):
    rng = np.random.default_rng(seed)
    dates = bdays(n)
    spy = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    ief = 50 * np.exp(np.cumsum(rng.normal(0, 0.003, n)))
    return E.build_panel(dates, spy, ief)


# 1. guard and grid
try:
    E.build_panel(bdays(10, "2018-10-22").append(pd.bdate_range("2018-10-29", periods=1)),
                  np.ones(11), np.ones(11))
    check("date guard aborts on rows after 2018-10-26", False)
except RuntimeError:
    check("date guard aborts on rows after 2018-10-26", True)
check("grid has K = 3 cells", len(E.THETAS) == 3 and E.THETAS == [0.15, 0.20, 0.30])
check("Bonferroni threshold uses M_cum = 373", abs(E.P_THRESH - 0.05 / 373) < 1e-15)

# 2. episode detector on a known path: two episodes of depth >= 10%, one shallow dip
seq = np.array([100] * 5 + [90, 80, 85, 95, 100] + [110] + [100, 105, 110] + [95, 85, 100], float)
masks = E.episode_masks(seq)
check("episode detector finds exactly the two deep episodes", len(masks) == 2, f"found {len(masks)}")

# 3. oracle: planted regime edge must be recovered by the rule (B = 2000)
pan, regime = regime_panel(7, planted=True)
D, S, _ = E.decision_states(pan, 0.15)
k, unit, w = E.eval_map(len(pan["P"]), D, S)
bear = regime[k + 1] == 1
check("oracle: rule is mostly in IEF during planted bear", w[bear].mean() < 0.5, f"w|bear={w[bear].mean():.2f}")
print(f"diag oracle: w|bull={w[~bear].mean():.2f} (re-entry lag, reported not asserted)", flush=True)
res = E.run_all(pan, thetas=[0.15], B=2000, workers=2)
r = res["DD|SPY|IEF|th0.15"]
check("oracle: d > 0 and null p < 0.01 (B=2000)", r["d"] > 0 and r["p_null"] < 0.01,
      f"d={r['d']:+.4f} p={r['p_null']:.4f}")

# 4. null: iid zero-drift returns, no edge; min p over 3 cells >= 0.05
npan = null_panel(11)
res0 = E.run_all(npan, thetas=E.THETAS, B=2000, workers=2)
ps = [res0[c]["p_null"] for c in res0]
check("null: min p over 3 cells >= 0.05 (B=2000)", min(ps) >= 0.05, f"ps={[round(x, 3) for x in ps]}")

# 5. causality: perturbing prices after t0 leaves decisions and states <= t0 unchanged
base, _ = regime_panel(3, planted=False)
t0 = 2000
P2 = base["P"].copy()
rng = np.random.default_rng(5)
P2[t0 + 1 :] *= np.exp(rng.normal(0, 0.05, len(P2) - t0 - 1)).cumprod()
pert = E.build_panel(base["dates"], P2, base["I"])
D1, S1, _ = E.decision_states(base, 0.15)
D2, S2, _ = E.decision_states(pert, 0.15)
m1, m2 = D1 <= t0, D2 <= t0
check("causality: decisions <= t0 identical", np.array_equal(D1[m1], D2[m2]))
check("causality: states at decisions <= t0 identical", np.array_equal(S1[m1], S2[m2]))
changed = (not np.array_equal(S1, S2[: len(S1)])) if len(S1) == len(S2) else True
check("causality: perturbation is not vacuous (later states differ)", changed)

# 6. return timing: weight set at close k earns return of k+1 (cost on change day k)
W = np.array([1.0, 0.0, 0.0, 1.0, 1.0])
rx = np.array([0.0, 0.10, 0.0, 0.0, 0.0])
ri = np.zeros(5)
rp = E.port_ret(W, rx, ri, 0.0005)
check("timing: rp[k] uses w[k] (w[1]=0 blocks rx[1]; only the switch cost remains)",
      np.isclose(rp[1], -0.0005), f"rp1={rp[1]:.6f}")
rp_b = E.port_ret(np.array([0.0, 1.0, 1.0, 1.0, 1.0]), np.array([0.0, 0.1, 0.0, 0.0, 0.0]), ri, 0.0005)
check("timing: w[1]=1 earns rx[1]=0.10 less cost 5bp", np.isclose(rp_b[1], 0.10 - 0.0005), f"{rp_b[1]:.6f}")
W2 = np.array([0.0, 1.0, 1.0, 1.0, 1.0])
rx2 = np.array([0.0, 0.10, 0.0, 0.0, 0.0])
rd = E.port_ret(W2, rx2, ri, 0.0005, lag=1)
check("delay: w[0]=0 applied at k=1, so the 10% day-1 move is not earned; only the switch cost",
      np.isclose(rd[1], -0.0005) and np.isclose(E.port_ret(W2, rx2, ri, 0.0005)[1], 0.0995),
      f"rd1={rd[1]:.6f} rp1={E.port_ret(W2, rx2, ri, 0.0005)[1]:.6f}")

# 7. calendar-preserving null: permuted path changes only at decision-unit boundaries, exposure preserved
C = E.DATA
E.DATA.clear()
E.DATA[0] = {"S": S, "unit": unit, "rx": np.zeros(len(k)), "ri": np.zeros(len(k))}
Wn = E.null_weights(E.DATA[0], np.random.default_rng(9), 50)
ok_cal = True
for row in Wn:
    ch = np.nonzero(np.diff(row) != 0)[0] + 1
    for j in ch:
        if unit[j] == unit[j - 1] and unit[j] >= 0:
            ok_cal = False
check("calendar: permuted states change only at decision-unit boundaries", ok_cal)
ex_ok = all(abs(row[unit >= 0].mean() - S.mean()) < 0.1 for row in Wn)
check("calendar: permuted exposure close to observed (block permutation)", ex_ok)
E.DATA.clear()
E.DATA.update(C)

# 8. state-level oracle (validates null + metrics pipeline): planted state = true regime lagged one session
pan2, regime2 = regime_panel(7, planted=True)
n2 = len(pan2["P"])
D2, S2b, _ = E.decision_states(pan2, 0.15)
k2 = np.arange(E.BURN, n2 - 1)
Wp = (regime2[k2] == 0).astype(float)  # planted: SPY when true regime (lag 0 in decision terms)
C2 = {"S": Wp[:0] if False else np.zeros(0), "unit": np.full(len(k2), -1), "rx": pan2["P"][k2 + 1] / pan2["P"][k2] - 1,
      "ri": pan2["I"][k2 + 1] / pan2["I"][k2] - 1, "w": Wp, "dates": pan2["dates"][k2 + 1],
      "bull": pan2["P"][k2] > 0, "masks": []}
mp = E.cell_metrics(C2)
dd_obs = mp["d"]
diffs = np.log1p(E.port_ret(Wp, C2["rx"], C2["ri"], E.COST)) - np.log1p(C2["rx"])
check("state oracle: planted regime state gives d > 0", dd_obs > 0, f"d={dd_obs:+.4f}")

print("FAILED:" if FAILS else "ALL TESTS PASSED", FAILS if FAILS else "", flush=True)
sys.exit(1 if FAILS else 0)
