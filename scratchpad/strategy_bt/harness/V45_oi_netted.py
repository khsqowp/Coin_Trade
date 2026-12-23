import json, math, os, zipfile
from statistics import NormalDist
import numpy as np, pandas as pd

BASE = '/home/noroot/CODE/Coin_Trade'
TD = BASE + '/trading_data'
H = BASE + '/scratchpad/strategy_bt/harness'
MD = TD + '/external/crypto/binance_um_metrics_train'
OUT = TD + '/cache/v45_train'
HALF = pd.Timestamp('2022-09-30')

p = pd.read_pickle(TD + '/cache/v25_train/panel.pkl')
O = p['O'].astype(float); Q = p['Q'].astype(float); F = p['F'].astype(float)
days = O.index
cols = list(O.columns)
uni = json.load(open(H + '/V45_universe.json'))
sig_days = [pd.Timestamp(k) for k in uni]
assert len(sig_days) == 693, len(sig_days)

# ---- metrics parse (quality rules from prereg section 3)
man = pd.read_csv(MD + '/MANIFEST.csv', dtype={'date': str, 'symbol': str})
ok = man[man.status == 'ok']
rec = {}
qa = {'files_ok': int(len(ok)), 'files_unusable': 0, 'rows_dropped': 0}
for s, d in zip(ok.symbol, ok.date):
    with zipfile.ZipFile(f'{MD}/{s}/{s}-metrics-{d}.zip') as z:
        df = pd.read_csv(z.open(z.namelist()[0]))
    t = pd.to_datetime(df['create_time'], errors='coerce')
    good = (t.dt.strftime('%Y-%m-%d') == d) & (t.dt.second == 0) & (t.dt.minute % 5 == 0)
    n_raw = len(df)
    df = df.assign(t=t)[good].sort_values('t', kind='stable')
    n0 = len(df)
    df = df[~df.duplicated('t', keep='first')]
    qa['rows_dropped'] += n_raw - len(df)
    if len(df) < 200:
        qa['files_unusable'] += 1
        continue
    rec[(s, pd.Timestamp(d))] = (float(df['sum_open_interest_value'].iloc[-1]),
                                 float(df['sum_toptrader_long_short_ratio'].mean()))
assert len(rec) > 0

oiv = pd.Series({k: v[0] for k, v in rec.items()}).unstack(0).reindex(days)
tls = pd.Series({k: v[1] for k, v in rec.items()}).unstack(0).reindex(days)
oiv = oiv.reindex(columns=cols); tls = tls.reindex(columns=cols)
S = {
    'oi7': np.log(oiv / oiv.shift(7)),
    'oivol': np.log(oiv / Q),
    'tls': np.log(tls),
}
for k in S:
    S[k] = S[k].replace([np.inf, -np.inf], np.nan)
U = pd.DataFrame(False, index=days, columns=cols)
for d, syms in uni.items():
    U.loc[pd.Timestamp(d), [s for s in syms if s in U.columns]] = True

cfgs = [(sn, sg, K) for sn in ('oi7', 'oivol', 'tls') for sg in (1, -1) for K in (5, 9)]
names = [f'{sn}_{"pos" if sg > 0 else "neg"}_K{K}' for sn, sg, K in cfgs]
assert len(names) == 12
n = len(sig_days)
Oa, Fa, Ua = O.values, F.values, U.values
Sa = {k: v.values for k, v in S.items()}
pos = {d: i for i, d in enumerate(days)}
acc = {(nm, L): {'g': np.zeros(n), 'f': np.zeros(n), 'turn': np.zeros(n), 'a': np.zeros(n)} for nm in names for L in (1, 2)}
prev = {(nm, L): np.zeros(len(cols)) for nm in names for L in (1, 2)}
for j, t in enumerate(sig_days):
    i = pos[t]
    for L in (1, 2):
        f = i + L
        r = Oa[f + 1] / Oa[f] - 1
        rz = np.where(np.isfinite(r), r, 0.0)
        fund = Fa[f]
        fz = np.where(np.isfinite(fund), fund, 0.0)
        base = Ua[i] & np.isfinite(r)
        for nm, (sn, sg, K) in zip(names, cfgs):
            s = Sa[sn][i]
            m = base & np.isfinite(s)
            idx = np.where(m)[0]
            w = np.zeros(len(cols))
            if len(idx) >= 2 * K:
                order = idx[np.argsort(sg * s[idx], kind='stable')]
                w[order[-K:]] = 0.5 / K
                w[order[:K]] = -0.5 / K
                acc[(nm, L)]['a'][j] = 1.0
            a = acc[(nm, L)]
            a['g'][j] = float(np.dot(w, rz))
            a['f'][j] = float(np.dot(w, fz))
            a['turn'][j] = float(np.abs(w - prev[(nm, L)]).sum())
            prev[(nm, L)] = w
