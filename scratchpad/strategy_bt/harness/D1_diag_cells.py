"""D1 descriptive diagnostics on T2 DEV (post-hoc, DEV slice only; the loader refuses CONFIRM rows).

Recomputes every cell of the T2 grid with cost components switched off, using the engine's own sleeve
formula (t2_core.bar_returns_full) split into per-symbol columns. Per-symbol sleeve contributions are linear in
the subset mask (fee term |dP| is per sleeve), so every subset of a group is one matrix product.
Each subset result is checked against the engine (bar-level max abs diff, first and last subset per L).
DESCRIPTIVE ONLY: no thresholds, no pass/fail, no new grid, no new hypothesis.

Usage: D1_diag_cells.py OUT_DIR [--start G0] [--stop G1] [--workers W]
"""
import argparse
import csv
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

HARNESS = Path("/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness")
sys.path.insert(0, str(HARNESS))
import t2_core as C  # noqa: E402
import t2_grid as G  # noqa: E402
from t2_worker import build_segments  # noqa: E402

PANEL = "/home/noroot/CODE/Coin_Trade/trading_data/cache/t2_20261216/job_t2/inputs/t2_panel_dev_1m.npz"
UP_T, DN_T = 0.01, -0.01  # daily benchmark regime labels (descriptive only)
_SEGS = None
_GROUPS = None

FIELDS = ["cell_id", "fam", "L", "h", "subset", "nd", "net_tot", "fee_tot", "gross_tot", "lag0_tot", "bench_tot",
          "mean_expo", "mean_abs_expo", "turn_day", "drift_day", "n_up", "n_dn", "n_side",
          "up_net", "up_gross", "up_bench", "dn_net", "dn_gross", "dn_bench", "sd_net", "sd_gross", "sd_bench",
          "max_abs_diff_vs_engine"]


def _init(path):
    global _SEGS, _GROUPS
    _SEGS = build_segments(path)
    _GROUPS = G.groups()


def comp_cols(w, p, fee_on, fund_on, lag=1):
    """Engine sleeve formula, returned per symbol column (T x S). lag 0 is look-ahead, diagnostic only."""
    o, c, f = p["open"], p["close"], p["funding"]
    S = o.shape[1]
    ex = np.vstack([np.zeros((1, S)), w[:-1]]) if lag == 1 else w.copy()
    P = ex / S
    Hh = np.vstack([np.zeros((1, S)), P[:-1]])
    prev_c = np.vstack([c[:1], c[:-1]])
    gap = o / prev_c - 1.0
    gap[0] = 0.0
    intra = c / o - 1.0
    sl = Hh * gap + P * intra - np.abs(P - Hh) * C.PERP_FEE * fee_on - P * f * fund_on
    return sl, P, np.abs(P - Hh), np.abs(P * intra + Hh * gap)


def daily_matrix(R, offs):
    return np.stack([np.prod(1.0 + R[o:o + C.MIN_PER_DAY], axis=0) - 1.0 for o in offs])


