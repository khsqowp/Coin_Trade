"""Diagnostic (not a result): centering of Null A and Null B for the top cells, B=400 per era."""
import numpy as np
import z68_run as q
import z67_run as z

panel, cols = z.load_panel()
names = z.CELL_NAMES
pick = [names.index("T200DD|c1.0|MOM1_L12|VT0.15"), names.index("FREE|c0.0|MOM1_L12|VT0.1")]
for ei, era in enumerate(q.ERAS):
    lo, hi = z.ERAS[era]
    p = panel[(panel.index >= lo) & (panel.index <= hi)]
    d, rm, rf, R = p.index, p["rm"].to_numpy(), p["rf"].to_numpy(), p[cols].to_numpy()
    sig = z.month_end_idx(d)
    A = np.column_stack([R, rf])
    SW, E, F = z.targets(rm, rf, R, sig)
    TW = z.cell_targets(SW, E, F)
    obs = q.dS_block(A, TW, sig, rm, rf, q.COST6)
    nA = q.null_shift(A, TW, sig, rm, rf, 400, np.random.default_rng(7 + ei))
    nB = q.null_perm(A, SW, E, F, sig, rm, rf, 400, np.random.default_rng(107 + ei))
    for c in pick:
        b = nA[:, c]
        s = f"{era} {names[c]} obs {obs[c]:.3f} nullA mean {b.mean():.3f} sd {b.std():.3f} q95 {np.quantile(b,0.95):.3f}"
        if c < 128:
            k = int(np.nonzero(q.REG == c)[0][0])
            bb = nB[:, k]
            s += f" | nullB mean {bb.mean():.3f} sd {bb.std():.3f} q95 {np.quantile(bb,0.95):.3f}"
        print(s, flush=True)
