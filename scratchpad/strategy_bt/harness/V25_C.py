#!/usr/bin/env python3
"""V25 family C (signal) on the TRAIN panel only (data up to 2023-11-05). Usage: V25_C.py grid | run.

Base engine: ROT_orderlevel.simulate and V12_mom.target, extracted by AST from the engine files and executed
unchanged (sha256 of each extracted source is recorded). Portfolio rules are the base ones; only the score and
the universe mask vary by configuration.
"""
import ast, hashlib, json, os, pickle, sys, types
from pathlib import Path
import numpy as np
import pandas as pd

TD = Path(os.environ['TRADING_DATA_DIR'])
HARN = Path('/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness')
PANEL = TD / 'cache/v25_train/panel.pkl'
OUT = TD / 'cache/v25_train/C'
ANCHOR = pd.Timestamp('2020-03-01')
TRAIN_END = pd.Timestamp('2023-11-05')
R, OFFS, K, N_TOP = 3, (0, 1, 2), 8, 45
FEES = {'10bp': 0.001, '20bp': 0.002}
HALVES = {'select': ('2020-03-01', '2021-12-31'), 'check': ('2022-01-01', '2023-11-05')}
N_BONF = 96
BOOT_B, BOOT_LEN, SEED = 2000, 20, 20261224
TRUNC_DATES = ['2021-06-30', '2022-09-30']
NB_NEED = 0.7

# id, kind, params, neighbours (grid ids; adjacency within the family, fixed before the run)
GRID = [
    dict(id='C01', kind='mom', L=7, skip=0, nb=['C02']),
    dict(id='C02', kind='mom', L=21, skip=0, nb=['C01', 'C03']),
    dict(id='C03', kind='mom', L=30, skip=0, nb=['C02', 'C04']),
    dict(id='C04', kind='mom', L=60, skip=0, nb=['C03', 'C05']),
    dict(id='C05', kind='mom', L=90, skip=0, nb=['C04', 'C06']),
    dict(id='C06', kind='mom', L=120, skip=0, nb=['C05']),
    dict(id='C07', kind='mom', L=7, skip=1, nb=['C08']),
    dict(id='C08', kind='mom', L=14, skip=1, nb=['C07', 'C09']),
    dict(id='C09', kind='mom', L=30, skip=1, nb=['C08', 'C10']),
    dict(id='C10', kind='mom', L=60, skip=1, nb=['C09']),
    dict(id='C11', kind='blend', parts=[[7, 0], [30, 0]], nb=['C12']),
    dict(id='C12', kind='blend', parts=[[14, 0], [60, 0]], nb=['C11', 'C13']),
    dict(id='C13', kind='blend', parts=[[7, 0], [14, 0], [30, 0], [60, 0]], nb=['C12', 'C14']),
    dict(id='C14', kind='blend', parts=[[30, 0], [90, 0]], nb=['C13']),
    dict(id='C15', kind='btcres', L=14, nb=['C16']),
    dict(id='C16', kind='btcres', L=30, nb=['C15', 'C17']),
    dict(id='C17', kind='btcres', L=60, nb=['C16']),
    dict(id='C18', kind='volad', L=14, nb=['C19']),
    dict(id='C19', kind='volad', L=30, nb=['C18', 'C20']),
    dict(id='C20', kind='volad', L=60, nb=['C19']),
    dict(id='C21', kind='liq', L=14, floor=1e7, nb=['C22']),
    dict(id='C22', kind='liq', L=14, floor=5e7, nb=['C21']),
    dict(id='C23', kind='liq', L=30, floor=1e7, nb=['C24']),
    dict(id='C24', kind='liq', L=60, floor=1e7, nb=['C23']),
]
RULES = {
    'base': 'F12 drifting (ROT_orderlevel convention D), 14-day momentum, PIT top45 by 30d median quote volume, long 8 short 8, every 3 days, next-open fill, 3 offsets, actual funding',
    'halves': HALVES, 'fees': FEES,
    'survive': 'S1: excess CAGR over base > 0 in both halves at 10bp and 20bp; S2: at least 70% of grid neighbours satisfy S1; S3: the score shifted one day (decision at t uses t-1 data) satisfies S1',
    'bonferroni_N': N_BONF, 'bonferroni_note': 'four-family preregistered maximum (4 x 24); family C is 24 of it',
    'bootstrap': {'type': 'stationary, centred, one-sided', 'B': BOOT_B, 'mean_block': BOOT_LEN, 'seed': SEED, 'series': 'daily return of config minus base at 10bp over full sim'},
    'truncation_dates': TRUNC_DATES, 'panel_end': str(TRAIN_END.date()),
}


def grid_hash():
    return hashlib.sha256(json.dumps({'grid': GRID, 'rules': RULES}, sort_keys=True, default=str).encode()).hexdigest()


def extract(path, names):
    src = path.read_text(encoding='utf-8')
    segs = {n.name: ast.get_source_segment(src, n) for n in ast.parse(src).body
            if isinstance(n, ast.FunctionDef) and n.name in names}
    return segs


