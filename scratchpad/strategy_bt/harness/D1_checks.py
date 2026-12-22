"""D1 engine/data checks on the T2 DEV panel (descriptive; DEV slice only, loader refuses CONFIRM)."""
import json
import sys
from pathlib import Path

import numpy as np

HARNESS = Path("/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness")
sys.path.insert(0, str(HARNESS))
import t2_core as C  # noqa: E402
from t2_worker import build_segments  # noqa: E402

PANEL = "/home/noroot/CODE/Coin_Trade/trading_data/cache/t2_20261216/job_t2/inputs/t2_panel_dev_1m.npz"
segs = build_segments(PANEL)
out = {}

# (1) window and benchmark regime counts
bd_all = np.concatenate([sg["bench"] for sg in segs])
out["segments"] = len(segs)
out["segment_bars"] = [int(sg["panel"]["ts"].shape[0]) for sg in segs]
out["complete_days"] = int(len(bd_all))
out["bench_total"] = float(np.prod(1 + bd_all) - 1)
out["bench_day_quantiles"] = [float(x) for x in np.quantile(bd_all, [0.05, 0.25, 0.5, 0.75, 0.95])]
out["days_up_gt1pct"] = int((bd_all > 0.01).sum())
out["days_dn_lt_minus1pct"] = int((bd_all < -0.01).sum())
out["days_side"] = int(((bd_all >= -0.01) & (bd_all <= 0.01)).sum())

# (2) funding: nonzero settlement bars and rates
fund_nz = np.concatenate([(sg["panel"]["funding"] != 0).sum(0) for sg in segs])
fund_val = np.concatenate([sg["panel"]["funding"][sg["panel"]["funding"] != 0] for sg in segs])
out["funding_nonzero_bars_total"] = int(fund_nz.sum())
out["funding_rate_mean"] = float(fund_val.mean()) if fund_val.size else None
out["funding_rate_abs_p50"] = float(np.median(np.abs(fund_val))) if fund_val.size else None
out["funding_rate_abs_max"] = float(np.max(np.abs(fund_val))) if fund_val.size else None
out["funding_sum_per_symbol_mean"] = float(np.mean(np.concatenate([sg["panel"]["funding"].sum(0) for sg in segs])))

# (3) drift-rebalance check: constant all-long exposure L=3 (per segment), engine vs static notional
def comp_gross(w, p):
    o, c = p["open"], p["close"]
    S = o.shape[1]
    ex = np.vstack([np.zeros((1, S)), w[:-1]])
    P = ex / S
    Hh = np.vstack([np.zeros((1, S)), P[:-1]])
    prev_c = np.vstack([c[:1], c[:-1]])
    gap = o / prev_c - 1.0
    gap[0] = 0.0
    intra = c / o - 1.0
    return (Hh * gap + P * intra).sum(1), np.abs(P * intra + Hh * gap).sum()

eng_tot, stat_tot, drift_turn, bars = 1.0, 1.0, 0.0, 0
for sg in segs:
    p = sg["panel"]
    T = len(p["ts"])
    w = np.full((T, 6), 3.0)
    r_g, dr = comp_gross(w, p)
    eng_tot *= float(np.prod(1 + C.daily_days(r_g, sg["offsets"]) * 0 + 0) if False else 1.0)
    days_eng = C.daily_days(r_g, sg["offsets"])
    eng_tot *= float(np.prod(1 + days_eng))
    # static notional: 0.5 of equity per symbol fixed at segment open, no rebalancing, gross of fees/funding
    c = p["close"]
    seg_ret = (0.5 * (c / c[0] - 1.0)).sum(1)  # cumulative return on equity at each bar, gross
    end = seg_ret[-1] if False else float(seg_ret[-1])
    stat_tot *= (1.0 + end)
    drift_turn += float(dr)
    bars += T
ndays = len(bd_all)
out["L3_allLong_gross_engine_total"] = eng_tot - 1.0
out["L3_allLong_gross_static_notional_total"] = stat_tot - 1.0
out["L3_allLong_implicit_drift_turnover_per_day"] = drift_turn / ndays
out["L3_allLong_drift_cost_if_7bp_per_day"] = drift_turn / ndays * C.PERP_FEE
out["L3_allLong_drift_cost_if_7bp_total_compounded_approx"] = float(np.exp(-drift_turn * C.PERP_FEE) - 1.0)
out["DESCRIPTIVE_ONLY"] = True
print(json.dumps(out, indent=1, ensure_ascii=False), flush=True)
