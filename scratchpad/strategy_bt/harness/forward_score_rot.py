#!/usr/bin/env python3
"""Forward scorer for F12 (14/3/8 rotation), F13 (F12 + short-leg guard) and the F10 status.

Preregs: docs/research/F12_PREREG_forward_rotation.md, F13_PREREG_forward_rotation_short_guard.md,
F10_PREREG_forward_five_rules.md. Forward evidence starts 2026-12-24; nothing earlier counts.
Run by hand only (no schedule):
  --fetch      public Binance futures REST, no key -> trading_data/external/crypto/binance_forward_rot/
  --score      writes trading_data/cache/forward/{F10,F12,F13}.json (empty record until 2026-12-24 closes)
  --selfcheck  F12 engine vs V14_A figures; F10 stored V9 artefacts
  --seen       F13 one SEEN run 2023-11..2026-11, F12 beside it -> trading_data/cache/forward/F13_seen.json
"""
import argparse
import ast
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V12_mom as V  # noqa: E402  frozen helpers: read_zip, perp, target, metrics, run_all, EXCL
import V14_B as B  # noqa: E402  frozen V14-B design C engine (sim, run, phase_avg, stats)

TD = Path(os.environ['TRADING_DATA_DIR'])
CR = TD / 'external/crypto'
ARCH = CR / 'binance_um_klines_1d_all/zip'
FARCH = CR / 'binance_um_funding_all/zip'
FWD = CR / 'binance_forward_rot'
OUT = TD / 'cache/forward'
FAPI = 'https://fapi.binance.com'
UA = 'research-fetch/1.0'
LB, K, R, N_TOP = 14, 8, 3, 45
OFFS = (0, 1, 2)
FEE = {'10bp': 0.001, '20bp': 0.002}
GUARD = 2.0
FIRST_EVIDENCE = pd.Timestamp('2026-12-24')
ARCH_END = pd.Timestamp('2026-11-30')
SEEN_WIN = (pd.Timestamp('2023-11-01'), pd.Timestamp('2026-11-30'))
PREREG = {'F10': 'docs/research/F10_PREREG_forward_five_rules.md',
          'F12': 'docs/research/F12_PREREG_forward_rotation.md',
          'F13': 'docs/research/F13_PREREG_forward_rotation_short_guard.md',
          'F14': 'docs/research/F14_PREREG_forward_design_c.md'}


def _v11_sets():
    ns = {'set': set}
    src = (HARNESS / 'V11_pit.py').read_text(encoding='utf-8')
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in {'EXCL_INDEX', 'EXCL_STABLE_FX', 'EXCL_NONCRYPTO'} for t in node.targets):
            exec(compile(ast.Module([node], []), 'v11_excl', 'exec'), ns)
    return ns['EXCL_INDEX'], ns['EXCL_STABLE_FX'], ns['EXCL_NONCRYPTO']


V11_INDEX, V11_STABLE, V11_NONCRYPTO = _v11_sets()


def excluded(sym, level):
    """level 'v14': V12 exclusions only (the V14_A convention). level 'f12': also index, stable-FX and non-crypto contracts."""
    base = sym[:-4]
    if sym in V.EXCL or base in V.EXCL or base.startswith(V.EXCL_PREFIX):
        return True
    # BZ (Brent) is non-crypto per the F12 wording but missing from the V11 list
    return level == 'f12' and base in (V11_INDEX | V11_STABLE | V11_NONCRYPTO | {'BZ'})


def _day_frame(path, names):
    df = pd.read_csv(path)
    df.index = pd.DatetimeIndex(pd.to_datetime(df['ts'].astype('int64'), unit='ms')).normalize()
    return df[names]


