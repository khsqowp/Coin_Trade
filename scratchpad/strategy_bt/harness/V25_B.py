#!/usr/bin/env python3
"""V25 family B (sizing) on the TRAIN panel only (cache/v25_train/panel.pkl, data < 2023-11-06).

Usage: V25_B.py grid   -> writes cache/v25_train/B/grid.json (no results)
       V25_B.py run    -> checks base vs ROT_orderlevel, runs all grid configs, writes results.json
Engine: order-level, drifting units (F12 convention D), decision at close t every 3 days per offset,
fill at next open (plus optional one-day delay), fee per side on traded notional, actual funding.
"""
import itertools
import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

TD = Path(os.environ['TRADING_DATA_DIR'])
D = TD / 'cache/v25_train'
OUT = D / 'B'
ANCHOR = pd.Timestamp('2020-03-01')
END = pd.Timestamp('2023-11-05')
LB, N_TOP, K, R, VOL_WIN = 14, 45, 8, 3, 30
HALVES = {'select': ('2020-03-01', '2021-12-31'), 'check': ('2022-01-01', '2023-11-05')}
FEES = {'10bp': 0.001, '20bp': 0.002}
DELAYS = (0, 1)
VT, CAP = 0.30, 0.08
GL = [0.5, 1.0, 1.5]
BASE_ID = 'EW_vtnone_g1.0_capnone'
NTRIALS = 24
NEIGH_MIN = 0.70
DIMS = ('weight', 'vol_target', 'gross', 'cap')


def enumerate_grid():
    cfgs = []
    for w, v, g, c in itertools.product(['EW', 'IV'], [None, VT], GL, [None, CAP]):
        cid = f"{w}_vt{'none' if v is None else v}_g{g}_cap{'none' if c is None else c}"
        cfgs.append({'id': cid, 'weight': w, 'vol_target': v, 'gross': g, 'cap': c})
    assert len(cfgs) == NTRIALS and len({c['id'] for c in cfgs}) == NTRIALS
    assert BASE_ID in {c['id'] for c in cfgs}
    return cfgs


def spec():
    return {'family': 'B sizing', 'prereg': 'docs/research/V25_PREREG_rotation_train_improve.md',
            'panel': 'cache/v25_train/panel.pkl (end 2023-11-05 only)', 'n_configs': NTRIALS,
            'configs': enumerate_grid(), 'base_id': BASE_ID,
            'dims': {'weight': ['EW', 'IV (inverse vol, trailing 30d, within leg)'],
                     'vol_target': [None, f'{VT} annualised sleeve vol, scales gross down only'],
                     'gross': GL, 'cap': [None, f'{CAP} of NAV per name, water-filled within leg']},
            'halves': HALVES, 'fees': FEES, 'delays': {'0': 'fill next open', '1': 'fill open t+2'},
            'survival': {'raw_beat': 'CAGR > base CAGR in select and check at 10bp and 20bp',
                         'matched_beat': 'CAGR > base scaled to same mean gross, in both halves, both fees',
                         'neighbours': f'>= {NEIGH_MIN} of one-step grid neighbours pass raw_beat',
                         'delay': 'raw_beat holds with one-day extra fill delay (config vs base both delayed)',
                         'bootstrap': 'stationary bootstrap (mean block 20d) p of daily excess vs base, 10bp, full pre-cut span, Bonferroni x24',
                         'freeze': 'at most 3 survivors'},
            'note': 'family B only; families A, C, D not run here, so the total is 24 for this study slice'}


def load_panel():
    P = pickle.load(open(D / 'panel.pkl', 'rb'))
    for k, v in P.items():
        assert v.index.max() <= END, k
    return P


def leg_weights(raw, budget, cap):
    w = np.zeros(len(raw))
    free = np.ones(len(raw), bool)
    rem = budget
    for _ in range(len(raw) + 1):
        if rem <= 1e-12 or not free.any():
            break
        alloc = np.where(free, rem * raw / raw[free].sum(), 0.0)
        if cap is None or (alloc[free] <= cap).all():
            w[free] = alloc[free]
            break
        over = free & (alloc > cap)
        w[over] = cap
        rem -= cap * over.sum()
        free = free & ~over
    return w


