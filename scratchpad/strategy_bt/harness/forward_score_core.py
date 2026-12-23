#!/usr/bin/env python3
"""Forward scorer for F15 (D2_ws0.5_core) and F16 (D2_ws0.5_sleeve_long_leg).

Prereg: docs/research/F15_F16_PREREG_forward_core_sleeve.md. Rule math is V25_D (simulate_nav, v12_target,
f4_share, ret_stats, ANCHOR, OFFS, R, LB, N_TOP). The F12 sleeve universe, the forward data store and the
refusal / rerun guards are forward_score_rot (FSR). Forward evidence starts 2026-12-25; nothing earlier counts.
  --selfcheck  V25_D D2 configs on the TRAIN panel only (panel.pkl, ends 2023-11-05) vs v25_train/D/results.json
  --score      writes {F15,F16}.json in FSR.OUT. Refuses unless the last FSR fetch is clean and runs through the
               last complete day. An overlapping past day that changed keeps the old file (FSR.emit, exit 2).
  --fetch      FSR.fetch for the shared store (public Binance futures REST, no key)
  --mechanics  forward path in a sandbox (TRADING_DATA_DIR must be a *sandbox* folder): guards and record shape only.
Run by hand only (no schedule).
"""
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V25_D as V25  # noqa: E402  rule definitions
import forward_score_rot as FSR  # noqa: E402  F12 universe, data store, refusal, emit, funding_gap

CORE, SLEEVE = 'D2_ws0.5_core', 'D2_ws0.5_sleeve_long_leg'
RULES = {'F15': CORE, 'F16': SLEEVE}
WS = 0.5
WINDOW_START = pd.Timestamp('2026-12-25')
TRAIN_END = pd.Timestamp('2023-11-05')
BP = {'10bp': FSR.FEE['10bp'], '20bp': FSR.FEE['20bp']}
PREREG = 'docs/research/F15_F16_PREREG_forward_core_sleeve.md'
KEEP_RULE = 'keep only if total_return > btc_hold_total_return and |mdd| < |btc_hold_mdd|, at 10bp and at 20bp'


def v25_universe(C, Q):
    """V25_D universe on the panel columns: top N_TOP by 30-day median quote volume, 30 bars of history."""
    have = C.notna() & (C.notna().cumsum() >= 30)
    med = Q.where(have).rolling(30, min_periods=30).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    return (rk <= V25.N_TOP) & med.notna()


def sleeve_returns(O, C, F, M, share, i0, fee, gate_long):
    """V25_D sleeve: three offsets, decision at close, next-open fill, drifting weights. Dates from position i0."""
    dates = C.index[i0:]
    n = C.shape[1]
    Ov = O.to_numpy(float)[i0:]
    Cv = C.to_numpy(float)[i0:]
    last = pd.DataFrame(Cv).ffill().to_numpy()
    Fv = F.to_numpy(float)[i0:]
    Sv = (C / C.shift(V25.LB) - 1).to_numpy(float)[i0:]
    Mv = M.to_numpy(bool)[i0:]
    g = share[i0:]

    def ok_at(t):
        return Mv[t] & np.isfinite(Cv[t]) & np.isfinite(Sv[t])

    def decide(t):
        w = V25.v12_target(Sv[t], ok_at(t))
        return np.where(w > 0, w * g[t], w) if gate_long else w

    nav = sum(V25.simulate_nav(fee, k, Ov, Cv, last, Fv, dates, decide, n) for k in V25.OFFS)
    assert np.isfinite(nav).all() and (nav > 0).all(), 'bad nav'
    return nav / np.r_[1.0, nav[:-1]] - 1


def rule_returns(cfg, O, C, F, M, a, fee):
    """Daily return of one rule from a. CORE = (1-WS) BTC scaled by the F4 share lagged 2 days, + WS sleeve.
    SLEEVE = (1-WS) BTC held, + WS sleeve with long weights scaled by the F4 share at the decision close."""
    i0 = int(np.flatnonzero(C.index >= a)[0])
    share = V25.f4_share(C['BTCUSDT'].to_numpy(float))
    btc = C['BTCUSDT'].pct_change(fill_method=None).fillna(0.0).to_numpy(float)[i0:]
    sleeve = sleeve_returns(O, C, F, M, share, i0, fee, gate_long=(cfg == SLEEVE))
    wc = (1 - WS) * np.r_[0.0, 0.0, share[:-2]][i0:] if cfg == CORE else np.full(btc.size, 1 - WS)
    prev = np.r_[0.0, wc[:-1]]
    return wc * btc - fee * np.abs(wc - prev) + WS * sleeve