def load(end):
    """Daily USDT-M panels from the archive plus binance_forward_rot, through `end` inclusive."""
    kl, fu = {}, {}
    for f in ARCH.iterdir():
        m = re.match(r'^(.+?)-1d-\d{4}-\d{2}\.zip$', f.name)
        if m and V.perp(m.group(1)):
            kl.setdefault(m.group(1), []).append(V.read_zip(f, [0, 1, 4, 7], ['ts', 'open', 'close', 'qv']))
    for f in FARCH.iterdir():
        m = re.match(r'^(.+?)-fundingRate-\d{4}-\d{2}\.zip$', f.name)
        if m and V.perp(m.group(1)):
            fu.setdefault(m.group(1), []).append(V.read_zip(f, [0, 2], ['ts', 'rate']))
    if (FWD / 'klines_1d').is_dir():
        for p in (FWD / 'klines_1d').glob('*.csv'):
            kl.setdefault(p.stem, []).append(_day_frame(p, ['ts', 'open', 'close', 'qv']))
        for p in (FWD / 'funding').glob('*.csv'):
            fu.setdefault(p.stem, []).append(_day_frame(p, ['ts', 'rate']))
    O, C, Q, F, FO = {}, {}, {}, {}, {}
    for s, lst in kl.items():
        d = pd.concat(lst)
        d = d[~d.index.duplicated(keep='last')].sort_index()
        d = d[d.index <= end]
        if len(d):
            O[s], C[s], Q[s] = d['open'], d['close'], d['qv']
    for s, lst in fu.items():
        d = pd.concat(lst)
        d = d[~d['ts'].duplicated(keep='last')]
        g = d.groupby(level=0)['rate']
        F[s], FO[s] = g.sum(), g.count()
    cols = sorted(C)
    idx = pd.date_range(min(x.index.min() for x in C.values()), end, freq='D')

    def wide(dct, fill=None):
        w = pd.DataFrame(dct).reindex(index=idx, columns=cols)
        return w if fill is None else w.fillna(fill)

    return wide(O), wide(C), wide(Q), wide(F, 0.0), wide(FO, 0.0)


def pit_mask(C, Q, level):
    """Top 45 by 30-day median quote volume, at least 30 daily bars up to t (V12 rule, new exclusions)."""
    cols = [c for c in C.columns if not excluded(c, level)]
    c, q = C[cols], Q[cols]
    have = c.notna() & (c.notna().cumsum() >= 30)
    med = q.where(have).rolling(30, min_periods=30).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    return ((rk <= N_TOP) & med.notna()).reindex(columns=C.columns, fill_value=False)


def run(O, C, F, S, M, anchor, off, fee, exec_, guard):
    """One start offset, shares so weights drift between rebalances.
    exec_='close': fill at the decision close (V14_A convention). exec_='open': decision at close t, fill at open t+1 (F12 prereg).
    guard: a short whose close reaches guard * entry is closed at the next open; the slot stays flat until the next rebalance."""
    dates = C.index
    cv, ov = C.to_numpy(float), O.to_numpy(float)
    fv, sv, mv = np.nan_to_num(F.to_numpy(float)), S.to_numpy(float), M.to_numpy(bool)
    T, n = cv.shape
    last = pd.DataFrame(cv).ffill().to_numpy()
    ov = np.where(np.isfinite(ov), ov, last)
    dec = ((dates - anchor).days % R) == off
    q, entry, cash = np.zeros(n), np.zeros(n), 1.0
    nav = np.ones(T)
    pend_w, pend_g = None, np.zeros(n, bool)
    trades = guards = 0

    def settle(old, new, px):  # cash change when moving old -> new shares at px, fee on traded notional
        val = np.nan_to_num((new - old) * px)
        return -val.sum() - fee * np.abs(val).sum()

    for t in range(T):
        px = ov[t]
        if exec_ == 'open' and pend_w is not None:
            E = cash + np.nansum(q * px)
            new = np.where(pend_w != 0, pend_w * E / px, 0.0)
            cash += settle(q, new, px)
            entry = np.where(pend_w != 0, px, entry)
            q, pend_w = new, None
            trades += 1
        elif pend_g.any():
            g = pend_g & (q != 0)
            new = np.where(g, 0.0, q)
            cash += settle(q, new, px)
            q = new
            guards += int(g.sum())
        pend_g = np.zeros(n, bool)
        dead = (q != 0) & ~np.isfinite(cv[t])  # no bar today: closed at its last price
        if dead.any():
            new = np.where(dead, 0.0, q)
            cash += settle(q, new, last[t])
            q = new
        if t > 0:
            cash -= np.nansum(q * last[t - 1] * fv[t])
        if exec_ == 'close' and dec[t]:
            ok = mv[t] & np.isfinite(cv[t]) & np.isfinite(sv[t])
            w = V.target(sv[t], ok)
            E = cash + np.nansum(q * last[t])
            pc = np.where(np.isfinite(cv[t]), cv[t], last[t])
            new = np.where(w != 0, w * E / pc, 0.0)
            cash += settle(q, new, pc)
            entry = np.where(w != 0, pc, entry)
            q = new
            trades += 1
        elif exec_ == 'open' and dec[t]:
            ok = mv[t] & np.isfinite(cv[t]) & np.isfinite(sv[t])
            pend_w = V.target(sv[t], ok)
        if guard is not None:
            pend_g = (q < 0) & np.isfinite(cv[t]) & (cv[t] >= guard * entry)
        nav[t] = cash + np.nansum(q * last[t])
    prev = np.r_[1.0, nav[:-1]]
    return nav / prev - 1, {'trades': trades, 'guard_closes': guards}


