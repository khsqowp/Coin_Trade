# E1 design-stage power screen (no data read): DEV 26 days and TRAIN daily panel ~1095 days (consumed, screen-level).
# Strategy daily sd ~ mean_abs_expo * sigma_bench (sigma_bench ASSUMED 2.4%/day). MDE on mean = 2.8*sd/sqrt(N), annualized x365.
import glob, json, sys
import numpy as np, pandas as pd
D = "/home/noroot/CODE/Coin_Trade/trading_data/cache/d1_diag"
df = pd.concat([pd.read_csv(f, usecols=["fam","mean_abs_expo","gross_tot"]) for f in sorted(glob.glob(D + "/D1_cells_*.csv"))], ignore_index=True)
F = df[df.fam == "F_regime"]
sd = F.mean_abs_expo.clip(lower=1e-9) * 0.024
out = {}
for name, N in [("DEV_26d", 26), ("TRAIN_daily_1095d", 1095)]:
    mde_day = 2.8 * sd / np.sqrt(N)
    out[name] = dict(mde_per_year_median=float(mde_day.median() * 365), mde_per_year_p10=float(mde_day.quantile(0.1) * 365),
                     median_mean_abs_expo=float(F.mean_abs_expo.median()))
out["F_gross_per_year_median_TRAIN_scaled"] = None
json.dump(out, sys.stdout, indent=1)
