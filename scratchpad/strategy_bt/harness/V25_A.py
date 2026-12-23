#!/usr/bin/env python3
"""V25 family A (turnover) on the TRAIN span only. Panel cut 2023-11-05.
mode grid: writes A/grid.json (reads no data). mode run: checks grid.json, simulates all configs, writes A/results.json.
Base engine: ROT_orderlevel.simulate (convention D). Variants: simulate_a (rank band + hold days + delay), base case checked bitwise vs RO.simulate."""
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v25_train/A'
PANEL = TD / 'cache/v25_train/panel.pkl'
ANCHOR = pd.Timestamp('2020-03-01')
CUT = pd.Timestamp('2023-11-05')
LB, N_TOP, SLOTS = 14, 45, 8
FEES = {'10bp': 0.001, '20bp': 0.002}
HALVES = {'H1': ['2020-03-01', '2021-12-31'], 'H2': ['2022-01-01', '2023-11-05']}
KEEP = [8, 10, 12, 16, 20, 24]
HOLD = [3, 5, 7, 10]
BASE_ID = 'K8_H3'
N_BOOT, BLOCK, SEED = 2000, 10, 20261224


def grid_doc():
    cfgs = [{'id': f'K{k}_H{h}', 'keep_band': k, 'hold_days': h} for k in KEEP for h in HOLD]
    ids = {(c['keep_band'], c['hold_days']): c['id'] for c in cfgs}
    nb = {}
    for k in KEEP:
        for h in HOLD:
            ki, hi = KEEP.index(k), HOLD.index(h)
            cand = [(ki - 1, hi), (ki + 1, hi), (ki, hi - 1), (ki, hi + 1)]
            nb[f'K{k}_H{h}'] = [ids[(KEEP[a], HOLD[b])] for a, b in cand if 0 <= a < len(KEEP) and 0 <= b < len(HOLD)]
    doc = {'family': 'A turnover, V25 prereg',
           'prereg': 'docs/research/V25_PREREG_rotation_train_improve.md',
           'train_span': ['2020-03-01', '2023-11-05'], 'panel': 'trading_data/cache/v25_train/panel.pkl',
           'base_id': BASE_ID,
           'base_engine': 'scratchpad/strategy_bt/harness/ROT_orderlevel.py simulate, convention D (drifting), F12 rules',
           'definitions': {
               'keep_band': 'band = k + (keep_band - 8) ranks, k = min(8, n//2) slots per side; a held long (short) stays while its score rank among PIT universe names is inside the top (bottom) band; slots take held names in band first, then the best remaining by 14-day return. keep_band=8 is the base (no buffer)',
               'hold_days': 'rebalance every hold_days days, hold_days sleeves on offsets 0..H-1 from 2020-03-01, each 1/H of capital'},
           'configs': cfgs, 'neighbours': nb, 'fees': FEES, 'halves': HALVES,
           'delay_test': 'fill one day later (open of t+2), run for configs passing beats_base, compared with undelayed base, 10bp and 20bp',
           'survival': {'beats_base': 'CAGR above base in H1 and in H2, at 10bp and 20bp',
                        'neighbours_min_frac': 0.7,
                        'neighbours': 'grid 4-neighbours (one step in keep_band or hold_days) that themselves meet beats_base',
                        'delay': 'delayed config beats undelayed base in H1 and H2 at 10bp and 20bp'},
           'bootstrap': {'type': 'stationary', 'mean_block': BLOCK, 'n': N_BOOT, 'seed': SEED,
                         'excess': 'daily return minus base, full train span, one-sided p that mean excess <= 0'},
           'trial_count': len(cfgs)}
    return json.loads(json.dumps(doc))


def mode_grid():
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / 'grid.json'
    p.write_text(json.dumps(grid_doc(), indent=1, ensure_ascii=False), encoding='utf-8')
    print('grid written', p, 'sha256', hashlib.sha256(p.read_bytes()).hexdigest(), 'configs', grid_doc()['trial_count'], flush=True)


