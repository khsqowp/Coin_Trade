#!/usr/bin/env python3
"""V39: equal-weight ensemble of the preregistered crypto sleeves, TRAIN only.
Prereg: docs/research/V39_PREREG_ensemble.md. Only data before 2023-11-06 is read.
S1 V26_A A_L60_LF_V30 | S2 V26_B B10 | S3 V26_C vol_C, don_C, dt_C (equal weight) | S4 V25_A K8_H3 (base rotation).
V26_C is rebuilt by executing its frozen rule code (loader and funding sections skipped); funding is taken
from the v25 panel daily sum (F), split over the 00/08/16 UTC slots, because raw 2023-11 files are not opened."""
import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v39_train'
P25 = TD / 'cache/v25_train/panel.pkl'
P26C = TD / 'cache/v26_train/C/panel.pkl'
CUT = pd.Timestamp('2023-11-05')
ANCHOR = pd.Timestamp('2020-03-01')
HALVES = {'H1': (pd.Timestamp('2020-03-01'), pd.Timestamp('2021-12-31')),
          'H2': (pd.Timestamp('2022-01-01'), CUT)}
COSTS = {'10bp': (0.001, 0.10, 10), '20bp': (0.002, 0.20, 20)}  # (V25/V26A fraction, V26C percent, V26B bp)
LAGS = {'base': 1, 'delay': 2}
IV_WIN = 90
BTC = 'BTCUSDT'
CSEL = ('select', 'check')


def cagr(r):
    r = np.asarray(r, float)
    if len(r) == 0:
        return float('nan')
    g = np.prod(1 + r)
    return -1.0 if g <= 0 else float(g ** (365.0 / len(r)) - 1)


def mdd(r):
    nav = np.r_[1.0, np.cumprod(1 + np.asarray(r, float))]
    return float(np.min(nav / np.maximum.accumulate(nav) - 1))


def half(s, h):
    a, b = HALVES[h]
    return s[(s.index >= a) & (s.index <= b)]


def sleeve_s1(raw):
    import V26_A as A1
    O, C, Q, F = (raw[k] for k in ('O', 'C', 'Q', 'F'))
    dts = C.index
    i0 = int(np.flatnonzero(dts >= ANCHOR)[0])
    Oa, Ca, Fa = O.to_numpy(float), C.to_numpy(float), F.to_numpy(float)
    W, dec = A1.targets({'lookback': 60, 'mode': 'LF', 'vol_window': 30}, C, Q, i0)
    out = {}
    for cn, (fee, _, _) in COSTS.items():
        for ln, lag in LAGS.items():
            nav, _, _ = A1.simulate(W, dec, Oa, Ca, Fa, fee, lag, i0)
            out[(cn, ln)] = pd.Series(A1.ret(nav, i0), index=dts[i0:])
    return out, A1


def sleeve_s2(raw):
    import V26_B as B2
    assert B2.idx.max() <= CUT
    P = B2.positions(B2.Ov, B2.Qv, B2.Fv, 7, 0.2, 0.25, 1)
    dates = B2.idx[1:]
    out = {}
    for cn, (_, _, bp) in COSTS.items():
        for ln, lag in LAGS.items():
            g, f, tu = B2.pnl_parts(P, lag)
            out[(cn, ln)] = pd.Series(g + f - bp / 1e4 * tu, index=dates)
    return out, B2


