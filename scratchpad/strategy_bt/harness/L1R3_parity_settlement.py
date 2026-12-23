#!/usr/bin/env python3
"""L1R3 A4 FIX-1: funding parity on settlement minutes only (00/08/16 UTC), offset -1 (rate of row t0-1),
plus the all-minute comparison for explanation. Overlap 2026-11-01..11-11 UTC, DEV-only inputs."""
import sys, json, numpy as np, pandas as pd
SRC, PANEL, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
S0 = 1793145600000; MIN = 60000
p = np.load(PANEL, allow_pickle=True)
syms = [x[:-4] if x.endswith("USDT") else x for x in p["symbols"]]
g = pd.read_parquet(SRC + "/funding/funding_minute_grid.parquet")
G = S0 + MIN * np.arange(34 * 1440)
fr = g.pivot(index="minute_open_ms", columns="symbol", values="last_funding_rate").reindex(index=G, columns=syms).values
pf = p["funding"]
A = int((np.datetime64("2026-11-01") - np.datetime64("2026-10-28")) / np.timedelta64(1, "m"))
B = int((np.datetime64("2026-11-12") - np.datetime64("2026-10-28")) / np.timedelta64(1, "m"))
T = np.arange(0, 34 * 1440 - 62, 480)
sel = T[(T >= A) & (T < B)]
out = dict(window="2026-11-01..2026-11-11 UTC", settlement_minutes=len(sel))
for off in (-1, 0):
    m = fr[sel + off]; t = pf[sel]; both = np.isfinite(m) & np.isfinite(t)
    out[f"settlement_offset_{off}"] = dict(both=int(both.sum()), mismatch=int((both & ~np.isclose(m, t, rtol=0, atol=1e-12)).sum()))
m = fr[A:B - 1]; t = pf[A:B - 1]
nz = np.isfinite(m) & np.isfinite(t)
out["all_minute_offset_-1"] = dict(both=int(nz.sum()), mismatch=int((nz & ~np.isclose(m, t, rtol=0, atol=1e-12)).sum()),
                                   panel_nonzero_frac=float(np.mean(t[nz] != 0)), panel_nonzero_at_settlement=int(np.sum(pf[sel] != 0)))
json.dump(out, open(OUT, "w"), indent=1)
print(json.dumps(out))
