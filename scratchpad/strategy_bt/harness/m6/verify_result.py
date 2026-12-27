#!/usr/bin/env python3
"""Independent verifier for the M6 primary result. Written from docs/research/M6_PREREG_ml_xs.md, not from run.py.
Usage:
  verify_result.py PANEL.npz PRIMARY_P.npy RESULTS.json      (real files: only when the lead provides them)
  verify_result.py --selftest                                   (synthetic data only)
Recomputes signal, books, held weights, daily gross/funding/cost at 10 and 20bp, the 24h-delayed variant, half returns
(compounded and summed), block p, BTC + 1.0 x sleeve, and diagnostics. Compares with RESULTS.json and with oos_daily.npz
in the same folder. Never refits a model; the null p-value is taken from RESULTS.json and marked as not recomputed."""
import json
import os
import sys
import warnings

import numpy as np
from scipy.stats import rankdata

DAY = 86400
K = 10
MIN_NAMES = 2 * K            # prereg gives no minimum; days with fewer valid names are flat (counted)
COSTS = {'10bp': 0.001, '20bp': 0.002}
BLOCK_L, BLOCK_REPS, SEED = 7, 10000, 20261227


def ep(s):
    return int(np.datetime64(s, 's').astype(np.int64))


def unit_rank(v, mask):
    """Rank within mask among finite values, mapped to [-0.5, 0.5]; ties averaged; one valid name -> 0; others NaN."""
    v = np.asarray(v, np.float64)
    out = np.full(v.shape, np.nan)
    idx = np.flatnonzero(mask & np.isfinite(v))
    n = idx.size
    if n == 1:
        out[idx] = 0.0
    elif n > 1:
        out[idx] = (rankdata(v[idx], method='average') - 1) / (n - 1) - 0.5
    return out


def decision_rows(t, start, end):
    """00:00 UTC rows, contiguous 24h to the next 00:00 row, decision day in [start, end - 1 day)."""
    r = np.flatnonzero(t % DAY == 0)
    r = r[r + 6 < len(t)]
    r = r[t[r + 6] - t[r] == DAY]
    return r[(t[r] >= start) & (t[r] + DAY < end)]


def signal(P, e45, rows):
    S = np.full((len(rows), P.shape[1]), np.nan)
    for a, r in enumerate(rows):
        cols = np.vstack([unit_rank(P[r, :, k], e45[r]) for k in range(P.shape[2])])
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            S[a] = np.nanmean(cols, axis=0)
    return S


def book(S, e45, rows):
    W = np.zeros(S.shape)
    flat = 0
    for a, r in enumerate(rows):
        v = np.flatnonzero(e45[r] & np.isfinite(S[a]))
        if v.size < MIN_NAMES:
            flat += 1
            continue
        order = v[np.lexsort((v, -np.round(S[a, v], 12)))]   # highest first; signals equal to 1e-12 are exact ties, broken by lower column index
        W[a, order[:K]] = 0.5 / K
        W[a, order[-K:]] = -0.5 / K
    return W, flat


def held(W, delay=0):
    """Held weight = mean of the last three daily targets (missing earlier targets count as 0); delay shifts targets by whole days."""
    Ws = np.zeros_like(W)
    Ws[delay:] = W[:len(W) - delay] if delay else W
    H = np.zeros_like(W)
    for lag in range(3):
        H[lag:] += Ws[:len(W) - lag] / 3.0
    return H


def account(H, px, fund, rows):
    with np.errstate(all='ignore'):
        R = px[rows + 6] / px[rows] - 1.0                                        # fill-to-fill over the day
        FD = np.nansum(np.stack([fund[rows + k] for k in range(6)]), axis=0)     # settlements in (t+1h, t+25h]
    Rz = np.where(np.isfinite(R), R, 0.0)
    FZ = np.where(np.isfinite(FD), FD, 0.0)
    prev = np.vstack([np.zeros((1, H.shape[1])), H[:-1]])
    dH = np.abs(H - prev)
    return dict(R=R, gross=(H * Rz).sum(1), fund=(H * FZ).sum(1), turn=dH.sum(1), dH=dH,
                gi=H * Rz, fi=H * FZ, miss=int(((H != 0) & ~np.isfinite(R)).sum()))


