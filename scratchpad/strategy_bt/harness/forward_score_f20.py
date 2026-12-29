#!/usr/bin/env python3
# UNFINISHED (2026-12-29): not reviewed; do not use for forward verdicts. See docs/research/FINAL_20261229.md.
"""Forward scorer for F20: F4 BTC/cash gate core plus the F17 taker sleeve at gross 1.0 (the V63 rule at g = 1.0).

Prereg: docs/research/F20_PREREG_forward_gate_sleeve.md (frozen). Reference: docs/research/V63_RESULT.md (V63_gate_sleeve.py).
Reuses forward_score_taker (sleeve engine with the prereg exit rule, funding, forward store, refusal, day reader),
forward_score_rot (pit_mask), V54 (cagr, bootstrap, margin constants) and V49 (archive loaders, mdd) for the TRAIN check.
Core: the F4 four-signal gate on BTC PERPETUAL closes with funding (the V63 convention the prereg names). The spot-close F4
record in forward_score.py is a different series and is not used here. Margin P6 needs daily high and low, which the F17
store does not keep, so F20 has its own kline store (same Binance endpoint) with high and low, under binance_forward_f20.
Window: 2027-01-03 to 2027-12-31, one review. Before 2027-01-03 --score writes EMPTY_RECORD, fetches nothing and computes nothing.
The sleeve grid is anchored at 2027-01-03 for the window (on the 2020-03-01 grid), so no position is carried in from December.
  --selfcheck  TRAIN only (archive <= 2023-10, V63 loaders): reproduces the V63 g = 1.0, 20 bp FULL figures and P-flags.
  --fetch      F20 kline store (high, low) from Binance public REST. Stops on 403 or 429 (exit 2).
  --score      writes trading_data/cache/forward/F20.json.
Run by hand only.
"""
import argparse
import datetime as dt
import json
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import forward_score_taker as F  # noqa: E402
import forward_score_rot as FSR  # noqa: E402
import ROT_orderlevel as RO  # noqa: E402
import V12_mom as V  # noqa: E402
import V49_overlay as V49  # noqa: E402
import V54_portfolio as V54  # noqa: E402

NAME = 'F20'
PREREG = 'docs/research/F20_PREREG_forward_gate_sleeve.md'
REF = F.TD / 'cache/v63_train/results.json'
FWD20 = F.TD / 'external/crypto/binance_forward_f20/klines_1d'
BTC, HEAD, ANN = 'BTCUSDT', '20bp', 365.0
FEES = {'10bp': 0.001, '20bp': 0.002}
COLS6 = ['open', 'high', 'low', 'close', 'qv', 'tbqv']
WINDOW = pd.Timestamp('2027-01-03')
REVIEW = pd.Timestamp('2027-12-31')
LIVE_HALVES = {'H1': (WINDOW, pd.Timestamp('2027-06-30')), 'H2': (pd.Timestamp('2027-07-01'), REVIEW)}
TRAIN_LABEL_END = pd.Timestamp('2023-10-30')
KEEP_RULE = 'keep only if P1 to P7 all hold at 20 bp on the window (F20 prereg, keep rule)'
assert F.K == 10 and FSR.N_TOP == 45, 'sleeve must be the F17 config (K 10, top 45)'


@contextmanager
def anchored(anchor):
    old = F.ANCHOR
    F.ANCHOR = anchor
    try:
        yield
    finally:
        F.ANCHOR = old


def univ_keep(s):
    return V.perp(s) and RO.why_excluded(s) is None


def core(cb):
    """F4 gate on BTC closes. Weight from close t (share of 4 signals on) earns the return t+1 to t+2 (V63)."""
    sig = pd.concat([cb > cb.rolling(k, min_periods=k).mean() for k in (50, 100, 200)] +
                    [cb > cb.shift(30)], axis=1).fillna(False).astype(float)
    w_t = sig.sum(axis=1).to_numpy(float) / 4.0
    w = np.zeros(len(cb))
    w[2:] = w_t[:-2]
    c = cb.to_numpy(float)
    r = np.zeros(len(cb))
    r[1:] = c[1:] / c[:-1] - 1.0
    return w, r


