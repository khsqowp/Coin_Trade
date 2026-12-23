#!/usr/bin/env python3
"""V48 runner (docs/research/V48_PREREG_reverse_intraday.md, frozen).
POSTHOC UM TRAIN part (sign +1, costs paid again) and the deciding spot 2018-02..2019-12 test.
Opens only UM months <= 2023-10 and spot months 2017-12..2019-12. Writes trading_data/cache/v48_train/results.json."""
import csv
import json
import os
import pickle
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V42_taker as V42  # noqa: E402
import V47_intraday as V47  # noqa: E402
import forward_score_rot as FSR  # noqa: E402

TD = Path(os.environ['TRADING_DATA_DIR'])
SPOT1H = TD / 'external/crypto/binance_spot_1h_all'
SPOT1D = TD / 'external/crypto/binance_spot_1d_all'
PANEL = TD / 'cache/v25_train/panel.pkl'
OUT = TD / 'cache/v48_train'
FEES = {'10bp': 0.001, '20bp': 0.002}
RATES = {'b10': 0.10, 'b30': 0.30}
LAGS = {'next_open': 1, 'plus1d': 2}
RS = (7, 3)
RANK_W = 7
K_UM = 9
NMIN = 10
GATE_MONTHS = 12
ALPHA = 0.05 / 4
SP_ANCHOR = pd.Timestamp('2018-02-01')
SP_END = pd.Timestamp('2019-12-31')
SP_LOAD = pd.Timestamp('2017-12-01')
STABLE = {'USDC', 'TUSD', 'PAX', 'BUSD', 'USDS', 'DAI', 'USDSB', 'USDP', 'GUSD', 'USDN', 'SUSD'}
FIAT = {'EUR', 'GBP', 'TRY', 'BRL', 'AUD', 'RUB', 'ZAR', 'NGN', 'UAH', 'IDRT', 'BIDR', 'BVND', 'VND',
        'PLN', 'RON', 'ARS', 'MXN', 'KRW', 'BKRW'}
LEV = re.compile(r'(UP|DOWN|BULL|BEAR)$')


def usdt_ok(sym):
    if not sym.endswith('USDT'):
        return False
    b = sym[:-4]
    return bool(b) and b not in STABLE and b not in FIAT and not LEV.search(b)


def spot_hourly(sym, months):
    end_ms = (SP_END + pd.Timedelta(days=1)).value // 10**6
    parts = []
    for mo in months:
        p = SPOT1H / 'zip' / f'{sym}-1h-{mo}.zip'
        with zipfile.ZipFile(p) as z, z.open(z.namelist()[0]) as fh:
            raw = pd.read_csv(fh, header=None, usecols=[0, 1, 4, 7])
        raw = raw.apply(lambda s: pd.to_numeric(s, errors='coerce')).dropna()
        ts = raw[0].to_numpy(float)
        ts = np.where(ts > 1e14, ts / 1000.0, ts)
        k = ts < end_ms
        parts.append(pd.DataFrame({'ts': ts[k], 'o': raw[1].to_numpy()[k], 'c': raw[4].to_numpy()[k],
                                   'qv': raw[7].to_numpy()[k]}))
    d = pd.concat(parts)
    dt = pd.to_datetime(d.ts.astype('int64'), unit='ms')
    d = d.assign(day=dt.dt.normalize().to_numpy(), hour=dt.dt.hour.to_numpy())
    d = d[(d.o > 0) & (d.c > 0) & (d.qv > 0)].copy()
    r = np.log(d.c / d.o)
    d['r2'] = r * r
    d['pos2'] = np.where(r > 0, r * r, 0.0)
    d['neg2'] = np.where(r < 0, r * r, 0.0)
    d['late'] = np.where(d.hour >= 18, r, 0.0)
    d['absr'] = r.abs()
    a = d.groupby('day').agg(n=('r2', 'size'), nh=('hour', 'nunique'), r2=('r2', 'sum'), pos2=('pos2', 'sum'),
                             neg2=('neg2', 'sum'), late=('late', 'sum'), absr=('absr', 'sum'))
    a = a[(a.n == 24) & (a.nh == 24) & (a.r2 > 0) & (a.absr > 0)]
    return pd.DataFrame({'UMD': (a.pos2 - a.neg2) / a.r2, 'LATE': a.late / a.absr})