def net(acc, c):
    return acc['gross'] - acc['fund'] - c * acc['turn']


def pipeline(P, e45, px, fund, rows, delay=0):
    S = signal(P, e45, rows)
    W, flat = book(S, e45, rows)
    H = held(W, delay)
    out = account(H, px, fund, rows)
    out.update(S=S, W=W, H=H, flat=flat)
    return out


def cagr(x):
    return float(np.prod(1 + x) ** (365.0 / len(x)) - 1.0)


def mdd(x):
    E = np.r_[1.0, np.cumprod(1 + x)]
    return float((E / np.maximum.accumulate(E) - 1).min())


def sharpe(x):
    return float(x.mean() / x.std(ddof=1) * np.sqrt(365))


def block_p(x, reps=BLOCK_REPS, L=BLOCK_L, seed=SEED):
    """One-sided moving-block bootstrap p for mean(x) > 0: share of centred resampled means >= observed mean."""
    n = len(x)
    y = x - x.mean()
    nb = -(-n // L)
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n - L + 1, size=(reps, nb))
    idx = (starts[:, :, None] + np.arange(L)).reshape(reps, -1)[:, :n]
    return float((y[idx].mean(axis=1) >= x.mean()).mean())


def f17_net(X, j_tbs, e45, px, fund, rows, c):
    """Diagnostic F17-style rule: 28-day taker share (feature fd_v42_tbshare28), top 10 / bottom 10, rebalanced every 7 test days."""
    S17 = X[rows, :, j_tbs].astype(float)
    W17, _ = book(S17, e45, rows)
    reb = np.arange(len(rows)) % 7 == 0
    last = np.maximum.accumulate(np.where(reb, np.arange(len(rows)), 0))
    H17 = W17[last]
    return net(account(H17, px, fund, rows), c)


def out_c1(n10, n20, h1):
    comp = lambda x, m: np.prod(1 + x[m]) - 1
    return comp(n10, h1) > 0 and comp(n10, ~h1) > 0 and comp(n20, h1) > 0 and comp(n20, ~h1) > 0


def out_c2(d10, h1):
    return (np.prod(1 + d10[h1]) - 1) > 0 and (np.prod(1 + d10[~h1]) - 1) > 0


