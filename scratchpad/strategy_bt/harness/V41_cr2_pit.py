"""V41: PIT retest of 13 remaining CR2 factors (TRAIN only).
Prereg: docs/research/V41_PREREG_cr2_pit.md. Nothing on or after 2023-11-06 is loaded."""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
HARNESS = REPO / 'scratchpad/strategy_bt/harness'
sys.path.insert(0, str(HARNESS))
sys.path.insert(0, str(REPO))
import CR2_factors as CF  # frozen residual() and portfolio()
import ROT_orderlevel as RO  # non-crypto exclusion, as V25/V33
import V33_funding2d as V33  # loading, PIT membership, accounting, stats, BTC hold

TD = REPO / 'trading_data'  # same location as TRADING_DATA_DIR on this server
OUT_DIR = TD / 'cache/v41_train'
START, END = V33.START, V33.END
H1, H2 = V33.H1, V33.H2
BTC = V33.BTC
TR = pd.Timestamp('2022-06-30')
FACTORS = ['mom07', 'mom14', 'mom28', 'rev03', 'low_vol', 'low_beta', 'liquidity', 'high52w',
           'volume_surge', 'idio_vol', 'skew', 'max_day', 'downside']
EXCLUDED = {'funding': 'V33 done', 'drawdown': 'V33 done', 'basis': 'no spot input in mandated panels',
            'premium': 'no premium input in mandated panels', 'oi_change': 'no open-interest input in mandated panels'}
SCHEDULES = {'2d': 2, '7d': 7}
MODES = ('long', 'neutral')
SCEN = {'base': (0.0006, 1), 'fee12': (0.0012, 1), 'delay': (0.0006, 2), 'stress': (0.0012, 2)}
N_CELLS = len(FACTORS) * len(SCHEDULES) * len(MODES)
BONF_P = 0.05 / N_CELLS


def build_high(C, v26):
    cols = {}
    for c in C.columns:
        f = v26['F'].get(c[:-4])
        if f is None:
            cols[c] = pd.Series(np.nan, index=C.index)
            continue
        h = f['High'].copy()
        h.index = h.index.tz_localize(None)
        h = h[~h.index.duplicated()].sort_index()
        cols[c] = h.reindex(C.index)
    return pd.DataFrame(cols, index=C.index)


def availability(C, Q, member):
    qq = Q.where(Q > 0)
    ok = C.notna() & (qq.rolling(7).count() >= 6)
    ok[BTC] = False
    return ok & member


def raw_inputs(C, Q, High):
    """Same formulas as CR2_factors.factors for the 13 factors that have their inputs."""
    qq = Q.where(Q > 0)
    ret = np.log(C).diff()
    btc = ret[BTC]
    beta = ret.rolling(28).cov(btc).div(btc.rolling(28).var(), axis=0)
    idio = ret - beta.shift(1).mul(btc, axis=0)
    vol = ret.rolling(21).std()
    liq = np.log(qq).rolling(21).median()
    raw = {
        'mom07': (idio.rolling(7).sum(), (vol, liq)),
        'mom14': (idio.rolling(14).sum(), (vol, liq)),
        'mom28': (idio.rolling(28).sum(), (vol, liq)),
        'rev03': (-idio.rolling(3).sum(), (vol, liq)),
        'low_vol': (-vol, (beta, liq)),
        'low_beta': (-beta, (vol, liq)),
        'liquidity': (liq, (vol, beta)),
        'high52w': (C / High.rolling(364).max(), (vol, liq)),
        'volume_surge': (np.log(qq).rolling(3).mean() - liq.shift(3), (vol, liq)),
        'idio_vol': (-idio.rolling(21).std(), (vol, liq)),
        'skew': (-idio.rolling(21).skew(), (vol, liq)),
        'max_day': (-idio.rolling(21).max(), (vol, liq)),
        'downside': (-ret.clip(upper=0).pow(2).rolling(21).mean(), (vol, liq)),
    }
    return {f: raw[f] for f in FACTORS}, beta


