#!/usr/bin/env python3
"""V62 POST-HOC DIAGNOSTIC (no new rule, no pass role). Same positions as V42 C_W28_K10_s+ (imported from V42_taker, unchanged).
Decomposes the book's PnL by liquidity (30d median quote volume at entry), by leg, by name; applies a size-dependent
square-root impact model calibrated to V50; reports concentration of PnL in the top 10 name-weeks.
TRAIN only: V42.load_archive keeps archive months <= 2023-10, filtered by file name before any read."""
import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V42_taker as V42  # noqa: E402
import forward_score_rot as FSR  # noqa: E402

TD = Path(os.environ['TRADING_DATA_DIR'])
PANEL = TD / 'cache/v25_train/panel.pkl'
OUT = TD / 'cache/v62_diag'
W, K, L = 28, 10, 1
FEE = 0.001  # 10 bp per unit traded
SIG_WIN = 30  # daily sigma window (V50 used 168 hourly bars; daily analogue)
ACCTS = {'10k': 1e4, '100k': 1e5, '1m': 1e6}
BAND_EDGES = [0, 1e6, 1e7, 1e8, np.inf]
BAND_LABELS = ['<1M', '1-10M', '10-100M', '>=100M']
# V50 Q3 published values: impact drag %/yr (H1, H2) and mean impact bp per priced trade
V50 = {'10k': (0.56, 0.33, 1.8), '100k': (1.76, 1.04, 5.7), '1m': (5.57, 3.30, 17.9)}
H1, H2, FULL = V42.H1, V42.H2, V42.FULL
YRS = {'H1': ((H1[1] - H1[0]).days + 1) / 365.0, 'H2': ((H2[1] - H2[0]).days + 1) / 365.0}


def summ(d, ycal):
    if len(d) == 0:
        return {'n': 0}
    imp = d.imp_1m.fillna(0.0)
    return {'n': int(len(d)), 'net_pp': round(100 * d.net.sum(), 2), 'gross_pp': round(100 * d.gross.sum(), 2),
            'fund_pp': round(100 * d.fund.sum(), 2), 'fee_pp': round(-100 * d.fee.sum(), 2),
            'mean_net_bp': round(1e4 * d.net.mean(), 1), 'win': round(float((d.net > 0).mean()), 3),
            'imp1m_pp_cal': round(-100 * ycal * imp.sum(), 2),
            'net_after_imp1m_pp_cal': round(100 * (d.net - ycal * imp).sum(), 2)}


