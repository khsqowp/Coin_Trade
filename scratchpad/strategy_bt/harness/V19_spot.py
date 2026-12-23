#!/usr/bin/env python3
"""V19 prereg runner (docs/research/V19_PREREG_rotation_spot_2018_2019.md, commit 3f5cdeb).
Spot 14/3/8 rotation, drifting weights, next-open fills, 2018-02-01..2019-12-31, run once.
Engine logic follows ROT_orderlevel.simulate (convention D) plus a daily short-borrow charge and a fill delay.
Writes trading_data/cache/v19_20261224/result.json."""
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V12_mom as V  # noqa: E402  read_zip, target (k longs / k shorts, equal weight)

TD = Path(os.environ['TRADING_DATA_DIR'])
SPOT = TD / 'external/crypto/binance_spot_1d_all_ext/zip'
DELIST = TD / 'external/crypto/binance_delisted/data/spot/monthly/klines'
OUT = TD / 'cache/v19_20261224'
ANCHOR = pd.Timestamp('2020-03-01')
WIN = (pd.Timestamp('2018-02-01'), pd.Timestamp('2019-12-31'))
LOAD_END = '2019-12'
LB, N_TOP, R, MIN_QUAL, MIN_BARS = 14, 45, 3, 24, 30
OFFS = (0, 1, 2)
NULL_N, SEED = 1000, 20261224
RUNS = {'base_10bp_borrow10': (0.001, 0, 0.10), 'fee20bp_borrow30': (0.002, 0, 0.30), 'delay1_10bp_borrow10': (0.001, 1, 0.10)}
EXCL_EXPLICIT = {'USDCUSDT', 'TUSDUSDT', 'PAXUSDT', 'USDSUSDT', 'USDSBUSDT', 'BUSDUSDT', 'DAIUSDT', 'USDPUSDT',
                 'GUSDUSDT', 'USTCUSDT', 'FDUSDUSDT', 'USDTUSDT', 'EURUSDT', 'GBPUSDT', 'AUDUSDT', 'BRLUSDT',
                 'TRYUSDT', 'RUBUSDT', 'UAHUSDT', 'NGNUSDT', 'ZARUSDT', 'IDRTUSDT'}
RENAME_CHAINS = [['BCCUSDT', 'BCHABCUSDT', 'BCHUSDT']]  # spliced only if the boundary price ratio is continuous
LEV = ('UP', 'DOWN', 'BULL', 'BEAR')
RE_KL = re.compile(r'^(.+?)-1d-(\d{4}-\d{2})\.zip$')
RE_1M = re.compile(r'^(.+?)-1m-(\d{4}-\d{2})\.zip$')


def reason(sym):
    base = sym[:-4]
    if sym in EXCL_EXPLICIT or base.startswith('USD') or base in {'EUR', 'GBP', 'AUD', 'BRL', 'TRY', 'RUB'}:
        return 'stable_fiat'
    if base.endswith(LEV) and len(base) > 4:
        return 'leveraged'
    return None


def load_daily():
    kl = defaultdict(list)
    for f in SPOT.iterdir():
        m = RE_KL.match(f.name)
        if m and m.group(2) <= LOAD_END and m.group(1).endswith('USDT'):
            kl[m.group(1)].append(V.read_zip(f, [0, 1, 4, 7], ['ts', 'open', 'close', 'qv']))
    sym = {}
    for s, lst in kl.items():
        d = pd.concat(lst)
        d = d[~d.index.duplicated(keep='last')].sort_index()
        d = d[(d[['open', 'close']] > 0).all(axis=1)][['open', 'close', 'qv']]
        if len(d):
            sym[s] = d
    return sym


def merge_chains(sym, diag):
    for chain in RENAME_CHAINS:
        present = [c for c in chain if c in sym]
        if len(present) < 2:
            continue
        ok = True
        for a, b in zip(present, present[1:]):
            ra, fb = sym[a].index.max(), sym[b].index.min()
            ratio = float(sym[a].loc[ra, 'close'] / sym[b].loc[fb, 'open'])
            joined = (fb - ra).days <= 1 and 0.8 <= ratio <= 1.25
            ok &= joined
            diag.append({'pair': f'{a}->{b}', 'last_a': str(ra.date()), 'first_b': str(fb.date()),
                         'close_a_over_open_b': ratio, 'joined': bool(joined)})
        if ok:  # one asset: splice the pieces, later pair wins on overlapping days
            d = pd.concat([sym[c] for c in present]).sort_index()
            d = d[~d.index.duplicated(keep='last')]
            for c in present:
                del sym[c]
            sym[present[0]] = d


