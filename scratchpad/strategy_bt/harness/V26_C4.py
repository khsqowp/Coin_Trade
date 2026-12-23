#!/usr/bin/env python3
"""V26 family C, fourth leader = Heikin-Ashi base (grid in v26_train/C4/grid.json, written before this ran).
TRAIN only: reads the pre-cut panel v26_train/C/panel.pkl (built by V26_C.py), asserts every date <= 2023-11-05.
Engine, halves, costs, delay, benchmark and pass rule are copied from V26_C.py."""
import glob, json, os, sys, zipfile
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
sys.path.insert(0, str(REPO))
TD = Path(os.environ['TRADING_DATA_DIR'])
FUND_DIR = TD / 'external/crypto/binance_um_funding_all/zip'
PANEL = TD / 'cache/v26_train/C/panel.pkl'
OUT = TD / 'cache/v26_train/C4'
UTC = 'UTC'
CUT = pd.Timestamp('2023-11-06', tz=UTC)
LAST = pd.Timestamp('2023-11-05', tz=UTC)
CUT_MS = int(CUT.value // 1_000_000)
SEL = (pd.Timestamp('2020-03-01', tz=UTC), pd.Timestamp('2021-12-31', tz=UTC))
CHK = (pd.Timestamp('2022-01-01', tz=UTC), LAST)
TOPK, NBR_NEED = 8, 0.7
FEES = {'10bp': 0.10, '20bp': 0.20}

from app.technical_portfolio_engine import simulate_portfolio

grid = json.loads((OUT / 'grid.json').read_text())
assert grid['picked_leader'].startswith('Heikin-Ashi')

# ---- 1. pre-cut panel, asserted
P = pd.read_pickle(PANEL)
F, member, pad_info = P['F'], P['member'], P['pad_info']
for s, f in F.items():
    assert f.index.max() <= LAST and f.index.min() < CUT, s
assert member.index.max() <= LAST and all(v <= LAST for v in pad_info.values())
print('panel symbols', len(F), 'max date', max(f.index.max() for f in F.values()).date(), flush=True)


def gate(d, s):
    mem = member[s].reindex(d.index).fillna(False).astype(bool)
    d = d.copy()
    d['SIGNAL'] = d['SIGNAL'].fillna(False).astype(bool) & mem
    d['VOL_RATIO'] = d['VOL_RATIO'].fillna(0.0)
    d['ATR14'] = 0.0; d['STOP_LEVEL'] = 0.0
    return d


def build_ha(p=None):
    """Heikin-Ashi base rule, reimplemented from heikin_ashi_signal_core / technical_signal_common logic."""
    out = {}
    for s, f in F.items():
        o, h, l, c = f.Open, f.High, f.Low, f.Close
        hc = (o + h + l + c) / 4
        hcv = hc.to_numpy()
        hov = np.empty(len(f)); hov[0] = (o.iloc[0] + c.iloc[0]) / 2
        for i in range(1, len(f)):
            hov[i] = (hov[i - 1] + hcv[i - 1]) / 2
        ho = pd.Series(hov, index=f.index)
        bull = hc > ho
        sig = bull & ~bull.shift(1, fill_value=True)
        tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
        atr = tr.ewm(alpha=1 / 14, adjust=False).mean()
        d = f.copy()
        d['SIGNAL'] = sig
        d['VOL_RATIO'] = ((hc - ho) / atr).replace([np.inf, -np.inf], 0)
        out[s] = gate(d, s)
    return out


# ---- 2. funding: monthly files before 2023-11 only (see grid.json deviations)
_ft = {}
def month_start(name):
    import re
    m = re.search(r'-(\d{4})-(\d{2})\.zip$', name)
    return pd.Timestamp(int(m[1]), int(m[2]), 1, tz=UTC)


def funding(base):
    if base not in _ft:
        tbl = {}
        for z in glob.glob(str(FUND_DIR / f'{base}USDT-fundingRate-*.zip')):
            if month_start(os.path.basename(z)) >= pd.Timestamp('2023-11-01', tz=UTC): continue
            with zipfile.ZipFile(z) as zf:
                raw = pd.read_csv(zf.open(zf.namelist()[0]))
            t = raw['calc_time'].to_numpy(np.int64) // 60000 * 60000
            r = raw['last_funding_rate'].to_numpy(float)
            keep = t < CUT_MS
            tbl.update({int(a): b for a, b in zip(t[keep], r[keep])})
        _ft[base] = tbl
    return _ft[base]


def settle_times(a, b):
    t = a.floor('8h'); out = []
    while t < b:
        if t > a: out.append(t)
        t += pd.Timedelta('8h')
    return out


def run(prep, win, fee, hold):
    sub = {s: f.loc[win[0]:win[1]] for s, f in prep.items()}
    sub = {s: f for s, f in sub.items() if len(f)}
    keys = sorted(sub)
    dates = sorted(set().union(*(f.index for f in sub.values())))
    pos = {d: i for i, d in enumerate(dates)}
    ex = np.zeros((len(dates), len(keys)))
    for j, s in enumerate(keys):
        if s in pad_info and pad_info[s] in pos: ex[pos[pad_info[s]], j] = 1
    full = simulate_portfolio(sub, top_k=TOPK, hold_days=hold, return_trace=True, fee_pct_one_way=fee, exit_signals=ex)
    eq = pd.Series(full['equity'], index=dates)
    cash = pd.Series(0.0, index=dates); paid = 0.0; missing = 0
    for rec in full['records']:
        base = rec['symbol']
        ent, ext = pd.Timestamp(rec['entry_date']), pd.Timestamp(rec['exit_date'])
        tbl = funding(base)
        for ts in settle_times(ent, ext):
            key = int(ts.value // 1_000_000); day = ts.normalize()
            if key not in tbl or day not in prep[base].index:
                missing += 1; continue
            amt = -rec['qty'] * prep[base].loc[day, 'Open'] * tbl[key]
            paid += amt
            if day in cash.index: cash.loc[day] += amt
    return dict(net=eq + cash.cumsum(), trades=len(full['records']), paid=float(paid), missing=missing)


def cagr(series):
    years = (series.index[-1] - series.index[0]).days / 365.25
    return float((series.iloc[-1] / series.iloc[0]) ** (1 / years) - 1)


def mdd(series):
    return float((1 - series / series.cummax()).max())


def btc_hold(win):
    b = F['BTC'].loc[win[0]:win[1]]
    nav = b.Close / b.Open.iloc[0]
    return dict(cagr=cagr(nav), mdd=mdd(nav))


def delayed(prep):
    return {s: d.assign(SIGNAL=d['SIGNAL'].shift(1, fill_value=False).astype(bool)) for s, d in prep.items()}


# ---- 3. evaluate
prep = build_ha()
results = {}
for cfg in grid['configs']:
    hold = cfg['params']['hold']
    pd_ = delayed(prep)
    cells, ok_all = {}, True
    for hname, win in (('select', SEL), ('check', CHK)):
        bh = btc_hold(win)
        for cname, fee in FEES.items():
            base = run(prep, win, fee, hold); dl = run(pd_, win, fee, hold)
            bc, dc = cagr(base['net']), cagr(dl['net'])
            beats = bool(bc > bh['cagr'] and dc > bh['cagr'])
            cells[f'{hname}_{cname}'] = dict(cagr=bc, mdd=mdd(base['net']), trades=base['trades'],
                                              funding_paid=base['paid'], funding_missing=base['missing'],
                                              delay_cagr=dc, btc_cagr=bh['cagr'], btc_mdd=bh['mdd'], beats=beats)
            ok_all &= beats
    results[cfg['id']] = dict(params=cfg['params'], neighbours=cfg['neighbours'], cells=cells, pass_all=bool(ok_all))
    print(cfg['id'], 'pass', ok_all, {k: round(v['cagr'], 4) for k, v in cells.items()}, flush=True)

for cid, r in results.items():
    nb = r['neighbours']
    r['neighbour_pass_frac'] = float(np.mean([results[n]['pass_all'] for n in nb])) if nb else 0.0
    r['survivor'] = bool(r['pass_all'] and r['neighbour_pass_frac'] >= NBR_NEED)
survivors = [c['id'] for c in grid['configs'] if results[c['id']]['survivor']]
out = dict(prereg='docs/research/V26_PREREG_train_pit_reexamination.md', family='C', leader='heikin_ashi_base',
           label='TRAIN_ONLY', data_max_date=str(max(f.index.max() for f in F.values()).date()),
           n_configs=len(grid['configs']), configs=results, survivors=survivors, frozen_for_forward=survivors[:2],
           deviations=grid['deviations'])
(OUT / 'results.json').write_text(json.dumps(out, indent=1, default=str, ensure_ascii=False))
print('SURVIVORS', survivors, flush=True)
