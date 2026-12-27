#!/usr/bin/env python3
"""M6 feature panel (docs/research/M6_PREREG_ml_xs.md, Data and Panel interface).
TRAIN only: a source file is opened only if the month in its name is <= the cut month, and rows at or after the cut are dropped.
Usage: features.py [cut, default 2023-11-01] -> trading_data/cache/m6/panel.npz
Symbol list: column list of cache/v25_train/panel.pkl (the V42 rule; only the column names are used)."""
import csv
import os
import pickle
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

TD = Path(os.environ['TRADING_DATA_DIR'])
EXT = TD / 'external/crypto'
K1H = EXT / 'binance_um_1h_train'
KD = EXT / 'binance_um_klines_1d_all/zip'
FUND = EXT / 'binance_um_funding_all/zip'
PREM = EXT / 'binance_um_premium_1d_v46'
META = EXT / 'binance_um_metrics_train'
PANEL_PKL = TD / 'cache/v25_train/panel.pkl'
OUT = TD / 'cache/m6/panel.npz'
DEFAULT_CUT = pd.Timestamp('2023-11-01')
BTC = 'BTCUSDT'
G0 = pd.Timestamp('2019-12-01')
HEND = pd.Timestamp('2023-10-31 23:00')
T0 = pd.Timestamp('2020-01-01 04:00')
LAST_T = pd.Timestamp('2023-10-31 20:00')
HOUR, DAY = 3_600_000, 86_400_000
G0MS = int(G0.value // 1_000_000)
NH = int((HEND - G0) // pd.Timedelta(hours=1)) + 1
ND = int((HEND.normalize() - G0) // pd.Timedelta(days=1)) + 1
GROUPS = ('price', 'flow', 'funding', 'positioning', 'intraday')


def cms(x):
    return int(pd.Timestamp(x).value // 1_000_000)


def ms_arr(idx):
    return np.asarray(pd.DatetimeIndex(idx).values.astype('datetime64[ms]').astype(np.int64))


def ym_ok(ym, cut):
    return ym <= (cut - pd.Timedelta(seconds=1)).strftime('%Y-%m')


def read_num(path, cols):
    """Numeric columns of a headerless csv zip. cols[0] is the time (ms, or us); non-numeric rows (headers) are dropped."""
    with zipfile.ZipFile(path) as z:
        with z.open(z.namelist()[0]) as fh:
            raw = pd.read_csv(fh, header=None)
    a = raw.iloc[:, cols].apply(lambda s: pd.to_numeric(s, errors='coerce')).to_numpy(float)
    a = a[~np.isnan(a[:, 0])]
    ts = np.where(a[:, 0] > 1e14, a[:, 0] / 1000.0, a[:, 0]).astype(np.int64)
    return ts, a[:, 1:]


def _lg(x):
    return np.log(x.where(x > 0))


def load_hourly(keep, cut):
    pos, cm = {s: i for i, s in enumerate(keep)}, cms(cut)
    shape = (NH, len(keep))
    A = {'O': np.full(shape, np.nan), 'C': np.full(shape, np.nan)}
    A.update({k: np.full(shape, np.nan, np.float32) for k in ('H', 'L', 'QV', 'TB', 'CNT')})
    with open(K1H / 'MANIFEST.csv', encoding='utf-8') as f:
        rows = [r for r in csv.DictReader(f) if r['symbol'] in pos and r['status_at_fetch'].startswith('OK') and ym_ok(r['month'], cut)]
    files, mx = 0, 0
    for r in rows:
        s, ym = r['symbol'], r['month']
        ts, v = read_num(K1H / 'data/futures/um/monthly/klines' / s / '1h' / f'{s}-1h-{ym}.zip', [0, 1, 2, 3, 4, 7, 8, 10])
        hi = (ts - G0MS) // HOUR
        k = (ts < cm) & (hi >= 0) & (hi < NH)
        if not k.any():
            continue
        hi, v, j = hi[k], v[k], pos[s]
        for key, col in (('O', 0), ('H', 1), ('L', 2), ('C', 3), ('QV', 4), ('CNT', 5), ('TB', 6)):
            A[key][hi, j] = v[:, col]
        mx = max(mx, int(ts[k].max()))
        files += 1
    return A, dict(files=files, max_ts=mx)


def load_daily(keep, cut):
    pos, cm = {s: i for i, s in enumerate(keep)}, cms(cut)
    shape = (ND, len(keep))
    A = {k: np.full(shape, np.nan) for k in ('C', 'QV', 'CNT', 'TB')}
    files, mx = 0, 0
    for f in sorted(KD.iterdir()):
        m = re.match(r'^(.+?)-1d-(\d{4})-(\d{2})\.zip$', f.name)
        if not m or m.group(1) not in pos or not ym_ok(f'{m.group(2)}-{m.group(3)}', cut):
            continue
        ts, v = read_num(f, [0, 4, 7, 8, 10])
        di = (ts - G0MS) // DAY
        k = (ts < cm) & (di >= 0) & (di < ND)
        if not k.any():
            continue
        di, v, j = di[k], v[k], pos[m.group(1)]
        for key, col in (('C', 0), ('QV', 1), ('CNT', 2), ('TB', 3)):
            A[key][di, j] = v[:, col]
        mx = max(mx, int(ts[k].max()))
        files += 1
    return A, dict(files=files, max_ts=mx)


def load_premium(keep, cut):
    pos, cm = {s: i for i, s in enumerate(keep)}, cms(cut)
    A = np.full((ND, len(keep)), np.nan)
    with open(PREM / 'MANIFEST.csv', newline='') as f:
        rows = [r for r in csv.DictReader(f) if r['status'] == 'OK' and r['checksum_ok'] == 'True'
                and r['key'].split('/')[0] in pos and ym_ok(r['key'].split('/')[1], cut)]
    files, mx = 0, 0
    for r in rows:
        s, ym = r['key'].split('/')
        ts, v = read_num(PREM / 'zip' / s / f'{s}-1d-{ym}.zip', [0, 4])
        di = (ts - G0MS) // DAY
        k = (ts < cm) & (di >= 0) & (di < ND)
        if not k.any():
            continue
        A[di[k], pos[s]] = v[k, 0]
        mx = max(mx, int(ts[k].max()))
        files += 1
    return A, dict(files=files, max_ts=mx)


def load_funding(keep, cut):
    pos, cm = {s: i for i, s in enumerate(keep)}, cms(cut)
    parts, files, mx = {}, 0, 0
    for f in sorted(FUND.iterdir()):
        m = re.match(r'^(.+?)-fundingRate-(\d{4})-(\d{2})\.zip$', f.name)
        if not m or m.group(1) not in pos or not ym_ok(f'{m.group(2)}-{m.group(3)}', cut):
            continue
        ts, v = read_num(f, [0, 2])
        k = (ts < cm) & ~np.isnan(v[:, 0])
        parts.setdefault(m.group(1), []).append((ts[k], v[k, 0]))
        files += 1
    out = {}
    for s, lst in parts.items():
        ts = np.concatenate([a for a, _ in lst])
        rate = np.concatenate([b for _, b in lst])
        o = np.argsort(ts, kind='stable')
        ts, rate = ts[o], rate[o]
        last = np.r_[ts[1:] != ts[:-1], True]  # duplicate print times: keep the last
        ts, rate = ts[last], rate[last]
        if len(ts):
            out[s] = (ts, rate, np.concatenate([[0.0], np.cumsum(rate)]))
            mx = max(mx, int(ts.max()))
    return out, dict(files=files, max_ts=mx)


def load_metrics(keep, cut):
    """5-min metrics rows aggregated to the hour [b, b+1h). Rows in that hour have create_time <= b+55min, so the hourly bar at t-1h only uses rows <= t-5min."""
    pos, cm = {s: i for i, s in enumerate(keep)}, cms(cut)
    A = {k: np.full((NH, len(keep)), np.nan, np.float32) for k in ('OI', 'LSR', 'TLS', 'TKR')}
    cd_ = cut.strftime('%Y-%m-%d')
    rows = []  # file presence on disk (the manifest was not updated by the full download); name date < cut day
    for s in keep:
        for p in sorted((META / s).glob(f'{s}-metrics-*.zip')):
            d = p.name[len(s) + 9:-4]
            if d < cd_:
                rows.append({'symbol': s, 'date': d})
    files, mx = 0, 0
    for r in rows:
        s, d = r['symbol'], r['date']
        with zipfile.ZipFile(META / s / f'{s}-metrics-{d}.zip') as z:
            df = pd.read_csv(z.open(z.namelist()[0]))
        t = pd.to_datetime(df['create_time'], errors='coerce')
        good = t.notna() & (t < cut) & (t.dt.strftime('%Y-%m-%d') == d) & (t.dt.second == 0) & (t.dt.minute % 5 == 0)
        df = df.assign(t=t)[good].sort_values('t', kind='stable')
        df = df[~df.duplicated('t', keep='first')]
        if len(df) < 200:  # V45 quality rule: unusable file
            continue
        df = df.assign(h=df['t'].dt.floor('h'))
        g = df.groupby('h')
        agg = pd.DataFrame({'OI': g['sum_open_interest_value'].last(), 'LSR': g['count_long_short_ratio'].mean(),
                            'TLS': g['sum_toptrader_long_short_ratio'].mean(), 'TKR': g['sum_taker_long_short_vol_ratio'].mean()})
        hi = (ms_arr(agg.index) - G0MS) // HOUR
        k = (hi >= 0) & (hi < NH)
        for key in A:
            A[key][hi[k], pos[s]] = agg[key].to_numpy()[k]
        mx = max(mx, int(df['t'].max().value // 1_000_000))
        files += 1
    return A, dict(files=files, max_ts=mx)


def ap(out, name, grp, arr):
    """Append one feature as float32 with non-finite values set to NaN (keeps peak memory low)."""
    out.append((name, grp, np.where(np.isfinite(arr), arr, np.nan).astype(np.float32)))


def rm(x, w):
    return x.rolling(w, min_periods=int(0.75 * w)).mean()


def rs(x, w):
    return x.rolling(w, min_periods=int(0.75 * w)).sum()


def rsd(x, w):
    return x.rolling(w, min_periods=int(0.75 * w)).std()


def price_feats(H, D, hp, dp):
    out = []

    def at_h(df):
        return df.to_numpy(float)[hp]

    def at_d(df):
        return df.to_numpy(float)[dp]
    lc = _lg(H['C'])
    for L in (1, 2, 4, 8, 12, 24, 48, 72, 168, 336):
        ap(out, f'ph_ret{L}h', 'price', at_h(lc - lc.shift(L)))
    DC = D['C']
    dlc = _lg(DC)
    dr = dlc.diff()
    for k in (1, 2, 3, 5, 7, 14, 28, 56, 90, 180):
        ap(out, f'pd_ret{k}d', 'price', at_d(dlc - dlc.shift(k)))
    ap(out, 'pd_vol28', 'price', at_d(dr.rolling(28, min_periods=20).std()))
    ap(out, 'pd_vol90', 'price', at_d(dr.rolling(90, min_periods=60).std()))
    ap(out, 'pd_skew28', 'price', at_d(dr.rolling(28, min_periods=20).skew()))
    ap(out, 'pd_hi28', 'price', at_d(dlc - np.log(DC.rolling(28, min_periods=20).max())))
    ap(out, 'pd_lo28', 'price', at_d(dlc - np.log(DC.rolling(28, min_periods=20).min())))
    ap(out, 'pd_ma7v28', 'price', at_d(np.log(DC.rolling(7, min_periods=5).mean()) - np.log(DC.rolling(28, min_periods=20).mean())))
    b = dr[BTC]
    cov = dr.mul(b, axis=0).rolling(28, min_periods=20).mean() - dr.rolling(28, min_periods=20).mean().mul(b.rolling(28, min_periods=20).mean(), axis=0)
    ap(out, 'pd_beta28', 'price', at_d(cov.div(b.rolling(28, min_periods=20).var(), axis=0)))
    DQ = D['QV'].where(D['QV'] > 0)
    ap(out, 'pd_amihud28', 'price', at_d(_lg((dr.abs() / DQ).rolling(28, min_periods=20).mean())))
    ret7 = dlc - dlc.shift(7)
    ap(out, 'pd_rsbtc7', 'price', at_d(ret7.sub(ret7[BTC], axis=0)))
    return out


def flow_feats(H, D, hp, dp):
    out = []

    def at_h(df):
        return df.to_numpy(float)[hp]

    def at_d(df):
        return df.to_numpy(float)[dp]
    DQ = D['QV'].where(D['QV'] > 0)
    DTB, DCN = D['TB'], D['CNT'].where(D['CNT'] > 0)
    SH = DTB / DQ
    tbs = {}
    for w in (1, 3, 7, 14, 28):
        tbs[w] = DTB.rolling(w, min_periods=w).sum() / DQ.rolling(w, min_periods=w).sum()
        ap(out, f'fd_tbs{w}d', 'flow', at_d(tbs[w]))
    ap(out, 'fd_v42_tbshare28', 'flow', at_d(SH.rolling(28, min_periods=28).mean()))  # V42 feature: 28-day mean of daily share
    ap(out, 'fd_tbs_chg7v28', 'flow', at_d(tbs[7] - tbs[28]))
    ap(out, 'fd_tbs_chg3v28', 'flow', at_d(tbs[3] - tbs[28]))
    m7 = SH.rolling(7, min_periods=7).mean()
    ap(out, 'fd_tbs_wkchg', 'flow', at_d(m7 - m7.shift(7)))
    q7 = DQ.rolling(7, min_periods=7).mean()
    q28 = DQ.rolling(28, min_periods=28).mean()
    q90 = DQ.rolling(90, min_periods=60).mean()
    ap(out, 'fd_qv_1vs7', 'flow', at_d(_lg(DQ) - _lg(q7)))
    ap(out, 'fd_qv_7vs28', 'flow', at_d(_lg(q7) - _lg(q28)))
    ap(out, 'fd_qv_7vs90', 'flow', at_d(_lg(q7) - _lg(q90)))
    ap(out, 'fd_cnt_1vs28', 'flow', at_d(_lg(DCN) - _lg(DCN.rolling(28, min_periods=28).mean())))
    ap(out, 'fd_cnt_7vs28', 'flow', at_d(_lg(DCN.rolling(7, min_periods=7).mean()) - _lg(DCN.rolling(28, min_periods=28).mean())))
    sz7 = _lg(DQ.rolling(7, min_periods=7).sum() / DCN.rolling(7, min_periods=7).sum())
    sz28 = _lg(DQ.rolling(28, min_periods=28).sum() / DCN.rolling(28, min_periods=28).sum())
    ap(out, 'fd_avgsz7', 'flow', at_d(sz7))
    ap(out, 'fd_avgsz_chg', 'flow', at_d(sz7 - sz28))
    ap(out, 'fd_lqv28', 'flow', at_d(_lg(q28)))

    QH = H['QV'].where(H['QV'] > 0)
    CNh = H['CNT'].where(H['CNT'] > 0)
    TBh = H['TB']
    for w in (4, 12, 24, 72, 168):
        ap(out, f'fh_tbs{w}h', 'flow', at_h(rs(TBh, w) / rs(QH, w)))
    ap(out, 'fh_tbs1h', 'flow', at_h(TBh / QH))
    ap(out, 'fh_tbs_chg24v168', 'flow', at_h(rs(TBh, 24) / rs(QH, 24) - rs(TBh, 168) / rs(QH, 168)))
    ap(out, 'fh_lcnt24', 'flow', at_h(_lg(rm(CNh, 24))))
    ap(out, 'fh_cnt_chg24v168', 'flow', at_h(_lg(rm(CNh, 24)) - _lg(rm(CNh, 168))))
    ap(out, 'fh_cnt_1h', 'flow', at_h(_lg(CNh) - _lg(rm(CNh, 168))))
    sz24 = _lg(rs(QH, 24) / rs(CNh, 24))
    ap(out, 'fh_avgsz24', 'flow', at_h(sz24))
    ap(out, 'fh_avgsz_chg24v168', 'flow', at_h(sz24 - _lg(rs(QH, 168) / rs(CNh, 168))))
    ap(out, 'fh_qv_1h', 'flow', at_h(_lg(QH) - _lg(rm(QH, 168))))
    ap(out, 'fh_qv_24v168', 'flow', at_h(_lg(rm(QH, 24)) - _lg(rm(QH, 168))))
    return out


def funding_feats(Fu, PR, keep, tms, dp):
    """Funding per symbol from prints with time <= t, premium index from completed days. Also returns the target sum fund."""
    out = []
    T, N = len(tms), len(keep)
    names = ['fn_last', 'fn_mean_last3', 'fn_mean_last9', 'fn_mean_last21', 'fn_mean_last84',
             'fn_sum_last21', 'fn_sum_last84', 'fn_last_dev21', 'fn_mean3_chg']
    FN = {n: np.full((T, N), np.nan, np.float32) for n in names}
    fund = np.full((T, N), np.nan)
    for j, s in enumerate(keep):
        if s not in Fu:
            continue
        ts, rate, cs = Fu[s]
        p = np.searchsorted(ts, tms, side='right')

        def msum(k):
            return np.where(p >= k, cs[p] - cs[np.maximum(p - k, 0)], np.nan)
        m3, m21 = msum(3) / 3, msum(21) / 21
        last = np.where(p >= 1, rate[np.maximum(p - 1, 0)], np.nan)
        vals = {'fn_last': last, 'fn_mean_last3': m3, 'fn_mean_last9': msum(9) / 9, 'fn_mean_last21': m21,
                'fn_mean_last84': msum(84) / 84, 'fn_sum_last21': msum(21), 'fn_sum_last84': msum(84),
                'fn_last_dev21': last - m21, 'fn_mean3_chg': m3 - m21}
        for n, v in vals.items():
            FN[n][:, j] = v
        # target: settlements with time in (t+1h, t+5h]; NaN before the symbol's first print
        lo = np.searchsorted(ts, tms + HOUR, side='right')
        hi = np.searchsorted(ts, tms + 5 * HOUR, side='right')
        fund[:, j] = np.where(tms + 5 * HOUR >= ts[0], cs[hi] - cs[lo], np.nan)
    for n in names:
        out.append((n, 'funding', FN[n]))
    del FN

    def at_d(df):
        return df.to_numpy(float)[dp]
    ap(out, 'pm_d1', 'funding', at_d(PR))
    ap(out, 'pm_mean7', 'funding', at_d(PR.rolling(7, min_periods=5).mean()))
    ap(out, 'pm_mean28', 'funding', at_d(PR.rolling(28, min_periods=20).mean()))
    ap(out, 'pm_dev28', 'funding', at_d(PR - PR.rolling(28, min_periods=20).mean()))
    return out, fund


def positioning_feats(H, M, hp):
    out = []

    def at_h(df):
        return df.to_numpy(float)[hp]
    QH = H['QV'].where(H['QV'] > 0)
    lo_oi = _lg(M['OI'])
    for w in (6, 24, 72, 168):
        ap(out, f'po_oi_chg{w}h', 'positioning', at_h(lo_oi - lo_oi.shift(w)))
    ap(out, 'po_oi_vs_qv168', 'positioning', at_h(lo_oi - _lg(rm(QH, 168))))
    ls24, ls168 = _lg(rm(M['LSR'], 24)), _lg(rm(M['LSR'], 168))
    tl24, tl168 = _lg(rm(M['TLS'], 24)), _lg(rm(M['TLS'], 168))
    tk24, tk168 = _lg(rm(M['TKR'], 24)), _lg(rm(M['TKR'], 168))
    ap(out, 'po_lsr24', 'positioning', at_h(ls24))
    ap(out, 'po_lsr_chg', 'positioning', at_h(ls24 - ls168))
    ap(out, 'po_tls24', 'positioning', at_h(tl24))
    ap(out, 'po_tls_chg', 'positioning', at_h(tl24 - tl168))
    ap(out, 'po_tkr24', 'positioning', at_h(tk24))
    ap(out, 'po_tkr168', 'positioning', at_h(tk168))
    ap(out, 'po_tkr_chg', 'positioning', at_h(tk24 - tk168))
    ap(out, 'po_top_vs_glob24', 'positioning', at_h(tl24 - ls24))
    return out


def intraday_feats(H, HG, hp):
    out = []

    def at_h(df):
        return df.to_numpy(float)[hp]
    C, Hh, Lw = H['C'], H['H'], H['L']
    QH = H['QV'].where(H['QV'] > 0)
    lc = _lg(C)
    r = lc.diff()
    r2 = r * r
    pos2 = r2.where(r > 0, 0.0).where(r.notna())
    neg2 = r2.where(r < 0, 0.0).where(r.notna())
    ap(out, 'ih_rv24', 'intraday', at_h(rsd(r, 24)))
    ap(out, 'ih_rv72', 'intraday', at_h(rsd(r, 72)))
    ap(out, 'ih_rv168', 'intraday', at_h(rsd(r, 168)))
    ap(out, 'ih_skew24', 'intraday', at_h(r.rolling(24, min_periods=18).skew()))
    ap(out, 'ih_skew168', 'intraday', at_h(r.rolling(168, min_periods=126).skew()))
    ap(out, 'ih_kurt168', 'intraday', at_h(r.rolling(168, min_periods=126).kurt()))
    for w in (24, 168):
        ap(out, f'ih_ud{w}', 'intraday', at_h((rs(pos2, w) - rs(neg2, w)) / rs(r2, w)))
    ap(out, 'ih_max24', 'intraday', at_h(r.rolling(24, min_periods=18).max()))
    ap(out, 'ih_min24', 'intraday', at_h(r.rolling(24, min_periods=18).min()))
    late = pd.Series((HG.hour >= 18).astype(float), index=HG)
    ap(out, 'ih_late24', 'intraday', at_h(rs(r.mul(late, axis=0), 24) / rs(r.abs(), 24)))
    for w in (24, 168):
        hi_w = Hh.rolling(w, min_periods=int(0.75 * w)).max()
        lo_w = Lw.rolling(w, min_periods=int(0.75 * w)).min()
        ap(out, f'ih_clv{w}', 'intraday', at_h(((C - lo_w) / (hi_w - lo_w)).where(hi_w > lo_w)))
        ap(out, f'ih_rng{w}', 'intraday', at_h(rm((Hh - Lw) / C, w)))
    ap(out, 'ih_conc24', 'intraday', at_h(QH.rolling(24, min_periods=18).max() / rs(QH, 24)))
    up = (r > 0).astype(float).where(r.notna())
    ap(out, 'ih_up24', 'intraday', at_h(rm(up, 24)))
    ap(out, 'ih_up168', 'intraday', at_h(rm(up, 168)))
    ap(out, 'ih_absmove24', 'intraday', at_h(rm(r.abs(), 24)))
    hod = HG.hour
    for nm, mk in {'asia': hod < 8, 'eu': (hod >= 8) & (hod < 16), 'us': hod >= 16}.items():
        sess = QH.mul(pd.Series(mk.astype(float), index=HG), axis=0)
        ap(out, f'ih_sess_{nm}168', 'intraday', at_h(rs(sess, 168) / rs(QH, 168)))
    return out


def universe():
    """Perp symbols with a daily archive file (month <= 2023-10) or a delisted futures folder, minus ROT_orderlevel.why_excluded (V49 rule)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from ROT_orderlevel import why_excluded
    names = set()
    for f in KD.iterdir():
        m = re.match(r'^(.+?)-1d-(\d{4})-(\d{2})\.zip$', f.name)
        if m and ym_ok(f'{m.group(2)}-{m.group(3)}', pd.Timestamp('2023-11-01')):
            names.add(m.group(1))
    names |= {p.name for p in (EXT / 'binance_delisted/data/futures/um/monthly/klines').iterdir() if p.is_dir()}
    return sorted(s for s in names if s.endswith('USDT') and not why_excluded(s))



def build(cut=DEFAULT_CUT):
    cut = pd.Timestamp(cut)
    keep = universe()
    N, btc = len(keep), keep.index(BTC)
    Hr, hinf = load_hourly(keep, cut)
    Dy, dinf = load_daily(keep, cut)
    Pm, pinf = load_premium(keep, cut)
    Fu, finf = load_funding(keep, cut)
    Mt, minf = load_metrics(keep, cut)

    tt = pd.date_range(T0, LAST_T, freq='4h')
    tt = tt[np.asarray(tt + pd.Timedelta(hours=1) < cut)]
    tms = ms_arr(tt)
    T = len(tt)
    hp = (tms - G0MS) // HOUR - 1              # bar t-1h: last closed hourly bar at t
    hn = hp + 2                                # bar t+1h: fill bar
    dp = (tms - tms % DAY - G0MS) // DAY - 1   # last completed UTC day at t
    HG = pd.date_range(G0, periods=NH, freq='h')
    DG = pd.date_range(G0, periods=ND, freq='D')
    H = {k: pd.DataFrame(v, index=HG, columns=keep) for k, v in Hr.items()}
    D = {k: pd.DataFrame(v, index=DG, columns=keep) for k, v in Dy.items()}
    PR = pd.DataFrame(Pm, index=DG, columns=keep)
    M = {k: pd.DataFrame(v, index=HG, columns=keep).shift(1) for k, v in Mt.items()}  # A1: rows <= t-1h, so bar t-2h
    del Hr, Dy, Pm, Mt

    # universe: top N by 30-day median daily quote volume (completed days), 1h bar at t-1h present
    med = D['QV'].where(D['QV'] > 0).rolling(30, min_periods=30).median().to_numpy(float)[dp]
    hv = H['C'].notna().to_numpy()[hp]
    rk = pd.DataFrame(np.where(hv, med, np.nan)).rank(axis=1, ascending=False, method='first').to_numpy()
    elig100, elig45 = rk <= 100, rk <= 45
    px = H['O'].to_numpy(float)[hn]

    feats = []
    feats += price_feats(H, D, hp, dp)
    feats += flow_feats(H, D, hp, dp)
    fo, fund = funding_feats(Fu, PR, keep, tms, dp)
    feats += fo
    feats += positioning_feats(H, M, hp)
    feats += intraday_feats(H, HG, hp)
    del H, D, M, PR, Fu

    F = len(feats)
    X = np.empty((T, N, F), np.float32)
    names, groups = [], []
    for j in range(F):
        nm, grp, arr = feats[j]
        X[:, :, j] = arr
        names.append(nm)
        groups.append(grp)
        feats[j] = None
    mx = max(hinf['max_ts'], dinf['max_ts'], pinf['max_ts'], finf['max_ts'], minf['max_ts'])
    info = dict(files=dict(hourly=hinf['files'], daily=dinf['files'], premium=pinf['files'], funding=finf['files'], metrics=minf['files']),
                max_data_ts=str(pd.Timestamp(mx, unit='ms')), n_symbols=N, btc_col=btc, cut=str(cut))
    return dict(t=tms // 1000, sym=np.array(keep), X=X, feat=np.array(names), group=np.array(groups),
                elig100=elig100, elig45=elig45, px=px, fund=fund, btc=np.int64(btc), info=info)


def summarize(out):
    t, X, g, el, el45 = out['t'], out['X'], out['group'], out['elig100'], out['elig45']
    yrs = pd.to_datetime(t, unit='s').year.to_numpy()
    print('X', X.shape, 'T', len(t), 'N', len(out['sym']), 'F', X.shape[2], 'dtype', X.dtype)
    for grp in GROUPS:
        print('group', grp, int((g == grp).sum()), ','.join(out['feat'][g == grp]))
    for y in np.unique(yrs):
        m = yrs == y
        Xe = X[m][el[m]]
        nan = ' '.join(f'{grp}={np.isnan(Xe[:, g == grp]).mean():.3f}' for grp in GROUPS)
        pxn = int((el[m] & np.isnan(out['px'][m])).sum())
        print(y, 'rows', int(m.sum()), 'elig100/row', round(float(el[m].sum(1).mean()), 1), 'elig45/row', round(float(el45[m].sum(1).mean()), 1),
              'NaN share on elig100:', nan, 'px NaN among elig100', pxn)


def main():
    cut = pd.Timestamp(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CUT
    out = build(cut)
    info = out.pop('info')
    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez(OUT, **out)
    print('wrote', OUT, 'info', info, flush=True)
    summarize(out)


if __name__ == '__main__':
    main()
