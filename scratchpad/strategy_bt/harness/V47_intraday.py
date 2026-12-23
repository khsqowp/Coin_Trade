#!/usr/bin/env python3
"""V47 TRAIN runner (docs/research/V47_PREREG_intraday_shape.md, frozen): intraday-shape daily cross-sectional signals from USDT-M 1h bars.
Opens only archive files with month <= 2023-10 and 1h rows up to 2023-10-31. Reuses V42_taker loader, targets and backtest unchanged.
Writes trading_data/cache/v47_train/results.json."""
import csv
import json
import math
import os
import pickle
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V42_taker as V42  # noqa: E402
import forward_score_rot as FSR  # noqa: E402  pit_mask (top 45 by 30d median quote volume, causal)

TD = Path(os.environ['TRADING_DATA_DIR'])
K1 = TD / 'external/crypto/binance_um_1h_train'
PANEL = TD / 'cache/v25_train/panel.pkl'
OUT = TD / 'cache/v47_train'
END = pd.Timestamp('2023-10-31')
ANCHOR = pd.Timestamp('2020-03-01')
RS = (7, 3)
FEATS = {'RV': -1, 'UMD': -1, 'LATE': -1, 'MAX': -1, 'TBDISP': -1}
RANK_W, K = 7, 9
FEES = {'10bp': 0.001, '20bp': 0.002}
LAGS = {'next_open': 1, 'plus1d': 2}
H1 = (pd.Timestamp('2020-03-01'), pd.Timestamp('2021-12-31'))
H2 = (pd.Timestamp('2022-01-01'), END)
H1T = (pd.Timestamp('2020-05-30'), H1[1])
H2T = (pd.Timestamp('2022-04-01'), END)
FULL = (ANCHOR, END)
ALPHA_BONF = 0.05 / 10


def hourly_features(sym, months):
    end_ms = (END + pd.Timedelta(days=1)).value // 10**6
    parts = []
    for m in months:
        p = K1 / 'data/futures/um/monthly/klines' / sym / '1h' / f'{sym}-1h-{m}.zip'
        with zipfile.ZipFile(p) as z, z.open(z.namelist()[0]) as fh:
            raw = pd.read_csv(fh, header=None, usecols=[0, 1, 4, 7, 10])
        raw = raw.apply(lambda s: pd.to_numeric(s, errors='coerce'))
        ts = raw[0].to_numpy(float)
        ts = np.where(ts > 1e14, ts / 1000.0, ts)
        df = pd.DataFrame({'ts': ts, 'o': raw[1].to_numpy(), 'c': raw[4].to_numpy(),
                           'qv': raw[7].to_numpy(), 'tb': raw[10].to_numpy()}).dropna()
        df = df[df.ts < end_ms]
        parts.append(df)
    d = pd.concat(parts)
    assert d.ts.max() < end_ms
    dt = pd.to_datetime(d.ts.astype('int64'), unit='ms')
    d = d.assign(day=dt.dt.normalize().to_numpy(), hour=dt.dt.hour.to_numpy())
    d = d[(d.o > 0) & (d.c > 0) & (d.qv > 0)].copy()
    r = np.log(d.c / d.o)
    d['r'] = r
    d['r2'] = r * r
    d['pos2'] = np.where(r > 0, r * r, 0.0)
    d['neg2'] = np.where(r < 0, r * r, 0.0)
    d['late'] = np.where(d.hour >= 18, r, 0.0)
    d['absr'] = r.abs()
    d['b'] = 2 * d.tb / d.qv - 1
    a = d.groupby('day').agg(n=('r', 'size'), nh=('hour', 'nunique'), r2=('r2', 'sum'), pos2=('pos2', 'sum'),
                             neg2=('neg2', 'sum'), late=('late', 'sum'), absr=('absr', 'sum'),
                             rmax=('r', 'max'), bsd=('b', 'std'))
    a = a[(a.n == 24) & (a.nh == 24) & (a.r2 > 0) & (a.absr > 0)]
    out = pd.DataFrame({'RV': np.sqrt(a.r2), 'UMD': (a.pos2 - a.neg2) / a.r2, 'LATE': a.late / a.absr,
                        'MAX': a.rmax, 'TBDISP': a.bsd})
    return out, len(parts)


