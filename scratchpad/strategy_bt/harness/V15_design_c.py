"""V15 runner: design C (V14-B rule, fix2 exclusions) on 2020-03-01..2021-12-31, backward, run once.
Prereg docs/research/V15_PREREG_design_c_backward.md (6d0c941). Null: non-wrapping lag shift as in the V12 audit.
Also reproduces the V14-B fix2 result and checks look-ahead by truncation. Writes trading_data/cache/v15_20261224/result.json."""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

H = Path(__file__).resolve().parent
sys.path.insert(0, str(H))
import V14_B as V  # noqa: E402
from V12_mom import ROOT, load_panels, pit_mask, read_zip  # noqa: E402

OUT = ROOT / 'trading_data/cache/v15_20261224'
FIX2 = ROOT / 'trading_data/cache/v14_20261223/B_fix2'
V12_RES = ROOT / 'trading_data/cache/v12_20261223/result.json'
WIN0, WIN1 = pd.Timestamp('2020-03-01'), pd.Timestamp('2021-12-31')
ANCHOR = WIN0            # offsets 0,1 of this anchor are the same two phases as V14-B's 2022-01-01 anchor
OFFSETS = (0, 1)
NULL_N, SEED = 1000, 20261223


def spot_btc():
    d = ROOT / 'trading_data/external/crypto/binance_spot_1d_all/zip'
    parts = [read_zip(f, [0, 4, 7], ['ts', 'close', 'qv'])['close'] for f in sorted(d.iterdir())
             if re.match(r'^BTCUSDT-1d-\d{4}-\d{2}\.zip$', f.name)]
    s = pd.concat(parts).sort_index()
    return s[~s.index.duplicated(keep='last')]


def pit_fix2(C, Q):
    ex = set(json.loads((FIX2 / 'exclusion_list.json').read_text())['union'])
    Q2 = Q.copy()
    Q2[[c for c in Q2.columns if c.endswith('USDT') and c[:-4] in ex]] = np.nan
    return pit_mask(C, Q2, 45)


def build(C, Q, F, spot, cut=None):
    if cut is not None:
        C, Q, F = C.loc[:cut], Q.loc[:cut], F.loc[:cut]
    Rt = C.pct_change(fill_method=None).fillna(0.0)
    mom = {L: (C / C.shift(L) - 1).to_numpy(float) for L in (V.L_BASE, V.L_TREND, V.L_CRASH)}
    bidx = pd.date_range(spot.index.min(), C.index.max(), freq='D')
    btc = C['BTCUSDT'].reindex(bidx).combine_first(spot.reindex(bidx))  # spot closes only as warm-up
    up = (btc / btc.rolling(V.SMA_N, min_periods=V.SMA_N).mean() - 1 > 0).reindex(C.index, fill_value=False)
    crash = (btc.pct_change(14, fill_method=None) < V.CRASH_THR).reindex(C.index, fill_value=False)
    return {'idx': C.index, 'C': C.to_numpy(float), 'mom': mom, 'up': up.to_numpy(bool),
            'crash': crash.to_numpy(bool), 'pv': pit_fix2(C, Q).to_numpy(bool),
            'Rt': Rt.to_numpy(float), 'F': F.to_numpy(float), 'cols': list(C.columns)}


def window(D, start, end, anchor):
    i0, i1 = D['idx'].get_loc(start), D['idx'].get_loc(end) + 1
    s = slice(i0, i1)
    idx = D['idx'][s]
    return {'idx': idx, 'Cv': D['C'][s], 'moms': {L: m[s] for L, m in D['mom'].items()},
            'up': D['up'][s], 'crash': D['crash'][s], 'pv': D['pv'][s], 'Rt': D['Rt'][s], 'F': D['F'][s],
            'days': np.asarray((idx - anchor).days)}


