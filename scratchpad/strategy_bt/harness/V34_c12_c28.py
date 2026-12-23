#!/usr/bin/env python3
"""V34: PIT TRAIN retest of C12-08 (CR-DISP-SHARPE-LS lb30 disp0.4) and C28-06 (CR-SPOT-SHARPE-DUALMOM lb21 tv0.22).
Prereg docs/research/V34_PREREG_c12_c28_pit.md. Reads only v25/v26 panels (end 2023-11-05) and frozen harness code."""
import hashlib, json, os, sys, types
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
HARN = REPO / 'scratchpad/strategy_bt/harness'
sys.path.insert(0, str(HARN))
import hx_coin as H            # frozen simulate_weights
import plugins_coin as PC      # frozen helpers and original c12
import plugins_coin_r3 as PR   # frozen original c28

TD = Path(os.environ['TRADING_DATA_DIR'])
P25 = TD / 'cache/v25_train/panel.pkl'
P26 = TD / 'cache/v26_train/C/panel.pkl'
OUT = TD / 'cache/v34_train'
PREREG = REPO / 'docs/research/V34_PREREG_c12_c28_pit.md'
LAST = pd.Timestamp('2023-11-05')
START = pd.Timestamp('2020-03-01')
H1END = pd.Timestamp('2021-12-31')
H2START = pd.Timestamp('2022-01-01')
N_TOP, MED_WIN, STEP = 45, 30, 5
FEES = {'10bp': 0.0010, '20bp': 0.0020}
LAGS = (1, 2)
RULES = {
    'C12-08': dict(kind='c12', long_only=False, centre=(30, 0.4),
                   nb=[(21, 0.4), (45, 0.4), (30, 0.0), (30, 0.6)]),
    'C28-06': dict(kind='c28', long_only=True, centre=(21, 0.22),
                   nb=[(14, 0.22), (30, 0.22), (21, 0.15), (21, 0.30)]),
}


def c12_pit(Craw, elig, lb, disp_pct):
    """Copy of plugins_coin.c12_disp_sharpe_ls; only change: scores and dispersion use eligible names."""
    r = PC._simple_returns(Craw)
    mu = np.where(elig, PC._rolling_mean(r, lb), np.nan)
    sd = np.where(elig, PC._rolling_std(r, lb), np.nan)
    sharpe = np.where(np.isfinite(sd) & (sd > 0), mu / sd, np.nan)
    T, N = Craw.shape
    with np.errstate(invalid='ignore'):
        valid_cnt = np.isfinite(mu).sum(axis=1)
        disp = np.full(T, np.nan, dtype=float)
        ok = valid_cnt >= 2
        if ok.any():
            disp[ok] = np.nanstd(mu[ok], axis=1)
    thr = (pd.Series(disp).rolling(60, min_periods=60).quantile(disp_pct).to_numpy(dtype=float)
           if disp_pct > 0 else np.full(T, -1.0))
    W = np.zeros((T, N), dtype=float)
    for d in range(T):
        if np.isfinite(disp[d]) and np.isfinite(thr[d]) and disp[d] >= thr[d]:
            W[d] = PC._dollar_neutral_ls(sharpe[d], 3, None)
    return W


def c28_pit(Craw, elig, lb, target_vol, k=3):
    """Copy of plugins_coin_r3._sharpe_dualmom_vt(k=3); only change: scores use eligible names."""
    r = PC._simple_returns(Craw)
    mu = PC._rolling_mean(r, lb)
    sd = PC._rolling_std(r, lb)
    sharpe = np.where(elig & np.isfinite(sd) & (sd > 0), mu / sd, np.nan)
    rv = PC._rolling_std(r, 20) * np.sqrt(365.0)
    T, N = Craw.shape
    W = np.zeros((T, N), dtype=float)
    for d in range(T):
        valid = [i for i in range(N) if np.isfinite(sharpe[d, i]) and np.isfinite(rv[d, i]) and rv[d, i] > 0 and sharpe[d, i] > 0]
        if not valid:
            continue
        valid.sort(key=lambda i: (-sharpe[d, i], i))
        for i in valid[:k]:
            W[d, i] = min(1.0 / k, (target_vol / rv[d, i]) / k)
        s = W[d].sum()
        if s > 1.0:
            W[d] /= s
    return W


def weights(kind, lb, par, Craw, elig):
    return c12_pit(Craw, elig, lb, par) if kind == 'c12' else c28_pit(Craw, elig, lb, par)


