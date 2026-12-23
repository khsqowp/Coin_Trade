#!/usr/bin/env python3
"""V26 family A: per-coin time-series momentum, TRAIN span only (panel cut 2023-11-05).
mode grid: writes A/grid.json, reads no data. mode run: checks grid.json, simulates every configuration, writes A/results.json."""
import hashlib, json, os, pickle, sys
from pathlib import Path
import numpy as np
import pandas as pd

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v26_train/A'
PANEL = TD / 'cache/v25_train/panel.pkl'
PREREG = 'docs/research/V26_PREREG_train_pit_reexamination.md'
ANCHOR = pd.Timestamp('2020-03-01')
CUT = pd.Timestamp('2023-11-05')
TRUNC = pd.Timestamp('2022-06-30')
LOOKBACKS = [14, 30, 60, 90, 120, 180]
MODES = ['LF', 'LS']
VOLWIN = [30, 90]
N_TOP, MIN_BARS, MED_WIN = 45, 30, 30
FEES = {'10bp': 0.001, '20bp': 0.002}
HALVES = {'H1': ('2020-03-01', '2021-12-31'), 'H2': ('2022-01-01', '2023-11-05')}
BENCH = 'BTCUSDT'
N_BOOT, BLOCK, SEED = 2000, 10, 20261224
NB_FRAC = 0.7


def configs():
    return [{'id': f'A_L{L}_{m}_V{v}', 'lookback': L, 'mode': m, 'vol_window': v}
            for L in LOOKBACKS for m in MODES for v in VOLWIN]


def neighbours(cfgs):
    byk = {(c['lookback'], c['mode'], c['vol_window']): c['id'] for c in cfgs}
    nb = {}
    for c in cfgs:
        L, m, v = c['lookback'], c['mode'], c['vol_window']
        i = LOOKBACKS.index(L)
        keys = [(LOOKBACKS[j], m, v) for j in (i - 1, i + 1) if 0 <= j < len(LOOKBACKS)]
        keys += [(L, m, v2) for v2 in VOLWIN if v2 != v]
        nb[c['id']] = [byk[k] for k in keys]
    return nb


def grid_doc():
    cfgs = configs()
    return {
        'family': 'A time-series momentum (V26 prereg)',
        'prereg': PREREG,
        'train_span': ['2020-03-01', '2023-11-05'],
        'panel': 'trading_data/cache/v25_train/panel.pkl (O,C,Q,F used; nothing dated after 2023-11-05 is loaded)',
        'universe': 'per day t: names with C and >=30 cumulative bars, ranked by 30-day median Q (rolling, causal), top 45. Stable/index, non-crypto and non-PERPETUAL exclusions are already applied to the panel columns.',
        'signal': 'sign of C[t]/C[t-L]-1 at decision close t. LF: long if positive, else flat. LS: long if positive, short if negative.',
        'sizing': 'inverse volatility: weight proportional to 1/sigma, sigma = std of daily close-to-close simple returns over vol_window days ending at t. LF: long leg sums to 1 (100% gross). LS: long leg sums to +0.5, short leg to -0.5. An empty leg is flat cash.',
        'execution': 'decision at close t, fill at open t+1 (base lag 1), rebalance daily. units = w*E/open. A held name with no open is sold at its last close.',
        'costs': {'fees': 'one-way 10bp and 20bp of traded notional, every trade', 'funding': 'daily sum of 8h prints F[t] x units x open[t]; longs pay when F>0'},
        'delay_test': 'fill at open t+2 (lag 2), same benchmark, both costs',
        'benchmark': 'BTCUSDT buy-and-hold: one entry at fill, same fee and funding model, same lag. LS compares to zero.',
        'halves': {k: list(v) for k, v in HALVES.items()},
        'survival': 'beats benchmark (LF: BTC CAGR; LS: 0) in H1 and in H2 at 10bp and 20bp with lag 1, AND in H1 and H2 at 10bp and 20bp with lag 2, AND at least 70% of grid neighbours also pass this test.',
        'neighbours': 'same mode and vol_window with lookback one step up or down in LOOKBACKS; same mode and lookback with the other vol_window.',
        'bootstrap': {'type': 'circular block', 'block': BLOCK, 'n': N_BOOT, 'seed': SEED,
                      'statistic': 'mean daily excess (LF: vs BTC at 10bp lag 1; LS: raw return), centred, one-sided p'},
        'trial_count': len(cfgs),
        'bonferroni': 'p x (V25 total trial count + 24), computed in run mode',
        'truncation_test': {'config': cfgs[0]['id'], 'cut': '2022-06-30', 'check': 'panel sliced at cut; NAV on every date before the cut must equal the full run'},
        'configs': cfgs,
        'neighbour_map': neighbours(cfgs),
        'freeze': 'at most 2 survivors may be frozen, first in grid order; recorded by run mode, not frozen by this run',
    }


