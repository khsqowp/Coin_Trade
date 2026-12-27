#!/usr/bin/env python3
"""V58: one-shot confirmation test of F17 (= V42 config C_W28_K10_s+) on coin data 2023-11-06..2026-05-31.

Prereg: docs/research/V58_PREREG_taker_test.md. Engine: forward_score_taker.py (F17, prereg exit rule).
Modes:
  --train-dryrun  TRAIN only (archive months <= 2023-10, V25 panel universe and funding). Reproduces V42
                  (H1 +165.8%, H2 +47.1% at 10bp next open) and prints the power estimate. Writes nothing.
  --pseudo-test   Runs the exact test path on TRAIN windows ending 2023-10-30. Writes nothing. No approval needed.
  (no flag)       TEST. Refuses unless docs/research/V58_TEST_APPROVAL.txt exists (this script never creates it).
                  Refuses if results.json exists (one shot). Reproduction gate first, then the test path.
Data-quality failures refuse with counts only, before any window return statistic is computed or printed.
"""
import argparse
import json
import math
import os
import pickle
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from scipy.optimize import brentq

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V12_mom as V  # noqa: E402  read_zip, perp
import ROT_orderlevel as RO  # noqa: E402  why_excluded (V25 exclusions; unknown-type base list)
import forward_score_taker as F  # noqa: E402  F17 engine, kline loader (archive only when forward=False)

REPO = Path('/home/noroot/CODE/Coin_Trade')
TD = Path(os.environ['TRADING_DATA_DIR'])
assert TD == REPO / 'trading_data', 'TRADING_DATA_DIR must be /home/noroot/CODE/Coin_Trade/trading_data'
PANEL = TD / 'cache/v25_train/panel.pkl'
REF = TD / 'cache/v42_train/results.json'
OUT = TD / 'cache/v58_test'
APPROVAL = REPO / 'docs/research/V58_TEST_APPROVAL.txt'

TEST_START = pd.Timestamp('2023-11-06')
TEST_END = pd.Timestamp('2026-05-31')
SPLIT_TEST = pd.Timestamp('2025-01-01')
PSEUDO = [('2020-03-09', '2023-10-30'), ('2021-01-04', '2023-10-30'),
          ('2022-01-03', '2023-10-30'), ('2022-11-07', '2023-10-30')]
V42_H1, V42_H2, TOL = 1.658, 0.471, 0.0005  # V42_RESULT.md, 10bp next open, compounded


def ym_of(ts):
    return (ts.year, ts.month)


def setup(start, end, split=None):
    ret_end = end - pd.Timedelta(days=1)  # the last return day needs the open of `end`
    if split is None:
        split = start + (ret_end - start) // 2
    return dict(start=start, end=end, ret_end=ret_end, split=split,
                load_from=ym_of(start - pd.Timedelta(days=60)), load_to=ym_of(end),
                sub_a=(start, split - pd.Timedelta(days=1)), sub_b=(split, ret_end))