def make_funding(F25):
    cache = {}

    def funding(base):
        if base not in cache:
            tbl = {}
            col = base + 'USDT'
            if col in F25.columns:
                for d, rate in F25[col].dropna().items():
                    d0 = pd.Timestamp(d).tz_localize('UTC')
                    for hh in (0, 8, 16):
                        tbl[int((d0 + pd.Timedelta(hours=hh)).value // 1_000_000)] = float(rate) / 3.0
            cache[base] = tbl
        return cache[base]
    return funding


def load_c_ns(raw_c, F25):
    src = (HARNESS / 'V26_C.py').read_text(encoding='utf-8')
    head = src[:src.index('# ---- 1. loader')]
    fam = src[src.index('def gate(d, s):'):src.index('# ---- 4. funding')]
    rest = src[src.index('def settle_times('):src.index('# ---- 5. evaluate')]
    ns = {'__name__': 'v26c_rebuild'}
    exec(compile(head, 'V26_C.head', 'exec'), ns)
    ns.update(F=raw_c['F'], member=raw_c['member'], pad_info=raw_c['pad_info'])
    exec(compile(fam, 'V26_C.families', 'exec'), ns)
    exec(compile(rest, 'V26_C.run', 'exec'), ns)
    ns['funding'] = make_funding(F25)
    return ns


def naive(s):
    if getattr(s.index, 'tz', None) is not None:
        s = s.copy()
        s.index = s.index.tz_convert(None)
    return s


def sleeve_s3(raw25, raw_c):
    ns = load_c_ns(raw_c, raw25['F'])
    grid = {c['id']: c for c in ns['grid']['configs']}
    per, ver = {}, {}
    for cid in ('vol_C', 'don_C', 'dt_C'):
        cfg = grid[cid]
        prep = ns['BUILD'][cfg['family']](cfg['params'])
        pdl = ns['delayed'](prep)
        hold = cfg['params']['hold']
        for cn, (_, fpct, _) in COSTS.items():
            for ln, pr in (('base', prep), ('delay', pdl)):
                rets = []
                for h, win in (('H1', ns['SEL']), ('H2', ns['CHK'])):
                    res = ns['run'](pr, win, fpct, hold)
                    rets.append(naive(res['net'].pct_change().dropna()))
                    if cn == '10bp' and ln == 'base':
                        ver[f'{cid}_{h}'] = {'cagr_mine': ns['cagr'](res['net']), 'trades': res['trades'],
                                             'funding_paid': res['paid'], 'funding_missing': res['missing']}
                per[(cid, cn, ln)] = pd.concat(rets)
    out = {}
    for cn in COSTS:
        for ln in LAGS:
            df = pd.concat([per[(cid, cn, ln)] for cid in ('vol_C', 'don_C', 'dt_C')], axis=1)
            out[(cn, ln)] = df.fillna(0.0).mean(axis=1)
    return out, ns, ver


def verify(s1, A1, s2, B2, s3, ver3, s4, RO):
    report = {}
    st = json.loads((TD / 'cache/v26_train/A/results.json').read_text(encoding='utf-8'))
    rec = [c for c in st['configs'] if c['id'] == 'A_L60_LF_V30'][0]['costs']['10bp']['base']
    report['S1'] = {h: {'mine': A1.cagr(half(s1[('10bp', 'base')], h).to_numpy()), 'stored': rec[h]['strat']} for h in HALVES}
    bst = json.loads((TD / 'cache/v26_train/B/results.json').read_text(encoding='utf-8'))
    b10 = [c for c in bst['configs'] if c['id'] == 'B10'][0]['metrics']
    sel = s2[('10bp', 'base')]
    report['S2'] = {
        'select_total_mine_aligned': float(np.prod(1 + half(sel, 'H1').to_numpy()) - 1),
        'select_total_stored': b10['lag1_bp10_select']['total_return'],
        'check_total_mine_aligned': float(np.prod(1 + half(sel, 'H2').to_numpy()) - 1),
        'check_total_stored': b10['lag1_bp10_check']['total_return'],
        'note': 'V26_B stats mask SEL[:T-1] on returns dated idx[1:], a one-day shift at the half edges',
    }
    s4_stored = json.loads((TD / 'cache/v25_train/A/results.json').read_text(encoding='utf-8'))['base']['K8_H3']['stats']['10bp']
    report['S4'] = {h: {'mine': RO.ret_stats(half(s4[('10bp', 'base')], h).to_numpy())['cagr'],
                        'stored': s4_stored[h]['cagr']} for h in HALVES}
    report['S3'] = ver3
    return report


def btc_half(raw, h, cn, lag):
    fee = COSTS[cn][0]
    C, O = raw['C'][BTC], raw['O'][BTC]
    a, b = HALVES[h]
    m = (C.index >= a) & (C.index <= b)
    c = C[m].ffill().to_numpy(float)
    o = O[m].ffill().to_numpy(float)
    e = lag - 1
    nav = np.ones(len(c))
    nav[e:] = (c[e:] / o[e]) * (1 - fee)
    r = nav / np.r_[1.0, nav[:-1]] - 1
    return pd.Series(r, index=C.index[m])


def mixes(sl, btc):
    V = pd.DataFrame(sl)
    m1 = V.mean(axis=1)
    m2 = 0.5 * btc + 0.5 * m1
    m3 = btc + 0.5 * V[['S2', 'S4']].mean(axis=1)
    sig = V.rolling(IV_WIN, min_periods=IV_WIN).std().shift(1)
    inv = 1.0 / sig
    W = inv.div(inv.sum(axis=1), axis=0)
    W[~sig.notna().all(axis=1)] = 0.25
    m4 = (W * V).sum(axis=1)
    return {'M1': m1, 'M2': m2, 'M3': m3, 'M4': m4}


def main():
    raw25 = pickle.load(open(P25, 'rb'))
    for k in ('O', 'C', 'Q', 'F'):
        assert raw25[k].index.max() <= CUT, (k, raw25[k].index.max())
    raw_c = pickle.load(open(P26C, 'rb'))
    assert max(f.index.max() for f in raw_c['F'].values()) <= pd.Timestamp('2023-11-05', tz='UTC')
    s1, A1 = sleeve_s1(raw25)
    s2, B2 = sleeve_s2(raw25)
    s3, ns, ver3 = sleeve_s3(raw25, raw_c)
    import V25_A as V25
    import ROT_orderlevel as RO
    A, last = V25.load_arrays()
    assert last <= CUT
    s4 = {}
    for cn, (fee, _, _) in COSTS.items():
        for ln, lag in LAGS.items():
            ev = V25.evaluate(A, 8, 3, fee, lag, RO)
            s4[(cn, ln)] = pd.Series(ev['r'], index=A['dates'])
    ver = verify(s1, A1, s2, B2, s3, ver3, s4, RO)
    print('VERIFY', json.dumps(ver, indent=1, default=float), flush=True)

    res = {'prereg': 'docs/research/V39_PREREG_ensemble.md', 'panel_max_date': str(CUT.date()),
           'verification': ver, 'halves': {h: [str(a.date()), str(b.date())] for h, (a, b) in HALVES.items()},
           'mixes': {}, 'cells': []}
    any_pass = {}
    for cn in COSTS:
        for ln, lag in LAGS.items():
            for h in HALVES:
                master = half(s1[(cn, ln)], h).index
                sl = {'S1': half(s1[(cn, ln)], h), 'S2': half(s2[(cn, ln)], h),
                      'S3': half(s3[(cn, ln)], h), 'S4': half(s4[(cn, ln)], h)}
                sl = {k: v.reindex(master).fillna(0.0) for k, v in sl.items()}
                btc = btc_half(raw25, h, cn, lag).reindex(master).fillna(0.0)
                mx = mixes(sl, btc)
                cell = {'cost': cn, 'lag': ln, 'half': h, 'days': int(len(master)),
                        'sleeves': {k: {'cagr': cagr(v), 'mdd': mdd(v)} for k, v in sl.items()},
                        'btc_hold_spot': {'cagr': cagr(btc), 'mdd': mdd(btc)},
                        'mixes': {k: {'cagr': cagr(v), 'mdd': mdd(v)} for k, v in mx.items()}}
                cell['pass_cell'] = {k: bool(cell['mixes'][k]['cagr'] > cell['btc_hold_spot']['cagr']
                                             and abs(cell['mixes'][k]['mdd']) <= abs(cell['btc_hold_spot']['mdd']))
                                     for k in mx}
                res['cells'].append(cell)
                for k, ok in cell['pass_cell'].items():
                    any_pass[k] = any_pass.get(k, True) and ok
                print(cn, ln, h, 'BTC', round(cell['btc_hold_spot']['cagr'], 4), round(cell['btc_hold_spot']['mdd'], 4),
                      {k: (round(v['cagr'], 4), round(v['mdd'], 4)) for k, v in cell['mixes'].items()},
                      {k: v['cagr'] for k, v in cell['sleeves'].items()}, flush=True)
    res['mixes_pass'] = {k: bool(v) for k, v in any_pass.items()}
    res['pass_rule'] = 'in both halves, at both costs and both lags: CAGR(mix) > CAGR(spot BTC) and |MDD(mix)| <= |MDD(spot BTC)'
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(res, indent=1, default=float, ensure_ascii=False), encoding='utf-8')
    print('MIXES_PASS', res['mixes_pass'], flush=True)


if __name__ == '__main__':
    main()
