#!/usr/bin/env python3
"""V25 family D (structure), TRAIN only. Data: trading_data/cache/v25_train/panel.pkl (ends 2023-11-05) and nothing else.
Engine: order-level port of ROT_orderlevel.simulate (conv D); base checked against the ROT function (extracted by ast) on the same inputs.
  --grid  writes OUT/grid.json (configs and rules) and computes nothing else
  --run   checks grid.json against grid(), runs base check, all configs, writes OUT/results.json
"""
import ast
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v25_train/D'
PANEL = TD / 'cache/v25_train/panel.pkl'
ROT = Path(__file__).resolve().parent / 'ROT_orderlevel.py'
ANCHOR = pd.Timestamp('2020-03-01')
LB, N_TOP, K_LEG, R, OFFS = 14, 45, 8, 3, (0, 1, 2)
FEES = {'10bp': 0.001, '20bp': 0.002}
HALVES = {'sel': ('2020-03-01', '2021-12-31'), 'chk': ('2022-01-01', '2023-11-05'), 'full': ('2020-03-01', '2023-11-05')}
BTC = 'BTCUSDT'
HEDGE_H = (0.25, 0.5, 0.75, 1.0)
CORE_WS = (0.25, 0.5, 0.75)
BOOT = {'B': 2000, 'block_mean': 20, 'seed': 25}
NB_MIN = 0.7
RULES = {
    'base': 'F12 rule: 14-day return rank, long 8 short 8 (0.5/8 each), decision every 3 days (offsets 0,1,2 as thirds), next-open fill, drifting weights, fee per side on traded notional, panel funding; universe = panel columns',
    'family': 'D structure only. 17 configs fixed before run; BTC prices from BTCUSDT in the panel',
    'gate': 'F4 four-signal share (SMA50/100/200 of close, close vs close 30 days earlier) on BTCUSDT close. Long-leg gate scales the long weights at each decision close (rebalance-time gate). Core gate is daily: weight for day d uses share at close d-2 (F4 lag), cost fee per unit weight traded',
    'core': 'portfolio = (1-sleeve_weight) BTC core + sleeve_weight F12 sleeve, fixed-weight mix, rebalancing between core and sleeve not charged',
    'delay': 'one-day delay = every fill one day later (fill at open t+2 for a decision at close t), core gate lagged one more day',
    'survival': 'both halves (sel 2020-03..2021-12, chk 2022-01..2023-11-05) beat base CAGR at 10bp and 20bp; at least 70% of grid neighbours do the same; delayed 10bp beats delayed base in both halves; p = stationary bootstrap (B=2000, mean block 20, seed 25) of mean daily excess over base, 10bp, full window, Bonferroni by D trial count',
    'trial_count_note': 'Bonferroni uses D-family count only; the prereg total across A-D is not available here',
}


