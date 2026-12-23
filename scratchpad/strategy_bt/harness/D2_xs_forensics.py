# D2 DESCRIPTIVE diagnostic: re-reads closed XS job inputs (TRAIN window only, 2020-11-01..2023-10-31) and
# replays xs_006 book with per-event write-off attribution. No new trials, no criteria changes.
import sys, json, datetime as dt
import numpy as np
sys.path.insert(0, "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/jobsrc/xs_006")
import L1XS_carry as X
PANEL = "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/input/d1_daily_panels_20261206.npz"
D, um, days = X.load_real(PANEL)
T, N = D["P"].shape
print("T", T, "first_day", str(dt.date(1970,1,1)+dt.timedelta(days=int(days[0]))), "last_day", str(dt.date(1970,1,1)+dt.timedelta(days=int(days[-1]))), "N", N, "HAS", int(D["HAS"].sum()))
print("universe_with_spot:", [u for u,h in zip(um, D["HAS"]) if h])
for j,u in enumerate(um):
    if not D["HAS"][j]: continue
    def span(a):
        ok = np.isfinite(a)
        if not ok.any(): return None
        idx = np.where(ok)[0]
        return (str(dt.date(1970,1,1)+dt.timedelta(days=int(days[idx[0]]))), str(dt.date(1970,1,1)+dt.timedelta(days=int(days[idx[-1]]))), int((~ok[idx[0]:idx[-1]+1]).sum()))
    print(u, "S", span(D["S"][:,j]), "P", span(D["P"][:,j]), "F", span(D["F"][:,j]), "H", span(D["H"][:,j]), "TR_false_days", int((~D["TR"][:,j]).sum()))