def path_stats(r):
    path = np.cumprod(1 + np.asarray(r, float))
    dd = np.r_[1.0, path] / np.maximum.accumulate(np.r_[1.0, path]) - 1
    return {'total_return': float(path[-1] - 1), 'mdd': float(dd.min())}


def assert_complete(r, name):
    if not np.isfinite(np.asarray(r, float)).all():
        raise SystemExit(f'REFUSED: {name} has a non-finite daily return in the window')


def rule_block(cfg, O, C, F, M, a, end, name):
    dates = C.loc[a:end].index
    btc = C['BTCUSDT'].pct_change(fill_method=None).fillna(0.0).loc[a:end].to_numpy(float)
    b = path_stats(btc)
    out = {'btc_hold': dict(b, days=int(btc.size))}
    keep_all = True
    for bp, fee in BP.items():
        r = rule_returns(cfg, O, C, F, M, a, fee)
        assert len(r) == len(dates), (name, bp, 'window length')
        assert_complete(r, f'{name} {bp}')
        s = path_stats(r)
        keep = bool(s['total_return'] > b['total_return'] and abs(s['mdd']) < abs(b['mdd']))
        keep_all &= keep
        out[bp] = dict(s, btc_hold_total_return=b['total_return'], btc_hold_mdd=b['mdd'], keep=keep,
                       daily_net_avg={str(d.date()): float(x) for d, x in zip(dates, r)})
    out['keep_both_fees'] = keep_all
    out['keep_rule'] = KEEP_RULE
    return out


def selfcheck():
    p = pd.read_pickle(V25.PANEL)
    O, C, Q, F = p['O'], p['C'], p['Q'], p['F']
    assert C.index.max() <= TRAIN_END, 'panel reaches past the train end'
    M = v25_universe(C, Q)
    ref = json.loads((V25.OUT / 'results.json').read_text(encoding='utf-8'))['configs']
    checks = {}
    for cfg in (CORE, SLEEVE):
        for bp, fee in BP.items():
            r = rule_returns(cfg, O, C, F, M, V25.ANCHOR, fee)
            dts = C.index[C.index >= V25.ANCHOR]
            for half, (a_, b_) in V25.HALVES.items():
                m = (dts >= pd.Timestamp(a_)) & (dts <= pd.Timestamp(b_))
                st = V25.ret_stats(r[m])
                want = ref[cfg]['metrics'][f'{bp}_nodelay'][half]
                dc, dm = st['cagr'] - want['cagr'], st['mdd'] - want['mdd']
                checks[f'{cfg}|{bp}|{half}'] = {'diff_cagr': float(dc), 'diff_mdd': float(dm),
                                                'match': bool(abs(dc) < 1e-9 and abs(dm) < 1e-9)}
    print(json.dumps({'span': [str(V25.ANCHOR.date()), str(TRAIN_END.date())], 'all_match': all(v['match'] for v in checks.values()),
                      'checks': checks}, indent=1), flush=True)
    if not all(v['match'] for v in checks.values()):
        sys.exit(1)


def write_record(name, rec, stamp):
    return FSR.emit(name, rec, stamp)


def score(end):
    FSR.OUT.mkdir(parents=True, exist_ok=True)
    why = FSR.refusal(end)
    if why:
        print('REFUSED, no record written:', why, flush=True)
        sys.exit(1)
    live = end >= WINDOW_START
    if live:
        O, C, Q, F, FO = FSR.load(end)
        if C['BTCUSDT'].last_valid_index() != end:
            print(f'REFUSED, no record written: BTCUSDT bar missing at {end.date()}', flush=True)
            sys.exit(1)
        M = FSR.pit_mask(C, Q, 'f12')
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    base = {'label': 'FORWARD', 'as_of_utc': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
            'last_complete_day': str(end.date()), 'window_start': str(WINDOW_START.date()), 'no_orders': True,
            'prereg': PREREG, 'fill': 'next daily open', 'exclusions': 'f12', 'universe': 'FSR pit_mask f12'}
    ok = []
    for name, cfg in RULES.items():
        rec = dict(base, rule=name, cfg=cfg)
        if live:
            rec.update(status='OK', days_recorded=len(C.loc[WINDOW_START:end]),
                       window=[str(WINDOW_START.date()), str(end.date())],
                       funding_gap=FSR.funding_gap(C, FO, WINDOW_START, end),
                       **rule_block(cfg, O, C, F, M, WINDOW_START, end, name))
        else:
            rec.update(status='EMPTY_RECORD', days_recorded=0,
                       note='no complete forward day yet; window starts 2026-12-25, nothing before it counts')
        ok.append(write_record(name, rec, stamp))
    if not all(ok):
        sys.exit(2)


