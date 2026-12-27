#!/usr/bin/env python3
"""Forward scorer for F17: V42 config C_W28_K10_s+ (aggressive-buy share, long top 10 / short bottom 10, weekly).

Prereg: docs/research/F17_PREREG_forward_taker.md (frozen). Rule and grid: scratchpad/strategy_bt/harness/V42_taker.py.
Forward window 2026-12-25..2027-12-31. Run by hand only (no schedule).
  --selfcheck  TRAIN only: archive files YYYY-MM <= 2023-10, dates clipped to 2023-10-31, funding from the v25 panel.
               Runs the engine with the V42 missing-open rule (must reproduce results.json) and with the prereg
               delisting rule (exit at last price with cost). Prints stored, recomputed and difference for C_W28_K10_s+.
  --score      writes trading_data/cache/forward/F17.json. Before 2026-12-25 it writes EMPTY_RECORD and fetches nothing.
               From 2026-12-25 it refuses (no record, exit 1) unless the last fetch is clean and runs through the last
               complete day, every symbol has no gap between its first and last bar, the contract class is known for
               every symbol with bars in the PIT lookback, and every held name-day has funding.
  --fetch      public Binance futures REST (exchangeInfo, klines 1d, fundingRate), no key, generic User-Agent.
               Stops at the first 403 or 429 and writes a manifest with `stopped` set, which score refuses.
"""
import argparse
import datetime as dt
import json
import math
import os
import pickle
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V12_mom as V  # noqa: E402  read_zip, perp
import forward_score_rot as FSR  # noqa: E402  pit_mask (f12), excluded, emit, last_complete_day, FWD contract classes
import ROT_orderlevel as RO  # noqa: E402  why_excluded (V25 exclusions)

TD = Path(os.environ['TRADING_DATA_DIR'])
ARCH = TD / 'external/crypto/binance_um_klines_1d_all/zip'
FARCH = TD / 'external/crypto/binance_um_funding_all/zip'
FWD = TD / 'external/crypto/binance_forward_taker'
OUT = TD / 'cache/forward'
PANEL = TD / 'cache/v25_train/panel.pkl'
REF = TD / 'cache/v42_train/results.json'
FAPI = 'https://fapi.binance.com'
UA = 'research-fetch/1.0'
CFG = 'C_W28_K10_s+'
W, K, REB, ANCHOR = 28, 10, 7, pd.Timestamp('2020-03-01')
FEES = {'10bp': 0.001, '20bp': 0.002}
LAGS = {'next_open': 1, 'plus1d': 2}
COLS = ['open', 'close', 'qv', 'tbqv']
ALPHA = 0.05
TRAIN_END = pd.Timestamp('2023-10-31')
H1 = (pd.Timestamp('2020-03-01'), pd.Timestamp('2021-12-31'))
H2 = (pd.Timestamp('2022-01-01'), pd.Timestamp('2023-10-30'))
H1T = (pd.Timestamp('2020-05-30'), H1[1])
H2T = (pd.Timestamp('2022-04-01'), H2[1])
FULL = (ANCHOR, H2[1])
WARM_YM = (2026, 10)  # archive months covering the 28-day signal and 30-day PIT before the window
WARM = pd.Timestamp('2026-10-01')
WINDOW_START = pd.Timestamp('2026-12-25')
FETCH_FROM = pd.Timestamp('2026-12-01')  # archive ends 2026-11-30
PREREG = 'docs/research/F17_PREREG_forward_taker.md'
KEEP_RULE = ('keep only if net total > 0 at 10bp and 20bp (next open fill) and at 10bp (fill one day later), '
             'and the one-sided t-test on 7-day block net returns at 10bp (next open) has p < 0.05')


class StopFetch(Exception):
    pass


def refuse(msg):
    print('REFUSED, no record written:', msg, flush=True)
    sys.exit(1)


def write(path, obj):
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=float), encoding='utf-8')


