#!/usr/bin/env python3
"""Capacity diagnostic for the 14/3/8 rotation, drifting convention D, 10bp/side.
Diagnostic on already-seen data only. No parameter search.
Impact per rebalance order: K * sigma_daily * sqrt(p), K=0.5 fixed in advance,
p = order USD / same-day quote volume, sigma = 30d std of daily simple returns known at the decision day.
"""
import json
import os
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V12_mom as V  # noqa: E402
import forward_score_rot as FSR  # noqa: E402
import ROT_orderlevel as RO  # noqa: E402

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/rot_20261224/capacity'
WS, WE = pd.Timestamp('2023-11-01'), pd.Timestamp('2026-11-30')
ACCTS = {'10k': 1e4, '100k': 1e5, '1m': 1e6}
FEE = 0.001
K_IMP = 0.5
SIG_WIN = 30
DAY_MS = 86400000
PRINT_TH = -0.001
MONTH_LO, MONTH_HI = '2023-10', '2026-12'
UA = 'rot-capacity-research/1.0'
ORD_COLS = ['k', 't', 'i', 'frac', 'px', 'qv', 'qvh1', 'sig', 'side']
EP_COLS = ['k', 'i', 't0', 't1', 'dec', 'side', 'pnl', 'lt', 'cens', 'neg8h', 'pr8h']


def _ms(ts):
    ts = np.asarray(ts, dtype=float)
    return np.where(ts > 1e14, ts / 1000.0, ts).astype('int64')


def _read_zip_cols(f, cols):
    with zipfile.ZipFile(f) as z, z.open(z.namelist()[0]) as fh:
        raw = pd.read_csv(fh, header=None)
    d = raw.iloc[:, cols].apply(lambda s: pd.to_numeric(s, errors='coerce')).dropna()
    return d.to_numpy(float)


def fetch_exchange_info():
    err = None
    for host in ('https://fapi.binance.com', 'https://fapi1.binance.com'):
        try:
            req = urllib.request.Request(host + '/fapi/v1/exchangeInfo', headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode('utf-8')), host
        except Exception as e:  # network failure is reported, not hidden
            err = repr(e)
    return None, err


