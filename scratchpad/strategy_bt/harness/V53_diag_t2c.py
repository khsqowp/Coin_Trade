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
bmed=bas.rolling(30,min_periods=30).median()
excl={c for c in C.columns if RO.why_excluded(c) is not None}
member=V33.pit_members(Q,excl); avail=V41.availability(C,Q,member)
names=['BTCSTUSDT','BTSUSDT','TLMUSDT','RAYUSDT','SCUSDT','FTTUSDT','CVCUSDT','ICPUSDT','HIFIUSDT','ANCUSDT']
for s in names:
    if s not in C.columns: print(s,'NOT IN PANEL'); continue
    print(s, 'excl' if s in excl else '', 'Cnn', int(C[s].notna().sum()), 'spot nn', int(spot[s].notna().sum()), 'member days', int(member[s].sum()) if s in member else 'na', 'avail days', int(avail[s].sum()), 'bmed>0.1 days', int((bmed[s].abs()>0.1).sum()), 'avail&bmed', int((avail[s]&(bmed[s].abs()>0.1)).sum()), 'avail&|b|>.1', int((avail[s]&(bas[s].abs()>0.1)).sum()))
print('member type', type(member), getattr(member,'dtypes',None) is not None and member.dtypes.unique())