def sleeve_weights(frames, idx, cols):
    """Sleeve weight in force on each day, as F.backtest applies it (prereg exit: no open on the fill day gives 0)."""
    dec = [t for t in idx if t >= F.ANCHOR and (t - F.ANCHOR).days % F.REB == 0 and t + pd.Timedelta(days=2) <= idx[-1]]
    S = (frames['tbqv'] / frames['qv']).where(frames['qv'] > 0)
    M = FSR.pit_mask(frames['close'], frames['qv'], 'f12')
    tg = F.targets(S.rolling(F.W, min_periods=F.W).mean(), M, dec, cols)
    eff = {t + pd.Timedelta(days=1): tg[t] for t in dec}
    Ov = frames['open'].to_numpy(float)
    out, w = np.zeros(Ov.shape), np.zeros(Ov.shape[1])
    for k in range(len(idx) - 1):
        if idx[k] in eff:
            w = np.where(np.isfinite(Ov[k]) & (Ov[k] > 0), eff[idx[k]], 0.0)
        out[k] = w
    return out


def bear_days(cb, dates, label_end):
    """A calendar quarter is bear when its last BTC close is more than 20% below the previous quarter end (V63 section 6)."""
    s = cb[cb.index <= label_end].dropna()
    q = s.groupby(s.index.to_period('Q')).last()
    qret = q / q.shift(1) - 1.0
    bear_q = set(qret[qret < -0.20].index)
    return np.array([d.to_period('Q') in bear_q for d in dates], bool)


def build_D(idx, cols, frames, Fv, res):
    bi = cols.index(BTC)
    w, r = core(frames['close'][BTC])
    return {'dates': idx, 'w': w, 'r': r, 'fB': Fv[:, bi], 'bi': bi, 'turnA': res['turn'],
            'sA': {fk: F.net_of(res, fee) for fk, fee in FEES.items()}, 'Wp': sleeve_weights(frames, idx, cols),
            'O': frames['open'].to_numpy(float), 'H': frames['high'].to_numpy(float), 'L': frames['low'].to_numpy(float),
            'Cb': frames['close'][BTC]}