def mode_grid():
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / 'grid.json'
    if p.exists():
        sys.exit(f'refuse: {p} exists')
    p.write_text(json.dumps(grid_doc(), indent=1, ensure_ascii=False), encoding='utf-8')
    print('grid written', len(configs()), 'configs', hashlib.sha256(p.read_bytes()).hexdigest())


def pit_mask(C, Q):
    have = C.notna() & (C.notna().cumsum() >= MIN_BARS)
    med = Q.where(have).rolling(MED_WIN, min_periods=MED_WIN).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    return ((rk <= N_TOP) & med.notna()).to_numpy(bool)


def targets(cfg, C, Q, i0):
    M = pit_mask(C, Q)
    L, V = cfg['lookback'], cfg['vol_window']
    sig = (C / C.shift(L) - 1).to_numpy(float)
    vol = C.pct_change(fill_method=None).rolling(V, min_periods=V).std().to_numpy(float)
    ok = M & np.isfinite(sig) & np.isfinite(vol) & (vol > 0)
    inv = np.where(ok, 1.0 / np.where(ok, vol, 1.0), 0.0)
    lw = np.where(ok & (sig > 0), inv, 0.0)
    sw = np.where(ok & (sig < 0), inv, 0.0)
    ls, ss = lw.sum(1, keepdims=True), sw.sum(1, keepdims=True)
    lnorm = np.divide(lw, ls, out=np.zeros_like(lw), where=ls > 0)
    snorm = np.divide(sw, ss, out=np.zeros_like(sw), where=ss > 0)
    W = lnorm if cfg['mode'] == 'LF' else 0.5 * lnorm - 0.5 * snorm
    W[:i0] = 0.0
    dec = np.zeros(len(C), bool)
    dec[i0:] = True
    return W, dec


def simulate(W, dec, O, C, F, fee, lag, i0):
    T, n = O.shape
    lastC = pd.DataFrame(C).ffill().to_numpy(float)
    q = np.zeros(n)
    cash = 1.0
    nav, cost, fund = np.ones(T), np.zeros(T), np.zeros(T)
    for t in range(i0, T):
        o = O[t]
        okO = np.isfinite(o)
        oz = np.where(okO, o, 0.0)
        if t > 0:
            dead = (q != 0) & ~okO
            if dead.any():
                pl = np.where(dead, q * lastC[t - 1], 0.0)
                c = fee * np.abs(pl).sum()
                cash += pl.sum() - c
                cost[t] += c
                q = np.where(dead, 0.0, q)
        d = t - lag
        if d >= i0 and dec[d]:
            w = np.where(okO, W[d], 0.0)
            E = cash + np.sum(q * oz)
            m = w != 0
            qn = np.zeros(n)
            qn[m] = w[m] * E / o[m]
            c = fee * np.sum(np.abs(qn - q) * oz)
            cash = E - np.sum(qn * oz) - c
            cost[t] += c
            q = qn
        f = np.where(np.isfinite(F[t]), F[t], 0.0)
        fp = np.sum(q * oz * f)
        cash -= fp
        fund[t] = fp
        pc = np.where(np.isfinite(C[t]), C[t], lastC[t])
        nav[t] = cash + np.sum(np.where(q != 0, q * pc, 0.0))
    return nav, cost, fund


def ret(nav, i0):
    x = nav[i0 - 1:]
    return x[1:] / x[:-1] - 1


def cagr(r):
    if len(r) == 0:
        return float('nan')
    g = np.prod(1 + r)
    return -1.0 if g <= 0 else float(g ** (365.0 / len(r)) - 1)