qa['cost_convention'] = 'netted: cost = c * sum|w_new - w_prev| per day, w on the fixed symbol grid'

H1m = np.array([d <= HALF for d in sig_days])
H2m = ~H1m
trunc = np.array([(d >= pd.Timestamp('2022-02-06')) and (d <= pd.Timestamp('2023-08-31')) for d in sig_days])

def net(nm, L, c):
    a = acc[(nm, L)]
    return a['g'] - a['f'] - (c / 1e4) * a['turn']

def stat(x):
    m, sd = x.mean(), x.std(ddof=1)
    return {'mean_bp': m * 1e4, 't': (m / (sd / math.sqrt(len(x)))) if sd > 0 else None, 'n_days': int(len(x))}

zcrit = NormalDist().inv_cdf(1 - 0.05 / 12)
out = {'convention': 'netted turnover |w_new - w_prev|', 'zcrit_bonferroni_12': zcrit, 'qa': qa, 'configs': {}}
for nm in names:
    cell = {}
    for L in (1, 2):
        for c in (10, 20):
            x = net(nm, L, c)
            cell[f'L{L}_c{c}'] = {'H1': stat(x[H1m]), 'H2': stat(x[H2m]), 'full': stat(x)}
    p1 = {k: (v['H1']['mean_bp'] > 0 and v['H2']['mean_bp'] > 0) for k, v in cell.items()}
    gross = acc[(nm, 1)]['g']
    turn = acc[(nm, 1)]['turn']
    prim = cell['L1_c20']
    out['configs'][nm] = {
        'cells': cell, 'P1_sign_all_8_halfcells': all(p1.values()), 'P1_detail': p1,
        'P2_bonferroni_t': prim['full']['t'] is not None and prim['full']['t'] >= zcrit,
        'P4_truncation_pos_both_halves': bool(stat(net(nm, 1, 20)[trunc & H1m])['mean_bp'] > 0 and stat(net(nm, 1, 20)[trunc & H2m])['mean_bp'] > 0),
        'gross_price_bp_L1': {'H1': float(gross[H1m].mean() * 1e4), 'H2': float(gross[H2m].mean() * 1e4), 'full': float(gross.mean() * 1e4)},
        'mean_turnover_per_day_L1': float(turn.mean()), 'mean_turnover_per_day_L2': float(acc[(nm, 2)]['turn'].mean()),
        'active_days': int(acc[(nm, 1)]['a'].sum()),
    }
for nm in names:
    other = [o for o in names if o.rsplit('_K', 1)[0] == nm.rsplit('_K', 1)[0] and o != nm]
    c_ = out['configs'][nm]
    c_['P3_neighbours_70pct'] = bool(c_['P1_sign_all_8_halfcells'] and all(out['configs'][o]['P1_sign_all_8_halfcells'] for o in other))
    c_['PASS'] = bool(c_['P1_sign_all_8_halfcells'] and c_['P2_bonferroni_t'] and c_['P3_neighbours_70pct'] and c_['P4_truncation_pos_both_halves'])

def clean(o):
    if isinstance(o, dict): return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not math.isfinite(float(o)) else float(o)
    if isinstance(o, np.integer): return int(o)
    if isinstance(o, (np.bool_, bool)): return bool(o)
    return o

OUT2 = TD + '/cache/v45_train_netted'
os.makedirs(OUT2, exist_ok=False)
json.dump(clean(out), open(OUT2 + '/results.json', 'w'), indent=1)
print('configs', len(names), 'PASS', sum(v['PASS'] for v in out['configs'].values()))
for nm in names:
    v = out['configs'][nm]; c_ = v['cells']
    print(f"{nm:14s} turn {v['mean_turnover_per_day_L1']:.2f} gross H1 {v['gross_price_bp_L1']['H1']:7.1f} H2 {v['gross_price_bp_L1']['H2']:7.1f} | L1c10 {c_['L1_c10']['H1']['mean_bp']:7.1f}/{c_['L1_c10']['H2']['mean_bp']:7.1f} L1c20 {c_['L1_c20']['H1']['mean_bp']:7.1f}/{c_['L1_c20']['H2']['mean_bp']:7.1f} PASS {v['PASS']}")
