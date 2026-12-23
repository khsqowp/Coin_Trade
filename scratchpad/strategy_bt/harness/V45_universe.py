import pandas as pd, json, sys
p = pd.read_pickle('/home/noroot/CODE/Coin_Trade/trading_data/cache/v25_train/panel.pkl')
Q = p['Q'].astype(float)
med = Q.rolling(30, min_periods=30).median()
start = pd.Timestamp('2021-12-01'); end = pd.Timestamp('2023-10-31')
sig_days = [d for d in Q.index if start + pd.Timedelta(days=7) <= d <= end]
need = set(); uni = {}
for d in sig_days:
    m = med.loc[d].dropna()
    top = m.sort_values(ascending=False).head(45).index.tolist()
    uni[str(d.date())] = top
    for s in top:
        need.add((s, d))
        dd = d - pd.Timedelta(days=7)
        if dd >= start: need.add((s, dd))
    # need also t-7 even if before start -> excluded (metrics start 2021-12-01)
json.dump(uni, open('/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/V45_universe.json','w'))
syms = sorted({s for s,_ in need})
print('signal days', len(sig_days), 'symbols', len(syms), 'unique symbol-days needed', len(need))
print('first/last signal', sig_days[0].date(), sig_days[-1].date())
ds = sorted({d for _,d in need}); print('file dates', ds[0].date(), ds[-1].date())
with open('/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/V45_need.csv','w') as f:
    f.write('symbol,date\n')
    for s,d in sorted(need, key=lambda x:(x[0],x[1])): f.write(f'{s},{d.date()}\n')