def boot_p(x):
    x = np.asarray(x, float)
    T = len(x)
    xc = x - x.mean()
    rng = np.random.default_rng(SEED)
    nb = -(-T // BLOCK)
    starts = rng.integers(0, T, size=(N_BOOT, nb))
    idx = ((starts[:, :, None] + np.arange(BLOCK)).reshape(N_BOOT, -1)[:, :T]) % T
    means = xc[idx].mean(axis=1)
    return float((means >= x.mean()).mean())


def survive(rec):
    for cost in FEES:
        for ln in ('base', 'delay'):
            for h in HALVES:
                if not rec['costs'][cost][ln][h]['beats']:
                    return False
    return True


def v25_trials():
    tot, parts = 0, {}
    for fam in 'ABCD':
        p = TD / f'cache/v25_train/{fam}/grid.json'
        if p.exists():
            g = json.loads(p.read_text(encoding='utf-8'))
            parts[fam] = int(g.get('trial_count', len(g.get('configs', []))))
            tot += parts[fam]
    return tot, parts


def mode_run():
    gp = OUT / 'grid.json'
    if not gp.exists():
        sys.exit('no grid.json: run mode grid first')
    gsha = hashlib.sha256(gp.read_bytes()).hexdigest()
    grid = json.loads(gp.read_text(encoding='utf-8'))
    cfgs = configs()
    assert grid['configs'] == cfgs, 'grid.json differs from code'
    raw = pickle.load(open(PANEL, 'rb'))
    O, C, Q, F = (raw[k].loc[raw[k].index <= CUT] for k in ('O', 'C', 'Q', 'F'))
    assert O.columns.equals(C.columns) and Q.columns.equals(C.columns) and F.columns.equals(C.columns)
    assert BENCH in C.columns
    dts = C.index
    i0 = int(np.flatnonzero(dts >= ANCHOR)[0])
    Oa, Ca, Fa = O.to_numpy(float), C.to_numpy(float), F.to_numpy(float)
    dts_r = dts[i0:]
    hmask = {h: (dts_r >= pd.Timestamp(a)) & (dts_r <= pd.Timestamp(b)) for h, (a, b) in HALVES.items()}
    years = len(dts_r) / 365.0
    bi = list(C.columns).index(BENCH)
    Wb = np.zeros_like(Ca)
    Wb[i0, bi] = 1.0
    decb = np.zeros(len(dts), bool)
    decb[i0] = True
    bench = {}
    for cost, fee in FEES.items():
        for ln, lag in (('base', 1), ('delay', 2)):
            nav, _, _ = simulate(Wb, decb, Oa, Ca, Fa, fee, lag, i0)
            bench[(cost, ln)] = ret(nav, i0)
    recs = []
    for cfg in cfgs:
        W, dec = targets(cfg, C, Q, i0)
        rec = {'id': cfg['id'], 'lookback': cfg['lookback'], 'mode': cfg['mode'], 'vol_window': cfg['vol_window'], 'costs': {}}
        for cost, fee in FEES.items():
            rec['costs'][cost] = {}
            for ln, lag in (('base', 1), ('delay', 2)):
                nav, cs, fs = simulate(W, dec, Oa, Ca, Fa, fee, lag, i0)
                r = ret(nav, i0)
                rb = bench[(cost, ln)] if cfg['mode'] == 'LF' else np.zeros_like(r)
                e = {'cagr': cagr(r), 'bench_cagr': cagr(rb), 'cost_total_pct': float(cs.sum() * 100),
                     'fund_total_pct': float(fs.sum() * 100)}
                for h in HALVES:
                    s, b = cagr(r[hmask[h]]), (cagr(rb[hmask[h]]) if cfg['mode'] == 'LF' else 0.0)
                    e[h] = {'strat': s, 'bench': b, 'beats': bool(s > b)}
                rec['costs'][cost][ln] = e
                if cost == '10bp' and ln == 'base':
                    rec['_excess'] = (r - rb).tolist()
        recs.append(rec)
    surv = {r['id']: survive(r) for r in recs}
    nbm = grid['neighbour_map']
    n25, parts25 = v25_trials()
    n_total = n25 + len(cfgs)
    for rec in recs:
        nbs = nbm[rec['id']]
        frac = sum(surv[x] for x in nbs) / len(nbs) if nbs else 0.0
        rec['survive_test'] = surv[rec['id']]
        rec['neighbour_survive_frac'] = frac
        rec['survives'] = bool(surv[rec['id']] and frac >= NB_FRAC)
        rec['boot_p'] = boot_p(rec.pop('_excess'))
        rec['bonferroni_p'] = min(1.0, rec['boot_p'] * n_total)
    survivors = [r['id'] for r in recs if r['survives']]
    # truncation test: panel cut at 2022-06-30, NAV before the cut must match the full run
    tc = cfgs[0]
    Wf, df_ = targets(tc, C, Q, i0)
    navf, _, _ = simulate(Wf, df_, Oa, Ca, Fa, FEES['10bp'], 1, i0)
    k = int((dts <= TRUNC).sum())
    Wt, dt_ = targets(tc, C.iloc[:k], Q.iloc[:k], i0)
    navt, _, _ = simulate(Wt, dt_, Oa[:k], Ca[:k], Fa[:k], FEES['10bp'], 1, i0)
    diff = float(np.abs(navf[i0:k] - navt[i0:k]).max())
    trunc = {'config': tc['id'], 'cut': str(TRUNC.date()), 'days_compared': k - i0, 'max_abs_nav_diff': diff, 'pass': bool(diff < 1e-12)}
    out = {'grid_sha256': gsha, 'panel_last_date': str(dts[-1].date()), 'train_days_from_anchor': int(len(dts_r)),
           'v25_trials': n25, 'v25_trials_by_family': parts25, 'n_total_trials': n_total,
           'truncation_test': trunc, 'survivors': survivors,
           'freeze_candidates': survivors[:2], 'configs': recs}
    (OUT / 'results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding='utf-8')
    print('truncation', trunc)
    print('v25_trials', n25, parts25, 'n_total', n_total)
    for r in recs:
        print(r['id'], 'surv_test', r['survive_test'], 'nb_frac', round(r['neighbour_survive_frac'], 2),
              'SURVIVES', r['survives'], 'p', round(r['boot_p'], 4), 'bonf', round(r['bonferroni_p'], 4))
    print('survivors', survivors)


if __name__ == '__main__':
    {'grid': mode_grid, 'run': mode_run}[sys.argv[1]]()