def weights_for(raw, beta, avail):
    av = avail.to_numpy(bool)
    beta = np.asarray(beta, dtype=float)
    out = {}
    for f, (val, ctrls) in raw.items():
        score = CF.residual(val.where(avail), tuple(c.where(avail) for c in ctrls))
        for m in MODES:
            out[(f, m)] = CF.portfolio(score, beta, av, m)
    return out


def benchmark(mode, Ov, Cv, bcol, s0, T, dates):
    if mode == 'neutral':
        return {s: {'full': 0.0, 'H1': 0.0, 'H2': 0.0} for s in SCEN}
    i_h1e = int(dates.get_loc(H1[1]))
    i_h2s = int(dates.get_loc(H2[0]))
    out = {}
    for s, (fee, lag) in SCEN.items():
        out[s] = {'full': V33.btc_hold(Ov, Cv, bcol, s0 + lag, T - 1, fee),
                  'H1': V33.btc_hold(Ov, Cv, bcol, s0 + lag, i_h1e, fee),
                  'H2': V33.btc_hold(Ov, Cv, bcol, i_h2s + lag, T - 1, fee)}
    return out


def judge(res, bench):
    screen = all(res[s]['H1']['net'] > 0 and res[s]['H2']['net'] > 0 for s in SCEN)
    beats = (res['base']['full']['net'] > bench['base']['full']
             and all(res['base'][h]['net'] > bench['base'][h] for h in ('H1', 'H2')))
    stress_ok = res['stress']['full']['sharpe'] > 0
    r = res['base']['_rets']
    sd = float(r.std(ddof=1))
    t = float(r.mean() / (sd / math.sqrt(len(r)))) if sd > 0 else 0.0
    p = 0.5 * math.erfc(t / math.sqrt(2))
    return {'SCREEN': bool(screen), 'PASS': bool(screen and beats and stress_ok),
            'beats_benchmark_base': bool(beats), 'stress_sharpe_positive': bool(stress_ok),
            'BONF': bool(r.mean() > 0 and p < BONF_P), 'p_one_sided_base': p, 't_base': t}


def truncation_check(raw, beta, avail, member, C, Q, High, excl):
    """Recompute everything on inputs cut at TR; rows up to TR must match the full run exactly."""
    k = int(C.index.get_loc(TR)) + 1
    Ct, Qt, Ht = C.loc[:TR], Q.loc[:TR], High.loc[:TR]
    member_t = V33.pit_members(Qt, excl)
    avail_t = availability(Ct, Qt, member_t)
    raw_t, beta_t = raw_inputs(Ct, Qt, Ht)
    W_t = weights_for(raw_t, beta_t, avail_t)
    W_f = weights_for(raw, beta, avail)
    bad = []
    if not np.array_equal(member.iloc[:k].to_numpy(), member_t.to_numpy()):
        bad.append('member')
    if not np.array_equal(avail.iloc[:k].to_numpy(), avail_t.to_numpy()):
        bad.append('avail')
    if not np.allclose(beta.to_numpy(float)[:k], beta_t.to_numpy(float), atol=1e-10, rtol=0, equal_nan=True):
        bad.append('beta')
    for f in FACTORS:
        if not np.allclose(raw[f][0].iloc[:k].to_numpy(float), raw_t[f][0].to_numpy(float),
                           atol=1e-10, rtol=0, equal_nan=True):
            bad.append(f'raw:{f}')
        for m in MODES:
            if not np.array_equal(W_f[(f, m)][:k], W_t[(f, m)]):
                bad.append(f'weights:{f}:{m}')
    return {'TR': str(TR.date()), 'rows_compared': k, 'pass': len(bad) == 0, 'mismatches': bad}


def clean(x):
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return float(x) if math.isfinite(float(x)) else None
    return x


