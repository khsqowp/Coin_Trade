#!/usr/bin/env python3
"""V28 forward power: months of forward days needed by the frozen F4-F16 records.

Noise source: trading_data/cache/v25_train/panel.pkl only (daily C, Q, F; 2020-01-01..2023-11-05).
Noise sample: 2020-08-01..2023-11-05. No later data is loaded. US data is not used (all candidates are crypto).
Model: proxy daily streams, demeaned gross (zero expected gross return), plus edge/365 on the candidate's
alpha stream, minus (bp/1e4) * turnover. BTC hold benchmark has zero drift. Moving-block bootstrap, block 30 days,
paired across streams. Proxies are nearest stand-ins (see V28_FORWARD_POWER.md); the scorers' own rules are
reproduced only in their decision logic, not their exact data.
Usage: safe_run --mem 4G .venv/bin/python -X utf8 scratchpad/strategy_bt/harness/V28_power.py [--selfcheck]
"""
import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd

TD = Path(os.environ['TRADING_DATA_DIR'])
PANEL = TD / 'cache/v25_train/panel.pkl'
TRAIN_END = pd.Timestamp('2023-11-05')
SAMPLE_START = pd.Timestamp('2020-08-01')
EDGES = (0.0, 0.10, 0.20, 0.40)
BLOCK, P, NMAX, SEED = 30, 1000, 1830, 28
DPM = 30.44          # days per month
WIN = 373            # 2026-12-24 .. 2027-12-31 inclusive
Z05, Z80 = 1.6448536, 0.8416212
EXCL = {'USDC', 'FDUSD', 'TUSD', 'BUSD', 'DAI', 'USDP', 'EUR', 'GBP', 'XAU', 'XAG', 'BTCDOM', 'DEFI', 'BZ', 'CL', 'NATGAS'}


def stats_full(r):
    """Total return and max drawdown (negative) for every prefix length at once. Path starts at 1.0."""
    path = np.cumprod(1.0 + np.maximum(r, -0.99), axis=1)
    peak = np.maximum.accumulate(np.maximum(path, 1.0), axis=1)
    dd = path / peak - 1.0
    return path - 1.0, np.minimum.accumulate(dd, axis=1)


def bt(R, W, lag):
    """Position at day s is W[s-lag] (weight set at close s-lag earns the return of day s)."""
    pos = np.zeros_like(W)
    pos[lag:] = W[:-lag]
    prev = np.vstack([np.zeros((1, W.shape[1])), pos[:-1]])
    return (pos * R).sum(1), np.abs(pos - prev).sum(1), pos


def rotation(score, U, Cv, K, R, guard=False, scale=None):
    """Target weights set at close t. Long top K (+0.5/K each), short bottom K (-0.5/K each), rebalance when t % R == 0.
    guard: a short whose close reaches 2x its entry is set to 0 until the next rebalance (F13)."""
    T, n = score.shape
    W = np.zeros((T, n))
    w = np.zeros(n)
    entry = np.full(n, np.nan)
    closed = np.zeros(n, bool)
    for t in range(T):
        if guard:
            trig = (w < 0) & ~closed & (Cv[t] >= 2 * entry)
            if trig.any():
                w = np.where(trig, 0.0, w)
                closed |= trig
        if t % R == 0:
            idx = np.flatnonzero(U[t] & np.isfinite(score[t]))
            if idx.size >= 2 * K:
                o = idx[np.argsort(score[t, idx], kind='stable')]
                new = np.zeros(n)
                new[o[-K:]] = 0.5 / K * (scale[t] if scale is not None else 1.0)
                new[o[:K]] = -0.5 / K
                w, entry, closed = new, Cv[t].copy(), np.zeros(n, bool)
        W[t] = w
    return W


def pit_top(C, Q, okn, n_top, min_bars):
    have = C.notna() & (C.notna().cumsum() >= min_bars)
    med = Q.where(have).rolling(30, min_periods=30).median().where(have)
    med = med.where(np.broadcast_to(okn, C.shape))
    rk = med.rank(axis=1, ascending=False, method='first')
    return ((rk <= n_top) & med.notna()).to_numpy()