def group_rows(i, g):
    subs = G.subsets_for(g)
    substr = ["-".join(str(x) for x in s) for s in subs]
    M = np.array([G.mask_for(s) for s in subs])  # (n, 6)
    n = len(subs)
    sig = [G.unit_signal(C.features(sg["panel"]), g) for sg in _SEGS]
    bdd = np.concatenate([sg["bench"] for sg in _SEGS])
    up, dn = bdd > UP_T, bdd < DN_T
    side = ~(up | dn)
    bench_tot = float(np.prod(1 + bdd) - 1)
    recs = []
    worst = 0.0
    for L in G.LEVERAGE:
        acc = {k: [] for k in ("net", "fee", "gross", "l0")}
        expo = np.zeros(n)
        absx = np.zeros(n)
        dP = np.zeros(n)
        dR = np.zeros(n)
        nbars = 0
        for sg, s in zip(_SEGS, sig):
            p = sg["panel"]
            w = L * s
            sl_n, P, dPc, drc = comp_cols(w, p, 1, 1)
            sl_f = comp_cols(w, p, 1, 0)[0]
            sl_g = comp_cols(w, p, 0, 0)[0]
            sl_0 = comp_cols(w, p, 0, 0, lag=0)[0]
            offs = sg["offsets"]
            acc["net"].append(daily_matrix(sl_n @ M.T, offs))
            acc["fee"].append(daily_matrix(sl_f @ M.T, offs))
            acc["gross"].append(daily_matrix(sl_g @ M.T, offs))
            acc["l0"].append(daily_matrix(sl_0 @ M.T, offs))
            expo += P.sum(0) @ M.T
            absx += np.abs(P).sum(0) @ M.T
            dP += dPc.sum(0) @ M.T
            dR += drc.sum(0) @ M.T
            nbars += len(P)
            for k in (0, n - 1):  # engine check on first and last subset of this L
                ref = C.bar_returns_full(G.cell_weights(s, L, subs[k]), p)[0]
                worst = max(worst, float(np.max(np.abs(sl_n @ M[k] - ref))))
        sdn, sdf, sdg, sd0 = (np.concatenate(acc[k]) for k in ("net", "fee", "gross", "l0"))
        nd = len(bdd)
        tot = lambda x: np.prod(1 + x, axis=0) - 1  # noqa: E731
        net_t, fee_t, gr_t, l0_t = tot(sdn), tot(sdf), tot(sdg), tot(sd0)
        for k in range(n):
            recs.append(dict(
                cell_id=f"g{i}-L{L}-s{substr[k]}", fam=g["fam"], L=L, h=g["h"],
                subset=substr[k], nd=nd,
                net_tot=float(net_t[k]), fee_tot=float(fee_t[k]), gross_tot=float(gr_t[k]),
                lag0_tot=float(l0_t[k]), bench_tot=bench_tot,
                mean_expo=float(expo[k] / max(nbars, 1)), mean_abs_expo=float(absx[k] / max(nbars, 1)),
                turn_day=float(dP[k] / nd), drift_day=float(dR[k] / nd),
                n_up=int(up.sum()), n_dn=int(dn.sum()), n_side=int(side.sum()),
                up_net=float(sdn[up, k].sum()), up_gross=float(sdg[up, k].sum()), up_bench=float(bdd[up].sum()),
                dn_net=float(sdn[dn, k].sum()), dn_gross=float(sdg[dn, k].sum()), dn_bench=float(bdd[dn].sum()),
                sd_net=float(sdn[side, k].sum()), sd_gross=float(sdg[side, k].sum()),
                sd_bench=float(bdd[side].sum()), max_abs_diff_vs_engine=worst))
    return recs


def _run(i):
    return group_rows(i, _GROUPS[i])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--stop", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    _init(PANEL)
    stop = a.stop or len(_GROUPS)
    idx = list(range(a.start, min(stop, len(_GROUPS))))
    t0 = time.time()
    n = 0
    worst = 0.0
    with open(out / f"D1_cells_{a.start}_{stop}.csv", "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=FIELDS)
        wr.writeheader()
        with Pool(a.workers, initializer=_init, initargs=(PANEL,)) as pool:
            for recs in pool.imap_unordered(_run, idx, chunksize=4):
                for r in recs:
                    wr.writerow(r)
                    n += 1
                    worst = max(worst, r["max_abs_diff_vs_engine"])
    meta = dict(start=a.start, stop=stop, groups=len(idx), cells=n, seconds=round(time.time() - t0, 1),
                max_abs_diff_vs_engine=worst, up_thr=UP_T, dn_thr=DN_T, DESCRIPTIVE_ONLY=True)
    (out / f"D1_cells_{a.start}_{stop}_meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta), flush=True)


if __name__ == "__main__":
    main()
