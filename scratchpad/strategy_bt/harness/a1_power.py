"""A1 synthetic power study (no real data). MDE per design = smallest planted mean (per day, after costs)
with >=80% recovery by a cluster (block) bootstrap test, one-sided alpha 0.05. Null false-pass at mu=0.

Designs:
  X  pooled paired-excess claim: 6 symbols x 1749 days, cross-symbol correlation rho=0.7, daily sd of paired
     excess d = 2.5% (BTC-vol calibrated, declared assumption). Test: mean of d over all symbol-days,
     cluster block bootstrap (60-day blocks, all symbols jointly).
  C  delta-neutral carry sleeve (BTC, E2 only): 1095 days, daily net sd 0.20% (declared assumption).
     Test: mean net daily return > 0, block bootstrap (60-day blocks).
"""
import json
import os
import sys

import numpy as np

BLOCK = 60
ALPHA = 0.05
B = 500
SIMS = 200
MUS = [0.0, 0.0002, 0.0005, 0.001, 0.0015, 0.002]
PLAUSIBLE_MU = 0.0003  # 0.03%/day ~ 11%/yr after costs: upper bound of plausible real excess / carry


def block_idx(T, B, rng, block=BLOCK):
    nb = int(np.ceil(T / block))
    starts = rng.integers(0, T - block + 1, (B, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(B, -1)[:, :T]
    return idx


def p_mean_gt0(x, rng, B=B):
    """x: (T,) or (T,S) daily values; cluster bootstrap over time blocks (all symbols together)."""
    T = x.shape[0]
    xm = x.mean(axis=1) if x.ndim == 2 else x
    idx = block_idx(T, B, rng)
    means = xm[idx].mean(axis=1)
    return float(np.mean(means <= 0))


def sim_X(mu, rng, T=1749, S=6, rho=0.7, sd=0.025):
    common = rng.standard_normal((T, 1))
    idio = rng.standard_normal((T, S))
    eps = sd * (np.sqrt(rho) * common + np.sqrt(1 - rho) * idio)
    return mu + eps


def sim_C(mu, rng, T=1095, sd=0.002):
    return mu + sd * rng.standard_normal(T)


def power(sim, mu, seed):
    rng = np.random.default_rng(seed)
    hits = 0
    for _ in range(SIMS):
        x = sim(mu, rng)
        hits += p_mean_gt0(x, rng) <= ALPHA
    return hits / SIMS


def main():
    out = {}
    for name, sim in [("X_pooled_paired", sim_X), ("C_carry_sleeve", sim_C)]:
        rows = {}
        for mu in MUS:
            rows[mu] = power(sim, mu, seed=int(mu * 1e6) + 17)
            print(f"{name} mu={mu:.4f} power={rows[mu]:.3f}", flush=True)
        mde = next((m for m in MUS[1:] if rows[m] >= 0.80), None)
        out[name] = {"power_by_mu": {str(k): v for k, v in rows.items()}, "false_pass_at_0": rows[0.0],
                     "MDE_per_day": mde, "plausible_mu_per_day": PLAUSIBLE_MU,
                     "passes_synthetic_gate": bool(mde is not None and mde <= PLAUSIBLE_MU and rows[0.0] <= 0.10)}
    path = os.path.join(os.environ.get("TRADING_DATA_DIR", "/tmp"), "L1A1_power_20261222.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