def pick(best_first, held, band_n, k, taken):
    band = best_first[:band_n]
    chosen = [i for i in band if held[i] and i not in taken][:k]
    cs = set(chosen)
    for i in best_first:
        if len(chosen) >= k:
            break
        if i not in cs and i not in taken:
            chosen.append(i)
            cs.add(i)
    return chosen


def target_a(score, ok, held_long, held_short, keep):
    idx = np.flatnonzero(ok)
    k = min(SLOTS, idx.size // 2)
    w = np.zeros(score.size)
    if not k:
        return w
    order = idx[np.argsort(score[idx], kind='stable')]
    band_n = k + keep - SLOTS
    longs = pick(order[::-1], held_long, band_n, k, set())
    shorts = pick(order, held_short, band_n, k, set(longs))
    w[longs] = 0.5 / k
    w[shorts] = -0.5 / k
    return w


def simulate_a(fee, off, hold, keep, delay, A):
    dates, Ov, Cv, last, Fv, Sv, Mv = (A[k] for k in ('dates', 'Ov', 'Cv', 'last', 'Fv', 'Sv', 'Mv'))
    T, n = Cv.shape
    dec = ((dates - ANCHOR).days % hold) == off
    q = np.zeros(n)
    cash = 1.0 / hold
    target, fill_at = None, None
    out = {k: np.zeros(T) for k in ('nav', 'cost', 'fund', 'trade', 'gross', 'net', 'npos')}
    dead_n = 0
    for t in range(T):
        o = Ov[t]
        ok_o = np.isfinite(o)
        if t > 0:
            dead = (q != 0) & ~ok_o
            if dead.any():
                v = np.where(dead, q * last[t - 1], 0.0)
                c = fee * np.abs(v).sum()
                cash += v.sum() - c
                q = np.where(dead, 0.0, q)
                out['cost'][t] += c
                out['trade'][t] += np.abs(v).sum()
                dead_n += int(dead.sum())
        if target is not None and t == fill_at:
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
            target, fill_at = None, None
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
        if dec[t]:
            ok = Mv[t] & np.isfinite(cl) & np.isfinite(Sv[t])
            target = target_a(Sv[t], ok, q > 0, q < 0, keep)
            fill_at = t + delay
    out['dead'] = dead_n
    return out


def evaluate(A, keep, hold, fee, delay, RO):
    parts = [simulate_a(fee, k, hold, keep, delay, A) for k in range(hold)]
    agg = {k: sum(p[k] for p in parts) for k in ('nav', 'cost', 'fund', 'trade', 'gross', 'net', 'npos')}
    nav = agg['nav']
    assert np.isfinite(nav).all() and (nav > 0).all(), 'bad NAV'
    r = nav / np.r_[1.0, nav[:-1]] - 1
    dts = A['dates']
    out = {'r': r, 'dead': int(sum(p['dead'] for p in parts))}
    for name, (a, b) in {'full': ['2020-03-01', '2023-11-05'], **HALVES}.items():
        m = (dts >= pd.Timestamp(a)) & (dts <= pd.Timestamp(b))
        st = RO.ret_stats(r[m])
        yrs = st['days'] / 365.25
        avg = nav[m].mean()
        st.update(turnover_ann_x=float(agg['trade'][m].sum() / avg / yrs),
                  cost_ann_pct=float(agg['cost'][m].sum() / avg / yrs * 100),
                  cost_total_pct=float(agg['cost'][m].sum() / avg * 100),
                  funding_ann_pct=float(agg['fund'][m].sum() / avg / yrs * 100),
                  max_gross_pct=float((agg['gross'][m] / nav[m]).max() * 100),
                  avg_positions=float(agg['npos'][m].mean()))
        out[name] = st
    return out


def stationary_p(x, seed):
    rng = np.random.default_rng(seed)
    T = x.size
    obs = x.mean()
    c = x - obs
    starts = rng.integers(0, T, size=(N_BOOT, T))
    flags = rng.random((N_BOOT, T)) < 1.0 / BLOCK
    flags[:, 0] = True
    ar = np.arange(T)
    lf = np.maximum.accumulate(np.where(flags, ar, 0), axis=1)
    pos = (np.take_along_axis(starts, lf, axis=1) + (ar - lf)) % T
    means = c[pos].mean(axis=1)
    return float((means >= obs).mean())


def load_arrays():
    P = pd.read_pickle(PANEL)
    C = P['C']
    assert C.index.max() <= CUT, f'panel reaches {C.index.max()}'
    O = P['O'].reindex(index=C.index, columns=C.columns)
    Q = P['Q'].reindex(index=C.index, columns=C.columns)
    F = P['F'].reindex(index=C.index, columns=C.columns)
    from ROT_orderlevel import why_excluded
    reasons = {c: why_excluded(c) for c in C.columns}
    elig = [c for c in C.columns if reasons[c] is None]
    ce, qe = C[elig], Q[elig]
    have = ce.notna() & (ce.notna().cumsum() >= 30)
    med = qe.where(have).rolling(30, min_periods=30).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    M = ((rk <= N_TOP) & med.notna()).reindex(columns=C.columns, fill_value=False)
    S = C / C.shift(LB) - 1
    i0 = int(np.flatnonzero(C.index >= ANCHOR)[0])
    Cv = C.to_numpy(float)[i0:]
    return {'dates': pd.DatetimeIndex(C.index[i0:]), 'Ov': O.to_numpy(float)[i0:], 'Cv': Cv,
            'last': pd.DataFrame(Cv).ffill().to_numpy(), 'Fv': F.to_numpy(float)[i0:],
            'Sv': S.to_numpy(float)[i0:], 'Mv': M.to_numpy(bool)[i0:]}, C.index.max()


def mode_run():
    import ROT_orderlevel as RO
    sys.path.insert(0, str(HARNESS))
    gp = OUT / 'grid.json'
    assert gp.exists(), 'grid.json must be written first (mode grid)'
    assert json.loads(gp.read_text(encoding='utf-8')) == grid_doc(), 'grid.json differs from the frozen grid'
    gsha = hashlib.sha256(gp.read_bytes()).hexdigest()
    A, last_day = load_arrays()
    # base check: simulate_a at keep=8, hold=3, delay=1 must equal RO.simulate (convention D) bitwise
    ref_ok, maxdiff = {}, 0.0
    for fn, fee in FEES.items():
        for off in range(3):
            ref = RO.simulate('D', fee, off, A['Ov'], A['Cv'], A['last'], A['Fv'], A['Sv'], A['Mv'], A['dates'])
            mine = simulate_a(fee, off, 3, 8, 1, A)
            same = all(np.array_equal(ref[k], mine[k]) for k in ('nav', 'cost', 'fund', 'trade', 'gross', 'net', 'npos'))
            ref_ok[f'{fn}_off{off}'] = bool(same and ref['dead'] == mine['dead'])
            maxdiff = max(maxdiff, float(np.abs(ref['nav'] - mine['nav']).max()))
    assert all(ref_ok.values()), ref_ok
    gd = grid_doc()
    cfgs = gd['configs']
    ev = {}
    for c in cfgs:
        for fn, fee in FEES.items():
            ev[(c['id'], fn, 1)] = evaluate(A, c['keep_band'], c['hold_days'], fee, 1, RO)
    base = {fn: ev[(BASE_ID, fn, 1)] for fn in FEES}

    def beats(cid):
        return all(ev[(cid, fn, 1)][h]['cagr'] > base[fn][h]['cagr'] for fn in FEES for h in HALVES)

    passes = {c['id']: beats(c['id']) for c in cfgs if c['id'] != BASE_ID}
    passes[BASE_ID] = False  # base is a grid neighbour; it does not beat itself
    res_cfg, survivors = {}, []
    for j, c in enumerate(cfgs):
        cid = c['id']
        if cid == BASE_ID:
            continue
        nb = gd['neighbours'][cid]
        frac = sum(passes[n] for n in nb) / len(nb)
        delayed = None
        if passes[cid]:
            for fn, fee in FEES.items():
                ev[(cid, fn, 2)] = evaluate(A, c['keep_band'], c['hold_days'], fee, 2, RO)
            delayed = all(ev[(cid, fn, 2)][h]['cagr'] > base[fn][h]['cagr'] for fn in FEES for h in HALVES)
        surv = bool(passes[cid] and frac >= 0.7 and delayed)
        ex = {}
        for fn in FEES:
            x = ev[(cid, fn, 1)]['r'] - ev[(BASE_ID, fn, 1)]['r']
            ex[fn] = {'mean_excess_daily': float(x.mean()), 'p_boot': stationary_p(x, SEED + j)}
        res_cfg[cid] = {'keep_band': c['keep_band'], 'hold_days': c['hold_days'], 'beats_base': passes[cid],
                        'neighbour_frac_beating': frac, 'delay_beats_base': delayed, 'survives': surv,
                        'excess': ex,
                        'stats': {fn: {h: ev[(cid, fn, 1)][h] for h in ['full', *HALVES]} for fn in FEES},
                        'dead_closes': {fn: ev[(cid, fn, 1)]['dead'] for fn in FEES}}
        if surv:
            survivors.append(cid)
    base_rec = {'stats': {fn: {h: base[fn][h] for h in ['full', *HALVES]} for fn in FEES},
                'dead_closes': {fn: base[fn]['dead'] for fn in FEES}}
    n_trials = gd['trial_count']
    for cid, rec in res_cfg.items():
        for fn in FEES:
            rec['excess'][fn]['p_bonf'] = min(1.0, rec['excess'][fn]['p_boot'] * n_trials)
    out = {'grid_sha256': gsha, 'trial_count_family_A': n_trials, 'panel_last_day': str(last_day.date()),
           'sim_first_day': str(A['dates'][0].date()), 'sim_last_day': str(A['dates'][-1].date()),
           'base_check': {'matches_RO_simulate': ref_ok, 'max_abs_nav_diff': maxdiff},
           'base': {BASE_ID: base_rec}, 'configs': res_cfg, 'survivors': survivors}
    (OUT / 'results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('base_check', all(ref_ok.values()), 'maxdiff', maxdiff, flush=True)
    for fn in FEES:
        for h in ['full', *HALVES]:
            s = base[fn][h]
            print(f"BASE {fn} {h:4s} CAGR {s['cagr']*100:7.2f} MDD {s['mdd']*100:7.2f} Sh {s['sharpe']:5.2f} TO {s['turnover_ann_x']:6.1f} cost {s['cost_ann_pct']:6.2f}%/y", flush=True)
    for cid, rec in res_cfg.items():
        s = rec['stats']['10bp']
        print(f"{cid:8s} beat {int(rec['beats_base'])} nb {rec['neighbour_frac_beating']:.2f} delay {rec['delay_beats_base']} surv {int(rec['survives'])} "
              f"H1 {s['H1']['cagr']*100:6.2f} H2 {s['H2']['cagr']*100:6.2f} TO {s['full']['turnover_ann_x']:6.1f} cost {s['full']['cost_ann_pct']:5.2f} "
              f"pB10 {rec['excess']['10bp']['p_bonf']:.3f}", flush=True)
    print('survivors', survivors, 'trials', n_trials, 'written', OUT / 'results.json', flush=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['grid']:
        mode_grid()
    elif sys.argv[1:] == ['run']:
        mode_run()
    else:
        raise SystemExit('usage: V25_A.py grid|run')
