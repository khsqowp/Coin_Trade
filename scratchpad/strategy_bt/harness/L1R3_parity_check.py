#!/usr/bin/env python3
"""L1R3 A4 parity: rebuilt DEV-only source vs existing T2 DEV panel, overlap 2026-11-01..11-11 UTC only.
Reads the T2 panel (DEV-only, built 2026-12-16) and the rebuilt files. Does not read any file beyond 11-30."""
import sys, json, numpy as np, pandas as pd
SRC, PANEL, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
S0 = 1793145600000; MIN = 60000
A = int((np.datetime64("2026-11-01") - np.datetime64("2026-10-28")) / np.timedelta64(1, "m"))
B = int((np.datetime64("2026-11-12") - np.datetime64("2026-10-28")) / np.timedelta64(1, "m"))
p = np.load(PANEL, allow_pickle=True)
ts = p["ts"]; syms = [x[:-4] if x.endswith("USDT") else x for x in p["symbols"]]; assert ts[0] == S0 and ts[1] - ts[0] == MIN, (ts[0], ts[1])
perp = pd.read_parquet(SRC + "/bars/1m/crypto_perp.parquet")
grid = pd.read_parquet(SRC + "/funding/funding_minute_grid.parquet")
res = dict(panel_symbols=syms, window="2026-11-01..2026-11-11 UTC", minutes=B - A)
GRID = S0 + MIN * np.arange(34 * 1440)
def piv(df, col):
    return df.pivot(index="bar_open_ms", columns="symbol", values=col).reindex(index=GRID, columns=syms)
po, pc = piv(perp, "open"), piv(perp, "close")
for name, mine, theirs in [("perp_open", po, p["open"]), ("perp_close", pc, p["close"])]:
    m = mine.values[A:B]; t = theirs[A:B]
    both = np.isfinite(m) & np.isfinite(t)
    res[name] = dict(both=int(both.sum()), mine_only=int((np.isfinite(m) & ~np.isfinite(t)).sum()),
                     panel_only=int((~np.isfinite(m) & np.isfinite(t)).sum()),
                     mismatch=int((both & (m != t)).sum()), max_abs_diff=float(np.nanmax(np.abs(m - t))) if both.any() else None)
try:
    spot = pd.read_parquet(SRC + "/spot_parity.parquet")
    sc = piv(spot, "close")
    S_B = int((np.datetime64("2026-11-03") - np.datetime64("2026-10-28")) / np.timedelta64(1, "m"))
    m = sc.values[A:S_B]; t = p["spot_close"][A:S_B]
    both = np.isfinite(m) & np.isfinite(t)
    res["spot_close_1101_1102"] = dict(both=int(both.sum()), mismatch=int((both & (m != t)).sum()),
                                       max_abs_diff=float(np.nanmax(np.abs(m - t))) if both.any() else None)
except FileNotFoundError:
    res["spot_close_1101_1102"] = "no spot parity file"
fr = grid.pivot(index="minute_open_ms", columns="symbol", values="last_funding_rate").reindex(index=GRID, columns=syms).values
pf = p["funding"]
best = {}
for off in (-1, 0, 1):
    m = np.roll(fr, -off, axis=0)[A:B]; t = pf[A:B]
    both = np.isfinite(m) & np.isfinite(t)
    best[str(off)] = dict(both=int(both.sum()), mismatch=int((both & ~np.isclose(m, t, rtol=0, atol=1e-12)).sum()))
res["funding_offset_check"] = best
json.dump(res, open(OUT, "w"), indent=1, default=str)
print(json.dumps(res, default=str)[:1500])