def account(D, g, fk, win, halves, label_end):
    """V63 account at gross g: core (BTC minus funding, cost on turnover) plus g times the sleeve, with its metrics."""
    fee = FEES[fk]
    dates = D['dates'][win]
    wW = D['w'][win]
    rB = (D['r'] - D['fB'])[win]
    turn = np.abs(np.diff(np.r_[0.0, wW]))
    dwb = np.zeros(len(wW))
    dwb[0] = 1.0
    R = wW * rB - fee * turn + g * D['sA'][fk][win]
    bench = rB - fee * dwb
    turnA = D['turnA'][win]

    def met(m):
        Rm, bm, yrs = R[m], bench[m], m.sum() / ANN
        o = {'cagr': V54.cagr_n(Rm), 'mdd': V49.mdd(Rm), 'btc_cagr': V54.cagr_n(bm), 'btc_mdd': V49.mdd(bm)}
        o['excess_pp'] = 100 * (o['cagr'] - o['btc_cagr'])
        o['core_turn_yr'] = float(turn[m].sum() / yrs)
        o['sleeve_turn_yr'] = float(g * turnA[m].sum() / yrs)
        o['p_excess'] = V54.boot_p(Rm - bm)
        return o

    masks = {'FULL': np.ones(len(R), bool), 'H1': (dates >= halves['H1'][0]) & (dates <= halves['H1'][1]),
             'H2': (dates >= halves['H2'][0]) & (dates <= halves['H2'][1])}
    m_ = {k: met(v) for k, v in masks.items()}
    O, Hh, Lo, Wsl, bi = D['O'][win], D['H'][win], D['L'][win], D['Wp'][win], D['bi']
    E = np.ones(len(R))
    E[1:] = np.cumprod(1.0 + R[:-1])
    ok = np.isfinite(O) & (O > 0)
    lo_p = np.minimum(np.where(ok & np.isfinite(Lo), Lo / np.where(ok, O, 1.0) - 1.0, 0.0), 0.0)
    hi_p = np.maximum(np.where(ok & np.isfinite(Hh), Hh / np.where(ok, O, 1.0) - 1.0, 0.0), 0.0)
    adv = np.where(Wsl > 0, Wsl * lo_p, np.where(Wsl < 0, Wsl * hi_p, 0.0)).sum(axis=1)
    coll = V54.HC * wW * E * (1.0 + lo_p[:, bi]) + g * E * adv
    has = np.full(len(R), g > 0)
    margin = {'liq_days': int(((coll < V54.MMR * g * E) & has).sum()),
              'im_fail_days': int(((V54.HC * wW * E < V54.IMR * g * E) & has).sum()),
              'min_margin_ratio': float((coll[has] / (g * E[has])).min()) if has.any() else None}
    bear = bear_days(D['Cb'], D['dates'], label_end)[win]
    full, h1, h2 = m_['FULL'], m_['H1'], m_['H2']
    flags = {'P1': full['excess_pp'] > 0,
             'P2': (full['mdd'] - full['btc_mdd']) >= 0.10,
             'P3': h1['excess_pp'] > 0 and h2['excess_pp'] > 0,
             'P4': full['p_excess'] < 0.05,
             'P5': full['core_turn_yr'] <= 12.0,
             'P6': margin['liq_days'] == 0 and float((wW + g).max()) <= 2.0,
             'P7': float(np.prod(1 + R[bear]) - 1) > float(np.prod(1 + bench[bear]) - 1)}
    return {'FULL': full, 'H1': h1, 'H2': h2, 'margin': margin, 'flags': flags, 'PASS': bool(all(flags.values())), 'R': R}


def train_inputs():
    per, idx, _ = V49.load_um()
    dates = pd.DatetimeIndex(idx)
    W_ = {c: pd.DataFrame({s: d[c] for s, d in per.items()}).reindex(dates) for c in COLS6}
    cols = list(W_['close'].columns)
    Fdf, _, _ = V49.load_funding(cols, dates)
    return dates, cols, W_, Fdf.fillna(0.0).to_numpy(float)


def compare(out, ref):
    rows = {}
    for h in ('FULL', 'H1', 'H2'):
        for k in ('cagr', 'mdd', 'btc_cagr', 'btc_mdd', 'excess_pp', 'p_excess', 'core_turn_yr', 'sleeve_turn_yr'):
            if h != 'FULL' and k not in ('cagr', 'excess_pp'):
                continue
            rows[f'{h}.{k}'] = (out[h][k], ref[h][k])
    for k in ('liq_days', 'im_fail_days', 'min_margin_ratio'):
        rows[f'margin.{k}'] = (out['margin'][k], ref['margin'][k])
    for k, v in ref['rule'].items():
        rows[f'flag.{k}'] = (bool(out['flags'][k]), bool(v))
    rows['PASS'] = (out['PASS'], ref['PASS'])
    res = {}
    for k, (a, b) in rows.items():
        if isinstance(a, bool) or a is None:
            res[k] = {'got': a, 'v63': b, 'diff': None, 'ok': a == b}
        else:
            res[k] = {'got': float(a), 'v63': float(b), 'diff': float(a - b), 'ok': None}
    return res


