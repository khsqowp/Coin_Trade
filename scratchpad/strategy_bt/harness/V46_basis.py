"""V46: PIT retest of frozen CR2 basis and premium factors (TRAIN only).
Prereg: docs/research/V46_PREREG_basis_premium.md. Nothing on or after 2023-11-06 is kept."""
import csv
import io
import json
import math
import os
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
HARNESS = REPO / 'scratchpad/strategy_bt/harness'
sys.path.insert(0, str(HARNESS))
sys.path.insert(0, str(REPO))
import CR2_factors as CF  # frozen residual() and portfolio()
import ROT_orderlevel as RO  # non-crypto exclusion, as V25/V33/V41
import V33_funding2d as V33  # load, pit_members, simulate, stats, btc_hold
import V41_cr2_pit as V41  # availability, weights_for, benchmark, clean, SCEN

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT_DIR = TD / 'cache/v46_train'
PREM_DIR = TD / 'external/crypto/binance_um_premium_1d_v46'
SPOT_DIRS = [TD / 'external/crypto/binance_spot_1d_all/zip', TD / 'external/crypto/binance_spot_1d_all_ext/zip']
START, END = V33.START, V33.END
H1, H2 = V33.H1, V33.H2
BTC = V33.BTC
TR = pd.Timestamp('2022-06-30')
FACTORS = ['basis', 'premium']
SCHEDULES = {'2d': 2, '7d': 7}
MODES = ('long', 'neutral')
SCEN = V41.SCEN
N_V41 = 52  # V41 cells
N_CELLS = len(FACTORS) * len(SCHEDULES) * len(MODES)  # 8
DENOM = N_V41 + N_CELLS  # 60
BONF_P = 0.05 / DENOM


def read_close(path):
    with zipfile.ZipFile(path) as z:
        name = [n for n in z.namelist() if n.endswith('.csv')][0]
        text = z.read(name).decode('utf-8', 'replace')
    out = {}
    for line in csv.reader(io.StringIO(text)):
        if not line or not line[0].strip().isdigit():
            continue  # header or blank
        t = int(line[0])
        if t > 10 ** 14:  # microseconds (post-2025 spot files); not expected in 2020-2023
            t //= 1000
        day = pd.Timestamp(t, unit='ms').normalize()
        if day <= END:
            out[day] = float(line[4])
    return out


def load_spot(symbols):
    have = {}
    for base in SPOT_DIRS:  # primary first; ext fills only absent (symbol, month)
        for p in sorted(base.glob('*.zip')):
            sym, ym = p.name.split('-1d-')[0], p.name.split('-1d-')[1][:-4]
            if sym not in symbols or ym > '2023-11':
                continue
            if (sym, ym) in have:
                continue
            have[(sym, ym)] = read_close(p)
    series = {}
    for (sym, ym), d in have.items():
        series.setdefault(sym, {}).update(d)
    return {s: pd.Series(v).sort_index() for s, v in series.items()}, len(have)