def day_frame(path, names):
    df = pd.read_csv(path)
    df.index = pd.DatetimeIndex(pd.to_datetime(df['ts'].astype('int64'), unit='ms')).normalize()
    return df[names]


def kline_parts(keep, ym_ok, forward, end):
    """Daily klines per symbol: archive months passing ym_ok, then the forward store, clipped to end."""
    per = {}
    for f in sorted(ARCH.iterdir()):
        m = re.match(r'^(.+?)-1d-(\d{4})-(\d{2})\.zip$', f.name)
        if m and keep(m.group(1)) and ym_ok((int(m.group(2)), int(m.group(3)))):
            per.setdefault(m.group(1), []).append(V.read_zip(f, [0, 1, 4, 7, 10], ['ts'] + COLS))
    if forward and (FWD / 'klines_1d').is_dir():
        for p in (FWD / 'klines_1d').glob('*.csv'):
            if keep(p.stem):
                per.setdefault(p.stem, []).append(day_frame(p, ['ts'] + COLS))
    out = {}
    for s, lst in per.items():
        d = pd.concat(lst)
        d = d[~d.index.duplicated(keep='last')].sort_index()
        d = d[d.index <= end]
        if len(d):
            out[s] = d
    return out


def frames_of(per, idx):
    cols = sorted(per)
    return cols, {c: pd.DataFrame({s: per[s][c] for s in cols}).reindex(index=idx, columns=cols) for c in COLS}


def funding_frames(keep, ym_ok, idx, cols, end):
    """Daily funding sum and print count per symbol (count 0 = no funding record that day)."""
    per = {}
    for f in sorted(FARCH.iterdir()):
        m = re.match(r'^(.+?)-fundingRate-(\d{4})-(\d{2})\.zip$', f.name)
        if m and keep(m.group(1)) and ym_ok((int(m.group(2)), int(m.group(3)))):
            per.setdefault(m.group(1), []).append(V.read_zip(f, [0, 2], ['ts', 'rate']))
    if (FWD / 'funding').is_dir():
        for p in (FWD / 'funding').glob('*.csv'):
            if keep(p.stem):
                per.setdefault(p.stem, []).append(day_frame(p, ['ts', 'rate']))
    fsum = pd.DataFrame(0.0, index=idx, columns=cols)
    fcnt = pd.DataFrame(0, index=idx, columns=cols)
    for s in cols:
        if s not in per:
            continue
        d = pd.concat(per[s])
        d = d[~d['ts'].duplicated(keep='last')]
        d = d[d.index <= end]
        g = d.groupby(level=0)['rate']
        fsum[s] = g.sum().reindex(idx).fillna(0.0)
        fcnt[s] = g.count().reindex(idx).fillna(0).astype(int)
    return fsum.to_numpy(float), fcnt.to_numpy(int)


def targets(X, M, dec, cols):
    """V42 target: long top K by 28-day mean aggressive-buy share, short bottom K, 0.5 gross each leg, PIT universe M."""
    pos = {c: i for i, c in enumerate(cols)}
    out = {}
    for t in dec:
        x = X.loc[t]
        xs = x[M.loc[t] & x.notna()]
        tg = np.zeros(len(cols))
        if len(xs) >= 2 * K:
            srt = xs.sort_values(kind='mergesort')
            tg[[pos[c] for c in srt.index[-K:]]] = 0.5 / K
            tg[[pos[c] for c in srt.index[:K]]] = -0.5 / K
            assert abs(tg.sum()) < 1e-12 and abs(np.abs(tg).sum() - 1) < 1e-12
        out[t] = tg
    return out