def selfcheck():
    idx, cols, W_, Fv = train_inputs()
    keep = set(cols)
    fsum_f, _ = F.funding_frames(lambda s: s in keep, lambda ym: ym <= (2023, 10), idx, cols, F.TRAIN_END)
    fund_diff = float(np.max(np.abs(fsum_f - Fv)))
    win = np.asarray((idx >= F.ANCHOR) & (idx <= TRAIN_LABEL_END))
    ref = json.loads(REF.read_text(encoding='utf-8'))['configs']['g=1.0|20bp']
    report, ok_all = {'funding': 'V63 loader; max abs diff vs F.funding_frames on TRAIN = %.3g' % fund_diff,
                      'span': [str(idx[0].date()), str(TRAIN_LABEL_END.date())], 'symbols': len(cols)}, True
    # v42: the sleeve exit rule V63 used (must match V63 to 1e-6). prereg: the F17 exit rule the forward scorer uses (tol 1e-4).
    for mode, tol in (('v42', 1e-6), ('prereg', 1e-4)):
        res = F.run_engine(idx, cols, W_, Fv, np.ones(Fv.shape, bool), mode)['next_open']
        out = account(build_D(idx, cols, W_, Fv, res), 1.0, HEAD, win, {'H1': F.H1, 'H2': F.H2}, TRAIN_LABEL_END)
        ch = compare(out, ref)
        ok = all((c['ok'] if c['ok'] is not None else abs(c['diff']) <= tol) for c in ch.values())
        report[mode] = {'tol': tol, 'selfcheck': 'PASS' if ok else 'FAIL', 'checks': ch}
        ok_all = ok_all and ok
    report['selfcheck'] = 'PASS' if ok_all else 'FAIL'
    print(json.dumps(report, indent=1, default=float), flush=True)
    if not ok_all:
        sys.exit(1)


def read_days(end):
    per = {}
    for f in sorted(F.ARCH.iterdir()):
        m = re.match(r'^(.+?)-1d-(\d{4})-(\d{2})\.zip$', f.name)
        if m and univ_keep(m.group(1)) and (int(m.group(2)), int(m.group(3))) >= F.WARM_YM:
            per.setdefault(m.group(1), []).append(V.read_zip(f, [0, 1, 2, 3, 4, 7, 10], ['ts'] + COLS6))
    if FWD20.is_dir():
        for p in FWD20.glob('*.csv'):
            if univ_keep(p.stem):
                per.setdefault(p.stem, []).append(F.day_frame(p, ['ts'] + COLS6))
    out = {}
    for s, lst in per.items():
        d = pd.concat(lst)
        d = d[~d.index.duplicated(keep='last')].sort_index()
        d = d[d.index <= end]
        if len(d):
            out[s] = d
    return out


def live_inputs(end):
    classes = F.classes_map()
    per = read_days(end)
    unknown = sorted(s for s, d in per.items() if d.index.max() >= end - pd.Timedelta(days=30) and s not in classes)
    if unknown:
        F.refuse(f'contract class unknown for {len(unknown)} symbols, e.g. {unknown[:5]}')
    per = {s: d for s, d in per.items() if classes.get(s) == 'PERPETUAL'}
    cal = pd.date_range(F.WARM, end, freq='D')
    bad = []
    for s, d in per.items():
        x = d.reindex(cal)
        for c in COLS6:
            a, b = x[c].first_valid_index(), x[c].last_valid_index()
            if a is not None and x.loc[a:b, c].isna().any():
                bad.append(f'{s}:{c}')
                break
    if bad:
        F.refuse(f'kline gaps inside a symbol series, e.g. {bad[:5]}')
    if BTC not in per:
        F.refuse('BTCUSDT has no bars')
    cols = sorted(per)
    frames = {c: pd.DataFrame({s: per[s][c] for s in cols}).reindex(index=cal, columns=cols) for c in COLS6}
    keep = set(cols)
    fsum, fcnt = F.funding_frames(lambda s: s in keep, lambda ym: ym >= F.WARM_YM, cal, cols, end)
    return cal, cols, frames, fsum, fcnt