def load_base():
    sim = extract(HARN / 'ROT_orderlevel.py', {'simulate', 'ret_stats'})
    tgt = extract(HARN / 'V12_mom.py', {'target'})
    assert set(sim) == {'simulate', 'ret_stats'} and set(tgt) == {'target'}
    ns = {'np': np, 'ANCHOR': ANCHOR, 'R': R, 'K': K, 'OFFS': OFFS}
    exec(tgt['target'], ns)
    exec(sim['simulate'], ns)
    exec(sim['ret_stats'], ns)
    ns['V'] = types.SimpleNamespace(target=ns['target'])
    shas = {k: hashlib.sha256(v.encode()).hexdigest()[:16] for k, v in {**sim, **tgt}.items()}
    return ns, shas


BASE, BASE_SHA = None, None


def universe(C, Q, floor=None):
    have = C.notna() & (C.notna().cumsum() >= 30)
    med = Q.where(have).rolling(30, min_periods=30).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    M = (rk <= N_TOP) & med.notna()
    if floor is not None:
        M = M & (med >= floor)
    return M.astype(bool)


def ret(C, L, s=0):
    return C.shift(s) / C.shift(s + L) - 1


def zs(X, M):
    Xm = X.where(M)
    return Xm.sub(Xm.mean(axis=1), axis=0).div(Xm.std(axis=1), axis=0)


def build(cfg, C, Q):
    k = cfg['kind']
    M = universe(C, Q, cfg.get('floor'))
    if k == 'mom':
        S = ret(C, cfg['L'], cfg['skip'])
    elif k == 'blend':
        S = sum(zs(ret(C, L, s), M) for L, s in cfg['parts'])
    elif k == 'liq':
        S = ret(C, cfg['L'])
    elif k == 'volad':
        sd = C.pct_change(fill_method=None).rolling(30, min_periods=20).std()
        S = ret(C, cfg['L']) / sd
    elif k == 'btcres':
        r = C.pct_change(fill_method=None)
        rb = r['BTCUSDT']
        beta = r.rolling(60, min_periods=45).cov(rb).div(rb.rolling(60, min_periods=45).var(), axis=0)
        S = (r - beta.mul(rb, axis=0)).rolling(cfg['L'], min_periods=cfg['L']).sum()
    else:
        raise ValueError(k)
    return S, M


def sim_panel(S, M, O, C, F, fee):
    i0 = int(np.flatnonzero(C.index >= ANCHOR)[0])
    dates = C.index[i0:]
    Ov, Cv = O.to_numpy(float)[i0:], C.to_numpy(float)[i0:]
    last = pd.DataFrame(Cv).ffill().to_numpy()
    Fv = F.to_numpy(float)[i0:]
    Sv, Mv = S.to_numpy(float)[i0:], M.to_numpy(bool)[i0:]
    parts = [BASE['simulate']('D', fee, k, Ov, Cv, last, Fv, Sv, Mv, dates) for k in OFFS]
    agg = {k: sum(p[k] for p in parts) for k in ('nav', 'cost', 'fund', 'trade', 'gross', 'net', 'npos')}
    nav = agg['nav']
    assert np.isfinite(nav).all() and (nav > 0).all(), 'bad NAV'
    r = nav / np.r_[1.0, nav[:-1]] - 1
    return pd.Series(r, index=dates), nav


def halves(r):
    out = {}
    for h, (a, b) in HALVES.items():
        m = (r.index >= pd.Timestamp(a)) & (r.index <= pd.Timestamp(b))
        out[h] = BASE['ret_stats'](r[m].to_numpy(float))
    return out


def boot_p(x):
    rng = np.random.default_rng(SEED)
    n, B = len(x), BOOT_B
    xc = x - x.mean()
    start = rng.integers(0, n, size=(B, n))
    restart = rng.random((B, n)) < 1.0 / BOOT_LEN
    idx = np.empty((B, n), dtype=int)
    idx[:, 0] = start[:, 0]
    for t in range(1, n):
        idx[:, t] = np.where(restart[:, t], start[:, t], (idx[:, t - 1] + 1) % n)
    means = xc[idx].mean(axis=1)
    return float((means >= x.mean()).mean())


