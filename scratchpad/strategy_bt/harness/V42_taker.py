#!/usr/bin/env python3
"""V42 TRAIN runner (docs/research/V42_PREREG_taker.md, frozen): cross-sectional aggressive-buy share, daily USDT-M.
Opens only archive months <= 2023-10 (filtered by file name before any read). Funding from the v25 panel, rows after 2023-10-31 dropped.
Writes trading_data/cache/v42_train/results.json."""
import json
import math
import os
import pickle
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V12_mom as V  # noqa: E402  read_zip
import forward_score_rot as FSR  # noqa: E402  pit_mask (top 45 by 30d median quote volume, causal)

TD = Path(os.environ['TRADING_DATA_DIR'])
ARCH = TD / 'external/crypto/binance_um_klines_1d_all/zip'
PANEL = TD / 'cache/v25_train/panel.pkl'
OUT = TD / 'cache/v42_train'
END = pd.Timestamp('2023-10-31')
ANCHOR = pd.Timestamp('2020-03-01')
REB = 7
WS, KS, SIGNS = (3, 7, 28), (5, 10), (1, -1)
FEES = {'10bp': 0.001, '20bp': 0.002}
LAGS = {'next_open': 1, 'plus1d': 2}
H1 = (pd.Timestamp('2020-03-01'), pd.Timestamp('2021-12-31'))
H2 = (pd.Timestamp('2022-01-01'), pd.Timestamp('2023-10-30'))
H1T = (pd.Timestamp('2020-05-30'), H1[1])
H2T = (pd.Timestamp('2022-04-01'), H2[1])
FULL = (ANCHOR, H2[1])
ALPHA_BONF = 0.05 / 12


def load_archive(keep):
    rows, used = {}, []
    for f in sorted(ARCH.iterdir()):
        m = re.match(r'^(.+?)-1d-(\d{4})-(\d{2})\.zip$', f.name)
        if not m or m.group(1) not in keep or (int(m.group(2)), int(m.group(3))) > (2023, 10):
            continue
        used.append(f.name)
        rows.setdefault(m.group(1), []).append(V.read_zip(f, [0, 1, 4, 7, 10], ['ts', 'open', 'close', 'qv', 'tbqv']))
    per = {}
    for sym, lst in rows.items():
        d = pd.concat(lst)
        d = d[~d.index.duplicated(keep='last')].sort_index()
        per[sym] = d[d.index <= END]
    idx = pd.date_range(min(d.index.min() for d in per.values()), END, freq='D')
    wide = {c: pd.DataFrame({s: d[c] for s, d in per.items()}).reindex(idx) for c in ('open', 'close', 'qv', 'tbqv')}
    return wide, used


def targets(X, M, K, cols, pos, dec):
    out = {}
    for t in dec:
        x = X.loc[t]
        xs = x[M.loc[t] & x.notna()]
        tg = np.zeros(len(cols))
        if len(xs) >= 2 * K:
            srt = xs.sort_values(kind='mergesort')
            lo = [pos[c] for c in srt.index[:K]]
            hi = [pos[c] for c in srt.index[-K:]]
            tg[hi], tg[lo] = 0.5 / K, -0.5 / K
            assert abs(tg.sum()) < 1e-12 and abs(np.abs(tg).sum() - 1) < 1e-12
        out[t] = tg
    return out


def backtest(effs, Ov, Fv, idx):
    T, n = Ov.shape
    w = np.zeros(n)
    gross, fund, turn = np.zeros(T), np.zeros(T), np.zeros(T)
    miss = np.zeros(T, dtype=int)
    for k in range(T - 1):
        e = effs.get(idx[k])
        if e is not None:
            turn[k] = np.abs(e - w).sum()
            w = e
        o0, o1 = Ov[k], Ov[k + 1]
        with np.errstate(all='ignore'):
            ok = np.isfinite(o0) & np.isfinite(o1) & (o0 > 0)
            ret = np.where(ok, o1 / np.where(ok, o0, 1.0) - 1, 0.0)
        miss[k] = int(np.count_nonzero((w != 0) & ~ok))
        gross[k] = w @ ret
        fund[k] = -(w @ Fv[k])
    return gross, fund, turn, miss


def window(dates, rng):
    return (dates >= rng[0]) & (dates <= rng[1])


def cell(net, dates, rng):
    m = window(dates, rng)
    return {'ret': float(np.prod(1 + net[m]) - 1), 'n_days': int(m.sum())}


