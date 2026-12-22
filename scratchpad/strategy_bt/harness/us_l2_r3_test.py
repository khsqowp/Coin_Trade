#!/usr/bin/env python3
"""Pre-real-data gate for PREREG_US_L2_R3_20261223.md (synthetic only). Exit 1 on any failure."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import us_l2_r3_eval as E  # noqa: E402

FAILS = []
N = 3800
BULL, BEAR = 400, 40
SIG_SPY = 0.005
REPS = 20
B_ORACLE = 2000
ALPHA_O = 0.01
RECOVERY_MIN = 16  # >= 80% of 20
FALSE_MAX = 2      # <= 10% of 20
WORKERS = os.cpu_count() or 1


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f" {detail}" if detail else ""), flush=True)
    if not ok:
        FAILS.append(name)


def bdays(n=N):
    return pd.bdate_range("2003-01-03", periods=n)


def planted_panel(theta: float, seed: int):
    rng = np.random.default_rng(seed)
    cyc = BULL + BEAR
    bear = (np.arange(N) % cyc) >= BULL
    depth = 1.5 * theta
    mu_b = np.log(1.0 - depth) / BEAR
    mu_u = np.log(1.5) / BULL
    drift = np.where(bear, mu_b, mu_u)
    spy = 100 * np.exp(np.cumsum(drift + rng.normal(0, SIG_SPY, N)))
    ief = 50 * np.exp(np.cumsum(np.full(N, 0.00015) + rng.normal(0, 0.002, N)))
    return E.build_panel(bdays(), spy, ief)


def null_panel(seed: int):
    rng = np.random.default_rng(seed)
    spy = 100 * np.exp(np.cumsum(rng.normal(0, SIG_SPY, N)))
    ief = 50 * np.exp(np.cumsum(rng.normal(0, 0.002, N)))
    return E.build_panel(bdays(), spy, ief)


# 1. guard, grid, denominator, episodes
try:
    E.build_panel(pd.bdate_range("2018-10-29", periods=3), np.ones(3), np.ones(3))
    check("date guard aborts on rows after 2018-10-26", False)
except RuntimeError:
    check("date guard aborts on rows after 2018-10-26", True)
check("grid has K = 3 cells", E.THETAS == [0.15, 0.20, 0.30])
check("M_cum = 376 and per-cell threshold 0.05/376", E.M_CUM == 376 and abs(E.P_THRESH - 0.05 / 376) < 1e-15)
seq = np.array([100] * 5 + [90, 80, 85, 95, 100] + [110] + [100, 105, 110] + [95, 85, 100], float)
check("episode detector finds the two deep episodes", len(E.episode_masks(seq)) == 2)

# 2. oracle recipe (section 2): planted depth 1.5 theta, 8 cycles, recovery >= 80% per cell
cyc_count = N // (BULL + BEAR)
check("oracle recipe: 8 complete planted cycles", cyc_count == 8, f"cycles={cyc_count}")
for cid, th in enumerate(E.THETAS):
    rec = 0
    ds = []
    for r in range(REPS):
        pan = planted_panel(th, 1000 * (cid + 1) + r)
        res = E.run_all(pan, thetas=[th], B=B_ORACLE, workers=WORKERS)
        c = res[f"DD|SPY|IEF|th{th:.2f}"]
        ds.append(c["d"])
        if c["d"] > 0 and c["p_null"] < ALPHA_O:
            rec += 1
    check(f"oracle th={th:.2f}: recovery >= 16/20", rec >= RECOVERY_MIN,
          f"recovered={rec}/20 median_d={np.median(ds):+.4f}")

# 3. null false pass (section 3): <= 2/20 per cell
fp = {c: 0 for c in E.THETAS}
for r in range(REPS):
    res = E.run_all(null_panel(5000 + r), thetas=E.THETAS, B=B_ORACLE, workers=WORKERS)
    for th in E.THETAS:
        if res[f"DD|SPY|IEF|th{th:.2f}"]["p_null"] < ALPHA_O:
            fp[th] += 1
for th in E.THETAS:
    check(f"null th={th:.2f}: false pass <= 2/20", fp[th] <= FALSE_MAX, f"false={fp[th]}/20")

# 4. causality, timing, calendar (same tests as R2)
base = planted_panel(0.15, 3)
t0 = 2000
P2 = base["P"].copy()
rng = np.random.default_rng(5)
P2[t0 + 1:] *= np.exp(rng.normal(0, 0.05, len(P2) - t0 - 1)).cumprod()
pert = E.build_panel(base["dates"], P2, base["I"])
D1, S1, _ = E.decision_states(base, 0.15)
D2, S2, _ = E.decision_states(pert, 0.15)
m1, m2 = D1 <= t0, D2 <= t0
check("causality: decisions and states <= t0 identical",
      np.array_equal(D1[m1], D2[m2]) and np.array_equal(S1[m1], S2[m2]))
W = np.array([1.0, 0.0, 0.0, 1.0, 1.0])
rx = np.array([0.0, 0.10, 0.0, 0.0, 0.0])
ri = np.zeros(5)
rp = E.port_ret(W, rx, ri, 0.0005)
check("timing: w[k] earns r[k+1]; switch cost 5 bp", np.isclose(rp[1], -0.0005), f"rp1={rp[1]:.6f}")
W2 = np.array([0.0, 1.0, 1.0, 1.0, 1.0])
rx2 = np.array([0.0, 0.10, 0.0, 0.0, 0.0])
rd = E.port_ret(W2, rx2, ri, 0.0005, lag=1)
check("delay: extra session applied", np.isclose(rd[1], -0.0005) and np.isclose(E.port_ret(W2, rx2, ri, 0.0005)[1], 0.0995))
k_idx = np.arange(20, 200)
unit = np.full(len(k_idx), -1)
Sg = np.zeros(0)
D_, S_, _ = E.decision_states(base, 0.15)
k_, unit_, w_ = E.eval_map(len(base["P"]), D_, S_)
C = {"S": S_, "unit": unit_, "rx": np.zeros(len(k_)), "ri": np.zeros(len(k_))}
Wn = E.null_weights(C, np.random.default_rng(9), 50)
cal = True
for row in Wn:
    for j in np.nonzero(np.diff(row) != 0)[0] + 1:
        if unit_[j] == unit_[j - 1] and unit_[j] >= 0:
            cal = False
check("calendar: permuted states change only at decision-unit boundaries", cal)

print("FAILED:" if FAILS else "ALL R3 GATE TESTS PASSED", FAILS if FAILS else "", flush=True)
sys.exit(1 if FAILS else 0)