def load_spot_daily():
    files = {}
    for r in csv.DictReader(open(SPOT1D / 'MANIFEST.csv', encoding='utf-8')):
        m = re.search(r'/(\w+?)-1d-(\d{4}-\d{2})\.zip$', r['key'])
        if not m or not r['status'].startswith('OK'):
            continue
        sym, mo = m.group(1), m.group(2)
        if not usdt_ok(sym) or not ('2017-12' <= mo <= '2019-12'):
            continue
        files.setdefault(sym, []).append(SPOT1D / 'zip' / Path(r['key']).name)
    per = {}
    for sym, paths in files.items():
        parts = []
        for p in sorted(paths):
            with zipfile.ZipFile(p) as z, z.open(z.namelist()[0]) as fh:
                raw = pd.read_csv(fh, header=None, usecols=[0, 1, 4, 7])
            raw = raw.apply(lambda s: pd.to_numeric(s, errors='coerce')).dropna()
            ts = raw[0].to_numpy(float)
            ts = np.where(ts > 1e14, ts / 1000.0, ts)
            parts.append(pd.DataFrame({'day': pd.to_datetime(ts.astype('int64'), unit='ms').normalize(),
                                       'o': raw[1].to_numpy(), 'c': raw[4].to_numpy(), 'qv': raw[7].to_numpy()}))
        d = pd.concat(parts)
        d = d[d.day <= SP_END].drop_duplicates('day', keep='last').set_index('day').sort_index()
        per[sym] = d
    idx = pd.date_range(SP_LOAD, SP_END, freq='D')
    wide = {c: pd.DataFrame({s: d[c] for s, d in per.items()}).reindex(idx) for c in ('o', 'c', 'qv')}
    return wide, sorted(per)


def load_spot_feat(cols, idx):
    months = {}
    for r in csv.DictReader(open(SPOT1H / 'MANIFEST.csv', encoding='utf-8')):
        m = re.search(r'/(\w+?)-1h-(\d{4}-\d{2})\.zip$', r['key'])
        if not m or not r['status'].startswith('OK'):
            continue
        sym, mo = m.group(1), m.group(2)
        if sym not in cols or not ('2017-12' <= mo <= '2019-12'):
            continue
        months.setdefault(sym, []).append(mo)
    per = {s: spot_hourly(s, sorted(ms)) for s, ms in months.items()}
    return {f: pd.DataFrame({s: per[s][f] for s in per}).reindex(index=idx, columns=cols) for f in ('UMD', 'LATE')}