def main():
    pan = pickle.load(open(PANEL, 'rb'))
    keep = set(pan['C'].columns)
    man = [r for r in csv.DictReader(open(K1 / 'MANIFEST.csv', encoding='utf-8'))
           if r['symbol'] in keep and r['month'] <= '2023-10' and r['status_at_fetch'].startswith('OK')]
    wide, used = V42.load_archive(keep)
    O, C, Q = wide['open'], wide['close'], wide['qv']
    idx = O.index
    assert idx.max() <= END
    cols = O.columns
    pos = {c: i for i, c in enumerate(cols)}
    months = {}
    for r in man:
        months.setdefault(r['symbol'], []).append(r['month'])
    per, nzip = {}, 0
    for sym, ms in months.items():
        per[sym], n = hourly_features(sym, sorted(ms))
        nzip += n
    feat = {f: pd.DataFrame({s: per[s][f] for s in per}).reindex(index=idx, columns=cols) for f in FEATS}
    F = pan['F'].loc[:END].reindex(index=idx, columns=cols).fillna(0.0)
    Fv, Ov = F.to_numpy(), O.to_numpy(dtype=float)
    M = FSR.pit_mask(C, Q, 'f12')
    store, valid = {}, {}
    for f, sgn in FEATS.items():
        X = feat[f].rolling(RANK_W, min_periods=RANK_W).mean()
        for R in RS:
            dec = [t for t in idx if t >= ANCHOR and (t - ANCHOR).days % R == 0 and t + pd.Timedelta(days=2) <= END]
            tg = V42.targets(X, M, K, cols, pos, dec)
            valid[(f, R)] = int(np.median([int((M.loc[t] & X.loc[t].notna()).sum()) for t in dec]))
            for lag, L in LAGS.items():
                effs = {t + pd.Timedelta(days=L): sgn * tg[t] for t in dec}
                store[(f, R, lag)] = V42.backtest(effs, Ov, Fv, idx)
    dates = pd.DatetimeIndex(idx)

    def win(rng):
        return np.asarray((dates >= rng[0]) & (dates <= rng[1]))

    def ret(net, rng):
        return float(np.prod(1 + net[win(rng)]) - 1)

    def netr(f, R, lag, fee):
        g_, fu_, tu_, _ = store[(f, R, lag)]
        return g_ + fu_ - fee * tu_

    def block_t(net, R):
        m = win(FULL)
        bid = np.asarray((dates[m] - ANCHOR).days // R)
        b = pd.Series(net[m]).groupby(bid).sum().to_numpy()
        t = b.mean() / (b.std(ddof=1) / math.sqrt(len(b)))
        return float(t), float(stats.t.sf(t, len(b) - 1)), int(len(b))

    cfgs = {}
    for f, sgn in FEATS.items():
        for R in RS:
            name = f'{f}_R{R}_s{"+" if sgn > 0 else "-"}'
            cells = {}
            for lag in LAGS:
                for fk, fee in FEES.items():
                    net = netr(f, R, lag, fee)
                    cells[f'{fk}|{lag}'] = {'H1': ret(net, H1), 'H2': ret(net, H2)}
            t_, p_, nb_ = block_t(netr(f, R, 'next_open', FEES['10bp']), R)
            other = [x for x in RS if x != R][0]
            on = netr(f, other, 'next_open', FEES['20bp'])
            nb_hold = ret(on, H1) > 0 and ret(on, H2) > 0
            net20 = netr(f, R, 'next_open', FEES['20bp'])
            trunc = {'H1T': ret(net20, H1T), 'H2T': ret(net20, H2T)}
            cells_pos = all(c['H1'] > 0 and c['H2'] > 0 for c in cells.values())
            cfgs[name] = {
                'feature': f, 'sign': sgn, 'rebal_days': R, 'median_valid_names': valid[(f, R)],
                'cells': cells, 'block_t': t_, 'block_p': p_, 'n_blocks': nb_,
                'neighbour': f'{f}_R{other}', 'neighbour_holds_20bp_next_open': bool(nb_hold),
                'neighbour_pass': bool(nb_hold), 'trunc': trunc,
                'trunc_pass': bool(trunc['H1T'] > 0 and trunc['H2T'] > 0),
                'cells_all_positive': bool(cells_pos), 'bonf_pass': bool(p_ < ALPHA_BONF),
            }
            cfgs[name]['pass'] = bool(cells_pos and p_ < ALPHA_BONF and nb_hold and cfgs[name]['trunc_pass'])
    res = {'prereg': 'docs/research/V47_PREREG_intraday_shape.md', 'n_configs': len(cfgs),
           'n_pass': int(sum(c['pass'] for c in cfgs.values())), 'bonf_alpha': ALPHA_BONF,
           'files_opened': {'daily_archive': len(used), 'hourly_zips': int(nzip)},
           'last_archive_month_opened': '2023-10', 'data_max_date': str(idx.max().date()),
           'n_symbols_daily': len(cols), 'n_symbols_1h': len(per), 'configs': cfgs}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('configs', len(cfgs), 'pass', res['n_pass'], 'zips', nzip, 'daily_files', len(used),
          'symbols_1h', len(per), 'max_date', idx.max().date())
    for name, c in cfgs.items():
        print(name, 'pass' if c['pass'] else 'fail', 'p=%.4f' % c['block_p'], 'nb=%s' % c['neighbour_holds_20bp_next_open'],
              'cells>0=%s' % c['cells_all_positive'], 'trunc=%s' % c['trunc_pass'], 'valid=%d' % c['median_valid_names'])


if __name__ == '__main__':
    main()
