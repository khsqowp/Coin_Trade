"""D1 descriptive summary of the cell decomposition (joins the T2 DEV cell table). DESCRIPTIVE ONLY."""
import glob
import json
from pathlib import Path

import numpy as np
import pandas as pd

D = Path("/home/noroot/CODE/Coin_Trade/trading_data/cache/d1_diag")
A = Path("/home/noroot/CODE/Coin_Trade/trading_data/cache/t2_20261216/analysis/t2_dev_cells_with_holm.csv")

d = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(str(D / "D1_cells_*_*.csv")))], ignore_index=True)
a = pd.read_csv(A)
m = d.merge(a[["cell_id", "t", "holm_p", "excess_mean", "strat_total", "bench_total", "trades", "params"]],
            on="cell_id", how="left")
res = {"rows_decomp": int(len(d)), "rows_joined_missing": int(m["holm_p"].isna().sum()),
       "unique_cell_ids": int(d.cell_id.nunique())}
res["max_abs_net_vs_csv_strat_total"] = float((m.net_tot - m.strat_total).abs().max())
res["max_abs_bench_vs_csv"] = float((m.bench_tot - m.bench_total).abs().max())
res["max_abs_diff_vs_engine_bar"] = float(d.max_abs_diff_vs_engine.max())
m["mode"] = m.params.str.extract(r'"mode": "(\w+)"')[0].fillna("n/a")
m["nsym"] = m.subset.str.count("-") + 1
m["fee_cost"] = m.fee_tot - m.gross_tot
m["fund_cost"] = m.net_tot - m.fee_tot
m["lag_gap"] = m.lag0_tot - m.gross_tot
m["never_in"] = m.mean_abs_expo <= 1e-12
m["sig"] = m.holm_p <= 0.05


def fam_table(x):
    return pd.Series(dict(
        cells=len(x), med_net=x.net_tot.median(), med_gross=x.gross_tot.median(), med_bench=x.bench_tot.median(),
        med_fee_cost=x.fee_cost.median(), med_fund_cost=x.fund_cost.median(), med_lag_gap=x.lag_gap.median(),
        share_net_neg=(x.net_tot < 0).mean(), share_gross_neg=(x.gross_tot < 0).mean(),
        share_flip_by_cost=((x.gross_tot > 0) & (x.net_tot < 0)).mean(),
        share_never_in_mkt=x.never_in.mean(), med_turn_day=x.turn_day.median(),
        med_mean_abs_expo=x.mean_abs_expo.median(), best_net=x.net_tot.max(), best_gross=x.gross_tot.max()))


fam = m.groupby("fam").apply(fam_table, include_groups=False)
fam_L = m.groupby(["fam", "L"]).apply(fam_table, include_groups=False)
res["family_table"] = fam.round(5).reset_index().to_dict("records")
fam_L.round(5).reset_index().to_csv(D / "D1_family_by_L.csv", index=False)
fam.round(5).reset_index().to_csv(D / "D1_family_summary.csv", index=False)

sig = m[m.sig]
res["sig_cells"] = int(len(sig))
res["sig_by_fam"] = sig.fam.value_counts().to_dict()
res["sig_by_L"] = {str(k): int(v) for k, v in sig.L.value_counts().sort_index().items()}
res["sig_by_mode"] = sig["mode"].value_counts().to_dict()
res["sig_median_mean_expo"] = float(sig.mean_expo.median())
res["sig_median_mean_abs_expo"] = float(sig.mean_abs_expo.median())
res["sig_share_expo_long"] = float((sig.mean_expo > 0).mean())
res["sig_share_expo_short"] = float((sig.mean_expo < 0).mean())
res["sig_median_t"] = float(sig.t.median())
res["sig_median_gross"] = float(sig.gross_tot.median())
res["sig_median_fee_cost"] = float(sig.fee_cost.median())
res["sig_median_fund_cost"] = float(sig.fund_cost.median())
res["sig_median_net"] = float(sig.net_tot.median())
res["sig_median_bench"] = float(sig.bench_tot.median())
res["sig_median_lag_gap_lookahead_diag"] = float(sig.lag_gap.median())
res["sig_share_gross_neg"] = float((sig.gross_tot < 0).mean())
res["sig_median_turn_day"] = float(sig.turn_day.median())
res["sig_corr_net_vs_bench"] = float(np.corrcoef(sig.net_tot, sig.bench_tot)[0, 1]) if len(sig) > 2 else None
reg = {}
for f, x in m.groupby("fam"):
    reg[f] = dict(up_med_net=float(x.up_net.median()), up_med_gross=float(x.up_gross.median()),
                  dn_med_net=float(x.dn_net.median()), dn_med_gross=float(x.dn_gross.median()),
                  side_med_net=float(x.sd_net.median()), side_med_gross=float(x.sd_gross.median()),
                  bench_up=float(x.up_bench.iloc[0]), bench_dn=float(x.dn_bench.iloc[0]),
                  bench_side=float(x.sd_bench.iloc[0]))
res["regime_sums_by_family_median_cell"] = reg
res["DESCRIPTIVE_ONLY"] = True
(D / "D1_analysis.json").write_text(json.dumps(res, indent=1, default=str, ensure_ascii=False))
print("ok", len(d))