def self_test():
    rng = np.random.default_rng(7)
    T, N = 400, 12
    C = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, (T, N)), axis=0))
    sf = types.SimpleNamespace(closes=C)
    days = np.arange(T)
    elig = np.ones((T, N), bool)
    for lb, disp in [(30, 0.4), (14, 0.0), (45, 0.6)]:
        a = PC.c12_disp_sharpe_ls(sf, days, lb, disp)
        b = c12_pit(C, elig, lb, disp)
        assert np.allclose(a, b, rtol=0, atol=1e-12), ('c12 copy mismatch', lb, disp)
        assert np.abs(a).sum() > 0, 'c12 self-test has no positions'
    for lb, tv in [(21, 0.22), (14, 0.15)]:
        a = PR.c28_spot_sharpe_dualmom_vt(sf, days, lb, tv)
        b = c28_pit(C, elig, lb, tv)
        assert np.allclose(a, b, rtol=0, atol=1e-12), ('c28 copy mismatch', lb, tv)
        assert a.sum() > 0, 'c28 self-test has no positions'
    print('SELFTEST OK', flush=True)


def universe(C, Q):
    """Same rule as V25_C.universe: top 45 by 30-day median quote volume, delisted names drop out."""
    have = C.notna() & (C.notna().cumsum() >= 30)
    med = Q.where(have).rolling(MED_WIN, min_periods=MED_WIN).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    return ((rk <= N_TOP) & med.notna()).to_numpy(bool)


def load():
    p25 = pd.read_pickle(P25)
    p26 = pd.read_pickle(P26)
    assert p26['last'] == '2023-11-05', p26['last']
    mx25 = max(p25[k].index.max() for k in ('O', 'C', 'Q', 'F'))
    assert mx25 <= LAST, mx25
    naive = lambda ix: ix.tz_localize(None) if getattr(ix, 'tz', None) is not None else ix
    mx26 = max([naive(f.index).max() for f in p26['F'].values()] + [naive(p26['member'].index).max()])
    assert mx26 <= LAST, mx26
    cal = p25['C'].index
    assert cal.max() <= LAST
    assert (np.diff(cal.values).astype('timedelta64[D]').astype(int) == 1).all(), 'calendar not daily'
    print('panel max dates v25', mx25.date(), 'v26', mx26.date(), 'cal', cal.min().date(), cal.max().date(), len(cal), flush=True)
    cols = list(p25['C'].columns)
    cset = set(cols)
    C_df = p25['C'].reindex(index=cal, columns=cols)
    Craw = C_df.to_numpy(float)
    Oraw = p25['O'].reindex(index=cal, columns=cols).to_numpy(float)
    Cff = C_df.ffill().to_numpy(float)
    Of = np.where(np.isfinite(Oraw), Oraw, Cff)
    Of = np.where(np.isfinite(Of), Of, 1.0)
    Cs = np.where(np.isfinite(Cff), Cff, 1.0)
    M = universe(C_df, p25['Q'].reindex(index=cal, columns=cols))
    elig = M & np.isfinite(Craw)
    # cross-check against the V26 PIT membership (keys are base names)
    m26 = p26['member'].rename(columns=lambda s: s if s in cset else s + 'USDT')
    m26.index = naive(m26.index)
    unmapped = [c for c in m26.columns if c not in cset]
    m26 = m26.reindex(index=cal, columns=cols).fillna(False).astype(bool).to_numpy()
    agree = float((m26 == M).mean())
    assert M.sum(axis=1).max() <= N_TOP
    Fd = p25['F'].reindex(index=cal, columns=cols).to_numpy(float)
    fund_missing = int((np.isnan(Fd) & elig).sum())
    Fd = np.nan_to_num(Fd, nan=0.0)
    SET = np.zeros((len(cal), 3, len(cols)))
    SET[:, 1, :] = Fd * Of
    bi = cols.index('BTCUSDT')
    info = dict(panel_max_v25=str(mx25.date()), panel_max_v26=str(mx26.date()), cal_start=str(cal.min().date()),
                n_symbols=len(cols), universe_mean=float(M.sum(axis=1).mean()), universe_min=int(M.sum(axis=1).min()),
                universe_max=int(M.sum(axis=1).max()), v26_member_agreement=agree, v26_unmapped_keys=len(unmapped),
                funding_missing_on_eligible=fund_missing)
    return dict(cal=cal, cols=cols, Craw=Craw, Of=Of, Cs=Cs, SET=SET, elig=elig, bi=bi, info=info)


def sim(W, s0, offset, fee, lag, long_only, D):
    days = np.arange(offset, W.shape[0] - s0, STEP)
    targets = W[s0:][days]
    panel = types.SimpleNamespace(opens=D['Of'][s0:], closes=D['Cs'][s0:], settlements=D['SET'][s0:])
    res, _, _ = H.simulate_weights(panel, days, targets, fee, lag, long_only)
    return res


def stats(res, n, k2):
    if res.failed or len(res.nav) != n:
        return dict(ok=False, net=-1.0, h1=-1.0, h2=-1.0)
    S = np.r_[1.0, np.asarray(res.nav, float)]
    assert np.isfinite(S).all() and len(S) == n + 1, 'nav check'
    return dict(ok=True, net=float(S[-1] - 1), h1=float(S[k2] - 1), h2=float(S[-1] / S[k2] - 1),
                mdd=float((1 - S / np.maximum.accumulate(S)).max()), trades=len(res.trades),
                max_concurrent=int(res.max_concurrent))


