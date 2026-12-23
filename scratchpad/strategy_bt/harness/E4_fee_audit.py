"""E4 fee-accounting audit (post-hoc, DEV only, descriptive). Recomputes 20 T2/D1 cells from the engine on the DEV panel
and checks turn_day*nd vs traded notional, fee vs 7bp x traded, compounding, and net reproduction."""
import glob, json, sys
from pathlib import Path
import numpy as np, pandas as pd
HARN = "/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness"
sys.path.insert(0, HARN)
import t2_core as C  # noqa: E402
import t2_grid as G  # noqa: E402
from t2_worker import build_segments  # noqa: E402
ROOT = Path("/home/noroot/CODE/Coin_Trade/trading_data/cache")
PANEL = str(ROOT / "t2_20261216/job_t2/inputs/t2_panel_dev_1m.npz")
OUT = ROOT / "goal_20261223/E4_fee_audit"; OUT.mkdir(parents=True, exist_ok=True)
S = 6
df = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(str(ROOT / "d1_diag/D1_cells_*.csv")))], ignore_index=True)
df["gi"] = df.cell_id.str.extract(r"^g(\d+)-")[0].astype(int)
df["T_turn"] = df.turn_day * df.nd
df["drag_all"] = df.gross_tot - df.fee_tot  # compounded fee drag (both exclude funding)
# 20-cell stratified draw: family quota, L levels round-robin, seed fixed before any look at results
quota = {"A_trend": 5, "A2_dual": 3, "C_donch_vt": 3, "E_xs": 3, "F_regime": 4, "D_carry": 2}
rng = np.random.default_rng(20261223)
picks = []
for fam, k in quota.items():
    cand = df[(df.fam == fam) & (df.T_turn > 0)] if fam != "D_carry" else df[df.fam == fam]
    for j in range(k):
        Lv = [0.5, 1.0, 2.0, 3.0][j % 4]
        pool = cand[np.isclose(cand.L, Lv)]
        picks.append(pool.iloc[int(rng.integers(len(pool)))])
sel = pd.DataFrame(picks).reset_index(drop=True)
segs = build_segments(PANEL)
groups = G.groups()
sig_cache = {}
rows = []
for _, r in sel.iterrows():
    gi, L = int(r.gi), float(r.L)
    sub = tuple(int(x) for x in str(r.subset).split("-"))
    if gi not in sig_cache:
        sig_cache[gi] = [G.unit_signal(C.features(sg["panel"]), groups[gi]) for sg in segs]
    lin_tr = lin_fee = 0.0; liq = 0; d0, d1 = [], []
    for sg, s in zip(segs, sig_cache[gi]):
        w = G.cell_weights(s, L, sub)
        r1, lq = C.bar_returns_full(w, sg["panel"], 1, 1.0)
        r0, _ = C.bar_returns_full(w, sg["panel"], 1, 0.0)
        ex = np.vstack([np.zeros((1, S)), w[:-1]]); P = ex / S; H = np.vstack([np.zeros((1, S)), P[:-1]])
        lin_tr += float(np.abs(P - H).sum()); lin_fee += float((r0 - r1).sum()); liq += lq
        d0.append(C.daily_days(r0, sg["offsets"])); d1.append(C.daily_days(r1, sg["offsets"]))
    d0, d1 = np.concatenate(d0), np.concatenate(d1)
    tot0, tot1 = float(np.prod(1 + d0) - 1), float(np.prod(1 + d1) - 1)
    rows.append(dict(cell_id=r.cell_id, fam=r.fam, L=L, subset=r.subset, nd=int(r.nd),
                     T_turn_d1=float(r.T_turn), traded_rerun=lin_tr, factor_turn=float(r.T_turn / lin_tr) if lin_tr > 0 else np.nan,
                     fee_lin=lin_fee, fee_expected=C.PERP_FEE * lin_tr, ratio_fee_lin=lin_fee / (C.PERP_FEE * lin_tr) if lin_tr > 0 else np.nan,
                     drag_comp=tot0 - tot1, comp_over_lin=(tot0 - tot1) / lin_fee if lin_fee > 0 else np.nan,
                     E1_implied_T=-float(r.fee_tot) / C.PERP_FEE, E1_factor=(-float(r.fee_tot) / C.PERP_FEE) / lin_tr if lin_tr > 0 else np.nan,
                     net_rerun=tot1, net_d1=float(r.net_tot), net_diff=tot1 - float(r.net_tot),
                     gross_d1=float(r.gross_tot), liq=liq))
out = pd.DataFrame(rows)
out.to_csv(OUT / "E4_cells20.csv", index=False)
fam = df.groupby("fam").agg(n=("cell_id", "size"), gross_med=("gross_tot", "median"), net_med=("net_tot", "median"),
                            drag_med=("drag_all", "median"), net_pos_share=("net_tot", lambda x: float((x > 0).mean())),
                            turn_med=("turn_day", "median"))
fam["fees_dominate"] = [bool(d > abs(g)) for d, g in zip(fam.drag_med, fam.gross_med)]  # rule: median drag > |median gross|
fam.to_csv(OUT / "E4_family_summary.csv")
summ = dict(n_cells=len(out), max_abs_net_diff=float(out.net_diff.abs().max()),
            factor_turn_values=sorted(set(np.round(out.factor_turn, 6))),
            ratio_fee_lin_min=float(out.ratio_fee_lin.min()), ratio_fee_lin_max=float(out.ratio_fee_lin.max()),
            comp_over_lin_median=float(out.comp_over_lin.median()), liq_total=int(out.liq.sum()),
            D_carry_zero_turn_all=bool((df[df.fam == "D_carry"].T_turn == 0).all()))
print(json.dumps(summ, indent=1, default=str))
print(out[["cell_id", "L", "factor_turn", "ratio_fee_lin", "comp_over_lin", "E1_factor", "net_diff"]].round(4).to_string())
print(fam.round(4).to_string())