def run_all(O, C, F, S, M, anchor, exec_, guard, fee):
    rows, nets = [], []
    for off in OFFS:
        net, aux = run(O, C, F, S, M, anchor, off, fee, exec_, guard)
        rows.append(dict(V.metrics(net, C.index), offset=off, **aux))
        nets.append(net)
    return rows, np.mean(nets, axis=0)


def prep(panel, level):
    O, C, Q, F, FO = panel
    return {'O': O, 'C': C, 'F': F, 'ret': C / C.shift(1) - 1, 'sig': C / C.shift(LB) - 1, 'M': pit_mask(C, Q, level)}


def stats(P, a, b, exec_, guard, keep_daily=False):
    sl = {k: P[k].loc[a:b] for k in ('O', 'C', 'F', 'sig', 'M')}
    dates = sl['C'].index
    btc = P['ret']['BTCUSDT'].loc[a:b].fillna(0.0).to_numpy(float)
    out = {'window': [str(a.date()), str(b.date())], 'exec': exec_, 'guard_close_multiple': guard,
           'btc_hold': V.metrics(btc, dates)}
    for name, fee in FEE.items():
        rows, avg = run_all(sl['O'], sl['C'], sl['F'], sl['sig'], sl['M'], a, exec_, guard, fee)
        block = {'cagr_mean_offsets': float(np.mean([r['cagr'] for r in rows])), 'avg_net': V.metrics(avg, dates),
                 'per_offset': rows, 'btc_plus_half_sleeve': V.metrics(0.5 * btc + 0.5 * avg, dates)}
        if keep_daily:
            block['daily_net_avg'] = {str(d.date()): float(x) for d, x in zip(dates, avg)}
        out[name] = block
    return out


def f14_run(C, Q, F, drop):
    """V14-B design C on the V12 PIT universe. drop(sym) removes a name from the universe only (its volume set to NaN)."""
    C = C.loc[:, C.notna().any()]
    Q, F = Q[C.columns].copy(), F[C.columns]
    Rt = C.pct_change(fill_method=None).fillna(0.0)
    mom = {L: C / C.shift(L) - 1 for L in (B.L_BASE, B.L_TREND, B.L_CRASH)}
    btc = C['BTCUSDT']
    up = (btc / btc.rolling(B.SMA_N, min_periods=B.SMA_N).mean() - 1 > 0).to_numpy()
    crash = (btc.pct_change(14, fill_method=None) < B.CRASH_THR).to_numpy()
    Q[[c for c in Q.columns if drop(c)]] = np.nan
    pit = V.pit_mask(C, Q)
    return B.run(C, F, Rt, mom, up, crash, pit), Rt['BTCUSDT']


