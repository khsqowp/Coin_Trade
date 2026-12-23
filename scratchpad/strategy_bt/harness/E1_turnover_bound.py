# E1 descriptive turnover bound for F_regime, from stored D1 cell totals only (no data read, no new trials).
# net(c, s) = net_tot + c*(gross_tot - net_tot) - (1-c)*T*s/1e4 ; T = turn_day*nd (equity-units traded)
# c = fraction of turnover removed (linear interpolation between exact with-fee anchor c=0 and no-fee anchor c=1)
# s = extra spread+slippage bp per unit traded (not in engine)
import glob, json, sys
import numpy as np, pandas as pd
D = "/home/noroot/CODE/Coin_Trade/trading_data/cache/d1_diag"
cols = ["cell_id","fam","L","h","subset","nd","net_tot","fee_tot","gross_tot","turn_day","mean_abs_expo"]
df = pd.concat([pd.read_csv(f, usecols=cols) for f in sorted(glob.glob(D + "/D1_cells_*.csv"))], ignore_index=True)
assert df.cell_id.is_unique
F = df[df.fam == "F_regime"].copy()
F["T"] = -F.fee_tot / 7e-4  # engine taker 7bp per unit traded; turn_day*nd gives about half this (see fee_per_unit_bp_turnday)
F["T_turnday"] = F.turn_day * F.nd
F["fee_per_unit_bp_turnday"] = -F.fee_tot / F["T_turnday"] * 1e4
out = {"n_F_cells": int(len(F)), "n_all_cells": int(len(df))}
out["fee_per_unit_bp_turnday_median"] = float(F.fee_per_unit_bp_turnday.median())
out["gross_pos_share"] = float((F.gross_tot > 0).mean())
out["gross_median"] = float(F.gross_tot.median())
out["net_median"] = float(F.net_tot.median())
out["net_pos_share"] = float((F.net_tot > 0).mean())
sc = {}
for c in [0.0, 0.5, 0.75, 0.9, 1.0]:
    for s in [0.0, 5.0]:
        n = F.net_tot + c * (F.gross_tot - F.net_tot) - (1 - c) * F["T"] * s / 1e4
        key = f"c{c}_s{s}"
        sc[key] = dict(median=float(n.median()), pos_share=float((n > 0).mean()),
                       pos_share_among_gross_pos=float((n[F.gross_tot > 0] > 0).mean()),
                       best=float(n.max()), n_pos=int((n > 0).sum()))
out["scenarios"] = sc
# minimal turnover cut making each gross-positive cell net positive (s=0), linear model
g = F[(F.gross_tot > 0) & (F.net_tot <= 0)]
cstar = -g.net_tot / (g.gross_tot - g.net_tot)
out["cstar_gross_pos_net_neg"] = dict(n=int(len(g)), median=float(cstar.median()),
    share_le_0_5=float((cstar <= 0.5).mean()), share_le_0_9=float((cstar <= 0.9).mean()), share_gt_1=float((cstar > 1).mean()))
# power screen: daily strategy sd approx mean_abs_expo * sigma_bench (sigma_bench ASSUMED 2.4%/day from D1 daily quantiles)
SIG_B, NDAYS = 0.024, 26
sd = F.mean_abs_expo.clip(lower=1e-9) * SIG_B
mde = 2.8 * sd * np.sqrt(NDAYS)
out["power_screen"] = dict(sigma_bench_assumed=SIG_B, ndays=NDAYS,
    mde_total_median=float(mde.median()), mde_total_min=float(mde.min()),
    n_cells_gross_ge_mde=int((F.gross_tot >= mde).sum()),
    share_gross_ge_mde=float((F.gross_tot >= mde).mean()),
    best_gross=float(F.gross_tot.max()))
json.dump(out, sys.stdout, indent=1)
