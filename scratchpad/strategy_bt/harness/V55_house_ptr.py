#!/usr/bin/env python3
"""V55 runner. Frozen spec: docs/research/V55_PREREG_house_ptr.md (2026-12-27).
TRAIN only: disclosures with disclose_date in [2015-01-01, 2018-08-31]; prices read with date <= 2018-10-26.
Writes trading_data/cache/v55_train/results.json."""
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v55_train'
PREREG = TD.parent / 'docs/research/V55_PREREG_house_ptr.md'
EV_DIR = TD / 'external/disclosures/house/events'
STK = TD / 'external/equities/us/yahoo_daily_us_stocks.parquet'
ETF = TD / 'external/equities/us/yahoo_daily_us_etf.parquet'
D_LO, D_HI = pd.Timestamp('2015-01-01'), pd.Timestamp('2018-08-31')
PX_END = pd.Timestamp('2018-10-26')
HS = (20, 60)
COST = 0.002
BLOCK, NBOOT, SEED = 3, 5000, 55


def load_events():
    d = pd.concat([pd.read_parquet(p) for p in sorted(EV_DIR.glob('*.parquet'))], ignore_index=True)
    cnt = {'rows_all': len(d)}
    d['dd'] = pd.to_datetime(d['disclose_date'], errors='coerce')
    d['td'] = pd.to_datetime(d['trade_date'], errors='coerce')
    bad = d['dd'].isna() | d['td'].isna() | (d['dd'] < pd.Timestamp('2012-01-01')) | (d['td'] > d['dd'])
    cnt['bad_dates_or_trade_after_disclose'] = int(bad.sum())
    d = d[~bad]
    win = (d['dd'] >= D_LO) & (d['dd'] <= D_HI) & d['ticker'].notna()
    cnt['outside_window_or_no_ticker'] = int((~win).sum())
    d = d[win].copy()
    d['tk'] = d['ticker'].str.upper().str.replace('.', '-', regex=False)
    d['cls'] = np.where(d['transaction_type'] == 'P', 'P', np.where(d['transaction_type'].str.startswith('S'), 'S', 'other'))
    return d, cnt


def load_prices():
    s = pd.read_parquet(STK, columns=['ticker', 'date', 'open', 'close', 'adj_close'],
                        filters=[('date', '<=', PX_END)])
    s = s[s['date'] >= pd.Timestamp('2014-12-01')]
    s['aopen'] = s['open'] * s['adj_close'] / s['close']
    e = pd.read_parquet(ETF, columns=['ticker', 'date', 'open', 'close', 'adj_close'],
                        filters=[('date', '<=', PX_END), ('ticker', '==', 'SPY')])
    e = e[e['date'] >= pd.Timestamp('2014-12-01')]
    spy = e.assign(aopen=e['open'] * e['adj_close'] / e['close']).sort_values('date')
    cal = pd.DatetimeIndex(spy['date'].values)
    spy_open = pd.Series(spy['aopen'].values, index=cal)
    px = {t: g.sort_values('date').set_index('date')['aopen'] for t, g in s.groupby('ticker')}
    return px, cal, spy_open


def events_ar(d, px, cal, spy_open):
    rows = []
    miss = {h: {'no_stock_ticker': 0, 'price_missing_at_entry_or_exit': 0, 'exit_after_TRAIN_end': 0} for h in HS}
    for r in d.itertuples(index=False):
        ei = cal.searchsorted(r.dd, side='right')           # first SPY day strictly after disclosure
        for h in HS:
            xi = ei + h
            key = (r.tk, h)
            if xi >= len(cal) or cal[xi] > PX_END:
                miss[h]['exit_after_TRAIN_end'] += 1
                continue
            if r.tk not in px:
                miss[h]['no_stock_ticker'] += 1
                continue
            p = px[r.tk]
            if cal[ei] not in p.index or cal[xi] not in p.index:
                miss[h]['price_missing_at_entry_or_exit'] += 1
                continue
            r_i = p[cal[xi]] / p[cal[ei]] - 1.0
            r_m = spy_open[cal[xi]] / spy_open[cal[ei]] - 1.0
            rows.append({'h': h, 'cls': r.cls, 'member': r.member_name, 'dd': r.dd, 'entry': cal[ei],
                         'month': str(cal[ei].to_period('M')), 'r': r_i, 'rm': r_m,
                         'AR': r_i - r_m - COST, 'conf': r.confidence, 'amt_low': r.amount_low})
    return pd.DataFrame(rows), miss


