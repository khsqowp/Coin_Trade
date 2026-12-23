"""POST-HOC diagnostic (not pre-registered, not a verdict): V46 basis 2d/7d neutral with the
10 symbols whose spot-UM basis is implausible (>1% of days |basis|>0.2) removed from the basis input."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0, '/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness')
sys.path.insert(0, '/home/noroot/CODE/Coin_Trade')
import V46_basis as R
import V33_funding2d as V33
import V41_cr2_pit as V41
BAD = ['BTCSTUSDT', 'BTSUSDT', 'TLMUSDT', 'RAYUSDT', 'SCUSDT', 'FTTUSDT', 'CVCUSDT', 'ICPUSDT', 'HIFIUSDT', 'ANCUSDT']
frames, v26, maxes = V33.load()
O, C, Q, F, FO = (frames[k] for k in ('O', 'C', 'Q', 'F', 'FO'))
dates = C.index; T = len(dates); s0 = int(dates.get_loc(V33.START)); bcol = list(C.columns).index(V33.BTC)
excl = {c for c in C.columns if R.RO.why_excluded(c) is not None}
member = V33.pit_members(Q, excl); avail = V41.availability(C, Q, member)
s, _ = R.load_spot(set(C.columns)); s = {k: v for k, v in s.items() if k not in BAD}
spot = R.align(s, dates, C.columns); prem = R.align({}, dates, C.columns)
raw, beta_df = R.raw_inputs(C, Q, spot, prem)
W = V41.weights_for({'basis': raw['basis']}, beta_df, avail)
Ov, Cv = O.to_numpy(float), C.to_numpy(float)
Fv = F.where(FO > 0).where(C.notna()).to_numpy(float); Cf = C.ffill().to_numpy(float)
rd = pd.DatetimeIndex(dates[s0 + 1:]); h1m = (rd >= V33.H1[0]) & (rd <= V33.H1[1]); h2m = (rd >= V33.H2[0]) & (rd <= V33.H2[1])
for sname, step in (('2d', 2), ('7d', 7)):
    sig = list(range(s0, T - 1, step))
    Wm = W[('basis', 'neutral')]
    out = {}
    for sc, (fee, lag) in V41.SCEN.items():
        rets, _ = V33.simulate(Ov, Cv, Fv, Cf, Wm, s0, lag, fee, sig)
        out[sc] = (V33.stats(rets)['net'], V33.stats(rets)['sharpe'], V33.stats(rets[h1m])['net'], V33.stats(rets[h2m])['net'], V33.stats(rets[h2m])['net'] > 0)
        if sc == 'base':
            r = rets; p = 0.5 * __import__('math').erfc(float(r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))) / np.sqrt(2))
    print(sname, 'neutral excl-10 | base net %.3f sh %.2f H1 %.3f H2 %.3f | fee12 net %.3f H2 %.3f | delay net %.3f | stress net %.3f sh %.2f H2 %.3f | p1 %.6f (threshold 0.000833)' % (
        out['base'][0], out['base'][1], out['base'][2], out['base'][3], out['fee12'][0], out['fee12'][3], out['delay'][0], out['stress'][0], out['stress'][1], out['stress'][3], p), flush=True)