def selfcheck():
    r = np.array([[0.1, -0.5]])
    tot, mdd = stats_full(r)
    assert np.allclose(tot, [[0.1, -0.45]]) and np.allclose(mdd, [[0.0, -0.5]]), (tot, mdd)
    W = np.arange(1, 11, dtype=float).reshape(10, 1) * np.ones((1, 2))
    _, _, pos = bt(np.zeros((10, 2)), W, 2)
    assert np.array_equal(pos[2:], W[:-2]) and not pos[:2].any(), 'lag-2 position check'
    rng = np.random.default_rng(1)
    N, mu, sd = 56, 0.01, 0.03            # analytic N for 80% power, one-sided 5%: ((Z05+Z80)*sd/mu)^2 = 55.6
    x = rng.normal(mu, sd, size=(20000, N))
    rate = np.mean(x.mean(1) * np.sqrt(N) / sd > Z05)
    assert 0.77 <= rate <= 0.83, f'iid 5%-test power {rate:.3f} not near 0.80'
    Cv = np.ones((60, 2))
    Cv[:, 0] = 1.02 ** np.arange(60)
    Cv[:, 1] = 1.0
    sc = np.zeros((60, 2))
    sc[:, 0], sc[:, 1] = -1.0, 1.0      # name 0 is the short leg
    W = rotation(sc, np.ones((60, 2), bool), Cv, 1, 100, guard=True)
    assert W[0, 0] == -0.5 and W[35, 0] == -0.5 and W[36, 0] == 0.0 and W[59, 0] == 0.0, 'short guard'
    print(f'SELFCHECK PASS: lag, stats, iid 5%-test power {rate:.3f}, guard', flush=True)


def load():
    p = pd.read_pickle(PANEL)
    C, Q, F = (p[k].astype(float) for k in ('C', 'Q', 'F'))
    assert C.index.max() <= TRAIN_END, 'panel reaches past the train end'
    okn = np.array([c.endswith('USDT') and c[:-4] not in EXCL for c in C.columns])
    return C, Q, F, okn


def build_base(C, Q, F, okn):
    """Full-length (gross, turnover) per proxy. Returns dict name -> (gross, turnover)."""
    Cv = C.to_numpy(float)
    T, n = Cv.shape
    cols = list(C.columns)
    bi = cols.index('BTCUSDT')
    R = C.pct_change(fill_method=None).fillna(0.0).to_numpy(float)
    btc, bc = R[:, bi], Cv[:, bi]
    sig = [bc > pd.Series(bc).rolling(k).mean().to_numpy() for k in (50, 100, 200)]
    sig.append(bc > np.r_[np.full(30, np.nan), bc[:-30]])
    share = np.stack(sig).mean(0)                      # F4 share of signals on
    base = {'btc': (btc, np.zeros(T))}
    W4 = np.zeros((T, n))
    W4[:, bi] = share
    base['f4'] = bt(R, W4, 2)[:2]
    sc14 = np.full((T, n), np.nan)
    sc14[14:] = Cv[14:] / Cv[:-14] - 1
    U45 = pit_top(C, Q, okn, 45, 30)
    U30 = pit_top(C, Q, okn, 30, 30)
    U30a = pit_top(C, Q, okn & (np.array(cols) != 'BTCUSDT'), 30, 90)
    base['s8'] = bt(R, rotation(sc14, U45, Cv, 8, 3), 1)[:2]
    base['g8'] = bt(R, rotation(sc14, U45, Cv, 8, 3, guard=True), 1)[:2]
    base['s12'] = bt(R, rotation(sc14, U45, Cv, 12, 2), 1)[:2]
    base['l8'] = bt(R, rotation(sc14, U45, Cv, 8, 3, scale=share), 1)[:2]
    first = np.r_[True, C.index.to_period('M')[1:] != C.index.to_period('M')[:-1]]
    Wa = np.zeros((T, n))
    w = np.zeros(n)
    for t in range(T):
        if first[t]:
            w = np.zeros(n)
            idx = np.flatnonzero(U30a[t])
            if idx.size:
                w[idx] = -0.5 / idx.size
        Wa[t] = w
    base['a11'] = bt(R, Wa, 1)[:2]
    Fv = F.to_numpy(float)
    assert np.nanmedian(np.abs(Fv)) < 0.01, 'funding units'
    base['f9'] = bt(R - np.nan_to_num(Fv), rotation(-Fv, U30, Cv, 10, 2), 1)[:2]
    sh2 = np.r_[0.0, 0.0, share[:-2]]
    base['c15b'] = (0.5 * sh2 * btc, 0.5 * np.abs(np.diff(sh2, prepend=0.0)))
    return base