def full_block_test(net, dates, a, b):
    """One-sided t on 7-day blocks lying entirely inside [a, b]. Partial edge blocks are dropped."""
    m = F.window(dates, a, b)
    d = pd.DatetimeIndex(dates[m])
    bid = np.asarray((d - F.ANCHOR).days // F.REB)
    g = pd.Series(net[m]).groupby(bid)
    blocks = g.sum()[g.count() == F.REB].to_numpy()
    n = len(blocks)
    t = blocks.mean() / (blocks.std(ddof=1) / math.sqrt(n))
    return float(t), float(stats.t.sf(t, n - 1)), n


def n_full_blocks(a, b):
    bid = np.asarray((pd.date_range(a, b, freq='D') - F.ANCHOR).days // F.REB)
    counts = np.bincount(bid - bid.min())
    return int((counts == F.REB).sum())


def power(d, n, alpha=0.05):
    """Power of the one-sided t test at alpha when the true per-block mean/sd is d."""
    df = n - 1
    return float(stats.nct.sf(stats.t.isf(alpha, df), df, d * math.sqrt(n)))


def trim_dead(per):
    """Cut each symbol at its last bar with quote volume > 0 (drops flat zero-volume bars after delisting)."""
    out = {}
    for s, d in per.items():
        nz = d.index[d['qv'] > 0]
        if len(nz):
            out[s] = d[d.index <= nz.max()]
    return out


def load_universe(st):
    """V42 universe: USDT perpetuals minus V25 exclusions. Unknown contract class is kept as PERPETUAL."""
    classes = F.classes_map()

    def keep(s):
        return V.perp(s) and RO.why_excluded(s) is None and classes.get(s, 'PERPETUAL') == 'PERPETUAL'
    per = F.kline_parts(keep, lambda ym: st['load_from'] <= ym <= st['load_to'], False, st['end'])
    return trim_dead(per)


def funding_archive(keep, ym_ok, idx, cols, end):
    """Daily funding sum and print count from the archive only (the forward store is never read here)."""
    per = {}
    for f in sorted(F.FARCH.iterdir()):
        m = re.match(r'^(.+?)-fundingRate-(\d{4})-(\d{2})\.zip$', f.name)
        if m and keep(m.group(1)) and ym_ok((int(m.group(2)), int(m.group(3)))):
            per.setdefault(m.group(1), []).append(V.read_zip(f, [0, 2], ['ts', 'rate']))
    fsum = pd.DataFrame(0.0, index=idx, columns=cols)
    fcnt = pd.DataFrame(0, index=idx, columns=cols)
    for s in cols:
        if s not in per:
            continue
        d = pd.concat(per[s])
        d = d[~d['ts'].duplicated(keep='last')]
        d = d[d.index <= end]
        g = d.groupby(level=0)['rate']
        fsum[s] = g.sum().reindex(idx).fillna(0.0)
        fcnt[s] = g.count().reindex(idx).fillna(0).astype(int)
    return fsum.to_numpy(float), fcnt.to_numpy(int)


def evaluate(res, dates, st, counts):
    a, b = st['start'], st['ret_end']
    n10o = F.net_of(res['next_open'], F.FEES['10bp'])
    n20o = F.net_of(res['next_open'], F.FEES['20bp'])
    n10p = F.net_of(res['plus1d'], F.FEES['10bp'])
    cells = {'10bp_next_open': F.cell_ret(n10o, dates, a, b),
             '20bp_next_open': F.cell_ret(n20o, dates, a, b),
             '10bp_plus1d': F.cell_ret(n10p, dates, a, b)}
    sub = {'A': F.cell_ret(n10o, dates, *st['sub_a']), 'B': F.cell_ret(n10o, dates, *st['sub_b'])}
    t, p, nb = full_block_test(n10o, dates, a, b)
    crit = {'P1': cells['10bp_next_open'] > 0 and cells['20bp_next_open'] > 0,
            'P2': cells['10bp_plus1d'] > 0,
            'P3': p < 0.05,
            'P4': sub['A'] > 0 and sub['B'] > 0}
    return {'verdict': 'PASS' if all(crit.values()) else 'FAIL', 'criteria': crit, 'cells': cells,
            'sub_halves_10bp_next_open': sub, 'block_t': t, 'block_p': p, 'n_blocks': nb,
            'data_quality_counts': counts, 'window': [str(a.date()), str(b.date())],
            'last_data_day': str(dates.max().date())}


def run_path(st):
    """The test path. Returns {'refused': ...} with counts only, or the evaluation."""
    per = load_universe(st)
    if not per:
        return {'refused': True, 'why': 'empty universe'}
    idx = pd.date_range(min(d.index.min() for d in per.values()), st['end'], freq='D')
    assert idx.max() <= st['end']
    cols, frames = F.frames_of(per, idx)
    Fv, Fcnt = funding_archive(lambda s: s in set(cols), lambda ym: st['load_from'] <= ym <= st['load_to'],
                               idx, cols, st['end'])
    res = F.run_engine(idx, cols, frames, Fv, Fcnt > 0, 'prereg')
    dates = pd.DatetimeIndex(idx)
    win = F.window(dates, st['start'], st['ret_end'])
    counts = {}
    for lag in F.LAGS:
        counts[f'{lag}_held_missing_open_days'] = int(res[lag]['gaps'][win].sum())
        counts[f'{lag}_held_missing_funding_days'] = int(res[lag]['nofund'][win].sum())
    if any(counts.values()):
        return {'refused': True, 'counts': counts, 'symbols': len(cols),
                'holes_by_symbol': holes_by_symbol(idx, frames, Fcnt, win, cols)}
    out = evaluate(res, dates, st, counts)
    out['symbols'] = len(cols)
    return out


def holes_by_symbol(idx, frames, Fcnt, win, cols, top=12):
    """Per symbol, counts only. (a) held return-days with no funding print, per fill lag (the engine's
    nofund count, attributed); (b) internal open gaps inside a symbol's own bar range, on the fill day k+1."""
    dec = [t for t in idx if t >= F.ANCHOR and (t - F.ANCHOR).days % F.REB == 0 and t + pd.Timedelta(days=2) <= idx[-1]]
    S = (frames['tbqv'] / frames['qv']).where(frames['qv'] > 0)
    M = F.FSR.pit_mask(frames['close'], frames['qv'], 'f12')
    tg = F.targets(S.rolling(F.W, min_periods=F.W).mean(), M, dec, cols)
    Ov = frames['open'].to_numpy(float)
    T = Ov.shape[0]
    fin = np.isfinite(Ov)
    first = np.where(fin.any(axis=0), fin.argmax(axis=0), T)
    last = np.where(fin.any(axis=0), T - 1 - fin[::-1].argmax(axis=0), -1)
    internal = (~fin) & (np.arange(T)[:, None] > first) & (np.arange(T)[:, None] < last)
    fill_day_in_win = np.roll(np.asarray(win), 1)[:, None]
    out = {'internal_open_gap_days_by_symbol': _top(pd.Series((internal & fill_day_in_win).sum(axis=0), index=cols), top)}
    for lag, L in F.LAGS.items():
        eff = {t + pd.Timedelta(days=L): tg[t] for t in dec}
        w = np.zeros(len(cols))
        cnt = np.zeros(len(cols), int)
        gap = np.zeros(len(cols), int)
        for k in range(T - 1):
            e = eff.get(idx[k])
            if e is not None:
                w = np.where(np.isfinite(Ov[k]) & (Ov[k] > 0), e, 0.0)
            if win[k]:
                cnt += ((w != 0) & (Fcnt[k] == 0))
                gap += ((w != 0) & ~(np.isfinite(Ov[k]) & np.isfinite(Ov[k + 1]) & (Ov[k] > 0)) & (last > k))
        out[f'{lag}_held_no_funding_by_symbol'] = _top(pd.Series(cnt, index=cols), top)
        out[f'{lag}_held_missing_open_by_symbol'] = _top(pd.Series(gap, index=cols), top)
    return out


def _top(ser, top):
    ser = ser[ser > 0].sort_values(ascending=False)
    return {'top': {k: int(v) for k, v in ser.head(top).items()}, 'symbols_total': int(len(ser))}


def train_check():
    """V42 reproduction on TRAIN with the panel universe. Returns numbers; prints nothing."""
    ref = json.loads(REF.read_text(encoding='utf-8'))['configs'][F.CFG]
    pan = pickle.load(open(PANEL, 'rb'))
    keep = set(pan['C'].columns)
    per = F.kline_parts(lambda s: s in keep, lambda ym: ym <= (2023, 10), False, F.TRAIN_END)
    idx = pd.date_range(min(d.index.min() for d in per.values()), F.TRAIN_END, freq='D')
    cols, frames = F.frames_of(per, idx)
    Fv = pan['F'].loc[:F.TRAIN_END].reindex(index=idx, columns=cols).fillna(0.0).to_numpy(float)
    res = F.run_engine(idx, cols, frames, Fv, np.ones(Fv.shape, bool), 'v42')
    rep = F.check_items(res, idx)
    h1, h2 = rep['cell|10bp|next_open|H1'], rep['cell|10bp|next_open|H2']
    reproduced = abs(h1 - V42_H1) <= TOL and abs(h2 - V42_H2) <= TOL
    stored_ok = all(abs(rep[k] - v) < 1e-9 for k, v in F.stored_items(ref).items() if v is not None and k in rep)
    dates = pd.DatetimeIndex(idx)
    ft, fp, fn = full_block_test(F.net_of(res['next_open'], F.FEES['10bp']), dates, F.ANCHOR, F.H2[1])
    d_train = ft / math.sqrt(fn)
    n_test = n_full_blocks(TEST_START, TEST_END - pd.Timedelta(days=1))
    d80 = brentq(lambda x: power(x, n_test) - 0.8, 1e-4, 3.0)
    return {
        'symbols': len(cols), 'max_date': str(idx.max().date()),
        'H1_10bp_next_open': h1, 'H2_10bp_next_open': h2, 'reproduces_V42': bool(reproduced),
        'matches_results_json_all_items': bool(stored_ok),
        'v42_block_t': rep['block_t'], 'v42_block_p': rep['block_p'], 'v42_n_blocks': rep['n_blocks'],
        'full_block_train_t': ft, 'full_block_train_p': fp, 'full_block_train_n': fn,
        'power': {
            'test_full_blocks': n_test,
            'train_per_block_d': d_train, 'train_annual_sharpe_equiv': d_train * math.sqrt(52),
            'power_at_train_d': power(d_train, n_test), 'power_at_half_train_d': power(d_train / 2, n_test),
            'd_for_80pct_power': d80, 'annual_sharpe_for_80pct_power': d80 * math.sqrt(52),
        },
    }


def train_dryrun():
    print(json.dumps(train_check(), indent=1, default=float), flush=True)


def pseudo_mode():
    for s, e in PSEUDO:
        st = setup(pd.Timestamp(s), pd.Timestamp(e))
        assert st['end'] <= pd.Timestamp('2023-10-31') and st['load_to'] <= (2023, 10)
        out = run_path(st)
        print(f"PSEUDO {s}..{e}:", json.dumps(out, default=float), flush=True)


def test_mode():
    st = setup(TEST_START, TEST_END, SPLIT_TEST)
    if not APPROVAL.exists():
        print('REFUSED, nothing written: approval file docs/research/V58_TEST_APPROVAL.txt is missing.', flush=True)
        sys.exit(2)
    if (OUT / 'results.json').exists():
        print('REFUSED, nothing written: results.json exists. The V58 test is one-shot.', flush=True)
        sys.exit(2)
    if not train_check()['reproduces_V42']:
        print('REFUSED, nothing written: TRAIN reproduction of V42 failed.', flush=True)
        sys.exit(2)
    out = run_path(st)
    if out.get('refused'):
        print('REFUSED, nothing written, counts only:', json.dumps(out, default=float), flush=True)
        sys.exit(2)
    out['prereg'] = 'docs/research/V58_PREREG_taker_test.md'
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print(json.dumps(out, indent=1, default=float), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--train-dryrun', action='store_true')
    ap.add_argument('--pseudo-test', action='store_true')
    a = ap.parse_args()
    if a.train_dryrun:
        train_dryrun()
    elif a.pseudo_test:
        pseudo_mode()
    else:
        test_mode()


if __name__ == '__main__':
    main()
