#!/usr/bin/env python3
"""V51 TRAIN runner (docs/research/V51_PREREG_spot_signal.md): V42 C_W28_K10_s+ with the taker share from SPOT klines.
Perp run is a reproduction check against V42. Spot archive months <= 2023-10 only (file name filter before read)."""
import json
import os
import pickle
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V42_taker as V42  # noqa: E402  perp archive loader, backtest, cells, block test, constants
import V12_mom as V  # noqa: E402  read_zip
import forward_score_rot as FSR  # noqa: E402  pit_mask

TD = Path(os.environ['TRADING_DATA_DIR'])
SPOT = TD / 'external/crypto/binance_spot_1d_all/zip'
OUT = TD / 'cache/v51_train'
END = V42.END
K, W = 10, 28
REPRO = {'H1': 1.657959324372599, 'H2': 0.4710051860011468, 'block_p': 0.0025555903287468496}
TOL = 1e-6


def load_spot(keep, idx, cols):
    rows, used = {}, []
    for f in sorted(SPOT.iterdir()):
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
    tb = pd.DataFrame({s: d['tbqv'] for s, d in per.items()}).reindex(index=idx, columns=cols)
    qv = pd.DataFrame({s: d['qv'] for s, d in per.items()}).reindex(index=idx, columns=cols)
    return tb, qv, used


def combined(Xp, Xs, M):
    ok = M & Xp.notna() & Xs.notna()
    rp = Xp.where(ok).rank(axis=1, pct=True)
    rs = Xs.where(ok).rank(axis=1, pct=True)
    return ((rp + rs) / 2).where(ok)


def evaluate(tg, dates, Ov, Fv, idx, dec):
    out = {'cells': {}, 'days_without_book': int(sum(not tg[t].any() for t in dec))}
    for lag, L in V42.LAGS.items():
        effs = {t + pd.Timedelta(days=L): tg[t] for t in dec}
        g, f, tu, miss = V42.backtest(effs, Ov, Fv, idx)
        for fk, fee in V42.FEES.items():
            net = g + f - fee * tu
            out['cells'][f'{fk}|{lag}'] = {'H1': V42.cell(net, dates, V42.H1), 'H2': V42.cell(net, dates, V42.H2)}
            if (fk, lag) == ('10bp', 'next_open'):
                out['block_t'], out['block_p'], out['n_blocks'] = V42.block_test(net, dates)
                m = V42.window(dates, V42.FULL)
                out['gross_full'] = V42.cell(g, dates, V42.FULL)['ret']
                out['funding_full_sum'] = float(f[m].sum())
                out['avg_turnover_per_reb'] = float(tu[m].sum() / max(1, (tu[m] > 0).sum()))
                out['missing_opens'] = int(miss.sum())
            if (fk, lag) == ('20bp', 'next_open'):
                out['trunc'] = {'H1T': V42.cell(net, dates, V42.H1T)['ret'], 'H2T': V42.cell(net, dates, V42.H2T)['ret']}
    c = out['cells']
    out['pos_both_halves_10bp_next_open'] = bool(c['10bp|next_open']['H1']['ret'] > 0 and c['10bp|next_open']['H2']['ret'] > 0)
    out['all_cells_pos'] = bool(all(v['H1']['ret'] > 0 and v['H2']['ret'] > 0 for v in c.values()))
    out['trunc_pos'] = bool(out['trunc']['H1T'] > 0 and out['trunc']['H2T'] > 0)
    return out