def suite(t, px, fund, e45, P, btc, X, feat, start, end, split):
    rows = decision_rows(t, start, end)
    dates = t[rows]
    years = dates.astype('datetime64[s]').astype('datetime64[Y]').astype(int) + 1970
    h1 = dates < split
    base = pipeline(P, e45, px, fund, rows, 0)
    dly = pipeline(P, e45, px, fund, rows, 1)
    n10, n20 = net(base, COSTS['10bp']), net(base, COSTS['20bp'])
    rb = px[rows + 6, btc] / px[rows, btc] - 1.0
    rc = rb + n10
    out = dict(rows=len(rows), flat_days=base['flat'], missing_px=base['miss'],
               gross=base['gross'], fund=base['fund'], turn=base['turn'], net10=n10, net20=n20,
               net10_delay=net(dly, COSTS['10bp']), btc=rb, dates=dates, h1=h1)
    out['primary'] = dict(sharpe_gross_minus_fund=sharpe(base['gross'] - base['fund']), sharpe_net10=sharpe(n10),
                          total_net10_sum=float(n10.sum()), total_net20_sum=float(n20.sum()),
                          h1_net10_sum=float(n10[h1].sum()), h2_net10_sum=float(n10[~h1].sum()),
                          h1_net20_sum=float(n20[h1].sum()), h2_net20_sum=float(n20[~h1].sum()),
                          h1_compounded_10=float(np.prod(1 + n10[h1]) - 1), h2_compounded_10=float(np.prod(1 + n10[~h1]) - 1),
                          h1_compounded_20=float(np.prod(1 + n20[h1]) - 1), h2_compounded_20=float(np.prod(1 + n20[~h1]) - 1),
                          turnover_daily=float(base['turn'].mean()), missing_px_events=base['miss'])
    d10 = net(dly, COSTS['10bp'])
    out['delayed'] = dict(h1_net10_sum=float(d10[h1].sum()), h2_net10_sum=float(d10[~h1].sum()),
                          h1_compounded_10=float(np.prod(1 + d10[h1]) - 1), h2_compounded_10=float(np.prod(1 + d10[~h1]) - 1))
    out['stats'] = dict(sleeve_net10_cagr=cagr(n10), btc_cagr=cagr(rb), combo_cagr=cagr(rc), sleeve_mdd=mdd(n10),
                        btc_mdd=mdd(rb), combo_mdd=mdd(rc), block7_p=block_p(n10))
    pr_ = out_p = None
    cp = out_pr = None
    out['criteria'] = dict(c1=bool(out_c1(n10, n20, h1)), c1_sum=bool(n10[h1].sum() > 0 and n10[~h1].sum() > 0 and n20[h1].sum() > 0 and n20[~h1].sum() > 0),
                           c2=bool(out_c2(d10, h1)), c2_sum=bool(d10[h1].sum() > 0 and d10[~h1].sum() > 0),
                           c3=bool(out['stats']['block7_p'] < 0.05),
                           c5=bool(cagr(rc) > cagr(rb) and mdd(rc) >= mdd(rb) - 0.05))
    # decomposition and attribution (per name, per leg, per day)
    per_name = (base['gi'] - base['fi'] - COSTS['10bp'] * base['dH']).sum(0)
    long_leg = (base['gi'] - base['fi'] - COSTS['10bp'] * base['dH'])[base['H'] > 0].sum()
    short_leg = (base['gi'] - base['fi'] - COSTS['10bp'] * base['dH'])[base['H'] < 0].sum()
    order = np.argsort(per_name)
    out['diag'] = dict(gross_sum=float(base['gross'].sum()), fund_sum=float(base['fund'].sum()),
                       cost10_sum=float((COSTS['10bp'] * base['turn']).sum()), cost20_sum=float((COSTS['20bp'] * base['turn']).sum()),
                       long_leg_net10_sum=float(long_leg), short_leg_net10_sum=float(short_leg),
                       top10_names=[(int(i), float(per_name[i])) for i in order[::-1][:10]],
                       bottom10_names=[(int(i), float(per_name[i])) for i in order[:10]],
                       top10_days=[(int(dates[a]), float(n10[a])) for a in np.argsort(n10)[::-1][:10]],
                       yearly_net10={int(y): float(np.prod(1 + n10[years == y]) - 1) for y in np.unique(years)})
    if X is not None and feat is not None and 'fd_lqv28' in feat:
        jl = feat.index('fd_lqv28')
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            lq = np.nanmean(X[rows, :, jl].astype(float), axis=0)
        lq = np.where(np.isfinite(lq), lq, np.inf)
        worst = np.argsort(lq)[:10]
        e_ex = e45.copy()
        e_ex[:, worst] = False
        ex = pipeline(P, e_ex, px, fund, rows, 0)
        nx = net(ex, COSTS['10bp'])
        out['ex_worst_liquidity'] = dict(removed=[int(i) for i in worst], cagr_net10=cagr(nx), sharpe_net10=sharpe(nx),
                                         total_net10_sum=float(nx.sum()), flat_days=ex['flat'])
    if X is not None and feat is not None and 'fd_v42_tbshare28' in feat:
        j17 = feat.index('fd_v42_tbshare28')
        f17 = f17_net(X, j17, e45, px, fund, rows, COSTS['10bp'])
        out['f17_corr_net10'] = float(np.corrcoef(n10, f17)[0, 1])
        out['f17_sharpe_net10'] = sharpe(f17)
    return out