def v12_target(score, ok):
    idx = np.flatnonzero(ok)
    k = min(K_LEG, idx.size // 2)
    w = np.zeros(score.size)
    if k:
        order = idx[np.argsort(score[idx], kind='stable')]
        w[order[-k:]] = 0.5 / k
        w[order[:k]] = -0.5 / k
    return w


def f4_share(p):
    s = pd.Series(p)
    sig = np.zeros((4, len(p)), bool)
    for k, n in enumerate((50, 100, 200)):
        sig[k] = p > s.rolling(n, min_periods=n).mean().to_numpy()
    sig[3, 30:] = p[30:] > p[:-30]
    return sig.mean(0)


def ret_stats(rr):
    yrs = len(rr) / 365.25
    path = np.cumprod(1 + rr)
    dd = np.r_[1.0, path] / np.maximum.accumulate(np.r_[1.0, path]) - 1
    return {'days': int(len(rr)), 'cagr': float(path[-1] ** (1 / yrs) - 1), 'mdd': float(dd.min()),
            'sharpe': float(rr.mean() / rr.std(ddof=1) * np.sqrt(365))}


def grid():
    cfg = []
    for g in ('none', 'long_leg'):
        for i, h in enumerate(HEDGE_H):
            nb = [f'D1_h{HEDGE_H[j]}_{g}' for j in (i - 1, i + 1) if 0 <= j < len(HEDGE_H)]
            cfg.append({'id': f'D1_h{h}_{g}', 'struct': 'long_alts_btc_short', 'hedge_ratio': h, 'gate_on': g, 'neighbours': nb})
    for g in ('none', 'core', 'sleeve_long_leg'):
        for i, ws in enumerate(CORE_WS):
            nb = [f'D2_ws{CORE_WS[j]}_{g}' for j in (i - 1, i + 1) if 0 <= j < len(CORE_WS)]
            cfg.append({'id': f'D2_ws{ws}_{g}', 'struct': 'btc_core_plus_sleeve', 'sleeve_weight': ws, 'gate_on': g, 'neighbours': nb})
    return cfg


def write_grid():
    OUT.mkdir(parents=True, exist_ok=True)
    cfgs = grid()
    doc = {'configs': cfgs, 'trial_count_D': len(cfgs), 'fees': FEES, 'halves': HALVES, 'bootstrap': BOOT,
           'neighbour_min_share': NB_MIN, 'rules': RULES}
    (OUT / 'grid.json').write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding='utf-8')
    print('grid written', len(cfgs), 'configs', OUT / 'grid.json', flush=True)


def simulate_nav(fee, off, Ov, Cv, last, Fv, dates, decide, n):
    T = Cv.shape[0]
    dec = ((dates - ANCHOR).days % R) == off
    q = np.zeros(n)
    cash = 1.0 / len(OFFS)
    target, pending = None, False
    nav = np.zeros(T)
    for t in range(T):
        o = Ov[t]
        ok_o = np.isfinite(o)
        if t > 0:
            dead = (q != 0) & ~ok_o
            if dead.any():
                v = np.where(dead, q * last[t - 1], 0.0)
                cash += v.sum() - fee * np.abs(v).sum()
                q = np.where(dead, 0.0, q)
        if pending:
            w = np.where(ok_o, target, 0.0)
            E = cash + np.where(q != 0, q * o, 0.0).sum()
            new = np.zeros(n)
            m = w != 0
            new[m] = w[m] * E / o[m]
            v = np.where(ok_o, (new - q) * o, 0.0)
            cash -= v.sum() + fee * np.abs(v).sum()
            q = new
            pending = False
        po = np.where(ok_o, o, last[t])
        cash -= np.where(q != 0, q * po * Fv[t], 0.0).sum()
        pc = np.where(np.isfinite(Cv[t]), Cv[t], last[t])
        nav[t] = cash + np.where(q != 0, q * pc, 0.0).sum()
        if dec[t]:
            target = decide(t)
            pending = True
    return nav


def boot_indices(n):
    rng = np.random.default_rng(BOOT['seed'])
    B = BOOT['B']
    restart = rng.random((B, n)) < 1.0 / BOOT['block_mean']
    cand = rng.integers(0, n, size=(B, n))
    idx = np.empty((B, n), dtype=np.int64)
    idx[:, 0] = cand[:, 0]
    for t in range(1, n):
        idx[:, t] = np.where(restart[:, t], cand[:, t], (idx[:, t - 1] + 1) % n)
    return idx


def base_check(sim_args):
    src = ROT.read_text(encoding='utf-8')
    tree = ast.parse(src)
    fns = {x.name: x for x in tree.body if isinstance(x, ast.FunctionDef)}
    ns = {'np': np, 'pd': pd, 'V': SimpleNamespace(target=v12_target), 'ANCHOR': ANCHOR, 'R': R, 'OFFS': OFFS}
    exec(ast.get_source_segment(src, fns['simulate']), ns)
    return ns['simulate']