def live(end):
    with anchored(WINDOW):
        cal, cols, frames, fsum, fcnt = live_inputs(end)
        win = np.asarray((cal >= WINDOW) & (cal <= end))
        res = F.run_engine(cal, cols, frames, fsum, fcnt > 0, 'prereg')['next_open']
        if res['gaps'][win].sum() > 0:
            F.refuse('held name with a missing open in the window')
        if res['nofund'][win].sum() > 0:
            F.refuse('held name-day without funding in the window')
        D = build_D(cal, cols, frames, fsum, res)
        out = account(D, 1.0, HEAD, win, LIVE_HALVES, end)
        alt = account(D, 1.0, '10bp', win, LIVE_HALVES, end)
    daily = {str(d.date()): float(x) for d, x in zip(cal[win], out.pop('R'))}
    alt.pop('R')
    return {'window': [str(WINDOW.date()), str(end.date())], 'days_recorded': int(win.sum()), 'symbols': len(cols),
            'config': 'F4 BTC/cash gate core + F17 sleeve at gross 1.0 (V63 rule, g = 1.0)',
            'result_20bp': out, 'result_10bp_info': {k: alt[k] for k in ('FULL', 'H1', 'H2', 'PASS')},
            'keep': out['PASS'], 'keep_rule': KEEP_RULE, 'daily_net_20bp': daily}


def fetch(end):
    if end < WINDOW:
        print('no window day yet; nothing fetched', flush=True)
        return
    FWD20.mkdir(parents=True, exist_ok=True)
    classes = F.classes_map()
    syms = sorted(s for s, c in classes.items() if c == 'PERPETUAL' and univ_keep(s))
    start_ms = int(F.FETCH_FROM.value // 10 ** 6)
    end_ms = int((end + pd.Timedelta(days=1)).value // 10 ** 6) - 1
    errors, stopped = [], None
    try:
        for s in syms:
            try:
                kl = F.get('/fapi/v1/klines', {'symbol': s, 'interval': '1d', 'startTime': start_ms, 'endTime': end_ms, 'limit': 1000})
            except F.StopFetch:
                raise
            except Exception as e:
                errors.append({'symbol': s, 'error': str(e)[:200]})
                continue
            if kl:
                pd.DataFrame([(int(r[0]), r[1], r[2], r[3], r[4], r[7], r[10]) for r in kl],
                             columns=['ts'] + COLS6).to_csv(FWD20 / f'{s}.csv', index=False)
            time.sleep(0.05)
    except F.StopFetch as e:
        stopped = str(e)
    F.write(FWD20.parent / 'MANIFEST.json', {'fetched_utc': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
                                             'through_day': str(end.date()), 'symbols_requested': len(syms),
                                             'errors': errors, 'stopped': stopped})
    print(f'fetched {len(syms) - len(errors)} of {len(syms)} symbols through {end.date()}, errors {len(errors)}, stopped {stopped}', flush=True)
    if stopped:
        sys.exit(2)


def refusal(end):
    p = FWD20.parent / 'MANIFEST.json'
    if not p.exists():
        return 'no F20 fetch manifest'
    man = json.loads(p.read_text(encoding='utf-8'))
    if man.get('stopped'):
        return f"last F20 fetch stopped: {man['stopped']}"
    if man.get('errors'):
        return f"last F20 fetch had {len(man['errors'])} error entries"
    if man.get('through_day') != str(end.date()):
        return f"last F20 fetch runs through {man.get('through_day')}, not {end.date()}"
    return F.refusal(end)


def score(end):
    F.OUT.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    base = {'label': 'FORWARD', 'rule': NAME, 'cfg': 'F4 gate core + F17 sleeve 1.0x', 'as_of_utc': now.isoformat(timespec='seconds'),
            'last_complete_day': str(end.date()), 'window_start': str(WINDOW.date()), 'no_orders': True, 'prereg': PREREG,
            'universe': 'core BTCUSDT PERP; sleeve PERPETUAL USDT, RO exclusions, pit_mask f12 top 45'}
    if end < WINDOW:
        rec = dict(base, status='EMPTY_RECORD', days_recorded=0,
                   note=f'no complete forward day yet; window starts {WINDOW.date()}; nothing fetched or computed')
    else:
        why = refusal(end)
        if why:
            F.refuse(why)
        rec = dict(base, status='OK', **live(end))
    if not FSR.emit(NAME, rec, now.strftime('%Y%m%dT%H%M%SZ')):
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