def backtest(eff, Ov, Cv, Fv, Hv, idx, exit_rule):
    """Open-to-open daily returns of constant weights. exit_rule 'v42': a held name with no next open earns 0, keeps its weight.
    exit_rule 'prereg': a held name with no open after the day is closed at its last close, cost on its weight, weight to 0."""
    T, n = Ov.shape
    fin = np.isfinite(Ov)
    last = np.where(fin.any(axis=0), T - 1 - np.argmax(fin[::-1], axis=0), -1)
    w = np.zeros(n)
    gross, fund, turn = np.zeros(T), np.zeros(T), np.zeros(T)
    gaps, exits, nofund = np.zeros(T, int), np.zeros(T, int), np.zeros(T, int)
    for k in range(T - 1):
        e = eff.get(idx[k])
        if e is not None and exit_rule == 'prereg':  # A2 bug fix: a target with no open on its fill day cannot fill
            e = np.where(np.isfinite(Ov[k]) & (Ov[k] > 0), e, 0.0)
        if e is not None:
            turn[k] = np.abs(e - w).sum()
            w = e.copy()
        o0, o1, c0 = Ov[k], Ov[k + 1], Cv[k]
        held = w != 0
        with np.errstate(all='ignore'):
            ok = np.isfinite(o0) & np.isfinite(o1) & (o0 > 0)
            if exit_rule == 'prereg':
                gone = held & ~ok & (last <= k) & np.isfinite(o0) & (o0 > 0)
            else:
                gone = np.zeros(n, bool)
            px = np.where(np.isfinite(c0), c0, o0)
            ret = np.where(ok, o1 / np.where(ok, o0, 1.0) - 1, 0.0)
            ret = np.where(gone, px / np.where(gone, o0, 1.0) - 1, ret)
        gaps[k] = int((held & ~ok & ~gone).sum())
        exits[k] = int(gone.sum())
        nofund[k] = int((held & ~Hv[k]).sum())
        gross[k] = w @ ret
        fund[k] = -(w @ np.where(np.isfinite(Fv[k]), Fv[k], 0.0))
        if gone.any():
            turn[k] += np.abs(w[gone]).sum()
            w = np.where(gone, 0.0, w)
    return {'gross': gross, 'fund': fund, 'turn': turn, 'gaps': gaps, 'exits': exits, 'nofund': nofund}


def run_engine(idx, cols, frames, Fv, Hv, exit_rule):
    dec = [t for t in idx if t >= ANCHOR and (t - ANCHOR).days % REB == 0 and t + pd.Timedelta(days=2) <= idx[-1]]
    S = (frames['tbqv'] / frames['qv']).where(frames['qv'] > 0)
    M = FSR.pit_mask(frames['close'], frames['qv'], 'f12')
    tg = targets(S.rolling(W, min_periods=W).mean(), M, dec, cols)
    Ov, Cv = frames['open'].to_numpy(float), frames['close'].to_numpy(float)
    res = {}
    for lag, L in LAGS.items():
        eff = {t + pd.Timedelta(days=L): tg[t] for t in dec}
        res[lag] = backtest(eff, Ov, Cv, Fv, Hv, idx, exit_rule)
    return res


def net_of(r, fee):
    return r['gross'] + r['fund'] - fee * r['turn']


def window(dates, a, b):
    return (dates >= a) & (dates <= b)


def cell_ret(net, dates, a, b):
    return float(np.prod(1 + net[window(dates, a, b)]) - 1)