def top10(d):
    s = d.net.sort_values(ascending=False)
    t = d.loc[s.head(10).index, ['dec', 'name', 'leg', 'med', 'net']].copy()
    t['dec'] = t['dec'].dt.strftime('%Y-%m-%d')
    return {'n_name_weeks': int(len(d)), 'total_pp': round(100 * d.net.sum(), 2),
            'top10_pp': round(100 * s.head(10).sum(), 2),
            'top10_share_of_net': round(float(s.head(10).sum() / d.net.sum()), 3),
            'top10_share_of_abs': round(float(d.net.abs().sort_values(ascending=False).head(10).sum() / d.net.abs().sum()), 3),
            'top10_rows': json.loads(t.to_json(orient='records'))}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    pan = pickle.load(open(PANEL, 'rb'))
    wide, used = V42.load_archive(set(pan['C'].columns))
    O, C, Q, TB = wide['open'], wide['close'], wide['qv'], wide['tbqv']
    idx, cols = O.index, O.columns
    T, n = len(idx), len(cols)
    pos = {c: i for i, c in enumerate(cols)}
    dpos = {t: i for i, t in enumerate(idx)}
    F = pan['F'].loc[:V42.END].reindex(index=idx, columns=cols).fillna(0.0)
    Fv, Ov = F.to_numpy(), O.to_numpy(dtype=float)
    S = (TB / Q).where(Q > 0)
    M = FSR.pit_mask(C, Q, 'f12')
    dec = [t for t in idx if t >= V42.ANCHOR and (t - V42.ANCHOR).days % V42.REB == 0 and t + pd.Timedelta(days=2) <= V42.END]
    tg = V42.targets(S.rolling(W, min_periods=W).mean(), M, K, cols, pos, dec)
    have = C.notna() & (C.notna().cumsum() >= 30)
    med = Q.where(have).rolling(30, min_periods=30).median().where(have)
    sig = np.log(C.where(C > 0)).diff().rolling(SIG_WIN, min_periods=SIG_WIN).std(ddof=1)

    # same schedule and accounting as V42.backtest, but keeping per-name contributions
    evk = {dpos[t + pd.Timedelta(days=L)]: t for t in dec}
    w = np.zeros(n)
    contrib, fcon, turn = np.zeros((T, n)), np.zeros((T, n)), np.zeros(T)
    events = []
    for k in range(T - 1):
        if k in evk:
            t = evk[k]
            e = tg[t]
            dw = e - w
            turn[k] = np.abs(dw).sum()
            events.append((k, t, e.copy(), dw.copy()))
            w = e.copy()
        o0, o1 = Ov[k], Ov[k + 1]
        with np.errstate(all='ignore'):
            ok = np.isfinite(o0) & np.isfinite(o1) & (o0 > 0)
            ret = np.where(ok, o1 / np.where(ok, o0, 1.0) - 1, 0.0)
        contrib[k] = w * ret
        fcon[k] = -w * Fv[k]
    gross, fund = contrib.sum(1), fcon.sum(1)
    dates = pd.DatetimeIndex(idx)
    net10 = gross + fund - FEE * turn
    net20 = gross + fund - 2 * FEE * turn
    repro = {'10bp_H1': V42.cell(net10, dates, H1)['ret'], '10bp_H2': V42.cell(net10, dates, H2)['ret'],
             '20bp_H1': V42.cell(net20, dates, H1)['ret'], '20bp_H2': V42.cell(net20, dates, H2)['ret'],
             '10bp_full': V42.cell(net10, dates, FULL)['ret'], 'events': len(events), 'files': len(used)}
    print('REPRO', json.dumps(repro))

    kends = [e[0] for e in events[1:]] + [T]
    recs = []
    for (k, t, e, dw), kend in zip(events, kends):
        gi, fi = contrib[k:kend].sum(0), fcon[k:kend].sum(0)
        for i in np.nonzero((e != 0) | (dw != 0))[0]:
            recs.append(dict(k=k, dec=t, name=cols[i], leg='long' if e[i] > 0 else ('short' if e[i] < 0 else 'exit'),
                             gross=gi[i], fund=fi[i], fee=FEE * abs(dw[i]), absdw=abs(dw[i]),
                             med=med.at[t, cols[i]], sig=sig.at[t, cols[i]]))
    R = pd.DataFrame(recs)
    assert abs(R.gross.sum() + R.fund.sum() - (gross.sum() + fund.sum())) < 1e-9
    assert abs(R.fee.sum() - FEE * turn.sum()) < 1e-9
    R['net'] = R.gross + R.fund - R.fee
    R['half'] = np.where(R.dec.between(*H1), 'H1', np.where(R.dec.between(*H2), 'H2', 'out'))
    for a, A in ACCTS.items():
        R['imp_' + a] = np.where((R.med > 0) & (R.sig > 0), R.absdw * R.sig * np.sqrt(A * R.absdw / R.med), np.nan)
    trades = R[R.absdw > 0]
    priced = trades.imp_1m.notna()

    # calibration to V50 Q3 (same positions; daily proxy for hourly sigma and volume)
    ratios, calib = [], {}
    for a in ACCTS:
        for j, h in enumerate(('H1', 'H2')):
            drag = 100 * R.loc[R.half == h, 'imp_' + a].sum() / YRS[h]
            calib[f'{a}_{h}'] = {'daily_proxy_drag_pct_yr': round(drag, 3), 'V50_drag_pct_yr': V50[a][j],
                                 'ratio_V50_over_proxy': round(V50[a][j] / drag, 3)}
            ratios.append(V50[a][j] / drag)
    ycal = float(np.exp(np.mean(np.log(ratios))))
    for a in ACCTS:
        calib[f'{a}_mean_price_bp_proxy'] = round(1e4 * (trades.loc[priced[priced].index, 'imp_' + a] / trades.loc[priced[priced].index, 'absdw']).mean(), 2)
        calib[f'{a}_V50_mean_bp'] = V50[a][2]
    calib.update({'trades_nonzero_dw': int(len(trades)), 'trades_priced_1m': int(priced.sum()), 'Y_cal': round(ycal, 3)})
    for a, A in ACCTS.items():
        part = (A * trades.absdw / trades.med)[priced]
        calib[f'{a}_part_gt10pct'] = round(float((part > 0.10).mean()), 4)
        calib[f'{a}_part_gt100pct'] = round(float((part > 1.0).mean()), 4)
        calib[f'{a}_part_max'] = round(float(part.max()), 4)

    # net return under impact (rebalance-day cost), compounded as V42.cell
    impact = {}
    for a in ACCTS:
        for ylab, y in (('Y0', 0.0), ('Y1_raw', 1.0), ('Y_cal', ycal)):
            s = np.zeros(T)
            np.add.at(s, R.k.to_numpy(), (R['imp_' + a].fillna(0.0) * y).to_numpy())
            nn = net10 - s
            impact[f'{a}|{ylab}'] = {h: round(100 * V42.cell(nn, dates, rng)['ret'], 2) for h, rng in (('H1', H1), ('H2', H2), ('full', FULL))}

    R['tercile'] = None
    held = R[R.leg != 'exit'].copy()
    edges_t = np.quantile(held.med.dropna(), [1 / 3, 2 / 3])
    R['tercile'] = pd.Series(np.digitize(R.med, edges_t), index=R.index).map({0: 'T1 low', 1: 'T2 mid', 2: 'T3 high'})
    R['band'] = pd.cut(R.med, BAND_EDGES, labels=BAND_LABELS, right=False).astype(object)
    held = R[R.leg != 'exit']
    table = {'tercile_edges_usd': [round(float(x)) for x in edges_t]}
    for dim, labels in (('tercile', ['T1 low', 'T2 mid', 'T3 high']), ('band', BAND_LABELS)):
        tb = {}
        for h in ('H1', 'H2', 'all'):
            hh = held if h == 'all' else held[held.half == h]
            for leg in ('long', 'short', 'both'):
                ll = hh if leg == 'both' else hh[hh.leg == leg]
                for lab in labels:
                    tb[f'{h}|{leg}|{lab}'] = summ(ll[ll[dim] == lab], ycal)
        table[dim] = tb
    table['exit_costs'] = {h: summ(R[(R.leg == 'exit') & ((R.half == h) if h != 'all' else True)], ycal)
                           for h in ('H1', 'H2', 'all')}
    table['by_name_top_bottom'] = {}
    nm = held.groupby('name').net.sum().sort_values()
    table['by_name_top_bottom'] = {'bottom10_pp': {k: round(100 * v, 2) for k, v in nm.head(10).items()},
                                   'top10_pp': {k: round(100 * v, 2) for k, v in nm.tail(10)[::-1].items()},
                                   'n_names': int(nm.size)}

    conc = {}
    for h in ('H1', 'H2', 'all'):
        conc[h] = top10(held if h == 'all' else held[held.half == h])
    recon = {'additive_net_pp_rows': round(100 * R.net.sum(), 3), 'additive_net_pp_daily': round(100 * net10.sum(), 3),
             'H1_rows_pp': round(100 * R.loc[R.half == 'H1', 'net'].sum(), 2), 'H2_rows_pp': round(100 * R.loc[R.half == 'H2', 'net'].sum(), 2)}
    R.drop(columns=['k']).assign(dec=R.dec.dt.strftime('%Y-%m-%d')).to_csv(OUT / 'v62_name_weeks.csv', index=False)
    res = {'diagnostic': 'post-hoc, TRAIN only, no pass role', 'repro': repro, 'calib': calib, 'impact_net_pct': impact,
           'liquidity': table, 'concentration_held_name_weeks': conc, 'recon': recon,
           'files_opened': len(used), 'data_max': str(idx.max().date())}
    (OUT / 'results.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
    print(json.dumps({k: res[k] for k in ('repro', 'calib', 'impact_net_pct', 'recon')}, ensure_ascii=False))
    print(json.dumps(res['concentration_held_name_weeks'], ensure_ascii=False)[:3000])


if __name__ == '__main__':
    main()