def mechanics():
    """Forward path in a sandbox. Prints guard and shape flags only, never a return."""
    sb = Path(os.environ['TRADING_DATA_DIR'])
    assert 'sandbox' in sb.name, 'mechanics needs a sandbox TRADING_DATA_DIR'
    man = FSR.FWD / 'MANIFEST.json'
    man.parent.mkdir(parents=True, exist_ok=True)
    checks = {}

    def manifest(**kw):
        man.write_text(json.dumps(kw), encoding='utf-8')

    manifest(through_day='2026-12-22', errors=[])
    checks['refuse_stale_manifest'] = FSR.refusal(pd.Timestamp('2026-12-25')) is not None
    manifest(through_day='2026-12-25', errors=[{'symbol': 'X', 'error': 'e'}])
    checks['refuse_manifest_errors'] = FSR.refusal(pd.Timestamp('2026-12-25')) is not None
    manifest(through_day='2026-12-23', errors=[])
    checks['clean_manifest_passes'] = FSR.refusal(pd.Timestamp('2026-12-23')) is None
    try:
        assert_complete(np.array([0.0, np.nan]), 'probe')
        checks['completeness_guard_trips'] = False
    except SystemExit:
        checks['completeness_guard_trips'] = True
    score(pd.Timestamp('2026-12-23'))
    checks['empty_records_written'] = all(
        json.loads((FSR.OUT / f'{n}.json').read_text(encoding='utf-8'))['status'] == 'EMPTY_RECORD' for n in RULES)
    old = {'status': 'OK', 'days_recorded': 1, '10bp': {'daily_net_avg': {'2026-12-25': 0.0}}}
    new = {'status': 'OK', 'days_recorded': 1, '10bp': {'daily_net_avg': {'2026-12-25': 1.0}}}
    stamp = 'MECH'
    checks['rerun_first_write'] = FSR.emit('MECH_TEST', old, stamp)
    checks['rerun_mismatch_kept_old'] = FSR.emit('MECH_TEST', new, stamp) is False
    checks['rerun_mismatch_aside_file'] = (FSR.OUT / f'MECH_TEST.rerun_mismatch_{stamp}.json').exists()
    C = pd.DataFrame(np.random.default_rng(1).uniform(50, 60, (40, 6)), index=pd.date_range('2027-01-01', periods=40),
                     columns=['BTCUSDT'] + [f'S{i}USDT' for i in range(5)])
    O = C.shift(1).fillna(C)
    F = pd.DataFrame(0.0, index=C.index, columns=C.columns)
    Q = pd.DataFrame(1e6, index=C.index, columns=C.columns)
    M = v25_universe(C, Q)
    checks['sim_finite_both_rules'] = all(
        np.isfinite(rule_returns(c, O, C, F, M, C.index[0], BP['20bp'])).all() for c in (CORE, SLEEVE))
    print(json.dumps({'checks': checks, 'all_pass': all(checks.values())}, indent=1), flush=True)
    if not all(checks.values()):
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ('selfcheck', 'score', 'mechanics', 'fetch'):
        ap.add_argument('--' + flag, action='store_true')
    a = ap.parse_args()
    if not any(vars(a).values()):
        ap.print_help()
        return
    end = FSR.last_complete_day()
    print('last complete UTC day', end.date(), flush=True)
    if a.fetch:
        FSR.fetch(end)
    if a.selfcheck:
        selfcheck()
    if a.mechanics:
        mechanics()
    if a.score:
        score(end)


if __name__ == '__main__':
    main()
