import sys
sys.argv=['x']
sys.path[:0]=['/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness','/home/noroot/CODE/Coin_Trade']
import numpy as np, pandas as pd
import V53_basis_attack as X
import V33_funding2d as V33, V41_cr2_pit as V41, ROT_orderlevel as RO
frames,_,_=V33.load()
O,C,Q,F,FO=(frames[k] for k in ('O','C','Q','F','FO'))
spot_s,_=X.V46.load_spot(set(C.columns)); spot=X.V46.align(spot_s,C.index,C.columns)
ratio=C/spot
bmed=(ratio-1).rolling(30,min_periods=30).median()
rmed=ratio.rolling(30,min_periods=30).median()
excl={c for c in C.columns if RO.why_excluded(c) is not None}
member=V33.pit_members(Q,excl); avail=V41.availability(C,Q,member)
print('avail type', avail.dtypes.unique(), 'avail shape', avail.shape, 'C shape', C.shape, 'spot nonnull', int(spot.notna().sum().sum()))
print('spot dtype', spot.dtypes.unique()[:3], 'ratio nonnull', int(ratio.notna().sum().sum()))
print('avail true total', int(avail.to_numpy().sum()))
bas=ratio-1
hit=(bas.abs()>0.1)&avail
for c in hit.columns:
    for d in hit.index[hit[c].to_numpy()]:
        print('AVAIL>0.1', c, d.date(), 'basis', round(float(bas.at[d,c]),4), 'bmed30', round(float(bmed.at[d,c]),4) if pd.notna(bmed.at[d,c]) else None, 'rmed30', round(float(rmed.at[d,c]),4) if pd.notna(rmed.at[d,c]) else None)
print('flagged by bmed>0.1 any date (all cols):', int((bmed.abs()>0.1).sum().sum()), ' avail among them:', int(((bmed.abs()>0.1)&avail).sum().sum()))
print('flagged by near-scale (all):', int((((rmed/1000-1).abs()<0.03)|((rmed/0.001-1).abs()<0.03)).sum().sum()))
print('avail among near-scale:', int((((rmed/1000-1).abs()<0.03)|((rmed/0.001-1).abs()<0.03)).__and__(avail).sum().sum()))
print('rows with avail & any nonnull ratio:', int((avail & ratio.notna()).to_numpy().sum()))
print('avail rows with spot NaN:', int((avail & spot.isna()).to_numpy().sum()), 'of', int(avail.to_numpy().sum()))