def main():
    frames, v26, maxes = V33.load()
    O, C, Q, F, FO = (frames[k] for k in ('O', 'C', 'Q', 'F', 'FO'))
    dates = C.index
    T = len(dates)
    s0 = int(dates.get_loc(START))
    bcol = list(C.columns).index(BTC)
    excl = {c for c in C.columns if RO.why_excluded(c) is not None}
    member = V33.pit_members(Q, excl)
    High = build_high(C, v26)
    avail = availability(C, Q, member)
    raw, beta_df = raw_inputs(C, Q, High)
    beta = beta_df.to_numpy(float)
    W = weights_for(raw, beta_df, avail)
    Ov, Cv = O.to_numpy(float), C.to_numpy(float)
    Fv = F.where(FO > 0).where(C.notna()).to_numpy(float)
    Cf = C.ffill().to_numpy(float)
    rd = pd.DatetimeIndex(dates[s0 + 1:])
    h1m = (rd >= H1[0]) & (rd <= H1[1])
    h2m = (rd >= H2[0]) & (rd <= H2[1])
    cells = []
    for f in FACTORS:
        for sname, step in SCHEDULES.items():
            sig = list(range(s0, T - 1, step))
            for m in MODES:
                Wm = W[(f, m)]
                res = {}
                for s, (fee, lag) in SCEN.items():
                    rets, st = V33.simulate(Ov, Cv, Fv, Cf, Wm, s0, lag, fee, sig)
                    res[s] = {'full': V33.stats(rets), 'H1': V33.stats(rets[h1m]), 'H2': V33.stats(rets[h2m]),
                              'exec': st, '_rets': rets}
                bench = benchmark(m, Ov, Cv, bcol, s0, T, dates)
                j = judge(res, bench)
                cells.append({'factor': f, 'schedule': sname, 'mode': m,
                              'avg_active_names': float(np.count_nonzero(Wm[sig], axis=1).mean()),
                              'benchmark': bench,
                              'scenarios': {s: {k: v for k, v in res[s].items() if k != '_rets'} for s in SCEN},
                              **j})
                print(f, sname, m, 'SCREEN' if j['SCREEN'] else '-', 'PASS' if j['PASS'] else '-',
                      round(res['base']['full']['net'], 4), flush=True)
    trunc = truncation_check(raw, beta_df, avail, member, C, Q, High, excl)
    mc = member.sum(axis=1).iloc[s0:]
    ac = avail.sum(axis=1).iloc[s0:]

    def labels(flag):
        return [f"{c['factor']}|{c['schedule']}|{c['mode']}" for c in cells if c[flag]]

    summary = {'screen_cells': labels('SCREEN'), 'pass_cells': labels('PASS'), 'bonf_cells': labels('BONF'),
               'n_screen': len(labels('SCREEN')), 'n_pass': len(labels('PASS')), 'n_bonf': len(labels('BONF')),
               'truncation_pass': trunc['pass']}
    payload = {
        'status': 'TRAIN_ONLY_NOT_G', 'prereg': 'docs/research/V41_PREREG_cr2_pit.md',
        'panel_max_dates': maxes, 'factors_run': FACTORS, 'factors_excluded': EXCLUDED,
        'n_cells': N_CELLS, 'bonf_p': BONF_P,
        'pit_members_per_day': {'min': int(mc.min()), 'max': int(mc.max()), 'mean': float(mc.mean())},
        'avail_names_per_day': {'min': int(ac.min()), 'max': int(ac.max()), 'mean': float(ac.mean())},
        'truncation_test': trunc, 'summary': summary, 'cells': cells,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / 'results.json').write_text(json.dumps(clean(payload), indent=2, allow_nan=False) + '\n')
    print('WROTE', OUT_DIR / 'results.json', 'cells', len(cells), 'screen', summary['n_screen'],
          'pass', summary['n_pass'], 'bonf', summary['n_bonf'], 'truncation', trunc['pass'], flush=True)


if __name__ == '__main__':
    main()