def panel(sym):
    cols = sorted(sym)
    idx = pd.date_range(min(d.index.min() for d in sym.values()), WIN[1], freq='D')
    O = pd.DataFrame({s: sym[s]['open'] for s in cols}).reindex(idx)
    C = pd.DataFrame({s: sym[s]['close'] for s in cols}).reindex(idx)
    Q = pd.DataFrame({s: sym[s]['qv'] for s in cols}).reindex(idx)
    return O, C, Q


def signal_universe(C, Q):
    have = C.notna() & (C.notna().cumsum() >= MIN_BARS)
    med = Q.where(have).rolling(MIN_BARS, min_periods=MIN_BARS).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    M = (rk <= N_TOP) & med.notna()
    S = C / C.shift(LB) - 1
    return S, M


def target_flat(score, ok):
    if int(ok.sum()) < MIN_QUAL:
        return np.zeros(score.size)
    return V.target(score, ok)


def simulate(off, cost, delay, bd, Sig, P, lo, hi):
    M, O, C, last, phase = P['M'], P['O'], P['C'], P['last'], P['phase']
    n = C.shape[1]
    tg = {}
    for t in range(lo, hi):
        if phase[t] == off:
            ok = M[t] & np.isfinite(C[t]) & np.isfinite(Sig[t])
            tg[t + 1 + delay] = target_flat(Sig[t], ok)
    q = np.zeros(n)
    cash = 1.0 / len(OFFS)
    nav = np.zeros(hi - lo)
    for t in range(lo, hi):
        o = O[t]
        ok_o = np.isfinite(o)
        if t > lo:  # no open while holding: close at last close
            dead = (q != 0) & ~ok_o
            if dead.any():
                v = np.where(dead, q * last[t - 1], 0.0)
                cash += v.sum() - cost * np.abs(v).sum()
                q = np.where(dead, 0.0, q)
        if t in tg:
            w = np.where(ok_o, tg[t], 0.0)
            E = cash + np.where(q != 0, q * o, 0.0).sum()
            new = np.zeros(n)
            m = w != 0
            new[m] = w[m] * E / o[m]
            v = np.where(ok_o, (new - q) * o, 0.0)
            cash -= v.sum() + cost * np.abs(v).sum()
            q = new
        po = np.where(ok_o, o, last[t])
        cash -= bd * np.where(q < 0, -q * po, 0.0).sum()
        pc = np.where(np.isfinite(C[t]), C[t], last[t])
        nav[t - lo] = cash + np.where(q != 0, q * pc, 0.0).sum()
    return nav


def run(Sig, P, lo, hi, cost, delay, borrow):
    parts = [simulate(off, cost, delay, borrow / 365, Sig, P, lo, hi) for off in OFFS]
    tot = np.r_[1.0, sum(parts)]
    per = {str(off): float(p[-1] * len(OFFS) - 1) for off, p in zip(OFFS, parts)}
    return tot, per