def month_stats(df):
    m = df.groupby('month')['AR'].mean().sort_index()
    x = m.to_numpy()
    n = len(x)
    if n < 2:
        return {'months': n, 'mean_AR': float(df['AR'].mean()) if len(df) else None, 'p': None, 't': None}
    t = x.mean() / (x.std(ddof=1) / np.sqrt(n))
    obs = x.mean()
    xc = x - obs
    rng = np.random.default_rng(SEED)
    nb = -(-n // BLOCK)
    st = rng.integers(0, n, size=(NBOOT, nb))
    ix = ((st[:, :, None] + np.arange(BLOCK)) % n).reshape(NBOOT, -1)[:, :n]
    p = float((xc[ix].mean(axis=1) >= obs).mean())
    return {'events': int(len(df)), 'months': n, 'mean_AR': float(df['AR'].mean()),
            'mean_month_AR': float(obs), 'hit_rate': float((df['AR'] > 0).mean()),
            't_month': float(t), 'p_block': p}


def summarize(df):
    out = {}
    for h in HS:
        s = df[df['h'] == h]
        out[f'h{h}'] = {
            'all': month_stats(s),
            'H1_2015_2016': month_stats(s[s['entry'] < pd.Timestamp('2017-01-01')]),
            'H2_2017_2018': month_stats(s[s['entry'] >= pd.Timestamp('2017-01-01')]),
            'conf_ge_0.6': month_stats(s[s['conf'] >= 0.6]),
            'amt_low_ge_15001': month_stats(s[s['amt_low'] >= 15001]),
        }
        top3 = s['member'].value_counts().index[:3].tolist()
        out[f'h{h}']['drop_top3_members'] = {'members_dropped': top3,
                                             'stats': month_stats(s[~s['member'].isin(top3)])}
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    d, cnt = load_events()
    cnt['events_in_window_with_ticker'] = len(d)
    cnt['purchase_events'] = int((d['cls'] == 'P').sum())
    cnt['sale_events'] = int((d['cls'] == 'S').sum())
    px, cal, spy_open = load_prices()
    buys, miss_b = events_ar(d[d['cls'] == 'P'], px, cal, spy_open)
    sales, miss_s = events_ar(d[d['cls'] == 'S'], px, cal, spy_open)
    res = summarize(buys)
    neg = summarize(sales) if len(sales) else {}
    n_buy_window = int((d['cls'] == 'P').sum())
    for h in HS:
        k = f'h{h}'
        covered = int((buys['h'] == h).sum())
        missing_n = n_buy_window - covered - miss_b[h]['exit_after_TRAIN_end']
        sum_ar = float(buys.loc[buys['h'] == h, 'AR'].sum())
        denom = covered + missing_n
        res[k]['missing_bound'] = {
            'covered_events': covered,
            'missing_events_excluding_exit_after_TRAIN_end': int(missing_n),
            'mean_AR_missing_at_zero': sum_ar / denom,
            'mean_AR_missing_at_-50pct': (sum_ar + missing_n * (-0.5 - COST)) / denom,
        }
    res['sale_control'] = {f'h{h}': month_stats(sales[sales['h'] == h]) if len(sales) else None for h in HS}
    pass_rule = {}
    for h in HS:
        a = res[f'h{h}']
        ok = {'P1': a['all']['mean_AR'] > 0,
              'P2': a['all']['p_block'] is not None and a['all']['p_block'] < 0.05,
              'P3': a['H1_2015_2016']['mean_AR'] > 0 and a['H2_2017_2018']['mean_AR'] > 0,
              'P4': a['drop_top3_members']['stats']['mean_AR'] > 0,
              'P5': res['sale_control'][f'h{h}'] is not None and res['sale_control'][f'h{h}']['mean_AR'] < 0}
        pass_rule[f'h{h}'] = ok
    verdict = 'PASS' if all(all(v.values()) for v in pass_rule.values()) else 'NO_PASS'
    out = {'prereg_sha256_16': hashlib.sha256(PREREG.read_bytes()).hexdigest()[:16],
           'counts': cnt, 'missing_buy_by_h': miss_b, 'missing_sale_by_h': miss_s,
           'buy': res, 'sale_negative_control_summary': neg, 'pass_rule': pass_rule, 'verdict': verdict}
    (OUT / 'results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
    print('verdict', verdict, json.dumps(cnt), json.dumps(miss_b))
    print('bound', {k: res[k]['missing_bound'] for k in ('h20', 'h60')})
    for h in HS:
        a = res[f'h{h}']['all']
        print('h', h, 'events', a['events'], 'months', a['months'], 'meanAR %.4f' % a['mean_AR'],
              'p %.3f' % a['p_block'], 'sale_meanAR', res['sale_control'][f'h{h}'] and round(res['sale_control'][f'h{h}']['mean_AR'], 4),
              'rule', pass_rule[f'h{h}'])


if __name__ == '__main__':
    main()