def exposure(cfg, navh):
    g = cfg['gross']
    if cfg['vol_target'] is None:
        return g
    r = navh[-(VOL_WIN + 1):]
    if len(r) < VOL_WIN + 1:
        return g
    rets = r[1:] / r[:-1] - 1
    s = rets.std(ddof=1) * np.sqrt(365)
    if not np.isfinite(s) or s <= 0:
        return g
    return min(g, cfg['vol_target'] / s)


def make_target(score, ok, vol, cfg, e):
    idx = np.flatnonzero(ok)
    k = min(K, idx.size // 2)
    W = np.zeros(score.size)
    if k == 0:
        return W
    order = idx[np.argsort(score[idx], kind='stable')]
    vi = vol[idx]
    fallback = np.nanmedian(vi) if np.isfinite(vi).any() else 1.0
    for names, sign in ((order[-k:], 1.0), (order[:k], -1.0)):
        if cfg['weight'] == 'EW':
            raw = np.ones(names.size)
        else:
            v = vol[names]
            v = np.where(np.isfinite(v), v, fallback)
            raw = 1.0 / np.maximum(v, 1e-4)
        W[names] = sign * leg_weights(raw, 0.5 * e, cfg['cap'])
    return W


def simulate(cfg, fee, delay, off, ctx):
    Ov, Cv, last, Fv, Sv, Mv, Vv, dates = ctx['O'], ctx['C'], ctx['last'], ctx['F'], ctx['S'], ctx['M'], ctx['vol'], ctx['dates']
    T, n = Cv.shape
    dec = ((dates - ANCHOR).days % R) == off
    q = np.zeros(n)
    cash = 1.0 / 3
    nav = np.zeros(T)
    gabs = np.zeros(T)
    navh = [1.0 / 3]
    target, fill_t = None, None
    for t in range(T):
        o = Ov[t]
        ok_o = np.isfinite(o)
        if t > 0:
            dead = (q != 0) & ~ok_o
            if dead.any():
                v = np.where(dead, q * last[t - 1], 0.0)
                cash += v.sum() - fee * np.abs(v).sum()
                q = np.where(dead, 0.0, q)
        if target is not None and t >= fill_t:
            w = np.where(ok_o, target, 0.0)
            E = cash + np.where(q != 0, q * o, 0.0).sum()
            new = np.zeros(n)
            m = w != 0
            new[m] = w[m] * E / o[m]
            v = np.where(ok_o, (new - q) * o, 0.0)
            cash -= v.sum() + fee * np.abs(v).sum()
            q = new
            target = None
        po = np.where(ok_o, o, last[t])
        cash -= np.where(q != 0, q * po * Fv[t], 0.0).sum()
        cl = Cv[t]
        pc = np.where(np.isfinite(cl), cl, last[t])
        mv = np.where(q != 0, q * pc, 0.0)
        nav[t] = cash + mv.sum()
        gabs[t] = np.abs(mv).sum()
        navh.append(nav[t])
        if dec[t]:
            ok = Mv[t] & np.isfinite(cl) & np.isfinite(Sv[t])
            target = make_target(Sv[t], ok, Vv[t], cfg, exposure(cfg, np.array(navh)))
            fill_t = t + 1 + delay
    return nav, gabs


def run(cfg, fee, delay, ctx):
    parts = [simulate(cfg, fee, delay, off, ctx) for off in (0, 1, 2)]
    nav = sum(p[0] for p in parts)
    gabs = sum(p[1] for p in parts)
    r = nav / np.r_[1.0, nav[:-1]] - 1
    return r, gabs / nav


def stats(r):
    yrs = len(r) / 365.25
    path = np.cumprod(1 + r)
    dd = np.r_[1.0, path] / np.maximum.accumulate(np.r_[1.0, path]) - 1
    return {'days': int(len(r)), 'cagr': float(path[-1] ** (1 / yrs) - 1), 'mdd': float(dd.min()),
            'sharpe': float(r.mean() / r.std(ddof=1) * np.sqrt(365))}


def sb_pvalue(x, B=2000, p=1 / 20, seed=0):
    rng = np.random.default_rng(seed)
    T = len(x)
    xc = x - x.mean()
    idx = np.empty((B, T), dtype=np.int64)
    idx[:, 0] = rng.integers(0, T, B)
    restart = rng.random((B, T)) < p
    newi = rng.integers(0, T, (B, T))
    for t in range(1, T):
        idx[:, t] = np.where(restart[:, t], newi[:, t], (idx[:, t - 1] + 1) % T)
    means = xc[idx].mean(axis=1)
    return float((means >= x.mean()).mean())


def main_run():
    cfgs = enumerate_grid()
    on_disk = json.loads((OUT / 'grid.json').read_text(encoding='utf-8'))
    assert on_disk['configs'] == spec()['configs'], 'grid.json does not match the enumerated grid'
    P = load_panel()
    O, C, Q, F = P['O'], P['C'], P['Q'], P['F']
    S = C / C.shift(LB) - 1
    have = C.notna() & (C.notna().cumsum() >= 30)
    med = Q.where(have).rolling(30, min_periods=30).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    M = ((rk <= N_TOP) & med.notna())
    vol = C.pct_change(fill_method=None).rolling(VOL_WIN, min_periods=20).std()
    i0 = int(np.flatnonzero(C.index >= ANCHOR)[0])
    dates = C.index[i0:]
    Cv = C.to_numpy(float)[i0:]
    ctx = {'O': O.to_numpy(float)[i0:], 'C': Cv, 'last': pd.DataFrame(Cv).ffill().to_numpy(),
           'F': F.to_numpy(float)[i0:], 'S': S.to_numpy(float)[i0:], 'M': M.to_numpy(bool)[i0:],
           'vol': vol.to_numpy(float)[i0:], 'dates': dates}
    dts = pd.DatetimeIndex(dates)
    masks = {h: (dts >= pd.Timestamp(a)) & (dts <= pd.Timestamp(b)) for h, (a, b) in HALVES.items()}
    full = np.ones(len(dts), bool)

    base_cfg = next(c for c in cfgs if c['id'] == BASE_ID)
    rot = json.loads((TD / 'cache/rot_20261224/rot_orderlevel_results.json').read_text(encoding='utf-8'))
    check = {}
    for fk in ('10bp', '20bp'):
        r, _ = run(base_cfg, FEES[fk], 0, ctx)
        mine = stats(r[masks['select']])
        ref = rot['runs'][f'D_{fk}']['windows']['2020-2021']['sleeve']
        check[fk] = {'mine_select': mine, 'rot_2020_2021': {k: ref[k] for k in ('days', 'cagr', 'mdd', 'sharpe')}}
        print('BASE CHECK', fk, 'mine', {k: round(mine[k], 6) for k in ('days', 'cagr', 'mdd', 'sharpe')},
              'rot', {k: round(ref[k], 6) for k in ('days', 'cagr', 'mdd', 'sharpe')}, flush=True)
        assert mine['days'] == ref['days'] and abs(mine['cagr'] - ref['cagr']) < 1e-9 \
            and abs(mine['mdd'] - ref['mdd']) < 1e-9 and abs(mine['sharpe'] - ref['sharpe']) < 1e-9, 'base mismatch'

    runs = {}
    for cfg in cfgs:
        for fk, fee in FEES.items():
            for d in DELAYS:
                runs[(cfg['id'], fk, d)] = run(cfg, fee, d, ctx)
        print('ran', cfg['id'], flush=True)

    res = {'spec': spec(), 'base_check': check, 'configs': {}}
    for cfg in cfgs:
        cid = cfg['id']
        row = {'cells': {}}
        for fk in FEES:
            for d in DELAYS:
                r, g = runs[(cid, fk, d)]
                rb, _ = runs[(BASE_ID, fk, d)]
                for h, m in masks.items():
                    s = stats(r[m])
                    s['avg_gross'] = float(g[m].mean())
                    s['max_gross'] = float(g[m].max())
                    s['base_cagr'] = stats(rb[m])['cagr']
                    if d == 0:
                        s['matched_base_cagr'] = stats(s['avg_gross'] * rb[m])['cagr']
                    row['cells'][f'{fk}_d{d}_{h}'] = s
        row['bootstrap_p_10bp'] = None
        r, _ = runs[(cid, '10bp', 0)]
        rb, _ = runs[(BASE_ID, '10bp', 0)]
        row['excess_daily_mean_10bp'] = float((r - rb).mean())
        if cid != BASE_ID:
            row['bootstrap_p_10bp'] = sb_pvalue(r - rb)
            row['bootstrap_p_bonf'] = min(1.0, row['bootstrap_p_10bp'] * NTRIALS)
        res['configs'][cid] = row

    def cells(cid):
        return res['configs'][cid]['cells']

    def raw_beat(cid, d=0):
        c = cells(cid)
        return all(c[f'{fk}_d{d}_{h}']['cagr'] > c[f'{fk}_d{d}_{h}']['base_cagr'] for fk in FEES for h in HALVES)

    def matched_beat(cid):
        c = cells(cid)
        return all(c[f'{fk}_d0_{h}']['cagr'] > c[f'{fk}_d0_{h}']['matched_base_cagr'] for fk in FEES for h in HALVES)

    def neighbours(cfg):
        out = []
        for o in cfgs:
            diff = [k for k in DIMS if o[k] != cfg[k]]
            if len(diff) == 1 and (diff[0] != 'gross' or abs(GL.index(o['gross']) - GL.index(cfg['gross'])) == 1):
                out.append(o['id'])
        return out

    survivors = []
    for cfg in cfgs:
        cid = cfg['id']
        if cid == BASE_ID:
            continue
        nb = neighbours(cfg)
        frac = float(np.mean([raw_beat(n) for n in nb]))
        flags = {'raw_beat_d0': raw_beat(cid, 0), 'matched_beat_d0': matched_beat(cid),
                 'neighbour_frac': frac, 'neighbours_n': len(nb), 'raw_beat_d1': raw_beat(cid, 1)}
        flags['survives'] = flags['raw_beat_d0'] and flags['matched_beat_d0'] and frac >= NEIGH_MIN and flags['raw_beat_d1']
        res['configs'][cid]['flags'] = flags
        if flags['survives']:
            survivors.append(cid)
    res['survivors'] = survivors
    res['trials'] = NTRIALS
    (OUT / 'results.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('survivors', survivors, flush=True)
    for cid in res['configs']:
        c = res['configs'][cid]
        f = c.get('flags', {})
        s10, c10 = c['cells']['10bp_d0_select'], c['cells']['10bp_d0_check']
        print(f"{cid:28s} sel {s10['cagr']*100:7.2f}% (base {s10['base_cagr']*100:7.2f}, mat {s10['matched_base_cagr']*100:7.2f}, g {s10['avg_gross']:.2f}) "
              f"chk {c10['cagr']*100:7.2f}% (base {c10['base_cagr']*100:7.2f}, mat {c10['matched_base_cagr']*100:7.2f}, g {c10['avg_gross']:.2f}) "
              f"p {c.get('bootstrap_p_10bp', float('nan')):.3f} nb {f.get('neighbour_frac', float('nan')):.2f} surv {f.get('survives', '-')}", flush=True)
    print('written', OUT / 'results.json', flush=True)


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    if mode == 'grid':
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / 'grid.json').write_text(json.dumps(spec(), indent=1, ensure_ascii=False), encoding='utf-8')
        print('grid written', NTRIALS, OUT / 'grid.json', flush=True)
    elif mode == 'run':
        main_run()
    else:
        sys.exit('usage: V25_B.py grid|run')