def f14_stats(panel, end):
    _O, C, Q, F, _FO = panel
    contracts = json.loads((FWD / 'contract_types.json').read_text(encoding='utf-8'))
    runs, btc_r = f14_run(C, Q, F, lambda c: contracts.get(c) != 'PERPETUAL')
    a = FIRST_EVIDENCE
    btc_w = btc_r.loc[a:end]
    out = {'window': [str(a.date()), str(end.date())], 'btc_hold': B.stats(btc_w)}
    for bp in (10, 20):
        cagr, avg, rows = B.phase_avg(runs, f'net{bp}', (a, end))
        mix_cagr = B.stats(0.5 * btc_w + 0.5 * avg.reindex(btc_w.index))['CAGR']
        out[f'{bp}bp'] = {'sleeve_phase_avg_cagr': cagr, 'btc_plus_half_sleeve_cagr': mix_cagr,
                          'pass': bool(cagr > 0 and mix_cagr >= out['btc_hold']['CAGR']), 'per_phase': rows}
    return out


def selfcheck_f14():
    C, Q, F, _FO = V.load_panels()
    excl = set(json.loads((TD / 'cache/v14_20261223/B_fix2/exclusion_list.json').read_text(encoding='utf-8'))['union'])
    runs, _btc = f14_run(C, Q, F, lambda c: c.endswith('USDT') and c[:-4] in excl)
    a, b = B.REPORT_WIN
    checks = {}
    for bp, ref in ((10, 0.381), (20, 0.233)):
        got = B.phase_avg(runs, f'net{bp}', (a, b))[0]
        checks[f'{bp}bp'] = {'engine': round(got, 4), 'v14_b_fix2': ref, 'diff_pp': round((got - ref) * 100, 2),
                             'within_2pp': bool(abs(got - ref) <= 0.02)}
    print(json.dumps({'window': [a, b], 'exclusion_names': len(excl), 'checks': checks}, indent=1, default=float), flush=True)


def write(path, obj):
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=float), encoding='utf-8')


def last_complete_day():
    return pd.Timestamp(dt.datetime.now(dt.timezone.utc).date()) - pd.Timedelta(days=1)


def _get(path, params):
    url = FAPI + path + ('?' + urllib.parse.urlencode(params) if params else '')
    err = None
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=30) as r:
                return json.loads(r.read())
        except Exception as e:  # backoff, then the caller records the failure
            err = e
            time.sleep(2 * (k + 1))
    raise err


