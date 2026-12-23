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
acc = {(nm, L): {'g': np.zeros(n), 'f': np.zeros(n), 'a': np.zeros(n)} for nm in names for L in (1, 2)}
fund_nan_sel = 0
for j, t in enumerate(sig_days):
    i = pos[t]
    for L in (1, 2):
        f = i + L
        r = Oa[f + 1] / Oa[f] - 1
        fund = Fa[f]
        base = Ua[i] & np.isfinite(r)
        for nm, (sn, sg, K) in zip(names, cfgs):
            s = Sa[sn][i]
            m = base & np.isfinite(s)
            idx = np.where(m)[0]
            if len(idx) < 2 * K:
                continue
            order = idx[np.argsort(sg * s[idx], kind='stable')]
            short, long = order[:K], order[-K:]
            fund_nan_sel += int(np.sum(~np.isfinite(fund[np.r_[long, short]])))
            fz = np.where(np.isfinite(fund), fund, 0.0)
            a = acc[(nm, L)]
            a['g'][j] = 0.5 * r[long].mean() - 0.5 * r[short].mean()
            a['f'][j] = 0.5 * fz[long].mean() - 0.5 * fz[short].mean()
            a['a'][j] = 1.0
qa['fund_nan_selected'] = fund_nan_sel

H1m = np.array([d <= HALF for d in sig_days])
H2m = ~H1m
trunc = np.array([(d >= pd.Timestamp('2022-02-06')) and (d <= pd.Timestamp('2023-08-31')) for d in sig_days])

def net(nm, L, c):
    a = acc[(nm, L)]
    return a['g'] - a['f'] - 2 * (c / 1e4) * a['a']

def stat(x):
    m, sd = x.mean(), x.std(ddof=1)
    return {'mean_bp': m * 1e4, 't': (m / (sd / math.sqrt(len(x)))) if sd > 0 else None,
            'n_days': int(len(x)), 'active_days': None}

zcrit = NormalDist().inv_cdf(1 - 0.05 / 12)
out = {'zcrit_bonferroni_12': zcrit, 'qa': qa, 'configs': {}}
for nm in names:
    cell = {}
    for L in (1, 2):
        for c in (10, 20):
            x = net(nm, L, c)
            cell[f'L{L}_c{c}'] = {'H1': stat(x[H1m]), 'H2': stat(x[H2m]), 'full': stat(x)}
    p1 = {k: (v['H1']['mean_bp'] > 0 and v['H2']['mean_bp'] > 0) for k, v in cell.items()}
    P1 = all(p1.values())
    prim = cell['L1_c20']
    P2 = prim['full']['t'] is not None and prim['full']['t'] >= zcrit
    P4 = stat(net(nm, 1, 20)[trunc & H1m])['mean_bp'] > 0 and stat(net(nm, 1, 20)[trunc & H2m])['mean_bp'] > 0
    out['configs'][nm] = {'cells': cell, 'P1_sign_all_8_halfcells': P1, 'P2_bonferroni_t': P2,
                          'P4_truncation_pos_both_halves': bool(P4),
                          'active_days': int(acc[(nm, 1)]['a'].sum()), 'P1_detail': p1}
for nm in names:
    sn, sg, K = cfgs[names.index(nm)]
    other = [o for o in names if o.rsplit('_K', 1)[0] == nm.rsplit('_K', 1)[0] and o != nm]
    P3 = out['configs'][nm]['P1_sign_all_8_halfcells'] and all(out['configs'][o]['P1_sign_all_8_halfcells'] for o in other)
    out['configs'][nm]['P3_neighbours_70pct'] = bool(P3)
    out['configs'][nm]['PASS'] = bool(out['configs'][nm]['P1_sign_all_8_halfcells'] and out['configs'][nm]['P2_bonferroni_t'] and P3 and out['configs'][nm]['P4_truncation_pos_both_halves'])

def clean(o):
    if isinstance(o, dict): return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if (o is None or not math.isfinite(float(o))) else float(o)
    if isinstance(o, (np.integer,)): return int(o)
    if isinstance(o, (np.bool_, bool)): return bool(o)
    return o

os.makedirs(OUT, exist_ok=True)
json.dump(clean(out), open(OUT + '/results.json', 'w'), indent=1)
npass = sum(v['PASS'] for v in out['configs'].values())
print('qa', qa)
print('configs', len(names), 'PASS', npass)
for nm in names:
    v = out['configs'][nm]; pr = v['cells']['L1_c20']
    print(f"{nm:18s} H1 {pr['H1']['mean_bp']:8.2f}bp H2 {pr['H2']['mean_bp']:8.2f}bp t {pr['full']['t'] or float('nan'):6.2f} P1 {v['P1_sign_all_8_halfcells']} P3 {v['P3_neighbours_70pct']} P4 {v['P4_truncation_pos_both_halves']} PASS {v['PASS']}")
