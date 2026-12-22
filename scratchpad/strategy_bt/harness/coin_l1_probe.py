"""Synthetic-only probe: planted-cell Holm p across drift sizes, with the planted cell's raw p and Holm p printed."""
import sys

import numpy as np

import coin_l1_core as C
import coin_l1_run as R
import coin_l1_test as T


def main():
    k0, k2 = 220, 220 + (1400 - 220) // 2
    cl = C.cells()
    for mu in (0.005, 0.01):
        raw, holm_p = [], []
        for s in range(8):
            S = T.synth(1000 + s, planted=True, mu=mu)
            S["lab"] = C.labels(S["close"][:, 0])
            rows = R.evaluate(S, k0, k2, cl)
            r = next(x for x in rows if x["cell"] == "H4_Lb2.0_Lr0.0")
            raw.append(r["p_raw"])
            holm_p.append(r["p_holm"])
        print(f"mu={mu} planted raw p={np.round(raw, 3).tolist()} holm={np.round(holm_p, 3).tolist()}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