def cand_streams(ix, E, dmv, tv):
    """Named candidate streams for index array ix (paths x days). Edge E is annual gross alpha on the alpha stream."""
    def net(k, bp, alpha=True):
        return dmv[k][ix] + (E / 365 if alpha else 0.0) - bp / 1e4 * tv[k][ix]
    return {'B': dmv['btc'][ix], 'F4': net('f4', 20), 'F9_6': net('f9', 6), 'F9_12': net('f9', 12),
            'A11': net('a11', 10), 'S8_10': net('s8', 10), 'S8_12': net('s8', 12), 'S8_20': net('s8', 20),
            'G8_10': net('g8', 10), 'G8_20': net('g8', 20), 'S12_10': net('s12', 10), 'S12_20': net('s12', 20),
            'L8_10': net('l8', 10), 'L8_20': net('l8', 20),
            'C15_10': net('c15b', 10, False), 'C15_20': net('c15b', 20, False)}


CANDS = ['F4', 'F9', 'F10', 'F11', 'F12', 'F13', 'F14', 'F15', 'F16']


def primary(name, s):
    """(candidate stream, benchmark stream) used for the analytic one-sided 5% mean test."""
    z = np.zeros_like(s['B'])
    return {'F4': (s['F4'], s['B']), 'F9': (s['F9_6'], z), 'F10': (s['B'] + 0.5 * s['S8_12'], s['B']),
            'F11': (s['B'] + s['A11'], s['B']), 'F12': (s['S8_10'], s['B']), 'F13': (s['G8_10'], s['B']),
            'F14': (s['S12_10'], s['B']), 'F15': (s['C15_10'] + 0.5 * s['S8_10'], s['B']),
            'F16': (0.5 * s['B'] + 0.5 * s['L8_10'], s['B'])}[name]