def q_stats(x):
    x = pd.Series(x, dtype=float)
    bad = int((~np.isfinite(x)).sum())
    x = x[np.isfinite(x)]
    if not len(x):
        return {'n': 0, 'nonfinite': bad}
    return {'n': int(len(x)), 'nonfinite': bad, 'p50': float(x.quantile(.5)), 'p90': float(x.quantile(.9)),
            'p99': float(x.quantile(.99)), 'max': float(x.max()), 'share_gt_1pct': float((x > .01).mean()),
            'share_gt_5pct': float((x > .05).mean()), 'share_gt_10pct': float((x > .10).mean())}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    O, C, Q, F, FO = FSR.load(RO.END)
    cols = list(C.columns)
    reasons = {c: RO.why_excluded(c) for c in cols}
    elig = [c for c in cols if reasons[c] is None]
    S = C / C.shift(RO.LB) - 1
    ce, qe = C[elig], Q[elig]
    have = ce.notna() & (ce.notna().cumsum() >= 30)
    med = qe.where(have).rolling(30, min_periods=30).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    M = ((rk <= RO.N_TOP) & med.notna()).reindex(columns=C.columns, fill_value=False)
    med = med.reindex(columns=C.columns)
    medM = med.where(M)
    n_pit = M.sum(axis=1)
    lowrank = medM.rank(axis=1, ascending=True, method='first')
    LT = (lowrank.le(n_pit / 3.0, axis=0) & M).to_numpy(bool)
    sig = C.pct_change(fill_method=None).rolling(SIG_WIN, min_periods=20).std()

    i0 = int(np.flatnonzero(C.index >= RO.ANCHOR)[0])
    dates = C.index[i0:]
    Ov = O.to_numpy(float)[i0:]
    Cv = C.to_numpy(float)[i0:]
    last = pd.DataFrame(Cv).ffill().to_numpy()
    Fv = F.to_numpy(float)[i0:]
    Sv = S.to_numpy(float)[i0:]
    Mv = M.to_numpy(bool)[i0:]
    Qv = Q.to_numpy(float)[i0:]
    sigv = sig.shift(1).to_numpy(float)[i0:]  # known at decision day t-1, used for fill t
    LTv = LT[i0:]
    win = np.asarray((dates >= WS) & (dates <= WE))
    dms = dates.values.astype('datetime64[ms]').astype('int64')
    T, n = Cv.shape
    colpos = {c: j for j, c in enumerate(cols)}

    want = {cols[j] for j in np.flatnonzero(M.loc[WS:WE].any().to_numpy())}

    # 1h first-hour quote volume: bar opening at 00:00 UTC = fill time
    H1 = {}
    for f in (TD / 'external/crypto/binance_um_v8/1h').iterdir():
        m = re.match(r'^(.+?)-1h-(\d{4})-(\d{2})\.zip$', f.name)
        if not m or m.group(1) not in want or not (MONTH_LO <= f'{m.group(2)}-{m.group(3)}' <= MONTH_HI):
            continue
        d = _read_zip_cols(f, [0, 7])
        ts = _ms(d[:, 0])
        sel = ts % DAY_MS == 0
        H1.setdefault(m.group(1), {}).update(zip(ts[sel].tolist(), d[sel, 1].tolist()))

    # raw 8h funding prints for names that were ever in the PIT universe in the window
    pieces = {}
    for f in FSR.FARCH.iterdir():
        m = re.match(r'^(.+?)-fundingRate-(\d{4})-(\d{2})\.zip$', f.name)
        if not m or m.group(1) not in want or not (MONTH_LO <= f'{m.group(2)}-{m.group(3)}' <= MONTH_HI):
            continue
        d = _read_zip_cols(f, [0, 2])
        pieces.setdefault(m.group(1), []).append((_ms(d[:, 0]), d[:, 1]))
    fdir = FSR.FWD / 'funding'
    if fdir.is_dir():
        for p in fdir.glob('*.csv'):
            if p.stem in want:
                df = pd.read_csv(p)
                pieces.setdefault(p.stem, []).append((_ms(df['ts']), df['rate'].to_numpy(float)))
    PR = np.zeros((T, n))
    NEG = np.zeros((T, n))
    for sym, lst in pieces.items():
        ts = np.concatenate([a for a, _ in lst])[::-1]
        rt = np.concatenate([b for _, b in lst])[::-1]
        _, first = np.unique(ts, return_index=True)
        ts, rt = ts[first], rt[first]
        day = (ts // DAY_MS) * DAY_MS
        pos = np.searchsorted(dms, day)
        ok = pos < len(dms)
        ok[ok] = dms[pos[ok]] == day[ok]
        j = colpos[sym]
        np.add.at(PR[:, j], pos[ok], 1.0)
        neg = ok & (rt < PRINT_TH)
        np.add.at(NEG[:, j], pos[neg], 1.0)

    def run(k, A, impact, rec):
        q = np.zeros(n)
        cash = 1.0 / len(RO.OFFS)
        target, pending = None, False
        dec = ((dates - RO.ANCHOR).days % RO.R) == k
        nav = np.zeros(T)
        imp_d = np.zeros(T)
        st = {'imp_miss': 0}
        acc = np.zeros(n)
        t0 = np.zeros(n, int)
        dd = np.zeros(n, int)
        side = np.zeros(n, int)
        lt = np.zeros(n, bool)
        ne = np.zeros(n)
        pr = np.zeros(n)
        eps, orders = [], []
        sh_n, sh_pr, sh_neg, sh_any = (np.zeros(T) for _ in range(4))

        def close(i, t, pnl, cens):
            eps.append((k, int(i), int(t0[i]), int(t), int(dd[i]), int(side[i]), float(pnl),
                        bool(lt[i]), bool(cens), float(ne[i]), float(pr[i])))

        def open_(i, t, f, s):
            t0[i], dd[i], side[i] = t, t - 1, s
            lt[i] = LTv[t - 1, i]
            ne[i] = pr[i] = 0.0
            acc[i] = f

        for t in range(T):
            o = Ov[t]
            ok_o = np.isfinite(o)
            if t > 0:  # no bar at open while holding: close at last close
                for i in np.flatnonzero((q != 0) & ~ok_o):
                    v = q[i] * last[t - 1, i]
                    c = FEE * abs(v)
                    cash += v - c
                    acc[i] += v - c
                    q[i] = 0.0
                    close(i, t, acc[i], False)
                    acc[i] = 0.0
            if target is not None and pending:
                w = np.where(ok_o, target, 0.0)
                E = cash + np.where(q != 0, q * o, 0.0).sum()
                new = np.zeros(n)
                m = w != 0
                new[m] = w[m] * E / o[m]
                dq = np.where(ok_o, new - q, 0.0)
                v = dq * np.where(ok_o, o, 0.0)  # NAV-fraction units; USD = v * A
                cost = FEE * np.abs(v)
                imp = np.zeros(n)
                idx = np.flatnonzero(dq != 0)
                if impact and idx.size:
                    with np.errstate(divide='ignore', invalid='ignore'):
                        ii = K_IMP * sigv[t, idx] * np.sqrt(np.abs(v[idx]) * A / Qv[t, idx]) * np.abs(v[idx])
                    bad = ~np.isfinite(ii)
                    st['imp_miss'] += int(bad.sum())
                    imp[idx] = np.where(bad, 0.0, ii)
                cash -= v.sum() + cost.sum() + imp.sum()
                imp_d[t] = imp.sum()
                if rec:
                    h1day = int(dms[t])
                    for i in idx:
                        orders.append((k, t, int(i), abs(v[i]), o[i], Qv[t, i],
                                       H1.get(cols[i], {}).get(h1day, np.nan), sigv[t, i], int(np.sign(new[i]))))
                for i in idx:
                    old, nw = q[i], new[i]
                    f = -v[i] - cost[i] - imp[i]
                    if old != 0 and nw == 0:
                        acc[i] += f
                        close(i, t, acc[i], False)
                        acc[i] = 0.0
                    elif old == 0:
                        open_(i, t, f, int(np.sign(nw)))
                    elif np.sign(old) == np.sign(nw):
                        acc[i] += f
                    else:  # sign flip: split into close leg and reopen leg
                        fr = abs(old) / (abs(old) + abs(nw))
                        f1 = old * o[i] - (cost[i] + imp[i]) * fr
                        acc[i] += f1
                        close(i, t, acc[i], False)
                        open_(i, t, f - f1, int(np.sign(nw)))
                    q[i] = nw
                pending = False
            po = np.where(ok_o, o, last[t])
            fpy = np.where(q != 0, q * po * Fv[t], 0.0)
            cash -= fpy.sum()
            acc -= fpy
            sh = q < 0
            ne[sh] += NEG[t, sh]
            pr[sh] += PR[t, sh]
            sh_n[t] = sh.sum()
            sh_pr[t] = PR[t, sh].sum()
            sh_neg[t] = NEG[t, sh].sum()
            sh_any[t] = (NEG[t, sh] > 0).sum()
            cl = Cv[t]
            pc = np.where(np.isfinite(cl), cl, last[t])
            nav[t] = cash + np.where(q != 0, q * pc, 0.0).sum()
            if dec[t]:
                ok = Mv[t] & np.isfinite(cl) & np.isfinite(Sv[t])
                target = V.target(Sv[t], ok)
                pending = True
        for i in np.flatnonzero(q != 0):
            close(i, T - 1, acc[i] + q[i] * last[T - 1, i], True)
        return {'nav': nav, 'imp': imp_d, 'imp_miss': st['imp_miss'], 'eps': eps, 'orders': orders,
                'sh_n': sh_n, 'sh_pr': sh_pr, 'sh_neg': sh_neg, 'sh_any': sh_any}

    def agg_ret(runs):
        nav = sum(r['nav'] for r in runs)
        return nav / np.r_[1.0, nav[:-1]] - 1

    OFFS = RO.OFFS
    base = [run(k, 1.0, False, True) for k in OFFS]
    rb = agg_ret(base)
    chk = RO.ret_stats(rb[win])['cagr']
    expected = json.loads((TD / 'cache/rot_20261224/rot_orderlevel_results.json').read_text(encoding='utf-8'))[
        'runs']['D_10bp']['windows']['2023-11..2026-11']['sleeve']['cagr']
    assert abs(chk - expected) < 1e-9, f'replication mismatch {chk} vs {expected}'
    print(f'REPLICATION OK window CAGR no-impact {chk:.6f} == saved D_10bp {expected:.6f}', flush=True)

    yrs = win.sum() / 365.25
    res = {'replication_cagr': chk, 'assumptions': {
        'convention': 'D drifting, 10bp per side, fills at next open, 3 offsets as 1/3 books',
        'impact': f'{K_IMP} * sigma30_daily(known at decision) * sqrt(USD_order / same_day_quote_volume)',
        'order_usd': 'NAV-fraction order x account size (account grows with strategy NAV path; ratios use no-impact path)',
        'same_day_volume': 'daily quote volume of fill day (uses fill-day total, ex-ante look-ahead)',
        'first_hour': '1h quote volume of the 00:00 UTC bar (fill time) from binance_um_v8/1h',
        'funding': 'raw 8h prints, short name-days; print < -0.1% counted; sign: short pays when rate<0',
        'universe': 'PIT top45 by 30d median quote volume, RO.why_excluded filter, unchanged'}}
    res['cagr_noimpact_window'] = RO.ret_stats(rb[win])

    res['impact'] = {}
    for an, A in ACCTS.items():
        runs = [run(k, A, True, False) for k in OFFS]
        r = agg_ret(runs)
        imp_tot = sum(x['imp'] for x in runs)
        avg = sum(x['nav'] for x in runs)[win].mean()
        s = RO.ret_stats(r[win])
        s['impact_cost_ann_pct'] = float(imp_tot[win].sum() / avg / yrs * 100)
        s['impact_missing_orders'] = int(sum(x['imp_miss'] for x in runs))
        res['impact'][an] = s
        print(f"IMPACT {an}: CAGR {s['cagr']*100:.2f}% MDD {s['mdd']*100:.1f}% impact {s['impact_cost_ann_pct']:.2f}%/y", flush=True)

    # orders (no-impact path; sizes scale linearly with account)
    od = pd.DataFrame([o for x in base for o in x['orders']], columns=ORD_COLS)
    od['sym'] = [cols[i] for i in od.i]
    od['date'] = dates[od.t.to_numpy()]
    od = od[(od.date >= WS) & (od.date <= WE)].reset_index(drop=True)
    res['orders_n_window'] = int(len(od))
    res['orders_by_account'] = {}
    for an, A in ACCTS.items():
        usd = od.frac * A
        r_same = usd / od.qv
        r_h1 = usd / od.qvh1
        od[f'usd_{an}'], od[f'r_{an}'], od[f'h_{an}'] = usd, r_same, r_h1
        res['orders_by_account'][an] = {'usd': q_stats(usd), 'ratio_same_day_qv': q_stats(r_same),
                                        'ratio_first_hour_qv': q_stats(r_h1)}
        print(f"ORDERS {an}: usd p50 {usd.median():.0f} max {usd.max():.0f} | same-day qv p50 {r_same.median():.4%} "
              f"p90 {r_same.quantile(.9):.4%} | 1h qv p50 {r_h1.median():.4%} p90 {r_h1.quantile(.9):.4%} "
              f"(1h missing {int(r_h1.isna().sum())})", flush=True)

    tab = od.groupby('sym')['r_1m'].agg(n='count', p50='median', p90=lambda s: s.quantile(.9), mx='max')
    tab = tab[tab.n >= 5].sort_values('p90', ascending=False)
    res['worst_names_1m_same_day'] = tab.head(10).reset_index().to_dict('records')
    tab_h = od.groupby('sym')['h_1m'].agg(p90=lambda s: s.quantile(.9), n=lambda s: s.notna().sum())
    res['worst_names_1m_first_hour_p90'] = tab_h[tab_h.n >= 5].sort_values('p90', ascending=False).head(10).reset_index().to_dict('records')

    info, src = fetch_exchange_info()
    if info:
        fl = {}
        for s in info['symbols']:
            if s['symbol'] not in want:
                continue
            f = {x['filterType']: x for x in s['filters']}
            lot = f.get('MARKET_LOT_SIZE') or f.get('LOT_SIZE') or {}
            mn = f.get('MIN_NOTIONAL') or {}
            fl[s['symbol']] = {'minQty': float(lot.get('minQty', 0)), 'step': float(lot.get('stepSize', 0)),
                               'minNotional': float(mn.get('notional', mn.get('minNotional', 0)) or 0),
                               'status': s.get('status'), 'ctype': s.get('contractType')}
        od['minQty'] = od.sym.map(lambda s: fl.get(s, {}).get('minQty', np.nan))
        od['step'] = od.sym.map(lambda s: fl.get(s, {}).get('step', np.nan))
        od['minNot'] = od.sym.map(lambda s: fl.get(s, {}).get('minNotional', np.nan))
        res['exchange_info_source'] = src
        res['exchange_info_names_matched'] = int(od.sym.isin(list(fl)).sum())
        res['exchange_info_orders_unmatched'] = int((~od.sym.isin(list(fl))).sum())
        res['min_notional_median_max'] = [float(pd.Series([v['minNotional'] for v in fl.values()]).median()),
                                          float(pd.Series([v['minNotional'] for v in fl.values()]).max())]
        res['lot'] = {}
        for an in ACCTS:
            usd = od[f'usd_{an}']
            qty = usd / od.px
            floored = np.floor(qty / od.step + 1e-9) * od.step
            res['lot'][an] = {
                'share_below_min_notional': float((usd < od.minNot).mean()),
                'share_below_min_qty': float((qty < od.minQty).mean()),
                'share_unexecutable_after_round': float(((floored < od.minQty) | (usd < od.minNot)).mean()),
                'rounding_err_share_gt_5pct': float(((qty - floored) / qty > .05).mean()),
                'rounding_err_median': float(((qty - floored) / qty).median()),
                'min_usd_order': float(usd.min())}
    else:
        res['exchange_info_error'] = src

    ep = pd.DataFrame(
        [e for x in base for e in x['eps']], columns=EP_COLS)
    ep['sym'] = [cols[i] for i in ep.i]
    ep['entry_date'] = dates[ep.t0.to_numpy()]
    ep = ep[(ep.entry_date >= WS) & (ep.entry_date <= WE)].reset_index(drop=True)
    prof = ep[ep.pnl > 0]
    res['episodes_window'] = {'n': int(len(ep)), 'profitable': int(len(prof)),
                              'share_entries_lowest_third_all': float(ep['lt'].mean()),
                              'profitable_from_lowest_third': int(prof['lt'].sum()),
                              'share_profitable_from_lowest_third': float(prof['lt'].mean()),
                              'share_positive_pnl_from_lowest_third': float(prof[prof['lt']].pnl.sum() / prof.pnl.sum()),
                              'total_pnl_sum_nav_units': float(ep.pnl.sum()),
                              'censored_open_at_end': int(ep.cens.sum())}
    sh = ep[ep.side < 0]
    shw = np.asarray((dates >= WS) & (dates <= WE))
    sh_pr_tot = sum(x['sh_pr'][shw].sum() for x in base)
    sh_neg_tot = sum(x['sh_neg'][shw].sum() for x in base)
    sh_nd = sum(x['sh_n'][shw].sum() for x in base)
    sh_any_tot = sum(x['sh_any'][shw].sum() for x in base)
    res['shorts_funding_window'] = {
        'short_name_days': int(sh_nd), 'short_8h_prints': int(sh_pr_tot),
        'share_prints_below_-0.1pct': float(sh_neg_tot / max(sh_pr_tot, 1)),
        'share_short_name_days_with_any_such_print': float(sh_any_tot / max(sh_nd, 1)),
        'short_episodes': int(len(sh)),
        'share_short_episodes_with_such_print': float((sh.neg8h > 0).mean()) if len(sh) else None,
        'share_short_prints_missing_coverage': float(1 - sh_pr_tot / max(sh_nd * 3, 1))}
    res['cagr_window_by_account'] = res['impact']

    (OUT / 'capacity_results.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    ep.to_csv(OUT / 'capacity_episodes.csv', index=False)
    od.drop(columns=['date']).to_csv(OUT / 'capacity_orders.csv', index=False)
    print(json.dumps({k: res[k] for k in ['episodes_window', 'shorts_funding_window', 'lot', 'worst_names_1m_same_day',
                                          'exchange_info_source', 'exchange_info_error'] if k in res},
                     indent=1, ensure_ascii=False, default=float), flush=True)
    print('written', OUT / 'capacity_results.json', flush=True)


if __name__ == '__main__':
    main()