def compare(mine, res):
    rows = []

    def add(name, a, b, tol):
        ok = b is not None and abs(a - b) <= tol * max(1.0, abs(b))
        rows.append((name, a, b, ok))
    p, rp = mine['primary'], res.get('primary', {})
    pairs = [('sharpe_gross_minus_fund', 'sharpe_gross_minus_fund'), ('sharpe_net10', 'sharpe_net10'),
             ('total_net10_sum', 'total_net10'), ('total_net20_sum', 'total_net20'),
             ('h1_net10_sum', 'h1_net10'), ('h2_net10_sum', 'h2_net10'),
             ('h1_net20_sum', 'h1_net20'), ('h2_net20_sum', 'h2_net20'),
             ('turnover_daily', 'turnover_daily'), ('missing_px_events', 'missing_px_events')]
    for mk, rk in pairs:
        add('primary.' + rk, float(p[mk]), rp.get(rk), 1e-6)
    d, rd = mine['delayed'], res.get('delayed_24h', {})
    add('delayed.h1_net10', d['h1_net10_sum'], rd.get('h1_net10'), 1e-6)
    add('delayed.h2_net10', d['h2_net10_sum'], rd.get('h2_net10'), 1e-6)
    s_, rs = mine['stats'], res.get('stats', {})
    for k in ('sleeve_net10_cagr', 'btc_cagr', 'combo_cagr', 'sleeve_mdd', 'btc_mdd', 'combo_mdd'):
        add('stats.' + k, s_[k], rs.get(k), 1e-6)
    for k in ('comp_h1_net10', 'comp_h2_net10', 'comp_h1_net20', 'comp_h2_net20'):
        ck = k.replace('comp_', '')
        add('primary.' + k + ' (compounded)', float(p[{'h1_net10': 'h1_compounded_10', 'h2_net10': 'h2_compounded_10',
                                                       'h1_net20': 'h1_compounded_20', 'h2_net20': 'h2_compounded_20'}[ck]]), rp.get(k), 1e-6)
    add('stats.block7_p (RNG differs, abs tol 0.02)', s_['block7_p'], rs.get('block7_p'), 0.02 / max(1.0, s_['block7_p']))
    add('stats.real_sharpe_gross_minus_fund', p['sharpe_gross_minus_fund'], rs.get('real_sharpe_gross_minus_fund'), 1e-6)
    return rows