def main():
    pan = pickle.load(open(V42.PANEL, 'rb'))
    keep = set(pan['C'].columns)
    wide, used_p = V42.load_archive(keep)
    O, C, Q, TB = wide['open'], wide['close'], wide['qv'], wide['tbqv']
    idx = O.index
    cols = O.columns
    pos = {c: i for i, c in enumerate(cols)}
    F = pan['F'].loc[:END].reindex(index=idx, columns=cols).fillna(0.0)
    Fv, Ov = F.to_numpy(), O.to_numpy(dtype=float)
    dates = pd.DatetimeIndex(idx.to_numpy())
    M = FSR.pit_mask(C, Q, 'f12')
    dec = [t for t in idx if t >= V42.ANCHOR and (t - V42.ANCHOR).days % V42.REB == 0 and t + pd.Timedelta(days=2) <= END]

    stb, sqv, used_s = load_spot(keep, idx, cols)
    for u in used_s:
        y, mo = re.search(r'-(\d{4})-(\d{2})\.zip$', u).groups()
        assert (int(y), int(mo)) <= (2023, 10), u

    Xp = (TB / Q).where(Q > 0).rolling(W, min_periods=W).mean()
    Xs = (stb / sqv).where(sqv > 0).rolling(W, min_periods=W).mean()
    Xc = combined(Xp, Xs, M)
    targets = {
        'perp_repro': V42.targets(Xp, M, K, cols, pos, dec),
        'spot': V42.targets(Xs, M, K, cols, pos, dec),
        'combined': V42.targets(Xc, M, K, cols, pos, dec),
    }
    res = {name: evaluate(tg, dates, Ov, Fv, idx, dec) for name, tg in targets.items()}

    p = res['perp_repro']
    repro = (abs(p['cells']['10bp|next_open']['H1']['ret'] - REPRO['H1']) < TOL
             and abs(p['cells']['10bp|next_open']['H2']['ret'] - REPRO['H2']) < TOL
             and abs(p['block_p'] - REPRO['block_p']) < TOL)
    assert repro, ('perp reproduction mismatch vs V42', p['cells']['10bp|next_open'], p['block_p'])

    rc = {'H1': [], 'H2': []}
    cov = {'H1': [], 'H2': []}
    for t in dec:
        half = 'H1' if t <= V42.H1[1] else 'H2'
        m = M.loc[t]
        xp, xs = Xp.loc[t], Xs.loc[t]
        ok = m & xp.notna() & xs.notna()
        cov[half].append((int(m.sum()), int((m & xs.notna()).sum())))
        if ok.sum() >= 10:
            rc[half].append(pd.Series(xp[ok].to_numpy()).corr(pd.Series(xs[ok].to_numpy()), method='spearman'))
    rank = {h: {'mean_spearman': float(np.mean(rc[h])), 'n_dates': len(rc[h])} for h in ('H1', 'H2')}
    coverage = {}
    for h in ('H1', 'H2'):
        a = np.array([x for x, _ in cov[h]])
        b = np.array([y for _, y in cov[h]])
        coverage[h] = {'mean_pit_names': float(a.mean()), 'mean_pit_with_spot': float(b.mean()), 'share_with_spot': float(b.sum() / a.sum())}
    ever = M.loc[dec].any()
    pit_ever = int(ever.sum())
    pit_ever_spot = int((ever & Xs.loc[dec].notna().any()).sum())

    s = res['spot']
    trig = []
    if not s['pos_both_halves_10bp_next_open']:
        trig.append('A1')
    if not s['block_p'] < 0.05:
        trig.append('A2')
    if not s['all_cells_pos']:
        trig.append('A3')
    if not s['trunc_pos']:
        trig.append('A4')
    if not (rank['H1']['mean_spearman'] >= 0.2 and rank['H2']['mean_spearman'] >= 0.2):
        trig.append('A5')

    out = {'prereg': 'docs/research/V51_PREREG_spot_signal.md', 'config': 'C_W28_K10_s+', 'repro_ok': bool(repro),
           'files_opened_perp': len(used_p), 'files_opened_spot': len(used_s), 'last_archive_month_opened': '2023-10',
           'data_max_date': str(idx.max().date()), 'n_perp_symbols': len(cols),
           'n_spot_symbols_with_data': int(stb.notna().any().sum()), 'pit_names_ever': pit_ever,
           'pit_names_ever_with_spot': pit_ever_spot, 'coverage': coverage, 'rank_corr_spearman': rank,
           'variants': res, 'against_triggers': trig, 'replication_supported': len(trig) == 0}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False,
                                                 default=lambda o: o.item() if hasattr(o, 'item') else str(o)), encoding='utf-8')
    print('repro_ok', repro, 'files perp', len(used_p), 'spot', len(used_s), 'max_date', idx.max().date())
    for name, r in res.items():
        print(name, 'H1 10bp', round(r['cells']['10bp|next_open']['H1']['ret'], 4), 'H2 10bp', round(r['cells']['10bp|next_open']['H2']['ret'], 4),
              'block_p', round(r['block_p'], 5), 'no_book', r['days_without_book'])
    print('rank_corr', {h: round(v['mean_spearman'], 3) for h, v in rank.items()}, 'coverage', {h: round(v['share_with_spot'], 3) for h, v in coverage.items()})
    print('pit_ever', pit_ever, 'with_spot', pit_ever_spot, 'triggers', trig)


if __name__ == '__main__':
    main()
