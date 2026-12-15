"""Z71 data-quality diagnostic (descriptive only, no strategy outputs). Gates are not changed here."""
import json
import os

import numpy as np
import pandas as pd

import z71_run as z

b = z.build()
ks = pd.Series(pd.DatetimeIndex(b["ks_index"]))
gaps = ks.diff().dt.days
big = ks[gaps > 10]
gap_info = [{"after": str(ks[i - 1].date()), "before": str(ks[i].date()), "days": int(gaps[i])} for i in big.index]
px_parts = []
for label in ("current", "delisted"):
    f = z.read_parquet("daily_stocks_" + label, ["code", "date", "open", "close", "volume"], [("date", "<=", z.CUT)])
    f["code"] = f.code.astype(str)
    f["src"] = label
    px_parts.append(f)
px = pd.concat(px_parts, ignore_index=True)
px["date"] = pd.to_datetime(px.date)
px = px[px.date >= z.START].copy()
px["bad"] = ~((px.volume > 0) & (px.close > 0) & (px.open > 0))
px["year"] = px.date.dt.year
bad_by = px.groupby(["year", "src"]).bad.agg(["mean", "size"]).reset_index()
bad_by_year = {f"{int(r.year)}_{r.src}": {"bad_share": round(float(r["mean"]), 4), "rows": int(r["size"])} for _, r in bad_by.iterrows()}
zero_vol_share = float((px.volume <= 0).mean())
nan_price_share = float(px.close.isna().mean())
per_year_codes = px[~px.bad].groupby("year").code.nunique().to_dict()
dec = b["dec"]
counts = [int(b["E"][t].sum()) for t in b["dpos"]]
below = [(str(d.date()), c) for d, c in zip(dec, counts) if c < 100]
by_year = {}
for d, c in zip(dec, counts):
    by_year.setdefault(d.year, []).append(c)
by_year_min = {int(y): {"min": int(min(v)), "median": float(np.median(v)), "max": int(max(v))} for y, v in by_year.items()}
out = dict(ks11_gaps_over_10_days=gap_info, bad_bar_share_by_year_and_file=bad_by_year,
           zero_or_nonpositive_volume_share=zero_vol_share, missing_close_share=nan_price_share,
           distinct_good_codes_per_year=per_year_codes, eligible_per_decision_month_by_year=by_year_min,
           months_below_100=below, n_decision_months=len(dec))
json.dump(out, open(os.path.join(z.ROOT, "Z71_dq_diag_20261215.json"), "w"), indent=1, default=float, ensure_ascii=False)
print(json.dumps(out, default=float, ensure_ascii=False)[:6000])
