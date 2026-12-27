import sys, types; sys.modules.setdefault("lightgbm", types.ModuleType("lightgbm"))
"""Audit: why run.py and verify_result.py holdings differ on the AWS primary. Read-only: imports run.py, edits nothing."""
import sys, numpy as np
HERE = "/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/m6"
sys.path.insert(0, HERE)
import run as R
import verify_result as V
from scipy.stats import rankdata

NPZ = "/home/noroot/CODE/Coin_Trade/trading_data/cache/m6/panel.npz"
PP = "/home/noroot/CODE/Coin_Trade/trading_data/cache/m6/aws/primary_P.npy"
z = np.load(NPZ)
t = np.asarray(z["t"], np.int64); e45 = np.asarray(z["elig45"], bool); e100 = np.asarray(z["elig100"], bool)
px = np.asarray(z["px"], float); fund = np.asarray(z["fund"], float); sym = [str(s) for s in z["sym"]]
P = np.load(PP)
dr = np.flatnonzero(t % R.DAY == 0); dr = dr[dr + 6 < len(t)]; dr = dr[t[dr + 6] - t[dr] == R.DAY]
tr = dr[(t[dr] >= R.TEST_START) & (t[dr] + R.DAY < R.DATA_END)]
R.G["D"] = dict(tr=tr, e45=e45, e100=e100, t=t)
dates = t[tr]

# run.py as executed (float32 xrank, float32 nanmean)
S_run = R.day_signal(P, e45)
W_run = R.book(S_run, e45[tr], 10)
H_run = R.held(W_run)
# independent float64 path
S64 = V.signal(P.astype(np.float64), e45, tr)
W64, flat = V.book(S64, e45, tr)
H64 = V.held(W64)
# float32 emulation of the same arithmetic in the verifier (per-column rank cast to float32, nanmean in float32)
cols = np.stack([np.vstack([V.unit_rank(P[r, :, k].astype(np.float64), e45[r]) for k in range(6)]) for r in tr])
S32 = np.nanmean(cols.astype(np.float32), axis=1).astype(np.float64)
W32, _ = V.book(S32, e45, tr)

diff_days = np.flatnonzero(np.any(W_run != W64, axis=1))
print("A. days with any holding difference run.py vs float64:", len(diff_days), "of", len(tr))
print("B. float32 emulation reproduces run.py weights exactly:", bool(np.array_equal(W32, W_run)),
      "  days differing:", int(np.any(W32 != W_run, axis=1).sum()))
print("C. float64 vs float32 signal: max |diff|", float(np.nanmax(np.abs(S64 - S32))), "  pairs with different order on tie-free days:", None)

# near-tie check at the cut-offs (rank 10 from top and bottom)
gaps = []
for a in diff_days:
    v = np.flatnonzero(e45[tr[a]] & np.isfinite(S64[a])); s = np.sort(S64[a, v])[::-1]
    gaps.append(min(s[9] - s[10], s[-11] - s[-10]))
print("D. smallest float64 gap at the top-10 / bottom-10 cut on differing days: min %.3e median %.3e max %.3e"
      % (min(gaps), np.median(gaps), max(gaps)) if gaps else "D. no differing days")

rows = []
for a in diff_days:
    r = tr[a]
    up, dn = set(np.flatnonzero(W_run[a] > 0)), set(np.flatnonzero(W64[a] > 0))
    sh, sn = set(np.flatnonzero(W_run[a] < 0)), set(np.flatnonzero(W64[a] < 0))
    rows.append((int(t[r]), sorted(up - dn), sorted(dn - up), sorted(sh - sn), sorted(sn - sh)))
for row in rows[:8]:
    ts, lo_run, lo_64, sh_run, sh_64 = row
    print("  day", ts, "long only run:", [sym[i] for i in lo_run], " long only f64:", [sym[i] for i in lo_64],
          " short only run:", [sym[i] for i in sh_run], " short only f64:", [sym[i] for i in sh_64])
for a in diff_days[:3]:
    r = tr[a]
    v = np.flatnonzero(e45[r] & np.isfinite(S64[a])); o = v[np.lexsort((v, -S64[a, v]))]
    print("  day", int(t[r]), "f64 S at cut (top/bottom 10 boundary):", [(sym[i], float(S64[a, i]), float(S_run[a, i])) for i in o[9:11]],
          [(sym[i], float(S64[a, i]), float(S_run[a, i])) for i in o[-11:-9]])

# missing-price count
ret = px[tr + 6] / px[tr] - 1
miss_run = int(((H_run != 0) & ~np.isfinite(ret)).sum()); miss_64 = int(((H64 != 0) & ~np.isfinite(ret)).sum())
print("E. missing-px held events: run.py", miss_run, " float64", miss_64)
mrun = np.argwhere((H_run != 0) & ~np.isfinite(ret)); m64 = np.argwhere((H64 != 0) & ~np.isfinite(ret))
print("   run.py-only:", [(int(t[tr[a]]), sym[i], float(H_run[a, i])) for a, i in set(map(tuple, mrun)) - set(map(tuple, m64))][:5])
print("   float64-only:", [(int(t[tr[a]]), sym[i], float(H64[a, i])) for a, i in set(map(tuple, m64)) - set(map(tuple, mrun))][:5])
print("F. turnover run.py %.6f float64 %.6f" % (np.abs(H_run - np.vstack([np.zeros((1, H_run.shape[1])), H_run[:-1]])).sum(1).mean(),
      np.abs(H64 - np.vstack([np.zeros((1, H64.shape[1])), H64[:-1]])).sum(1).mean()))