def main_run():
    cfgs = grid()
    doc = json.loads((OUT / 'grid.json').read_text(encoding='utf-8'))
    assert doc['configs'] == json.loads(json.dumps(cfgs)), 'grid.json differs from grid()'
    p = pd.read_pickle(PANEL)
    O, C, Q, F = p['O'], p['C'], p['Q'], p['F']
    assert C.index.max() < pd.Timestamp('2023-11-06'), 'panel leak'
    S = C / C.shift(LB) - 1
    have = C.notna() & (C.notna().cumsum() >= 30)
    med = Q.where(have).rolling(30, min_periods=30).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    M = (rk <= N_TOP) & med.notna()
    i0 = int(np.flatnonzero(C.index >= ANCHOR)[0])
    dates = C.index[i0:]
    T, n = len(dates), C.shape[1]
    Ov = O.to_numpy(float)[i0:]
    Cv = C.to_numpy(float)[i0:]
    last = pd.DataFrame(Cv).ffill().to_numpy()
    Fv = F.to_numpy(float)[i0:]
    Sv = S.to_numpy(float)[i0:]
    Mv = M.to_numpy(bool)[i0:]
    Ov_dl = np.vstack([Ov[1:], np.full((1, n), np.nan)])
    btc_col = list(C.columns).index(BTC)
    btc_ret = C[BTC].pct_change(fill_method=None).fillna(0.0).to_numpy(float)[i0:]
    share_full = f4_share(C[BTC].to_numpy(float))
    g_dec = share_full[i0:]
    g_core = np.r_[0.0, 0.0, share_full[:-2]][i0:]
    g_core_dl = np.r_[0.0, 0.0, 0.0, share_full[:-3]][i0:]
    dts = pd.DatetimeIndex(dates)
    masks = {k: (dts >= pd.Timestamp(a)) & (dts <= pd.Timestamp(b)) for k, (a, b) in HALVES.items()}

    def ok_at(t):
        return Mv[t] & np.isfinite(Cv[t]) & np.isfinite(Sv[t])

    def dec_base(t):
        return v12_target(Sv[t], ok_at(t))

    def dec_sleeve(gate_long):
        def f(t):
            w = v12_target(Sv[t], ok_at(t))
            return np.where(w > 0, w * g_dec[t], w) if gate_long else w
        return f

    def dec_hedge(h, gate_long):
        def f(t):
            ok = ok_at(t)
            alt = ok.copy()
            alt[btc_col] = False
            w = np.zeros(n)
            idx = np.flatnonzero(alt)
            k = min(K_LEG, idx.size)
            if k:
                top = idx[np.argsort(Sv[t][idx], kind='stable')][-k:]
                w[top] = 0.5 * (g_dec[t] if gate_long else 1.0) / k
            if ok[btc_col] and h > 0:
                w[btc_col] = -0.5 * h
            return w
        return f

    def run(fee, decide, delay):
        Ovx = Ov_dl if delay else Ov
        nav = sum(simulate_nav(fee, k, Ovx, Cv, last, Fv, dates, decide, n) for k in OFFS)
        assert np.isfinite(nav).all() and (nav > 0).all(), 'bad nav'
        prev = np.r_[1.0, nav[:-1]]
        return nav / prev - 1, nav

    def core_ret(ws, gate, fee, delay):
        gc = g_core_dl if delay else g_core
        wc = (1 - ws) * (gc if gate == 'core' else np.ones(T))
        prev_w = np.r_[0.0, wc[:-1]]
        return wc * btc_ret - fee * np.abs(wc - prev_w)

    # base check: ROT engine vs port on identical inputs
    rot_sim = base_check(None)
    check = {}
    for fee_name, fee in FEES.items():
        mine = sum(simulate_nav(fee, k, Ov, Cv, last, Fv, dates, dec_base, n) for k in OFFS)
        theirs = sum(rot_sim('D', fee, k, Ov, Cv, last, Fv, Sv, Mv, dates)['nav'] for k in OFFS)
        diff = float(np.max(np.abs(mine - theirs)))
        assert diff < 1e-9, ('base mismatch', fee_name, diff)
        check[fee_name] = diff
    print('base check max abs nav diff vs ROT_orderlevel.simulate:', check, flush=True)

    ret = {}
    for fee_name, fee in FEES.items():
        for delay in (False, True):
            ret[('BASE', fee_name, delay)] = run(fee, dec_base, delay)[0]
    for cfg in cfgs:
        for fee_name, fee in FEES.items():
            for delay in (False, True):
                if cfg['struct'] == 'long_alts_btc_short':
                    r = run(fee, dec_hedge(cfg['hedge_ratio'], cfg['gate_on'] == 'long_leg'), delay)[0]
                else:
                    ws = cfg['sleeve_weight']
                    sleeve = run(fee, dec_sleeve(cfg['gate_on'] == 'sleeve_long_leg'), delay)[0]
                    r = core_ret(ws, cfg['gate_on'], fee, delay) + ws * sleeve
                ret[(cfg['id'], fee_name, delay)] = r
        print('done', cfg['id'], flush=True)
    btc_key = 'BTC_HOLD'

    def stats(key):
        return {h: ret_stats(ret[key][m.to_numpy()] if False else ret[key][m]) for h, m in masks.items()}

    met = {k: {h: ret_stats(v[m]) for h, m in masks.items()} for k, v in ret.items()}
    met[btc_key] = {h: ret_stats(btc_ret[m]) for h, m in masks.items()}

    def beats(cid, fee_name, delay, half):
        return met[(cid, fee_name, delay)][half]['cagr'] > met[('BASE', fee_name, delay)][half]['cagr']

    A = {c['id']: all(beats(c['id'], f, False, h) for f in FEES for h in ('sel', 'chk')) for c in cfgs}
    idx = boot_indices(T)
    N = len(cfgs)
    out_cfg = {}
    for c in cfgs:
        cid = c['id']
        nb = c['neighbours']
        frac = (sum(A[x] for x in nb) / len(nb)) if nb else 0.0
        dly = beats(cid, '10bp', True, 'sel') and beats(cid, '10bp', True, 'chk')
        d = ret[(cid, '10bp', False)] - ret[('BASE', '10bp', False)]
        ex = d[idx].mean(axis=1)
        pval = float((ex <= 0).mean())
        surv = bool(A[cid] and frac >= NB_MIN and dly)
        rec = {'struct': c['struct'], 'params': {k: v for k, v in c.items() if k not in ('id', 'struct', 'neighbours')},
               'neighbours': nb, 'beats_base_both_halves_both_fees': A[cid], 'neighbour_share_beating': frac,
               'delay_beats_base_both_halves_10bp': bool(dly), 'survives': surv,
               'boot_p_excess_vs_base_10bp': pval, 'boot_p_bonferroni_D': min(1.0, pval * N), 'metrics': {}}
        for fee_name in FEES:
            for delay in (False, True):
                key = (cid, fee_name, delay)
                rec['metrics'][f'{fee_name}_{"delay" if delay else "nodelay"}'] = {
                    h: {**met[key][h], 'excess_cagr_vs_base': met[key][h]['cagr'] - met[('BASE', fee_name, delay)][h]['cagr'],
                        'cagr_vs_btc_hold': met[key][h]['cagr'] - met[btc_key][h]['cagr'],
                        'mdd_vs_btc_hold': met[key][h]['mdd'] - met[btc_key][h]['mdd']} for h in HALVES}
        out_cfg[cid] = rec
    base_rec = {f'{f}_{"delay" if dl else "nodelay"}': met[('BASE', f, dl)] for f in FEES for dl in (False, True)}
    res = {'base_check_max_abs_nav_diff': check, 'trial_count_D': N, 'panel_last_day': str(C.index.max().date()),
           'sim_first_day': str(dates[0].date()), 'sim_last_day': str(dates[-1].date()), 'days': T,
           'base': base_rec, 'btc_hold': met[btc_key], 'configs': out_cfg,
           'survivors': [k for k, v in out_cfg.items() if v['survives']]}
    (OUT / 'results.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('written', OUT / 'results.json', flush=True)
    print('survivors', res['survivors'], flush=True)


if __name__ == '__main__':
    if '--grid' in sys.argv:
        write_grid()
    elif '--run' in sys.argv:
        main_run()
    else:
        sys.exit('use --grid or --run')