def report(mine, res, outdir):
    print('days', mine['rows'], 'flat days (<20 valid names)', mine['flat_days'], 'missing px held', mine['missing_px'])
    d = mine['diag']
    print('DECOMP sums: gross %.6f fund %.6f cost10 %.6f cost20 %.6f' % (d['gross_sum'], d['fund_sum'], d['cost10_sum'], d['cost20_sum']))
    print('LEGS net10: long %.6f short %.6f' % (d['long_leg_net10_sum'], d['short_leg_net10_sum']))
    print('YEARLY net10 compounded:', {k: round(v, 4) for k, v in d['yearly_net10'].items()})
    print('TOP names', [(i, round(v, 5)) for i, v in d['top10_names']])
    print('WORST names', [(i, round(v, 5)) for i, v in d['bottom10_names']])
    print('TOP days', [(int(x), round(v, 5)) for x, v in d['top10_days']])
    if 'ex_worst_liquidity' in mine:
        e = mine['ex_worst_liquidity']
        print('EX 10 worst-liquidity names removed %s: CAGR %.4f Sharpe %.3f total %.4f flat %d' % (e['removed'], e['cagr_net10'], e['sharpe_net10'], e['total_net10_sum'], e['flat_days']))
    if 'f17_corr_net10' in mine:
        print('F17-style rule: corr with primary net10 %.4f, Sharpe %.3f' % (mine['f17_corr_net10'], mine['f17_sharpe_net10']))
    rows = compare(mine, res)
    print('COMPARE (name, recomputed, results.json, ok)')
    for name, a, b, ok in rows:
        print('  %-42s %14.8f %14s %s' % (name, a, 'None' if b is None else '%.8f' % b, 'OK' if ok else 'MISMATCH'))
    crit = res.get('criteria', {})
    names = {'c1': 'c1_compounded_net_pos_both_halves_10_20bp', 'c2': 'c2_compounded_delay24h_net_pos_both_halves_10bp',
             'c3': 'c3_block7_p_lt_05', 'c5': 'c5_btc_plus_sleeve'}
    for k in ('c1', 'c2', 'c3', 'c5'):
        print('criterion', k, 'recomputed', mine['criteria'][k], 'results.json', crit.get(names[k]))
    print('criterion c1/c2 with summed returns (prereg-text variant, not in results.json):', mine['criteria']['c1_sum'], mine['criteria']['c2_sum'])
    print('c4 (null p) NOT recomputed (needs refits); results.json null_p =', res.get('nulls_p', res.get('stats', {}).get('null_p')))
    npz = os.path.join(outdir, 'oos_daily.npz')
    if os.path.exists(npz):
        z = np.load(npz)
        for key, mine_arr in (('gross', mine['gross']), ('funding', mine['fund']), ('cost10', COSTS['10bp'] * mine['turn']),
                              ('net10', mine['net10']), ('btc', mine['btc']), ('net10_delay24h', mine['net10_delay'])):
            if key in z.files and z[key].shape == mine_arr.shape:
                print('oos_daily %-16s max abs diff %.3e' % (key, float(np.max(np.abs(z[key] - mine_arr)))))
            else:
                print('oos_daily', key, 'missing or shape differs')
    else:
        print('oos_daily.npz not found next to results.json')
    return all(ok for *_, ok in rows)


def load_panel(path):
    z = np.load(path)
    names = [str(s) for s in z['feat']] if 'feat' in z.files else None
    X = z['X'] if 'X' in z.files else None
    return dict(t=np.asarray(z['t'], np.int64), px=np.asarray(z['px'], float), fund=np.asarray(z['fund'], float),
                e45=np.asarray(z['elig45'], bool), btc=int(z['btc']), X=X, feat=names)