def fetch(end):
    (FWD / 'klines_1d').mkdir(parents=True, exist_ok=True)
    (FWD / 'funding').mkdir(parents=True, exist_ok=True)
    if end < ARCH_END + pd.Timedelta(days=1):
        print('no day after the archive end is complete yet; nothing to fetch', flush=True)
        return
    ex = _get('/fapi/v1/exchangeInfo', {})
    write(FWD / 'contract_types.json', {x['symbol']: x.get('contractType') for x in ex['symbols']})
    syms = sorted(s['symbol'] for s in ex['symbols'] if s.get('contractType') == 'PERPETUAL'
                  and s.get('quoteAsset') == 'USDT' and s.get('status') == 'TRADING')
    start_ms = int(pd.Timestamp('2026-12-01').value // 10 ** 6)
    end_ms = int((end + pd.Timedelta(days=1)).value // 10 ** 6) - 1
    errors = []
    for s in syms:
        try:
            kl = _get('/fapi/v1/klines', {'symbol': s, 'interval': '1d', 'startTime': start_ms, 'endTime': end_ms, 'limit': 1000})
            fr = _get('/fapi/v1/fundingRate', {'symbol': s, 'startTime': start_ms, 'endTime': end_ms, 'limit': 1000})
        except Exception as e:
            errors.append({'symbol': s, 'error': str(e)[:200]})
            continue
        if kl:
            pd.DataFrame([(int(r[0]), r[1], r[4], r[7]) for r in kl], columns=['ts', 'open', 'close', 'qv']).to_csv(FWD / 'klines_1d' / f'{s}.csv', index=False)
        if fr:
            pd.DataFrame([(int(x['fundingTime']), x['fundingRate']) for x in fr], columns=['ts', 'rate']).to_csv(FWD / 'funding' / f'{s}.csv', index=False)
        time.sleep(0.05)
    write(FWD / 'MANIFEST.json', {'fetched_utc': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
                                  'through_day': str(end.date()), 'symbols_requested': len(syms), 'errors': errors})
    print(f'fetched {len(syms) - len(errors)} of {len(syms)} symbols through {end.date()}, errors {len(errors)}', flush=True)


def score(end):
    OUT.mkdir(parents=True, exist_ok=True)
    panel = load(end)
    P = prep(panel, 'f12')
    print('panel through', P['C'].index[-1].date(), 'columns', P['C'].shape[1], flush=True)
    base = {'label': 'FORWARD', 'as_of_utc': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
            'last_complete_day': str(end.date()), 'data_through': str(P['C'].index[-1].date()),
            'first_evidence_day': str(FIRST_EVIDENCE.date()), 'no_orders': True}
    for rule, guard in (('F12', None), ('F13', GUARD)):
        rec = dict(base, rule=rule, prereg=PREREG[rule], fill='next daily open', exclusions='f12')
        if end < FIRST_EVIDENCE:
            rec.update(status='EMPTY_RECORD', days_recorded=0,
                       note='no complete forward day yet; evidence starts 2026-12-24, nothing before it counts')
        else:
            rec.update(status='OK', days_recorded=len(P['C'].loc[FIRST_EVIDENCE:end]),
                       **stats(P, FIRST_EVIDENCE, end, 'open', guard, keep_daily=True))
        write(OUT / f'{rule}.json', rec)
        print(rule, rec['status'], 'days', rec['days_recorded'], flush=True)
    rec = dict(base, rule='F14', prereg=PREREG['F14'], exclusions='contract_type != PERPETUAL',
               convention='V14-B design C: close-to-close, offsets 0 and 1 averaged, K=12, R=2')
    if end < FIRST_EVIDENCE:
        rec.update(status='EMPTY_RECORD', days_recorded=0,
                   note='no complete forward day yet; evidence starts 2026-12-24, nothing before it counts')
    else:
        rec.update(status='OK', days_recorded=len(P['C'].loc[FIRST_EVIDENCE:end]), **f14_stats(panel, end))
    write(OUT / 'F14.json', rec)
    print('F14', rec['status'], 'days', rec['days_recorded'], flush=True)
    write(OUT / 'F10.json', dict(base, rule='F10', prereg=PREREG['F10'], status='NOT_IMPLEMENTED', days_recorded=0,
                                 note='five V9 rules not wired: each frozen runner has its own engine, end hardcoded to 2026-11-30, no saved daily NAV. No forward record is produced; see --selfcheck for stored artefacts.'))
    print('F10 NOT_IMPLEMENTED', flush=True)


def seen():
    a, b = SEEN_WIN
    P = prep(load(b), 'f12')
    res = {'F12': stats(P, a, b, 'open', None), 'F13': stats(P, a, b, 'open', GUARD)}
    out = {'label': 'SEEN', 'rule': 'F13', 'prereg': PREREG['F13'], 'window': [str(a.date()), str(b.date())],
           'guard_close_multiple': GUARD, 'threshold_note': 'as written in the prereg, not searched',
           'fill': 'next daily open', 'exclusions': 'f12', 'decides_nothing': True,
           'note': 'descriptive only; cannot change the threshold or promote F13', 'results': res}
    write(OUT / 'F13_seen.json', out)
    for name in ('F12', 'F13'):
        for fee in FEE:
            s = res[name][fee]
            print(name, fee, 'cagr_mean_offsets %.4f' % s['cagr_mean_offsets'], 'mdd_avg %.4f' % s['avg_net']['mdd'],
                  'btc_cagr %.4f' % res[name]['btc_hold']['cagr'], flush=True)
    print('written', OUT / 'F13_seen.json', flush=True)


def selfcheck_f10():
    base = TD / 'cache/v9_20261223'
    out = {}
    for d in ('C12', 'C28', 'I06', 'I37'):
        p, r = base / d / 'parity.json', base / d / 'result.json'
        pj = json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}
        out[d] = {'parity_present': p.exists(), 'parity_status': pj.get('status', pj.get('pass')), 'result_present': r.exists()}
    out['funding2d_V8'] = 'no V9 result file; V8 figures only'
    out['note'] = 'stored-artefact check only; the five rules were not replayed'
    return out


def selfcheck():
    a, b = SEEN_WIN
    O, C, Q, F, FO = load(b)
    ret, sig = C / C.shift(1) - 1, C / C.shift(LB) - 1
    rep, masks = {}, {}
    for level in ('v14', 'f12'):
        M = pit_mask(C, Q, level)
        masks[level] = M.loc[a:b]
        W = {'C': C.loc[a:b], 'ret': ret.loc[a:b], 'F': F.loc[a:b], 'FO': FO.loc[a:b]}
        sg, m = sig.loc[a:b], M.loc[a:b]
        f10_rows, _ = V.run_all(W, FEE['10bp'], 0, a, sg, m)
        f20_rows, _ = V.run_all(W, FEE['20bp'], 0, a, sg, m)
        rep[f'{level}_fixed_close'] = {'cagr10': float(np.mean([r['cagr'] for r in f10_rows])),
                                       'cagr20': float(np.mean([r['cagr'] for r in f20_rows])),
                                       'cagr10_offsets': [round(r['cagr'], 4) for r in f10_rows]}
        for exec_ in ('close', 'open'):
            r10, _ = run_all(O.loc[a:b], C.loc[a:b], F.loc[a:b], sg, m, a, exec_, None, FEE['10bp'])
            r20, _ = run_all(O.loc[a:b], C.loc[a:b], F.loc[a:b], sg, m, a, exec_, None, FEE['20bp'])
            rep[f'{level}_drift_{exec_}'] = {'cagr10': float(np.mean([r['cagr'] for r in r10])),
                                             'cagr20': float(np.mean([r['cagr'] for r in r20])),
                                             'cagr10_offsets': [round(r['cagr'], 4) for r in r10]}
    only_v14 = sorted(set(masks['v14'].columns[masks['v14'].any()]) - set(masks['f12'].columns[masks['f12'].any()]))
    rep['symbols_in_v14_universe_only_excluded_by_f12'] = only_v14
    refs = {'v14_fixed_close vs V14_A (V14_RESULT main)': ('v14_fixed_close', 0.283323, 0.166333, 0.0005),
            'f12_fixed_close vs audit excl. non-crypto (30.4/18.6)': ('f12_fixed_close', 0.304, 0.186, 0.0015),
            'v14_drift_close vs audit drifting (55.1/40.0)': ('v14_drift_close', 0.551, 0.400, 0.0015),
            'f12_drift_close vs audit drifting (55.1/40.0)': ('f12_drift_close', 0.551, 0.400, 0.0015),
            'f12_drift_open (F12 prereg convention), reference only': ('f12_drift_open', None, None, None)}
    checks = {}
    for label, (key, r10, r20, tol) in refs.items():
        if r10 is None:
            checks[label] = 'reference only'
            continue
        d10, d20 = rep[key]['cagr10'] - r10, rep[key]['cagr20'] - r20
        checks[label] = {'diff10': round(d10, 5), 'diff20': round(d20, 5), 'match': bool(abs(d10) <= tol and abs(d20) <= tol)}
    print(json.dumps({'window': [str(a.date()), str(b.date())], 'engine': rep, 'checks': checks,
                      'f10_stored_artefacts': selfcheck_f10()}, indent=1, ensure_ascii=False, default=float), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ('fetch', 'score', 'selfcheck', 'seen'):
        ap.add_argument('--' + flag, action='store_true')
    ap.add_argument('--selfcheck-f14', dest='selfcheck_f14', action='store_true')
    a = ap.parse_args()
    if not any(vars(a).values()):
        ap.print_help()
        return
    end = last_complete_day()
    print('last complete UTC day', end.date(), flush=True)
    if a.fetch:
        fetch(end)
    if a.selfcheck:
        selfcheck()
    if a.selfcheck_f14:
        selfcheck_f14()
    if a.seen:
        seen()
    if a.score:
        score(end)


if __name__ == '__main__':
    main()