def weights(w, off):
    """Same loop as V14_B.sim, on a window; book is zero before the first rebalance."""
    T, n = w['Cv'].shape
    legs = {L: np.zeros(n) for L in w['moms']}
    W = np.zeros((T, n))
    for i in range(T):
        alive = np.isfinite(w['Cv'][i])
        for L, m in w['moms'].items():
            if w['days'][i] % V.R == off:
                ok = np.isfinite(m[i]) & alive & w['pv'][i]
                legs[L] = V.rank_book(m[i], ok)
            dead = (legs[L] != 0) & ~alive
            if dead.any():
                legs[L] = V.rescale(np.where(dead, 0.0, legs[L]))
        wi = legs[V.L_BASE]
        if w['up'][i]:
            wi = legs[V.L_TREND]
        if w['crash'][i]:
            wi = -legs[V.L_CRASH]
        W[i] = wi
    return W


def nets_for(W, w, delay):
    """Net daily returns at 10 and 20bp; earned position is W lagged 1+delay days."""
    T, n = W.shape
    E = np.zeros_like(W)
    E[1 + delay:] = W[:T - 1 - delay]
    gross = (E * w['Rt']).sum(1)
    fund = (E * w['F']).sum(1)
    turn = np.r_[0.0, np.abs(np.diff(E, axis=0)).sum(1)]
    return {bp: pd.Series(gross - c * turn - fund, index=w['idx']) for bp, c in V.COSTS.items()}


def lag(m, s):
    out = np.full(m.shape, np.nan)
    out[s:] = m[:-s]
    return out


def summ(nets_by_off, bp):
    rows = [V.stats(nets_by_off[off][bp]) for off in OFFSETS]
    return {'cagr_avg': float(np.mean([r['CAGR'] for r in rows])),
            'total_avg': float(np.mean([(1 + nets_by_off[off][bp]).prod() - 1 for off in OFFSETS])),
            'per_phase': rows}