def block_test(net, dates):
    m = window(dates, FULL)
    bid = np.asarray((dates[m] - ANCHOR).days // REB)
    blocks = pd.Series(net[m]).groupby(bid).sum().to_numpy()
    t = blocks.mean() / (blocks.std(ddof=1) / math.sqrt(len(blocks)))
    return float(t), float(stats.t.sf(t, len(blocks) - 1)), len(blocks)


def main():
    pan = pickle.load(open(PANEL, 'rb'))
    keep = set(pan['C'].columns)
    wide, used = load_archive(keep)
    O, C, Q, TB = wide['open'], wide['close'], wide['qv'], wide['tbqv']
    idx = O.index
    assert idx.max() <= END and all(int(re.search(r'-(\d{4})-(\d{2})\.zip$', u).group(1)) * 100 + int(re.search(r'-(\d{4})-(\d{2})\.zip$', u).group(2)) <= 202310 for u in used)
    cols = O.columns
    pos = {c: i for i, c in enumerate(cols)}
    F = pan['F'].loc[:END].reindex(index=idx, columns=cols).fillna(0.0)
    Fv, Ov = F.to_numpy(), O.to_numpy(dtype=float)
    S = (TB / Q).where(Q > 0)
    M = FSR.pit_mask(C, Q, 'f12')
    dec = [t for t in idx if t >= ANCHOR and (t - ANCHOR).days % REB == 0 and t + pd.Timedelta(days=2) <= END]

    cfg_res = {}
    for W in WS:
        X = S.rolling(W, min_periods=W).mean()
        for K in KS:
            tg = targets(X, M, K, cols, pos, dec)
            for sign in SIGNS:
                for lag, L in LAGS.items():
                    effs = {t + pd.Timedelta(days=L): sign * tg[t] for t in dec}
                    g, f, tu, miss = backtest(effs, Ov, Fv, idx)
                    key = f"C_W{W}_K{K}_s{'+' if sign > 0 else '-'}_{lag}"
                    cfg_res[key] = dict(W=W, K=K, sign=sign, lag=lag, g=g, f=f, tu=tu, miss=int(miss.sum()))

    dates = idx.to_numpy()
    dates = pd.DatetimeIndex(dates)
    out = {}
    for W in WS:
        for K in KS:
            for sign in SIGNS:
                name = f"C_W{W}_K{K}_s{'+' if sign > 0 else '-'}"
                r = {'cells': {}, 'neighbours': []}
                for lag in LAGS:
                    base = cfg_res[f"{name}_{lag}"]
                    for fk, fee in FEES.items():
                        net = base['g'] + base['f'] - fee * base['tu']
                        r['cells'][f'{fk}|{lag}'] = {'H1': cell(net, dates, H1), 'H2': cell(net, dates, H2)}
                        if lag == 'next_open' and fk == '10bp':
                            r['block_t'], r['block_p'], r['n_blocks'] = block_test(net, dates)
                            r['gross_full'] = cell(base['g'], dates, FULL)['ret']
                            r['funding_full_sum'] = float(base['f'][window(dates, FULL)].sum())
                            r['avg_turnover_per_reb'] = float(base['tu'][window(dates, FULL)].sum() / max(1, (base['tu'][window(dates, FULL)] > 0).sum()))
                            r['missing_opens'] = base['miss']
                        if lag == 'next_open' and fk == '20bp':
                            net20 = net
                            r['trunc'] = {'H1T': cell(net20, dates, H1T)['ret'], 'H2T': cell(net20, dates, H2T)['ret']}
                out[name] = r
    for name, r in out.items():
        W, K, s = int(name.split('_')[1][1:]), int(name.split('_')[2][1:]), 1 if name.endswith('+') else -1
        nb = []
        for W2 in WS:
            if abs(WS.index(W2) - WS.index(W)) == 1:
                nb.append(f"C_W{W2}_K{K}_s{'+' if s > 0 else '-'}")
        for K2 in KS:
            if K2 != K:
                nb.append(f"C_W{W}_K{K2}_s{'+' if s > 0 else '-'}")
        holds = [out[x]['cells']['20bp|next_open']['H1']['ret'] > 0 and out[x]['cells']['20bp|next_open']['H2']['ret'] > 0 for x in nb]
        r['neighbours'] = nb
        r['neighbours_holding'] = int(sum(holds))
        cells_pos = all(c['H1']['ret'] > 0 and c['H2']['ret'] > 0 for c in r['cells'].values())
        r['cells_all_positive'] = cells_pos
        r['bonf_pass'] = r['block_p'] < ALPHA_BONF
        r['neighbour_pass'] = sum(holds) >= math.ceil(0.7 * len(nb))
        r['trunc_pass'] = r['trunc']['H1T'] > 0 and r['trunc']['H2T'] > 0
        r['pass'] = bool(cells_pos and r['bonf_pass'] and r['neighbour_pass'] and r['trunc_pass'])
    n_pass = sum(r['pass'] for r in out.values())
    res = {'prereg': 'docs/research/V42_PREREG_taker.md', 'n_configs': len(out), 'n_pass': int(n_pass),
           'files_opened': len(used), 'last_archive_month_opened': '2023-10', 'data_max_date': str(idx.max().date()),
           'n_symbols': len(cols), 'bonf_alpha': ALPHA_BONF, 'configs': out}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('configs', len(out), 'pass', n_pass, 'files', len(used), 'symbols', len(cols), 'max_date', idx.max().date())
    for name, r in out.items():
        print(name, 'pass' if r['pass'] else 'fail', 'p=%.4f' % r['block_p'], 'nb=%d/%d' % (r['neighbours_holding'], len(r['neighbours'])),
              'cells>0=%s' % r['cells_all_positive'], 'trunc=%s' % r['trunc_pass'])


if __name__ == '__main__':
    main()