def load_premium(symbols):
    ok = set()
    with (PREM_DIR / 'MANIFEST.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            if r['status'] == 'OK' and r['checksum_ok'] == 'True':
                ok.add((r['key'].split('/')[0], r['key'].split('/')[1]))
    series = {}
    for sym, ym in sorted(ok):
        if sym not in symbols or ym > '2023-10':
            continue
        p = PREM_DIR / 'zip' / sym / f'{sym}-1d-{ym}.zip'
        series.setdefault(sym, {}).update(read_close(p))
    return {s: pd.Series(v).sort_index() for s, v in series.items()}, len(ok)


def align(series, index, cols):
    return pd.DataFrame({c: series[c].reindex(index) if c in series else pd.Series(np.nan, index=index)
                         for c in cols}, index=index)


def raw_inputs(C, Q, spot, prem):
    """CR2 basis and premium, identical formulas to CR2_factors.factors."""
    qq = Q.where(Q > 0)
    ret = np.log(C).diff()
    btc = ret[BTC]
    beta = ret.rolling(28).cov(btc).div(btc.rolling(28).var(), axis=0)
    vol = ret.rolling(21).std()
    liq = np.log(qq).rolling(21).median()
    basis = C.div(spot) - 1
    raw = {
        'basis': (-basis.rolling(7).median(), (vol, liq)),
        'premium': (-prem.rolling(7).median(), (vol, liq)),
    }
    return raw, beta


def judge(res, bench):
    screen = all(res[s]['H1']['net'] > 0 and res[s]['H2']['net'] > 0 for s in SCEN)
    beats = (res['base']['full']['net'] > bench['base']['full']
             and all(res['base'][h]['net'] > bench['base'][h] for h in ('H1', 'H2')))
    stress_ok = res['stress']['full']['sharpe'] > 0
    r = res['base']['_rets']
    sd = float(r.std(ddof=1))
    t = float(r.mean() / (sd / np.sqrt(len(r)))) if sd > 0 else 0.0
    p = 0.5 * math.erfc(t / np.sqrt(2))
    return {'SCREEN': bool(screen), 'PASS': bool(screen and beats and stress_ok),
            'beats_benchmark_base': bool(beats), 'stress_sharpe_positive': bool(stress_ok),
            'BONF': bool(r.mean() > 0 and p < BONF_P), 'p_one_sided_base': p, 't_base': t}


def truncation_check(C, Q, spot, prem, raw, beta, avail, member, W, excl):
    k = int(C.index.get_loc(TR)) + 1
    Ct, Qt, St, Pt = C.loc[:TR], Q.loc[:TR], spot.loc[:TR], prem.loc[:TR]
    member_t = V33.pit_members(Qt, excl)
    avail_t = V41.availability(Ct, Qt, member_t)
    raw_t, beta_t = raw_inputs(Ct, Qt, St, Pt)
    W_t = V41.weights_for(raw_t, beta_t, avail_t)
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
            if not np.array_equal(W[(f, m)][:k], W_t[(f, m)]):
                bad.append(f'weights:{f}:{m}')
    return {'TR': str(TR.date()), 'rows_compared': k, 'pass': len(bad) == 0, 'mismatches': bad}


def main():
    frames, v26, maxes = V33.load()
    O, C, Q, F, FO = (frames[k] for k in ('O', 'C', 'Q', 'F', 'FO'))
    dates = C.index
    T = len(dates)
    s0 = int(dates.get_loc(START))
    bcol = list(C.columns).index(BTC)
    symbols = set(C.columns)
    spot_s, n_spot_files = load_spot(symbols)
    prem_s, n_prem_ok = load_premium(symbols)
    spot = align(spot_s, dates, C.columns)
    prem = align(prem_s, dates, C.columns)
    assert spot.index.max() == END and prem.index.max() == END
    excl = {c for c in C.columns if RO.why_excluded(c) is not None}
    member = V33.pit_members(Q, excl)
    avail = V41.availability(C, Q, member)
    raw, beta_df = raw_inputs(C, Q, spot, prem)
    W = V41.weights_for(raw, beta_df, avail)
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
                bench = V41.benchmark(m, Ov, Cv, bcol, s0, T, dates)
                j = judge(res, bench)
                cells.append({'factor': f, 'schedule': sname, 'mode': m,
                              'avg_active_names': float(np.count_nonzero(Wm[sig], axis=1).mean()),
                              'benchmark': bench,
                              'scenarios': {s: {k: v for k, v in res[s].items() if k != '_rets'} for s in SCEN},
                              **j})
                print(f, sname, m, 'SCREEN' if j['SCREEN'] else '-', 'PASS' if j['PASS'] else '-',
                      round(res['base']['full']['net'], 4), flush=True)
    trunc = truncation_check(C, Q, spot, prem, raw, beta_df, avail, member, W, excl)
    cov = {f: {'mean_nonnan_frac_panel_days': float(raw[f][0].loc[START:END].notna().to_numpy().mean()),
               'nonnan_frac_2023_11_01_to_05': float(raw[f][0].loc['2023-11-01':END].notna().to_numpy().mean())}
           for f in FACTORS}
    mc = member.sum(axis=1).iloc[s0:]
    ac = avail.sum(axis=1).iloc[s0:]

    def labels(flag):
        return [f"{c['factor']}|{c['schedule']}|{c['mode']}" for c in cells if c[flag]]

    summary = {'screen_cells': labels('SCREEN'), 'pass_cells': labels('PASS'), 'bonf_cells': labels('BONF'),
               'n_screen': len(labels('SCREEN')), 'n_pass': len(labels('PASS')), 'n_bonf': len(labels('BONF')),
               'truncation_pass': trunc['pass']}
    payload = {
        'status': 'TRAIN_ONLY_NOT_G', 'prereg': 'docs/research/V46_PREREG_basis_premium.md',
        'panel_max_dates': maxes, 'factors_run': FACTORS,
        'n_cells': N_CELLS, 'bonf_denominator': DENOM, 'bonf_p': BONF_P,
        'data': {'spot_symbols_with_data': len(spot_s), 'spot_month_files_loaded': n_spot_files,
                 'premium_symbols_with_data': len(prem_s), 'premium_files_ok_manifest': n_prem_ok,
                 'panel_symbols_without_spot': sorted(c for c in C.columns if c not in spot_s),
                 'coverage': cov},
        'pit_members_per_day': {'min': int(mc.min()), 'max': int(mc.max()), 'mean': float(mc.mean())},
        'avail_names_per_day': {'min': int(ac.min()), 'max': int(ac.max()), 'mean': float(ac.mean())},
        'truncation_test': trunc, 'summary': summary, 'cells': cells,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / 'results.json').write_text(json.dumps(V41.clean(payload), indent=2, allow_nan=False) + '\n')
    print('WROTE', OUT_DIR / 'results.json', 'cells', len(cells), 'screen', summary['n_screen'],
          'pass', summary['n_pass'], 'bonf', summary['n_bonf'], 'truncation', trunc['pass'], flush=True)


if __name__ == '__main__':
    main()
