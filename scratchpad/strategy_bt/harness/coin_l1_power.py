"""Oracle power curve diagnostic (synthetic only). Reports Holm<=0.05 hit rate of the planted cell per drift size."""
import sys

import numpy as np

import coin_l1_core as C
import coin_l1_run as R
import coin_l1_test as T


def main(seeds=30):
    k0, k2 = 220, 220 + (1400 - 220) // 2
    cl = C.cells()
    for mu in (0.0015, 0.003, 0.005):
        hits = 0
        for s in range(seeds):
            S = T.synth(1000 + s, planted=True, mu=mu)
            S["lab"] = C.labels(S["close"][:, 0])
            rows = R.evaluate(S, k0, k2, cl)
            hits += next(r for r in rows if r["cell"] == "H4_Lb2.0_Lr0.0")["p_holm"] <= 0.05
        print(f"mu={mu} hit_rate={hits / seeds:.2f} (n={seeds})", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