def jdef(o):
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.integer):
        return int(o)
    return float(o)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    C, Q, F, _ = load_panels()
    spot = spot_btc()
    print('perp', C.shape, C.index.min().date(), C.index.max().date(), 'perp BTC first',
          C['BTCUSDT'].first_valid_index().date(), 'spot BTC', spot.index.min().date(), spot.index.max().date(), flush=True)
    D = build(C, Q, F, spot)

    # 1. reproduction of the V14-B fix2 final run (2023-11..2026-11 report window, anchor 2022-01-01)
    r0, r1 = pd.Timestamp('2022-01-01'), min(pd.Timestamp('2026-11-30'), C.index.max())
    wr = window(D, r0, r1, r0)
    rep = {10: [], 20: []}
    for off in OFFSETS:
        nets = nets_for(weights(wr, off), wr, 0)
        for bp in (10, 20):
            rep[bp].append(V.stats(nets[bp].loc['2023-11-01':'2026-11-30'])['CAGR'])
    ref = json.loads((FIX2 / 'result.json').read_text())['criteria_10_20bp']
    rep_diff = max(abs(a - b) for bp in (10, 20) for a, b in zip(rep[bp], [p['CAGR'] for p in ref[f'{bp}bp']['per_phase']]))
    print('REPRO max |diff| per-phase CAGR vs B_fix2:', rep_diff, flush=True)

    # 2. main run, once
    w = window(D, WIN0, WIN1, ANCHOR)
    W_full = {off: weights(w, off) for off in OFFSETS}
    nets0 = {off: nets_for(W_full[off], w, 0) for off in OFFSETS}
    nets1 = {off: nets_for(W_full[off], w, 1) for off in OFFSETS}
    s10, s20, sd1 = summ(nets0, 10), summ(nets0, 20), summ(nets1, 10)
    v12_total = json.loads(V12_RES.read_text())['main_10bp']['avg_total']
    print('MAIN 10bp cagr %.4f total %.4f | 20bp total %.4f | d1 total %.4f | V12 total %.4f' % (
        s10['cagr_avg'], s10['total_avg'], s20['total_avg'], sd1['total_avg'], v12_total), flush=True)

    # 3. non-wrapping lag null on the ranking signals (V12 audit: window-only signal, NaN fill, 10bp, offset-avg CAGR)
    obs = s10['cagr_avg']
    rng = np.random.default_rng(SEED)
    T = len(w['idx'])
    null = np.empty(NULL_N)
    for k in range(NULL_N):
        s = int(rng.integers(1, T))
        wn = dict(w, moms={L: lag(m, s) for L, m in w['moms'].items()})
        null[k] = np.mean([V.stats(nets_for(weights(wn, off), wn, 0)[10])['CAGR'] for off in OFFSETS])
    p = (1 + int((null >= obs).sum())) / (NULL_N + 1)
    print('NULL mean %.4f p95 %.4f max %.4f obs %.4f p %.4f' % (null.mean(), np.percentile(null, 95), null.max(), obs, p), flush=True)

    # 4. look-ahead by truncation: rebuild from a truncated panel, weights must match on common dates
    look = {}
    for cut in ('2020-12-31', '2021-06-30'):
        c = pd.Timestamp(cut)
        wt = window(build(C, Q, F, spot, cut=c), WIN0, c, ANCHOR)
        n = len(wt['idx'])
        for off in OFFSETS:
            Wt = weights(wt, off)
            look[f'cut{cut}_off{off}'] = {'rows': n, 'identical_weights': bool(np.array_equal(Wt, W_full[off][:n])),
                                          'max_abs_diff': float(np.abs(Wt - W_full[off][:n]).max())}
        look[f'cut{cut}_signals_identical'] = bool(np.array_equal(wt['pv'], w['pv'][:n]) and np.array_equal(wt['up'], w['up'][:n]) and np.array_equal(wt['crash'], w['crash'][:n]))
    look_ok = all(v for k, v in look.items() if k.endswith('identical_weights') or k.endswith('signals_identical') or (isinstance(v, dict) and 'identical_weights' in v and v['identical_weights']))
    look_ok = all(v['identical_weights'] for v in look.values() if isinstance(v, dict)) and all(v for v in look.values() if isinstance(v, bool))
    print('LOOKAHEAD identical', look_ok, flush=True)

    bcol = D['cols'].index('BTCUSDT')
    btc_r = pd.Series(w['Rt'][:, bcol], index=w['idx'])
    crit = {'net_gt0_10bp': s10['total_avg'] > 0, 'net_gt0_20bp': s20['total_avg'] > 0,
            'net_gt0_delay1d_10bp': sd1['total_avg'] > 0, 'p_lt_0_05': bool(p < 0.05),
            'total10_above_v12_base': s10['total_avg'] > v12_total}
    verdict = 'FORWARD_CANDIDATE' if (all(crit.values()) and look_ok) else 'REJECT'
    res = {'verdict': verdict, 'label': 'OUT_OF_SAMPLE_BACKWARD_PREREG_V15', 'window': [str(WIN0.date()), str(WIN1.date())],
           'criteria': crit, 'lookahead_ok': look_ok, 'lookahead': look,
           'main': {'10bp': s10, '20bp': s20, 'delay1d_10bp': sd1},
           'null': {'n': NULL_N, 'seed': SEED, 'statistic': 'mean over offsets of annualised net CAGR at 10bp',
                    'observed': obs, 'p_one_sided': p, 'null_mean': float(null.mean()),
                    'null_p95': float(np.percentile(null, 95)), 'null_max': float(null.max())},
           'v12_base_total_10bp': v12_total,
           'reproduction_v14b_fix2': {'max_abs_cagr_diff': rep_diff, 'mine': rep, 'ref': {bp: [p_['CAGR'] for p_ in ref[f'{bp}bp']['per_phase']] for bp in (10, 20)}},
           'reported_not_deciding': {'btc_hold': V.stats(btc_r)},
           'universe_size_in_window': {'min': int(D['pv'][w['idx'].get_indexer(w['idx'])].sum(1).min()) if False else int(w['pv'].sum(1).min()), 'max': int(w['pv'].sum(1).max())},
           'deviations': ['BTC regime uses perp BTCUSDT closes, spot BTCUSDT closes (binance_spot_1d_all) before perp listing as warm-up',
                          'anchor 2020-03-01 instead of 2022-01-01: offsets 0,1 are the same two phases',
                          'null shifts the three momentum panels (window-only, NaN fill as in V12 audit); regime flags are not shifted',
                          'one-day delay implemented as earned = W lagged 1+d days; reimplemented V14_B.sim and checked against B_fix2 (see reproduction)',
                          'PIT uses the fix2 exclusion union (268 bases: non-crypto and TRADIFI) on top of V12 PIT exclusions']}
    (OUT / 'result.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=jdef))
    print('VERDICT', verdict, crit, flush=True)


if __name__ == '__main__':
    main()
