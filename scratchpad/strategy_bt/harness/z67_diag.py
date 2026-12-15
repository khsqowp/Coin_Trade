"""Diagnostic (not a result): bootstrap centring check for top cells, 300 paths per era."""
import numpy as np
import z67_run as z

panel, cols = z.load_panel()
names = z.CELL_NAMES
idx_top = [names.index("T200|c1.0|MOM1_L12|VT0.1"), names.index("FREE|c0.0|MOM1_L12|VT0.1")]
for ei, era in enumerate(z.ERAS):
    lo, hi = z.ERAS[era]
    p = panel[(panel.index >= lo) & (panel.index <= hi)]
    rm, rf, R = p["rm"].to_numpy(), p["rf"].to_numpy(), p[cols].to_numpy()
    obs = z.path_dS(rm, rf, R)
    rng = np.random.default_rng(z.SEED + 1000 + ei)
    boots = np.array([z.path_dS(rm[i], rf[i], R[i]) for i in (z.stationary_idx(len(rm), rng) for _ in range(300))])
    for ci in idx_top:
        b = boots[:, ci]
        print(era, names[ci], "obs", round(obs[ci], 3), "boot mean", round(b.mean(), 3), "boot sd", round(b.std(), 3), "q05", round(np.quantile(b, 0.05), 3), "q95", round(np.quantile(b, 0.95), 3), flush=True)