def block_test(net, dates, a, b):
    m = window(dates, a, b)
    bid = np.asarray((dates[m] - ANCHOR).days // REB)
    blocks = pd.Series(net[m]).groupby(bid).sum().to_numpy()
    if len(blocks) < 2:
        return None, None, len(blocks)
    t = blocks.mean() / (blocks.std(ddof=1) / math.sqrt(len(blocks)))
    return float(t), float(stats.t.sf(t, len(blocks) - 1)), len(blocks)


def check_items(res, idx):
    """Every number the V42 results.json stores for C_W28_K10_s+, recomputed."""
    it = {}
    for fk, fee in FEES.items():
        for lag in LAGS:
            net = net_of(res[lag], fee)
            for h, rng in (('H1', H1), ('H2', H2)):
                it[f'cell|{fk}|{lag}|{h}'] = cell_ret(net, idx, *rng)
    r = res['next_open']
    it['block_t'], it['block_p'], it['n_blocks'] = block_test(net_of(r, FEES['10bp']), idx, *FULL)
    m = window(idx, *FULL)
    it['gross_full'] = float(np.prod(1 + r['gross'][m]) - 1)
    it['funding_full_sum'] = float(r['fund'][m].sum())
    it['avg_turnover_per_reb'] = float(r['turn'][m].sum() / max(1, (r['turn'][m] > 0).sum()))
    it['missing_opens'] = int(r['gaps'].sum() + r['exits'].sum())
    net20 = net_of(r, FEES['20bp'])
    it['trunc|H1T'] = cell_ret(net20, idx, *H1T)
    it['trunc|H2T'] = cell_ret(net20, idx, *H2T)
    return it


def stored_items(ref):
    it = {}
    for k, v in ref['cells'].items():
        if k.endswith('|next_open') or k.endswith('|plus1d'):
            for h in ('H1', 'H2'):
                it[f'cell|{k}|{h}'] = v[h]['ret']
    it['block_t'], it['block_p'], it['n_blocks'] = ref['block_t'], ref['block_p'], ref['n_blocks']
    it['gross_full'], it['funding_full_sum'] = ref['gross_full'], ref['funding_full_sum']
    it['avg_turnover_per_reb'], it['missing_opens'] = ref['avg_turnover_per_reb'], ref['missing_opens']
    it['trunc|H1T'], it['trunc|H2T'] = ref['trunc']['H1T'], ref['trunc']['H2T']
    return it


def selfcheck():
    ref = json.loads(REF.read_text(encoding='utf-8'))['configs'][CFG]
    pan = pickle.load(open(PANEL, 'rb'))
    keep = set(pan['C'].columns)
    per = kline_parts(lambda s: s in keep, lambda ym: ym <= (2023, 10), False, TRAIN_END)
    idx = pd.date_range(min(d.index.min() for d in per.values()), TRAIN_END, freq='D')
    cols, frames = frames_of(per, idx)
    Fv = pan['F'].loc[:TRAIN_END].reindex(index=idx, columns=cols).fillna(0.0).to_numpy(float)
    Hv = np.ones(Fv.shape, bool)
    mine = {mode: check_items(run_engine(idx, cols, frames, Fv, Hv, mode), idx) for mode in ('v42', 'prereg')}
    res_r = run_engine(idx, cols, frames, Fv, Hv, 'prereg')
    rows = {}
    for k, s in stored_items(ref).items():
        a, b = mine['v42'][k], mine['prereg'][k]
        rows[k] = {'stored': s, 'v42_rule': a, 'prereg_rule': b,
                   'diff_v42': None if a is None or s is None else float(a - s),
                   'diff_prereg': None if b is None or s is None else float(b - s)}
    d1 = max(abs(r['diff_v42']) for r in rows.values() if r['diff_v42'] is not None)
    d2 = max(abs(r['diff_prereg']) for r in rows.values() if r['diff_prereg'] is not None)
    print(json.dumps({'span': [str(idx[0].date()), str(TRAIN_END.date())], 'files': len(per), 'symbols': len(cols),
                      'v42_rule_max_abs_diff': d1, 'v42_rule_reproduces': bool(d1 < 1e-9),
                      'prereg_rule_max_abs_diff': d2,
                      'prereg_rule_exit_days': int(sum(r['exits'].sum() for r in res_r.values()) // len(res_r)),
                      'prereg_rule_gap_days': int(res_r['next_open']['gaps'].sum()),
                      'checks': rows}, indent=1, default=float), flush=True)
    if d1 >= 1e-9:  # the V42 rule must reproduce its stored results; the prereg rule differs by design
        sys.exit(1)


def classes_map():
    cmap = {}
    for p in (FSR.FWD / 'contract_types.json', FWD / 'contract_types.json'):
        if p.exists():
            for k, v in json.loads(p.read_text(encoding='utf-8')).items():
                cmap.setdefault(k, v)
    return cmap


def get(path, params):
    url = FAPI + path + '?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    err = None
    for k in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise StopFetch(f'HTTP {e.code} on {path}')
            err = e
        except (urllib.error.URLError, TimeoutError) as e:
            err = e
        time.sleep(2 * (k + 1))
    raise err


def fetch_funding(sym, start_ms, end_ms):
    """A2 bug fix: page fundingRate by fundingTime (limit 1000 per call) instead of one call."""
    rows, cur = [], start_ms
    while True:
        fr = get('/fapi/v1/fundingRate', {'symbol': sym, 'startTime': cur, 'endTime': end_ms, 'limit': 1000})
        rows += fr
        if len(fr) < 1000:
            return rows
        nxt = int(fr[-1]['fundingTime']) + 1
        if nxt <= cur:
            return rows
        cur = nxt


def fetch(end):
    if end < WINDOW_START:
        print('no complete window day yet; nothing fetched', flush=True)
        return
    (FWD / 'klines_1d').mkdir(parents=True, exist_ok=True)
    (FWD / 'funding').mkdir(parents=True, exist_ok=True)
    start_ms = int(FETCH_FROM.value // 10 ** 6)
    end_ms = int((end + pd.Timedelta(days=1)).value // 10 ** 6) - 1
    errors, syms, stopped = [], [], None
    try:
        ex = get('/fapi/v1/exchangeInfo', {})
        cmap = classes_map()
        for x in ex['symbols']:
            cmap.setdefault(x['symbol'], x.get('contractType'))
        write(FWD / 'contract_types.json', cmap)
        syms = sorted(x['symbol'] for x in ex['symbols'] if x.get('contractType') == 'PERPETUAL' and x.get('quoteAsset') == 'USDT')
        for s in syms:
            try:
                kl = get('/fapi/v1/klines', {'symbol': s, 'interval': '1d', 'startTime': start_ms, 'endTime': end_ms, 'limit': 1000})
                fr = fetch_funding(s, start_ms, end_ms)
            except StopFetch:
                raise
            except Exception as e:
                errors.append({'symbol': s, 'error': str(e)[:200]})
                continue
            if kl:
                pd.DataFrame([(int(r[0]), r[1], r[4], r[7], r[10]) for r in kl],
                             columns=['ts'] + COLS).to_csv(FWD / 'klines_1d' / f'{s}.csv', index=False)
            if fr:
                pd.DataFrame([(int(x['fundingTime']), x['fundingRate']) for x in fr], columns=['ts', 'rate']).to_csv(
                    FWD / 'funding' / f'{s}.csv', index=False)
            time.sleep(0.05)
    except StopFetch as e:
        stopped = str(e)
    write(FWD / 'MANIFEST.json', {'fetched_utc': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
                                  'through_day': str(end.date()), 'symbols_requested': len(syms),
                                  'errors': errors, 'stopped': stopped})
    print(f'fetched {len(syms) - len(errors)} of {len(syms)} symbols through {end.date()}, errors {len(errors)}, stopped {stopped}',
          flush=True)
    if stopped:
        sys.exit(2)


def refusal(end):
    man_p = FWD / 'MANIFEST.json'
    if not man_p.exists():
        return 'no fetch manifest'
    man = json.loads(man_p.read_text(encoding='utf-8'))
    if man.get('stopped'):
        return f"last fetch stopped: {man['stopped']}"
    if man.get('errors'):
        return f"last fetch had {len(man['errors'])} error entries"
    if man.get('through_day') != str(end.date()):
        return f"last fetch runs through {man.get('through_day')}, not {end.date()}"
    return None


def live(end):
    classes = classes_map()
    per = kline_parts(lambda s: V.perp(s) and RO.why_excluded(s) is None, lambda ym: ym >= WARM_YM, True, end)
    unknown = sorted(s for s, d in per.items() if d.index.max() >= WINDOW_START - pd.Timedelta(days=30) and s not in classes)
    if unknown:
        refuse(f'contract class unknown for {len(unknown)} symbols in the PIT lookback, e.g. {unknown[:5]}')
    per = {s: d for s, d in per.items() if classes.get(s) == 'PERPETUAL'}
    idx = pd.date_range(WARM, end, freq='D')
    cols, frames = frames_of(per, idx)
    bad = []
    for c in cols:
        for name in COLS:
            s = frames[name][c]
            a, b = s.first_valid_index(), s.last_valid_index()
            if a is not None and s.loc[a:b].isna().any():
                bad.append(f'{c}:{name}')
                break
    if bad:
        refuse(f'kline gaps inside a symbol series, e.g. {bad[:5]}')
    keep = set(cols)
    Fv, Fcnt = funding_frames(lambda s: s in keep, lambda ym: ym >= WARM_YM, idx, cols, end)
    res = run_engine(idx, cols, frames, Fv, Fcnt > 0, 'prereg')
    win = window(idx, WINDOW_START, end)
    for lag in LAGS:
        if res[lag]['gaps'][win].sum() > 0:
            refuse(f'held name with a missing open in the window ({lag})')
        if res[lag]['nofund'][win].sum() > 0:
            refuse(f'held name-day without funding in the window ({lag})')
    cells = {}
    for fk, fee in FEES.items():
        for lag in LAGS:
            cells[f'{fk}|{lag}'] = {'total_return': cell_ret(net_of(res[lag], fee), idx, WINDOW_START, end),
                                    'days': int((win & (idx < end)).sum())}
    net10 = net_of(res['next_open'], FEES['10bp'])
    t, p, nb = block_test(net10, idx, WINDOW_START, end)
    keep_all = bool(cells['10bp|next_open']['total_return'] > 0 and cells['20bp|next_open']['total_return'] > 0
                    and cells['10bp|plus1d']['total_return'] > 0 and p is not None and p < ALPHA)
    daily = {str(d.date()): float(x) for d, x in zip(idx[win & (idx < end)], net10[win & (idx < end)])}
    return {'window': [str(WINDOW_START.date()), str(end.date())], 'days_recorded': cells['10bp|next_open']['days'],
            'symbols': len(cols), 'exits_in_window': int(res['next_open']['exits'][win].sum()),
            'cells': cells, 'block_t': t, 'block_p': p, 'n_blocks': nb, 'keep': keep_all, 'keep_rule': KEEP_RULE,
            'daily_net_avg': daily}


def score(end):
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    base = {'label': 'FORWARD', 'rule': 'F17', 'cfg': CFG, 'as_of_utc': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
            'last_complete_day': str(end.date()), 'window_start': str(WINDOW_START.date()), 'no_orders': True,
            'prereg': PREREG, 'fill': 'next daily open',
            'universe': 'PERPETUAL USDT, RO exclusions, FSR pit_mask f12 (top 45 by 30-day median quote volume)'}
    if end < WINDOW_START:
        rec = dict(base, status='EMPTY_RECORD', days_recorded=0,
                   note='no complete forward day yet; window starts 2026-12-25, nothing fetched or computed')
    else:
        why = refusal(end)
        if why:
            refuse(why)
        rec = dict(base, status='OK', **live(end))
    if not FSR.emit('F17', rec, stamp):
        sys.exit(2)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ('selfcheck', 'score', 'fetch'):
        ap.add_argument('--' + flag, action='store_true')
    a = ap.parse_args()
    if not any(vars(a).values()):
        ap.print_help()
        return
    end = FSR.last_complete_day()
    print('last complete UTC day', end.date(), flush=True)
    if a.fetch:
        fetch(end)
    if a.selfcheck:
        selfcheck()
    if a.score:
        score(end)


if __name__ == '__main__':
    main()
