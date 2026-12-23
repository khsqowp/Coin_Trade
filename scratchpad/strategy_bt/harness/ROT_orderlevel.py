#!/usr/bin/env python3
"""Order-level simulator for the 14/3/8 momentum rotation. Independent of the V12/V14 engines.

Both conventions: decision at close t, every fill at the next daily open t+1, fee per side on traded notional.
  C  constant weights: units reset to target weights at every open (daily re-balance trades are charged)
  D  drifting: units set at the rebalance fill only (F12 prereg convention)
Three offsets run as separate thirds (1/3 capital each, anchor 2020-03-01) and are summed.
Funding: daily sum of 8h prints x units x open of that day. A holding with no bar at open closes at its last close, proceeds to cash.
Universe: PIT top 45 by 30-day median quote volume after excluding stable/index (V12), non-PERPETUAL contract type,
and (contract type unknown, i.e. delisted) the TRADIFI/non-crypto base list.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V12_mom as V  # noqa: E402  target() and EXCL lists
import forward_score_rot as FSR  # noqa: E402  archive loader, V11 non-crypto sets, contract types

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/rot_20261224'
ANCHOR = pd.Timestamp('2020-03-01')
END = pd.Timestamp('2026-11-30')
LB, N_TOP, R = 14, 45, 3
OFFS = (0, 1, 2)
CONVS = ('C', 'D')
FEES = {'10bp': 0.001, '20bp': 0.002}
WINDOWS = {'full': ('2020-03-01', '2026-11-30'), '2020-2021': ('2020-03-01', '2021-12-31'),
           '2022-2023-10': ('2022-01-01', '2023-10-31'), '2023-11..2026-11': ('2023-11-01', '2026-11-30')}
CT = json.loads((FSR.FWD / 'contract_types.json').read_text(encoding='utf-8'))
EXB = set(json.loads((TD / 'cache/v14_20261223/B_fix2/exclusion_list.json').read_text(encoding='utf-8'))['union'])
NONCRYPTO = FSR.V11_INDEX | FSR.V11_STABLE | FSR.V11_NONCRYPTO | {'BZ'}


def why_excluded(sym):
    if FSR.excluded(sym, 'v14'):
        return 'stable_index_fx'
    if sym in CT:
        return None if CT[sym] == 'PERPETUAL' else 'contract_type'
    if sym[:-4] in EXB:
        return 'unknown_type_base_list'
    return None


def simulate(conv, fee, off, Ov, Cv, last, Fv, Sv, Mv, dates):
    T, n = Cv.shape
    dec = ((dates - ANCHOR).days % R) == off
    q = np.zeros(n)
    cash = 1.0 / len(OFFS)
    target, pending = None, False
    out = {k: np.zeros(T) for k in ('nav', 'cost', 'fund', 'trade', 'gross', 'net', 'npos')}
    dead_n = 0
    for t in range(T):
        o = Ov[t]
        ok_o = np.isfinite(o)
        if t > 0:  # no bar at open while holding: close at last close, proceeds to cash
            dead = (q != 0) & ~ok_o
            if dead.any():
                v = np.where(dead, q * last[t - 1], 0.0)
                c = fee * np.abs(v).sum()
                cash += v.sum() - c
                q = np.where(dead, 0.0, q)
                out['cost'][t] += c
                out['trade'][t] += np.abs(v).sum()
                dead_n += int(dead.sum())
        if target is not None and (conv == 'C' or pending):
            w = np.where(ok_o, target, 0.0)
            E = cash + np.where(q != 0, q * o, 0.0).sum()
            new = np.zeros(n)
            m = w != 0
            new[m] = w[m] * E / o[m]
            v = np.where(ok_o, (new - q) * o, 0.0)
            c = fee * np.abs(v).sum()
            cash -= v.sum() + c
            out['cost'][t] += c
            out['trade'][t] += np.abs(v).sum()
            q = new
            pending = False
        po = np.where(ok_o, o, last[t])
        fp = np.where(q != 0, q * po * Fv[t], 0.0).sum()
        cash -= fp
        out['fund'][t] = fp
        cl = Cv[t]
        pc = np.where(np.isfinite(cl), cl, last[t])
        mv = np.where(q != 0, q * pc, 0.0)
        out['nav'][t] = cash + mv.sum()
        out['gross'][t] = np.abs(mv).sum()
        out['net'][t] = mv.sum()
        out['npos'][t] = int((q != 0).sum())
        if dec[t]:  # decision at close t, fill at next open
            ok = Mv[t] & np.isfinite(cl) & np.isfinite(Sv[t])
            target = V.target(Sv[t], ok)
            pending = True
    out['dead'] = dead_n
    return out


def ret_stats(rr):
    yrs = len(rr) / 365.25
    path = np.cumprod(1 + rr)
    dd = np.r_[1.0, path] / np.maximum.accumulate(np.r_[1.0, path]) - 1
    return {'days': int(len(rr)), 'cagr': float(path[-1] ** (1 / yrs) - 1), 'mdd': float(dd.min()),
            'sharpe': float(rr.mean() / rr.std(ddof=1) * np.sqrt(365))}


def window_stats(r, agg, m, btc):
    base = ret_stats(r[m])
    yrs = base['days'] / 365.25
    avg = agg['nav'][m].mean()
    base.update({
        'turnover_ann_x': float(agg['trade'][m].sum() / avg / yrs),
        'cost_total_pct_avg_eq': float(agg['cost'][m].sum() / avg * 100),
        'cost_ann_pct': float(agg['cost'][m].sum() / avg / yrs * 100),
        'funding_total_pct_avg_eq': float(agg['fund'][m].sum() / avg * 100),
        'funding_ann_pct': float(agg['fund'][m].sum() / avg / yrs * 100),
        'max_gross_pct': float(agg['gross_pct'][m].max() * 100),
        'max_net_long_pct': float(agg['net_pct'][m].max() * 100),
        'max_net_short_pct': float(-agg['net_pct'][m].min() * 100),
        'avg_positions': float(agg['npos'][m].mean()),
    })
    return {'sleeve': base, 'btc_hold': ret_stats(btc[m]), 'btc_plus_half_sleeve': ret_stats(0.5 * btc[m] + 0.5 * r[m])}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    O, C, Q, F, FO = FSR.load(END)
    reasons = {c: why_excluded(c) for c in C.columns}
    counts = pd.Series(reasons, dtype=object).fillna('kept').value_counts().to_dict()
    leak = sorted(c for c in C.columns if CT.get(c) == 'PERPETUAL' and reasons[c] is None and c[:-4] in NONCRYPTO)
    elig = [c for c in C.columns if reasons[c] is None]
    S = C / C.shift(LB) - 1
    ce, qe = C[elig], Q[elig]
    have = ce.notna() & (ce.notna().cumsum() >= 30)
    med = qe.where(have).rolling(30, min_periods=30).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    M = ((rk <= N_TOP) & med.notna()).reindex(columns=C.columns, fill_value=False)
    i0 = int(np.flatnonzero(C.index >= ANCHOR)[0])
    dates = C.index[i0:]
    Ov = O.to_numpy(float)[i0:]
    Cv = C.to_numpy(float)[i0:]
    last = pd.DataFrame(Cv).ffill().to_numpy()
    Fv = F.to_numpy(float)[i0:]
    Sv = S.to_numpy(float)[i0:]
    Mv = M.to_numpy(bool)[i0:]
    btc_all = C['BTCUSDT'].pct_change(fill_method=None).fillna(0.0).to_numpy(float)[i0:]
    dts = pd.DatetimeIndex(dates)
    masks = {k: ((dts >= pd.Timestamp(a)) & (dts <= pd.Timestamp(b))) for k, (a, b) in WINDOWS.items()}
    gap = (C.notna() & (FO == 0)).to_numpy()[i0:].sum() / max(C.notna().to_numpy()[i0:].sum(), 1)
    meta = {'archive_last_day': str(END.date()), 'symbols_loaded': int(C.shape[1]), 'excluded_counts': counts,
            'perpetual_typed_but_noncrypto_list_names': leak, 'eligible_symbols': len(elig),
            'avg_pit_names_per_day': float(Mv.sum(axis=1).mean()), 'funding_gap_share_of_priced_symbol_days': float(gap),
            'sim_first_day': str(dates[0].date()), 'sim_last_day': str(dates[-1].date()), 'days': int(len(dates))}
    results = {'meta': meta, 'runs': {}}
    for conv in CONVS:
        for name, fee in FEES.items():
            parts = [simulate(conv, fee, k, Ov, Cv, last, Fv, Sv, Mv, dates) for k in OFFS]
            agg = {k: sum(p[k] for p in parts) for k in ('nav', 'cost', 'fund', 'trade', 'gross', 'net', 'npos')}
            assert np.isfinite(agg['nav']).all() and (agg['nav'] > 0).all(), 'bad NAV'
            assert (agg['cost'] >= 0).all() and agg['npos'].max() <= 2 * 8 * len(OFFS), 'sanity'
            nav = agg['nav']
            prev = np.r_[1.0, nav[:-1]]
            r = nav / prev - 1
            agg['gross_pct'] = agg['gross'] / nav
            agg['net_pct'] = agg['net'] / nav
            btc = btc_all
            per_off = {}
            for k, p in zip(OFFS, parts):
                pr = p['nav'] / np.r_[1.0 / len(OFFS), p['nav'][:-1]] - 1
                per_off[str(k)] = ret_stats(pr[masks['full']])['cagr']
            wins = {wk: window_stats(r, agg, m, btc) for wk, m in masks.items()}
            key = f'{conv}_{name}'
            results['runs'][key] = {'convention': conv, 'fee_per_side': fee, 'dead_closes': int(sum(p['dead'] for p in parts)),
                                    'per_offset_cagr_full': per_off, 'windows': wins}
            pd.DataFrame({'date': dates.strftime('%Y-%m-%d'), 'nav': nav, 'ret': r, 'cost': agg['cost'], 'funding_paid': agg['fund'],
                          'traded_notional': agg['trade'], 'gross_pct': agg['gross_pct'], 'net_pct': agg['net_pct'],
                          'positions': agg['npos']}).to_csv(OUT / f'daily_{key}.csv', index=False)
            print(key, 'dead_closes', results['runs'][key]['dead_closes'], flush=True)
    results['runs']['btc_hold_full'] = {wk: ret_stats(btc_all[m]) for wk, m in masks.items()}
    (OUT / 'rot_orderlevel_results.json').write_text(json.dumps(results, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print(json.dumps(meta, indent=1, ensure_ascii=False, default=float), flush=True)
    for key, run in results['runs'].items():
        if key == 'btc_hold_full':
            continue
        for wk in WINDOWS:
            w = run['windows'][wk]
            s, b, mx = w['sleeve'], w['btc_hold'], w['btc_plus_half_sleeve']
            print(f"{key:9s} {wk:16s} CAGR {s['cagr']*100:7.2f} MDD {s['mdd']*100:7.2f} Sh {s['sharpe']:5.2f} "
                  f"TO {s['turnover_ann_x']:6.1f} cost {s['cost_ann_pct']:6.2f}%/y fund {s['funding_ann_pct']:6.2f}%/y "
                  f"gross {s['max_gross_pct']:6.1f} netL {s['max_net_long_pct']:6.1f} netS {s['max_net_short_pct']:6.1f} | "
                  f"BTC {b['cagr']*100:6.2f} MDD {b['mdd']*100:6.1f} | BTC+half {mx['cagr']*100:6.2f}", flush=True)
    print('written', OUT / 'rot_orderlevel_results.json', flush=True)


if __name__ == '__main__':
    main()