def btc_stats(D, s0, k2):
    bo = D['Of'][s0:, D['bi']]
    bc = D['Cs'][s0:, D['bi']]
    return dict(net=float(bc[-1] / bo[0] - 1), h1=float(bo[k2] / bo[0] - 1), h2=float(bc[-1] / bo[k2] - 1))


def avg(xs, key):
    return float(np.mean([x[key] for x in xs]))


def run_cell(W, long_only, fee, lag, D, s0, k2, btc):
    runs = []
    for off in range(STEP):
        res = sim(W, s0, off, fee, lag, long_only, D)
        st = stats(res, len(D['cal']) - s0, k2)
        st['offset'] = off
        st['A_h1'] = 0.5 * btc['h1'] + 0.5 * st['h1']
        st['A_h2'] = 0.5 * btc['h2'] + 0.5 * st['h2']
        runs.append(st)
    summ = {k: avg(runs, k) for k in ('net', 'h1', 'h2', 'A_h1', 'A_h2', 'mdd')}
    summ['ok_all_offsets'] = all(r['ok'] for r in runs)
    summ['per_offset_net'] = [r['net'] for r in runs]
    summ['trades_mean'] = avg(runs, 'trades') if summ['ok_all_offsets'] else None
    return summ, runs


def main():
    self_test()
    D = load()
    cal = D['cal']
    s0 = int(np.flatnonzero(cal == START)[0])
    assert cal[s0 - 1] == cal[0] or s0 > 0
    sim_dates = cal[s0:]
    assert sim_dates[-1] == LAST and sim_dates[0] == START
    k2 = int(np.flatnonzero(sim_dates == H2START)[0])
    assert sim_dates[k2 - 1] == H1END
    btc = btc_stats(D, s0, k2)
    prereg_sha = hashlib.sha256(PREREG.read_bytes()).hexdigest()
    out = dict(prereg='docs/research/V34_PREREG_c12_c28_pit.md', prereg_sha256=prereg_sha,
               source_sha256={f: hashlib.sha256((HARN / f).read_bytes()).hexdigest()
                              for f in ('hx_coin.py', 'plugins_coin.py', 'plugins_coin_r3.py')},
               info=D['info'], benchmark_btc=btc, label='TRAIN_ONLY_NOT_G', rules={})
    print('INFO', json.dumps(D['info']), flush=True)
    print('BTC', btc, flush=True)
    for name, R in RULES.items():
        cells = {'centre': R['centre']}
        cells.update({f'n{j + 1}': nb for j, nb in enumerate(R['nb'])})
        cres = {}
        for cname, par in cells.items():
            lb, p = par
            W = weights(R['kind'], lb, p, D['Craw'], D['elig'])
            W_active = float((np.abs(W[s0:]).sum(axis=1) > 0).mean())
            combos = [(f, l) for f in FEES for l in LAGS] if cname == 'centre' else [('10bp', 1)]
            cres[cname] = dict(par=[lb, p], active_day_frac=W_active, fills={})
            for f, l in combos:
                summ, runs = run_cell(W, R['long_only'], FEES[f], l, D, s0, k2, btc)
                cres[cname]['fills'][f'{f}_lag{l}'] = summ
                print(name, cname, (lb, p), f, 'lag', l, {k: round(v, 4) for k, v in summ.items() if isinstance(v, float)}, flush=True)
        cen = cres['centre']['fills']
        nbk = [f'n{j + 1}' for j in range(len(R['nb']))]
        base = cen['10bp_lag1']['net']
        frac = float(np.mean([cres[n]['fills']['10bp_lag1']['net'] >= 0.5 * base for n in nbk])) if base > 0 else 0.0
        ok20 = [cen[f'20bp_lag{l}'] for l in LAGS]
        checks = {
            'P1_net_positive_each_half_20bp_both_fills': all(x['ok_all_offsets'] and x['h1'] > 0 and x['h2'] > 0 for x in ok20),
            'P2_original_benchmark_BTC_plus_half_sleeve_20bp_both_fills': all(x['ok_all_offsets'] and x['h1'] > x['A_h1'] and x['h2'] > x['A_h2'] for x in ok20),
            'P3_beats_BTC_hold_each_half_20bp_both_fills': all(x['ok_all_offsets'] and x['h1'] > btc['h1'] and x['h2'] > btc['h2'] for x in ok20),
            'P4_flatness_base_10bp_lag1': bool(base > 0 and frac >= 0.7),
        }
        out['rules'][name] = dict(cells=cres, flatness_fraction=frac, base_10bp_lag1_net=base, checks=checks,
                                  verdict='PASS' if all(checks.values()) else 'FAIL',
                                  failed=[k for k, v in checks.items() if not v])
        print('VERDICT', name, out['rules'][name]['verdict'], 'failed', out['rules'][name]['failed'], 'frac', frac, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('written', OUT / 'results.json', flush=True)


if __name__ == '__main__':
    main()