def stats(tot, ndays):
    r = tot[1:] / tot[:-1] - 1
    total = float(tot[-1] - 1)
    dd = tot / np.maximum.accumulate(tot) - 1
    return {'days': int(ndays), 'total': total, 'cagr': float((1 + total) ** (365.25 / ndays) - 1),
            'mdd': float(dd.min()), 'sharpe': float(r.mean() / r.std(ddof=1) * np.sqrt(365))}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    sym = load_daily()
    sym_raw = dict(sym)
    chain_diag = []
    merge_chains(sym, chain_diag)
    excl = {s: reason(s) for s in sym if reason(s)}
    for s in excl:
        del sym[s]
    O, C, Q = panel(sym)
    dates = O.index
    lo, hi = dates.get_loc(WIN[0]), dates.get_loc(WIN[1]) + 1
    S, M = signal_universe(C, Q)
    Mv, Cv, Ov, Sv = M.to_numpy(bool), C.to_numpy(float), O.to_numpy(float), S.to_numpy(float)
    P = {'M': Mv, 'O': Ov, 'C': Cv, 'last': pd.DataFrame(Cv).ffill().to_numpy(),
         'phase': ((dates - ANCHOR).days % R).to_numpy()}
    # delisted and pre-2019 coverage: 1m-only archive months must have a 1d bar in the same month
    m1 = defaultdict(set)
    for root, _, fs in os.walk(DELIST):
        for f in fs:
            r = RE_1M.match(f)
            if r and r.group(2) <= LOAD_END and r.group(1).endswith('USDT'):
                m1[r.group(1)].add(r.group(2))
    dl_gaps = {}
    for s, months in sorted(m1.items()):
        have = set(sym_raw[s].index.strftime('%Y-%m')) if s in sym_raw else set()
        dl_gaps[s] = sorted(months - have)
    ok_count = (Mv & np.isfinite(Cv) & np.isfinite(Sv)).sum(axis=1)
    win_idx = np.arange(lo, hi)
    days_pos = int((ok_count[win_idx] >= MIN_QUAL).sum())
    first_pos = str(dates[win_idx[ok_count[win_idx] >= MIN_QUAL][0]].date()) if days_pos else None
    # look-ahead check: recompute signal and target from data truncated at t and compare with the full panel
    probes = np.linspace(lo + 40, hi - 1, 30).astype(int)
    mism = 0
    for t in probes:
        Sp, Mp = signal_universe(C.iloc[:t + 1], Q.iloc[:t + 1])
        sp, mp = Sp.iloc[t].to_numpy(float), Mp.iloc[t].to_numpy(bool)
        okp, okf = mp & np.isfinite(Cv[t]) & np.isfinite(sp), Mv[t] & np.isfinite(Cv[t]) & np.isfinite(Sv[t])
        same = np.allclose(sp, Sv[t], equal_nan=True) and np.array_equal(mp, Mv[t]) and \
            np.array_equal(target_flat(sp, okp), target_flat(Sv[t], okf))
        mism += int(not same)
    runs = {}
    for name, (cost, delay, borrow) in RUNS.items():
        tot, per = run(Sv, P, lo, hi, cost, delay, borrow)
        runs[name] = dict(stats(tot, hi - lo), cost=cost, delay=delay, borrow=borrow, per_offset_total=per)
        print(name, json.dumps(runs[name]), flush=True)
    actual = runs['base_10bp_borrow10']['total']
    rng = np.random.default_rng(SEED)
    lags = rng.integers(1, len(dates), size=NULL_N)
    null = []
    for L in lags:
        Sl = np.full_like(Sv, np.nan)
        Sl[L:] = Sv[:-L]
        tot, _ = run(Sl, P, lo, hi, 0.001, 0, 0.10)
        null.append(float(tot[-1] - 1))
    null = np.array(null)
    p = float((1 + np.sum(null >= actual)) / (1 + NULL_N))
    hold = runs['base_10bp_borrow10']['total'] > 0 and runs['delay1_10bp_borrow10']['total'] > 0 and p < 0.05
    res = {'prereg': 'docs/research/V19_PREREG_rotation_spot_2018_2019.md@3f5cdeb', 'label': 'OUT_OF_SAMPLE_BACKWARD',
           'window': [str(WIN[0].date()), str(WIN[1].date())], 'anchor': str(ANCHOR.date()),
           'raw_symbols_le_2019_12': len(sym_raw), 'excluded': excl, 'chains': chain_diag,
           'assets_in_panel': int(C.shape[1]), 'first_day_24_qualify': first_pos, 'days_with_position': days_pos,
           'window_days': int(hi - lo), 'lookahead_probes': len(probes), 'lookahead_mismatches': mism,
           'delisted_1m_months_without_1d': {k: v for k, v in dl_gaps.items() if v},
           'delisted_symbols_checked': len(dl_gaps), 'runs': runs,
           'null': {'n': NULL_N, 'seed': SEED, 'lags_min_max': [int(lags.min()), int(lags.max())],
                    'actual_total': actual, 'null_total_median': float(np.median(null)), 'p_one_sided': p},
           'holds': bool(hold)}
    (OUT / 'result.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('excluded', len(excl), 'panel assets', C.shape[1], 'pos days', days_pos, 'first', first_pos,
          'lookahead mismatches', mism, '/', len(probes), 'p', p, 'holds', hold, flush=True)
    print('written', OUT / 'result.json', flush=True)


if __name__ == '__main__':
    main()