def run_real(panel_path, p_path, res_path):
    pz = load_panel(panel_path)
    P = np.load(p_path).astype(np.float64)
    assert P.shape == pz['px'].shape + (6,), ('P shape', P.shape, pz['px'].shape)
    res = json.load(open(res_path, encoding='utf-8'))
    mine = suite(pz['t'], pz['px'], pz['fund'], pz['e45'], P, pz['btc'], pz['X'], pz['feat'],
                 ep('2021-01-01'), ep('2023-11-01'), ep('2022-06-01'))
    ok = report(mine, res, os.path.dirname(os.path.abspath(res_path)))
    print('VERIFY', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


def selftest():
    rng = np.random.default_rng(3)
    t = np.arange(ep('2020-12-31T00:00'), ep('2021-03-31T20:00'), 4 * 3600, dtype=np.int64)
    T, N = len(t), 60
    px = 100 * np.exp(np.cumsum(0.03 * rng.standard_normal((T, N)), axis=0))
    fund = 1e-4 * rng.standard_normal((T, N))
    e45 = rng.random((T, N)) < 0.75     # about 45 eligible names per row
    fut = np.full((T, N), np.nan)
    fut[:-6] = px[6:] / px[:-6] - 1
    P = np.stack([np.nan_to_num(fut) + 0.05 * rng.standard_normal((T, N))] * 6, axis=2)
    X = rng.standard_normal((T, N, 2)).astype(np.float32)
    feat = ['fd_v42_tbshare28', 'fd_lqv28']
    start, end, split = ep('2021-01-01'), ep('2021-03-31'), ep('2021-02-15')
    # 1. ranks
    z = unit_rank(np.array([3.0, 1.0, 2.0, np.nan]), np.ones(4, bool))
    assert np.allclose(z[:3], [0.5, -0.5, 0.0]) and np.isnan(z[3])
    assert np.allclose(unit_rank(np.array([1.0, 1.0, 2.0]), np.ones(3, bool)), [-0.25, -0.25, 0.5])
    # 2. book
    rows = decision_rows(t, start, end)
    S = signal(P, e45, rows)
    W, flat = book(S, e45, rows)
    nz = (W != 0).sum(1)
    assert set(np.unique(nz)).issubset({0, 2 * K}), np.unique(nz)
    assert np.allclose(np.abs(W).sum(1)[np.abs(W).sum(1) > 0], 1.0)
    # 3. held and delay
    H = held(np.array([[1.0], [0], [0], [0], [0]]))
    assert np.allclose(H[:, 0], [1 / 3, 1 / 3, 1 / 3, 0, 0])
    assert np.allclose(held(np.array([[1.0], [0], [0], [0], [0]]), 1)[:, 0], [0, 1 / 3, 1 / 3, 1 / 3, 0])
    # 4. accounting on a tiny case: one name long 0.5, one short 0.5, return +10% and -10%, funding 0.001 on the long
    px2 = np.array([[100.0, 100.0], [100.0, 100.0], [100.0, 100.0], [100.0, 100.0], [100.0, 100.0], [110.0, 90.0], [110.0, 90.0]])
    rows2 = np.array([0])
    fu2 = np.zeros((7, 2)); fu2[:6, 0] = 0.001 / 6
    acc = account(np.array([[0.5, -0.5]]), px2, fu2, rows2)
    assert np.isclose(acc['gross'][0], 0.5 * 0.1 + (-0.5) * (-0.1)) and np.isclose(acc['fund'][0], 0.5 * 0.001)
    assert np.isclose(acc['turn'][0], 1.0)
    # 5. causality: holdings up to day d unchanged when P after d is replaced
    cut = len(rows) // 2
    P2 = P.copy()
    P2[rows[cut] + 1:] = rng.standard_normal(P2[rows[cut] + 1:].shape)
    W2, _ = book(signal(P2, e45, rows), e45, rows)
    assert np.array_equal(W[:cut + 1], W2[:cut + 1]), 'future predictions changed past targets'
    # 6. planted signal: net effect positive and suite runs end to end
    s = suite(t, px, fund, e45, P, 0, X, feat, start, end, split)
    assert s['primary']['sharpe_net10'] > 0, s['primary']
    assert 'ex_worst_liquidity' in s and 'f17_corr_net10' in s
    # 7. compare logic: a results dict built from the verifier itself passes; a perturbed one fails
    pr = s['primary']
    res = dict(primary=dict(sharpe_gross_minus_fund=pr['sharpe_gross_minus_fund'], sharpe_net10=pr['sharpe_net10'],
                            total_net10=pr['total_net10_sum'], total_net20=pr['total_net20_sum'],
                            h1_net10=pr['h1_net10_sum'], h2_net10=pr['h2_net10_sum'],
                            h1_net20=pr['h1_net20_sum'], h2_net20=pr['h2_net20_sum'],
                            turnover_daily=pr['turnover_daily'], missing_px_events=pr['missing_px_events']),
               stats=dict(s['stats'], real_sharpe_gross_minus_fund=pr['sharpe_gross_minus_fund']),
               delayed_24h=dict(h1_net10=s['delayed']['h1_net10_sum'], h2_net10=s['delayed']['h2_net10_sum']), criteria={})
    assert all(ok for *_, ok in compare(s, res)), [r for r in compare(s, res) if not r[3]]
    bad = json.loads(json.dumps(res))
    bad['primary']['sharpe_net10'] += 0.5
    assert not all(ok for *_, ok in compare(s, bad))
    print('SELFTEST OK (synthetic only, no real file touched)')
    return 0


def main(argv):
    if len(argv) == 2 and argv[1] == '--selftest':
        return selftest()
    if len(argv) != 4:
        print(__doc__)
        return 2
    return run_real(argv[1], argv[2], argv[3])


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
