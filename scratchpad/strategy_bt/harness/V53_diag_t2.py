import sys
sys.argv=['x']
sys.path[:0]=['/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness','/home/noroot/CODE/Coin_Trade']
import numpy as np, pandas as pd
import V53_basis_attack as X
import V33_funding2d as V33, V41_cr2_pit as V41, ROT_orderlevel as RO
frames,_,_=V33.load()
O,C,Q,F,FO=(frames[k] for k in ('O','C','Q','F','FO'))
spot_s,_=X.V46.load_spot(set(C.columns)); spot=X.V46.align(spot_s,C.index,C.columns)
ratio=C/spot; bas=ratio-1
for s in ['BTCSTUSDT','BTSUSDT','TLMUSDT','RAYUSDT']:
    if s in C.columns:
        b=bas[s].dropna()
        print(s,'n',len(b),'median basis',round(float(b.median()),4),'n|b|>0.1',int((b.abs()>0.1).sum()),'rolling30 max',round(float(bas[s].rolling(30,min_periods=30).median().abs().max()),4))
    else: print(s,'not in panel')
excl={c for c in C.columns if RO.why_excluded(c) is not None}
member=V33.pit_members(Q,excl); avail=V41.availability(C,Q,member)
print('cells |basis|>0.1 anywhere:',int((bas.abs()>0.1).sum().sum()),' of which avail:',int(((bas.abs()>0.1)&avail).sum().sum()))
