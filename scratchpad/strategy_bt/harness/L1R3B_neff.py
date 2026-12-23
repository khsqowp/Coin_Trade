#!/usr/bin/env python3
"""L1R3B steps 1-2 (counts only, no returns). Inputs: spot_dev.parquet (L1R3B_build_spot.py) and perp bars from dev_source.tar.
Event = |log(perp_close/spot_close) - per-symbol DEV median| > 10 bp at minute t0, both bars present, and the 60m window
bars t0+1 .. t0+61 (perp open/close) present. Burst rule (fixed before any count): events of ALL symbols pooled, sorted by minute;
a new cluster starts when the gap to the previous event is > 60 min. Sensitivity (secondary): per-symbol gap>60, pooled gap 15 and 120."""
import os, json, sys
import numpy as np, pandas as pd
OUT = os.environ["OUT"]
S0 = 1793145600000; MIN = 60000; M = 34 * 1440
SY = ["BNB", "BTC", "DOGE", "ETH", "SOL", "XRP"]
assert pd.Timestamp(S0, unit="ms", tz="UTC").isoformat().startswith("2026-10-28T00:00")
def arr(df, col):
    d = {}
    for s in SY:
        a = np.full(M, np.nan); x = df[df.symbol == s].drop_duplicates("bar_open_ms")
        a[((x.bar_open_ms.values - S0) // MIN).astype(int)] = x[col].values; d[s] = a
    return d
perp = pd.read_parquet(OUT + "/bars/1m/crypto_perp.parquet"); spot = pd.read_parquet(OUT + "/spot_dev.parquet")
assert perp.bar_open_ms.max() < S0 + M * MIN and spot.bar_open_ms.max() < S0 + M * MIN
print("max ts perp", pd.Timestamp(perp.bar_open_ms.max(), unit="ms", tz="UTC"), "spot", pd.Timestamp(spot.bar_open_ms.max(), unit="ms", tz="UTC"))
pc, po, sc = arr(perp, "close"), arr(perp, "open"), arr(spot, "close")
res = dict(coverage={}, gaps={})
day = np.arange(M) // 1440
for s in SY:
    ok = np.isfinite(sc[s])
    res["coverage"][s] = [int(ok[day == d].sum()) for d in range(34)]
    miss = np.flatnonzero(~ok); runs = []
    if len(miss):
        br = np.flatnonzero(np.diff(miss) > 1) + 1
        for g in np.split(miss, br):
            runs.append([pd.Timestamp(S0 + int(g[0]) * MIN, unit="ms", tz="UTC").strftime("%m-%d %H:%M"), len(g)])
    res["gaps"][s] = [r for r in runs if r[1] >= 10]; res["gaps"][s + "_n_runs"] = len(runs); res["gaps"][s + "_missing_min"] = int(len(miss))
H = 60
ev = []; counts = {}
for s in SY:
    b = np.log(pc[s] / sc[s]); med = np.nanmedian(b); z = (b - med) * 1e4
    t = np.arange(M)
    cand = np.isfinite(z) & (np.abs(z) > 10)
    win = np.zeros(M, bool); win[: M - H - 2] = np.isfinite(po[s][1:M - H - 1]) & np.isfinite(po[s][1 + H:M - 1])  # entry open t0+1, exit open t0+1+H
    counts[s] = dict(median_bp=float(med * 1e4), minutes_valid=int(np.isfinite(z).sum()), ev_all=int(cand.sum()), ev_with_window=int((cand & win).sum()),
                     ev_gt5=int((np.isfinite(z) & (np.abs(z) > 5)).sum()), ev_gt25=int((cand & (np.abs(z) > 25)).sum()))
    for m in np.flatnonzero(cand & win): ev.append((int(m), s))
ev = pd.DataFrame(ev, columns=["m", "sym"]).sort_values("m").reset_index(drop=True)
def clusters(e, gap): return int((e.m.diff().fillna(1e9) > gap).sum()) if len(e) else 0
out = dict(counts=counts, n_events=len(ev), n_events_all=sum(c["ev_all"] for c in counts.values()))
out["K_pooled_gap60"] = clusters(ev, 60); out["K_pooled_gap15"] = clusters(ev, 15); out["K_pooled_gap120"] = clusters(ev, 120)
out["K_persym_gap60"] = sum(clusters(ev[ev.sym == s], 60) for s in SY)
cl = (ev.m.diff().fillna(1e9) > 60).cumsum(); sz = ev.groupby(cl).size()
out["cluster_size"] = dict(median=float(sz.median()), mean=float(sz.mean()), max=int(sz.max()), singletons=int((sz == 1).sum()))
out["events_by_sym"] = ev.groupby("sym").size().to_dict()
out["events_by_day"] = ev.groupby(ev.m // 1440).size().reindex(range(34), fill_value=0).tolist()
SIG, COST = 104.5, 12.0
for k in ("K_pooled_gap60", "K_persym_gap60", "K_pooled_gap15", "K_pooled_gap120"):
    out["MDE_" + k] = 2.8 * SIG / np.sqrt(max(out[k], 1))
out["MDE_iid_n"] = 2.8 * SIG / np.sqrt(max(len(ev), 1)); out["K_needed_for_MDE_lt_12"] = int(np.ceil((2.8 * SIG / COST) ** 2))
json.dump({**res, **out}, open(OUT + "/l1r3b_neff.json", "w"), indent=1, default=str)
print(json.dumps(out, indent=1, default=str)); print(json.dumps(res["gaps"], default=str)); print("coverage min/day", {s: min(v) for s, v in res["coverage"].items()})