def phase_grid():
    OUT.mkdir(parents=True, exist_ok=True)
    doc = {'sha256': grid_hash(), 'grid': GRID, 'rules': RULES, 'n_configs': len(GRID)}
    assert len(GRID) == 24 and len({g['id'] for g in GRID}) == 24
    (OUT / 'grid.json').write_text(json.dumps(doc, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
    print('grid.json written', doc['sha256'], 'configs', len(GRID), flush=True)


def phase_run():
    global BASE, BASE_SHA
    doc = json.loads((OUT / 'grid.json').read_text(encoding='utf-8'))
    assert doc['sha256'] == grid_hash(), 'grid changed after grid.json was written'
    BASE, BASE_SHA = load_base()
    print('base code sha16', BASE_SHA, flush=True)
    P = pickle.load(open(PANEL, 'rb'))
    O, C, Q, F = P['O'], P['C'], P['Q'], P['F']
    for k, v in P.items():
        assert v.index.max() <= TRAIN_END, k
    base_cfg = dict(kind='mom', L=14, skip=0)
    Sb, Mb = build(base_cfg, C, Q)
    rb, navb = {}, {}
    for fee in FEES:
        rb[fee], navb[fee] = sim_panel(Sb, Mb, O, C, F, FEES[fee])
    base_h = {fee: halves(rb[fee]) for fee in FEES}
    res = {'base_code_sha16': BASE_SHA, 'base': {f: base_h[f] for f in FEES}, 'configs': {}}
    print('BASE', {f: {h: round(base_h[f][h]['cagr'] * 100, 2) for h in HALVES} for f in FEES}, flush=True)
    S_all, M_all, navs10 = {}, {}, {}
    for g in GRID:
        S, M = build(g, C, Q)
        S_all[g['id']], M_all[g['id']] = S, M
        rec = {'params': {k: v for k, v in g.items() if k != 'nb'}, 'neighbours': g['nb'], 'fees': {}}
        r10, nav10 = sim_panel(S, M, O, C, F, FEES['10bp'])
        navs10[g['id']] = nav10
        for fee in FEES:
            r, _ = (r10, None) if fee == '10bp' else sim_panel(S, M, O, C, F, FEES[fee])
            hs = halves(r)
            rec['fees'][fee] = {h: {'cagr': hs[h]['cagr'], 'mdd': hs[h]['mdd'], 'sharpe': hs[h]['sharpe'],
                                    'excess_cagr': hs[h]['cagr'] - base_h[fee][h]['cagr']} for h in HALVES}
        Sd, Md = S.shift(1), M.shift(1, fill_value=False)
        rd = {fee: sim_panel(Sd, Md, O, C, F, FEES[fee])[0] for fee in FEES}
        rec['delay1'] = {fee: {h: halves(rd[fee])[h]['cagr'] - base_h[fee][h]['cagr'] for h in HALVES} for fee in FEES}
        ex = (r10 - rb['10bp']).to_numpy(float)
        rec['excess_mean_daily_10bp'] = float(ex.mean())
        rec['boot_p_raw'] = boot_p(ex)
        # truncation test: rebuild on data up to D, must reproduce score, mask and NAV path up to D
        tr = []
        for D in TRUNC_DATES:
            D = pd.Timestamp(D)
            C2, Q2, O2, F2 = C.loc[:D], Q.loc[:D], O.loc[:D], F.loc[:D]
            S2, M2 = build(g, C2, Q2)
            s_ok = np.allclose(S2.to_numpy(float), S.loc[:D].to_numpy(float), rtol=0, atol=1e-12, equal_nan=True)
            m_ok = np.array_equal(M2.to_numpy(bool), M.loc[:D].to_numpy(bool))
            _, nav2 = sim_panel(S2, M2, O2, C2, F2, FEES['10bp'])
            n_ok = np.allclose(nav2, navs10[g['id']][:len(nav2)], rtol=0, atol=1e-12)
            tr.append({'D': str(D.date()), 'score_ok': bool(s_ok), 'mask_ok': bool(m_ok), 'nav_prefix_ok': bool(n_ok)})
        rec['truncation'] = tr
        rec['truncation_pass'] = all(t['score_ok'] and t['mask_ok'] and t['nav_prefix_ok'] for t in tr)
        res['configs'][g['id']] = rec
        print(g['id'], 'trunc', rec['truncation_pass'], 'p', round(rec['boot_p_raw'], 4), flush=True)

    def s1(rec):
        return all(rec['fees'][f][h]['excess_cagr'] > 0 for f in FEES for h in HALVES)

    def s3(rec):
        return all(rec['delay1'][f][h] > 0 for f in FEES for h in HALVES)

    s1_map = {cid: s1(rec) for cid, rec in res['configs'].items()}
    for g in GRID:
        rec = res['configs'][g['id']]
        nb = g['nb']
        frac = sum(s1_map[n] for n in nb) / len(nb)
        rec['S1'] = s1_map[g['id']]
        rec['neighbour_frac'] = frac
        rec['S2'] = frac >= NB_NEED
        rec['S3'] = s3(rec)
        rec['survivor'] = bool(rec['S1'] and rec['S2'] and rec['S3'] and rec['truncation_pass'])
        rec['p_bonf'] = min(1.0, rec['boot_p_raw'] * N_BONF)
    surv = [g['id'] for g in GRID if res['configs'][g['id']]['survivor']]
    res['survivors'] = surv
    res['trials_run'] = len(GRID)
    res['n_bonf'] = N_BONF
    (OUT / 'results.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('SURVIVORS', surv, 'trials', len(GRID), flush=True)
    print('written', OUT / 'results.json', flush=True)


if __name__ == '__main__':
    {'grid': phase_grid, 'run': phase_run}[sys.argv[1]]()