def targets_var(X, M, cols, pos, dec):
    out, nl = {}, []
    for t in dec:
        x = X.loc[t]
        xs = x[M.loc[t] & x.notna()]
        n = len(xs)
        tg = np.zeros(len(cols))
        if n >= NMIN:
            k = max(2, n // 5)
            srt = xs.sort_values(kind='mergesort')
            lo = [pos[c] for c in srt.index[:k]]
            hi = [pos[c] for c in srt.index[-k:]]
            tg[hi] = 0.5 / k
            tg[lo] = -0.5 / k
        out[t] = tg
        nl.append(n)
    return out, nl


def backtest_spot(effs, Ov, idx):
    T, n = Ov.shape
    w = np.zeros(n)
    gross, turn, short = np.zeros(T), np.zeros(T), np.zeros(T)
    for k in range(T - 1):
        e = effs.get(idx[k])
        if e is not None:
            turn[k] = np.abs(e - w).sum()
            w = e
        o0, o1 = Ov[k], Ov[k + 1]
        with np.errstate(all='ignore'):
            ok = np.isfinite(o0) & np.isfinite(o1) & (o0 > 0)
            ret = np.where(ok, o1 / np.where(ok, o0, 1.0) - 1, 0.0)
        gross[k] = w @ ret
        short[k] = np.clip(-w, 0, None).sum()
    return gross, turn, short


def block_p(net, dates, anchor, end, R):
    m = np.asarray((dates >= anchor) & (dates <= end))
    bid = np.asarray((dates[m] - anchor).days // R)
    b = pd.Series(net[m]).groupby(bid).sum().to_numpy()
    t = b.mean() / (b.std(ddof=1) / np.sqrt(len(b)))
    return float(t), float(stats.t.sf(t, len(b) - 1)), int(len(b))


def comp(net, dates, rng):
    m = np.asarray((dates >= rng[0]) & (dates <= rng[1]))
    return float(np.prod(1 + net[m]) - 1)


def um_posthoc():
    pan = pickle.load(open(PANEL, 'rb'))
    keep = set(pan['C'].columns)
    man = [r for r in csv.DictReader(open(V47.K1 / 'MANIFEST.csv', encoding='utf-8'))
           if r['symbol'] in keep and r['month'] <= '2023-10' and r['status_at_fetch'].startswith('OK')]
    wide, used = V42.load_archive(keep)
    O, C, Q = wide['open'], wide['close'], wide['qv']
    idx = O.index
    assert idx.max() <= V47.END
    cols = O.columns
    pos = {c: i for i, c in enumerate(cols)}
    months = {}
    for r in man:
        months.setdefault(r['symbol'], []).append(r['month'])
    per, nzip = {}, 0
    for sym, ms in months.items():
        per[sym], n = V47.hourly_features(sym, sorted(ms))
        nzip += n
    feat = {f: pd.DataFrame({s: per[s][f] for s in per}).reindex(index=idx, columns=cols) for f in ('UMD', 'LATE')}
    F = pan['F'].loc[:V47.END].reindex(index=idx, columns=cols).fillna(0.0)
    Fv, Ov = F.to_numpy(), O.to_numpy(dtype=float)
    M = FSR.pit_mask(C, Q, 'f12')
    dates = pd.DatetimeIndex(idx)
    cfgs = {}
    for f in ('UMD', 'LATE'):
        X = feat[f].rolling(RANK_W, min_periods=RANK_W).mean()
        for R in RS:
            dec = [t for t in idx if t >= V47.ANCHOR and (t - V47.ANCHOR).days % R == 0
                   and t + pd.Timedelta(days=2) <= V47.END]
            tg = V42.targets(X, M, K_UM, cols, pos, dec)
            nets = {}
            for lag, L in LAGS.items():
                effs = {t + pd.Timedelta(days=L): tg[t] for t in dec}
                g, fu, tu, _ = V42.backtest(effs, Ov, Fv, idx)
                for fk, fee in FEES.items():
                    nets[f'{fk}|{lag}'] = g + fu - fee * tu
            name = f'{f}_R{R}_s+'
            cfgs[name] = {
                'label': 'POSTHOC_UM_TRAIN (sign +1 chosen after V47; not a test)',
                'cells': {k: {'H1': comp(v, dates, V47.H1),
                              'H2': comp(v, dates, V47.H2)}
                          for k, v in nets.items()},
                'block_t_10bp_next_open': None, 'block_p_10bp_next_open': None,
            }
            t_, p_, nb = block_p(nets['10bp|next_open'], dates, V47.ANCHOR, V47.END, R)
            cfgs[name].update({'block_t_10bp_next_open': t_, 'block_p_10bp_next_open': p_, 'n_blocks': nb,
                               'median_valid_names': int(np.median([int((M.loc[t] & X.loc[t].notna()).sum())
                                                                    for t in dec]))})
    return {'files_opened': {'daily_archive': len(used), 'hourly_zips': int(nzip)},
            'last_month_opened': '2023-10', 'configs': cfgs}


def spot_test(wide, feat):
    O, C = wide['o'], wide['c']
    idx = O.index
    cols = O.columns
    pos = {c: i for i, c in enumerate(cols)}
    Ov = O.to_numpy(dtype=float)
    M = C.notna() & (C.notna().cumsum() >= 30)
    dates = pd.DatetimeIndex(idx)
    full = (SP_ANCHOR, SP_END)
    h1, h2 = (SP_ANCHOR, pd.Timestamp('2018-12-31')), (pd.Timestamp('2019-01-01'), SP_END)
    cfgs = {}
    for f in ('UMD', 'LATE'):
        X = feat[f].rolling(RANK_W, min_periods=RANK_W).mean()
        for R in RS:
            name = f'{f}_R{R}_s+'
            dec = [t for t in idx if t >= SP_ANCHOR and (t - SP_ANCHOR).days % R == 0
                   and t + pd.Timedelta(days=2) <= SP_END]
            tg, nl = targets_var(X, M, cols, pos, dec)
            ser = pd.Series(nl, index=pd.DatetimeIndex(dec))
            mm = ser.groupby(ser.index.to_period('M')).median()
            gate_months = int((mm >= NMIN).sum())
            c = {'gate_months_median_ge_10': gate_months, 'gate_pass': gate_months >= GATE_MONTHS,
                 'median_n_names': float(np.median(nl)) if nl else 0.0, 'n_decisions': len(dec)}
            if not c['gate_pass']:
                c['pass'] = False
                cfgs[name] = c
                continue
            cells, nets, sdays = {}, {}, {}
            for lag, L in LAGS.items():
                effs = {t + pd.Timedelta(days=L): tg[t] for t in dec}
                g, tu, sh = backtest_spot(effs, Ov, idx)
                for fk, fee in FEES.items():
                    for rk, rate in RATES.items():
                        key = f'{fk}|{rk}|{lag}'
                        net = g - fee * tu - rate / 365.0 * sh
                        nets[key] = net
                        cells[key] = {'full': comp(net, dates, full), 'H1': comp(net, dates, h1),
                                      'H2': comp(net, dates, h2)}
            t_, p_, nb = block_p(nets['10bp|b10|next_open'], dates, SP_ANCHOR, SP_END, R)
            cells_pos = all(v['full'] > 0 for v in cells.values())
            c.update({'cells': cells, 'block_t_primary': t_, 'block_p_primary': p_, 'n_blocks': nb,
                      'cells_all_positive': bool(cells_pos), 'bonf_pass': bool(p_ < ALPHA),
                      'pass': bool(cells_pos and p_ < ALPHA)})
            cfgs[name] = c
    return cfgs


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    um = um_posthoc()
    print('UM posthoc done', um['files_opened'], flush=True)
    wide, sym_list = load_spot_daily()
    cols = wide['o'].columns
    feat = load_spot_feat(set(cols), wide['o'].index)
    print('spot symbols', len(cols), 'daily max', wide['o'].index.max().date(), flush=True)
    spot = spot_test(wide, feat)
    if not any(c['gate_pass'] for c in spot.values()):
        verdict = 'BLOCKED'
    else:
        verdict = 'PASS' if any(c['pass'] for c in spot.values()) else 'FAIL'
    res = {'prereg': 'docs/research/V48_PREREG_reverse_intraday.md', 'verdict': verdict,
           'n_pass': int(sum(c['pass'] for c in spot.values())), 'bonf_alpha': ALPHA,
           'spot_symbols': len(sym_list), 'spot_window': ['2018-02-01', '2019-12-31'],
           'spot_configs': spot, 'um_posthoc': um,
           'last_month_opened': {'um': '2023-10', 'spot': '2019-12'}}
    (OUT / 'results.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('VERDICT', verdict, 'pass', res['n_pass'], flush=True)
    for k, c in spot.items():
        if c['gate_pass']:
            print(k, 'pass' if c['pass'] else 'fail', 'p=%.4f' % c['block_p_primary'],
                  'cellsPos=%s' % c['cells_all_positive'], 'gate=%d' % c['gate_months_median_ge_10'],
                  'medN=%.1f' % c['median_n_names'], flush=True)
        else:
            print(k, 'BLOCKED gate_months=%d' % c['gate_months_median_ge_10'], flush=True)


if __name__ == '__main__':
    main()