def rule_pass(name, s):
    S = stats_full
    tB, mB = S(s['B'])
    if name == 'F4':
        tc, mc = S(s['F4'])
        return (mB < -0.40) & (np.abs(mc) <= np.abs(mB) - 0.15) & ((1 + tc) >= 0.75 * (1 + tB))
    if name == 'F9':
        return (S(s['F9_6'])[0] > 0) & (S(s['F9_12'])[0] > 0)
    if name == 'F10':
        tp, mp = S(s['B'] + 0.5 * s['S8_12'])
        return (tp > tB) & (np.abs(mp) <= np.abs(mB))
    if name == 'F11':
        tc, mc = S(s['B'] + s['A11'])
        return (tc > tB) & (np.abs(mc) <= np.abs(mB))
    if name in ('F12', 'F13', 'F14'):
        pre = {'F12': 'S8', 'F13': 'G8', 'F14': 'S12'}[name]
        ok = None
        for bp in ('10', '20'):
            t_s = S(s[f'{pre}_{bp}'])[0]
            t_mix = S(s['B'] + 0.5 * s[f'{pre}_{bp}'])[0]
            c = (t_s > 0) & (t_mix >= tB)
            if name == 'F13':
                c &= np.abs(S(s[f'G8_{bp}'])[1]) < np.abs(S(s[f'S8_{bp}'])[1])
            ok = c if ok is None else ok & c
        return ok
    if name == 'F15':
        ok = None
        for bp in ('10', '20'):
            tc, mc = S(s[f'C15_{bp}'] + 0.5 * s[f'S8_{bp}'])
            c = (tc > tB) & (np.abs(mc) < np.abs(mB))
            ok = c if ok is None else ok & c
        return ok
    if name == 'F16':
        ok = None
        for bp in ('10', '20'):
            tc, mc = S(0.5 * s['B'] + 0.5 * s[f'L8_{bp}'])
            c = (tc > tB) & (np.abs(mc) < np.abs(mB))
            ok = c if ok is None else ok & c
        return ok
    raise KeyError(name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--selfcheck', action='store_true')
    ap.parse_args()
    selfcheck()
    C, Q, F, okn = load()
    base = build_base(C, Q, F, okn)
    s0 = int(np.flatnonzero(C.index >= SAMPLE_START)[0])
    assert C.index[-1] == TRAIN_END
    Ts = len(C.index) - s0
    dmv = {k: g[s0:] - g[s0:].mean() for k, (g, _) in base.items()}
    tv = {k: t[s0:] for k, (_, t) in base.items()}
    assert all(abs(v.mean()) < 1e-12 for v in dmv.values()), 'demeaning'
    rng = np.random.default_rng(SEED)
    nb = -(-NMAX // BLOCK)
    st = rng.integers(0, Ts - BLOCK + 1, size=(P, nb))
    idx = (st[:, :, None] + np.arange(BLOCK)).reshape(P, nb * BLOCK)[:, :NMAX]
    print(f'sample {C.index[s0].date()}..{TRAIN_END.date()} days={Ts}  paths={P} block={BLOCK} NMAX={NMAX}', flush=True)
    btc_ann = dmv['btc'].std() * np.sqrt(365)
    print(f'BTC daily-return ann. vol in sample {btc_ann:.3f}', flush=True)
    for k in ('btc', 'f4', 's8', 'g8', 's12', 'l8', 'a11', 'f9', 'c15b'):
        print(f'  {k:6s} gross ann.vol {dmv[k].std()*np.sqrt(365):.3f}  zero-edge geometric drag/yr '
              f'{-0.5*dmv[k].var()*365:.3f}  turnover/day {tv[k].mean():.3f}', flush=True)
    ref = cand_streams(np.arange(Ts)[None, :], 0.0, dmv, tv)
    sd_ex = {}
    for name in CANDS:
        c, b = primary(name, ref)
        sd_ex[name] = float(np.std(c - b))
    print('---', flush=True)
    rows = {}
    for E in EDGES:
        s = cand_streams(idx, E, dmv, tv)
        for name in CANDS:
            pf = rule_pass(name, s)
            rows.setdefault(name, {})[E] = pf.mean(0)
        if E == 0.0:
            tB, mB = stats_full(s['B'])
            p_dd = float(np.mean(mB[:, WIN - 1] < -0.40))
        del s
    print(f'P(BTC window MDD < -40%) at window {WIN}d, zero edge: {p_dd:.3f}', flush=True)
    for name in CANDS:
        line = [name]
        for E in EDGES:
            p = rows[name][E]
            ok = np.flatnonzero(p >= 0.8)
            m = (ok[0] + 1) / DPM if ok.size else float('nan')
            line.append(f'E{int(E*100):02d}: N80={m:5.1f}mo' if ok.size else f'E{int(E*100):02d}: >60mo')
        line.append(f'false@window={rows[name][0.0][WIN-1]:.3f}')
        line.append(f'pow@window E20={rows[name][0.2][WIN-1]:.3f} E40={rows[name][0.4][WIN-1]:.3f}')
        if sd_ex[name] > 0:
            ana = [((Z05 + Z80) * sd_ex[name] / (E / 365)) ** 2 / DPM if E > 0 else float('inf') for E in EDGES[1:]]
            line.append('ideal5%mean-test mo: ' + ' '.join(f'{a:.1f}' for a in ana))
        print(' | '.join(line), flush=True)


if __name__ == '__main__':
    main()
