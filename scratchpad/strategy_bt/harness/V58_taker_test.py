#!/usr/bin/env python3
"""V58: one-shot confirmation test of F17 (= V42 config C_W28_K10_s+) on coin data 2023-11-06..2026-05-31.

Prereg: docs/research/V58_PREREG_taker_test.md. Engine: forward_score_taker.py (F17, prereg exit rule, A2 fixes).
Modes:
  --train-dryrun            TRAIN only (archive months <= 2023-10, V25 panel). Reproduces V42 and prints the power
                            estimate. Writes nothing.
  --pseudo-test             The exact test path on four TRAIN windows ending 2023-10-30. Writes nothing.
  --dq-only [--window S:E]  Data-quality counts with full symbol and date lists. No return numbers, no results.json.
                            Writes a receipt under cache/v58_dq/. Default window is the test window (needs approval).
  (no flag)                 TEST. Refuses unless: the approval file exists; results.json does not exist; the latest
                            dq-only receipt for the test window passed AND was made on the current backfill manifest;
                            and the manifest records a successful backfill job ending 2026-05-31.
Order: dq-only, backfill, dq-only, run. The approval file is never created here.
Inputs: archive (name-filtered), then the free-API backfill (name-filtered by END, archive never overwritten).
"""
import argparse
import hashlib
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
import forward_score_taker as F  # noqa: E402  F17 engine, loaders

REPO = Path('/home/noroot/CODE/Coin_Trade')
TD = Path(os.environ['TRADING_DATA_DIR'])
assert TD == REPO / 'trading_data', 'TRADING_DATA_DIR must be /home/noroot/CODE/Coin_Trade/trading_data'
PANEL = TD / 'cache/v25_train/panel.pkl'
REF = TD / 'cache/v42_train/results.json'
OUT = TD / 'cache/v58_test'
DQ = TD / 'cache/v58_dq'
BF = TD / 'external/crypto/binance_backfill'
APPROVAL = REPO / 'docs/research/V58_TEST_APPROVAL.txt'
COLS = F.COLS

GUARD = pd.Timestamp('2023-11-06')
TEST_START = pd.Timestamp('2023-11-06')
TEST_END = pd.Timestamp('2026-05-31')
SPLIT_TEST = pd.Timestamp('2025-01-01')
PSEUDO = [('2020-03-09', '2023-10-30'), ('2021-01-04', '2023-10-30'),
          ('2022-01-03', '2023-10-30'), ('2022-11-07', '2023-10-30')]
V42_H1, V42_H2, TOL = 1.658, 0.471, 0.0005  # V42_RESULT.md, 10bp next open, compounded
GAP_TOL = 0.005    # pre-registered: (held missing-open days + dropped A2 targets) / held name-days, per lag
FUND_TOL = 0.02    # pre-registered: held name-days with no funding print after backfill / held name-days, per lag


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


def bf_files(kind, end):
    """Backfill files whose END is on or before the window end. Name-based filter, before any read."""
    d = BF / kind
    out = []
    if d.is_dir():
        for p in sorted(d.glob('*.csv')):
            m = re.match(r'^(.+?)__(\d{4}-\d{2}-\d{2})__(\d{4}-\d{2}-\d{2})\.csv$', p.name)
            if m and pd.Timestamp(m.group(3)) <= end:
                out.append((m.group(1), p))
    return out


def merge_klines(per, end):
    """Fill missing daily bars and opens from the backfill. Archive values are never overwritten."""
    filled = 0
    for sym, p in bf_files('klines', end):
        if sym not in per:
            continue
        bf = pd.read_csv(p)
        if bf.empty:
            continue
        bf.index = pd.DatetimeIndex(pd.to_datetime(bf['ts'], unit='ms')).normalize()
        bf = bf[~bf.index.duplicated(keep='last')][COLS]
        bf = bf[bf.index <= end]
        d = per[sym]
        merged = d.combine_first(bf)
        filled += int((merged['open'].notna() & ~d['open'].reindex(merged.index).notna()).sum())
        per[sym] = merged
    return filled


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
    kfill = merge_klines(per, st['end'])
    return trim_dead(per), kfill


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


def fill_funding(fsum, fcnt, cols, idx, end):
    """Use backfilled funding only on days with no archive print."""
    pos = {c: i for i, c in enumerate(cols)}
    filled = 0
    for sym, p in bf_files('funding', end):
        if sym not in pos:
            continue
        bf = pd.read_csv(p)
        if bf.empty:
            continue
        day = pd.DatetimeIndex(pd.to_datetime(bf['ts'], unit='ms')).normalize()
        g = pd.Series(bf['rate'].to_numpy(float), index=day).groupby(level=0)
        s = g.sum().reindex(idx).fillna(0.0).to_numpy(float)
        c = g.count().reindex(idx).fillna(0).astype(int).to_numpy()
        j = pos[sym]
        m = (fcnt[:, j] == 0) & (c > 0) & np.asarray(idx <= end)
        filled += int(m.sum())
        fsum[:, j] = np.where(m, s, fsum[:, j])
        fcnt[:, j] = np.where(m, c, fcnt[:, j])
    return fsum, fcnt, filled


def proxy_fill(Fv, Fcnt, frames):
    """Pre-registered treatment for held funding holes that remain after backfill: the day's market median
    daily funding over symbols with a print, applied to traded symbols with no print. Counted by the gate."""
    traded = frames['qv'].to_numpy(float) > 0
    has = Fcnt > 0
    med = np.array([np.median(Fv[k][has[k]]) if has[k].any() else 0.0 for k in range(Fv.shape[0])])
    fill = (~has) & traded
    return np.where(fill, med[:, None], Fv), int(fill.sum())


def _top(arr, cols, top):
    ser = pd.Series(arr, index=cols)
    ser = ser[ser > 0].sort_values(ascending=False)
    if top is not None:
        ser = ser.head(top)
    return {k: int(v) for k, v in ser.items()}


def held_walk(idx, frames, Fcnt, win, cols, top=None):
    """Counts and attribution, per fill lag, inside the window. Walks the target weights as the engine does
    (held-position exits are not modelled here; the engine's own counts are used for the gate).
    dropped_targets_no_fill: a target chosen for a fill day with no open on that day, while the name still has
    later bars (F17 A2 zeroing). Targets of names already gone are not gaps (exit rule)."""
    dec = [t for t in idx if t >= F.ANCHOR and (t - F.ANCHOR).days % F.REB == 0 and t + pd.Timedelta(days=2) <= idx[-1]]
    S = (frames['tbqv'] / frames['qv']).where(frames['qv'] > 0)
    M = F.FSR.pit_mask(frames['close'], frames['qv'], 'f12')
    tg = F.targets(S.rolling(F.W, min_periods=F.W).mean(), M, dec, cols)
    Ov = frames['open'].to_numpy(float)
    T = Ov.shape[0]
    fin = np.isfinite(Ov)
    last = np.where(fin.any(axis=0), T - 1 - fin[::-1].argmax(axis=0), -1)
    out = {}
    for lag, L in F.LAGS.items():
        eff = {t + pd.Timedelta(days=L): tg[t] for t in dec}
        w = np.zeros(len(cols))
        held_total, dropped_total = 0, 0
        cnt, gap = np.zeros(len(cols), int), np.zeros(len(cols), int)
        gap_dates = []
        for k in range(T - 1):
            e = eff.get(idx[k])
            if e is not None:
                fillable = np.isfinite(Ov[k]) & (Ov[k] > 0)
                dropped = (e != 0) & ~fillable & (last > k)
                if win[k]:
                    dropped_total += int(dropped.sum())
                    gap += dropped
                    for j in np.flatnonzero(dropped):
                        gap_dates.append([str(idx[k].date()), cols[j], 'target_no_open_on_fill_day'])
                w = np.where(fillable, e, 0.0)
            if not win[k]:
                continue
            h = w != 0
            held_total += int(h.sum())
            cnt += h & (Fcnt[k] == 0)
            g = h & ~(np.isfinite(Ov[k]) & np.isfinite(Ov[k + 1]) & (Ov[k] > 0)) & (last > k)
            gap += g
            for j in np.flatnonzero(g):
                day = idx[k + 1] if not np.isfinite(Ov[k + 1][j]) else idx[k]
                gap_dates.append([str(day.date()), cols[j], 'held_no_open'])
        out[lag] = {'held_name_days': held_total, 'dropped_targets_no_fill': dropped_total,
                    'missing_open_by_symbol': _top(gap, cols, top),
                    'no_funding_by_symbol': _top(cnt, cols, top),
                    'missing_open_dates': sorted(gap_dates)}
    return out


def evaluate(res, dates, st, info):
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
            'data_quality': info, 'window': [str(a.date()), str(b.date())],
            'last_data_day': str(dates.max().date())}


def run_path(st, dq_only=False):
    """The test path. dq_only returns data-quality counts and lists only. Otherwise it returns a refusal
    (counts only) or the evaluation. Return statistics are computed in memory only and printed only after the gate."""
    per, kfill = load_universe(st)
    if not per:
        return {'passed': False, 'refused': True, 'data_quality': {'why': 'empty universe'}}
    idx = pd.date_range(min(d.index.min() for d in per.values()), st['end'], freq='D')
    assert idx.max() <= st['end']
    cols, frames = F.frames_of(per, idx)
    Fv, Fcnt = funding_archive(lambda s: s in set(cols), lambda ym: st['load_from'] <= ym <= st['load_to'],
                               idx, cols, st['end'])
    Fv, Fcnt, ffill = fill_funding(Fv, Fcnt, cols, idx, st['end'])
    Fv_used, proxied = proxy_fill(Fv, Fcnt, frames)
    res = F.run_engine(idx, cols, frames, Fv_used, Fcnt > 0, 'prereg')
    dates = pd.DatetimeIndex(idx)
    win = F.window(dates, st['start'], st['ret_end'])
    walk = held_walk(idx, frames, Fcnt, win, cols, top=None if dq_only else 12)
    info = {'backfill_klines_open_days_filled': kfill, 'backfill_funding_days_filled': ffill,
            'funding_proxy_cells_all_symbols': proxied, 'tolerance': {'missing_open': GAP_TOL, 'no_funding': FUND_TOL},
            'by_lag': {}}
    ok = True
    for lag in F.LAGS:
        held = walk[lag]['held_name_days']
        engine_gaps = int(res[lag]['gaps'][win].sum())
        dropped = walk[lag]['dropped_targets_no_fill']
        gaps = engine_gaps + dropped
        nof = int(res[lag]['nofund'][win].sum())
        gr = gaps / held if held else 1.0
        fr = nof / held if held else 1.0
        ok = ok and gr <= GAP_TOL and fr <= FUND_TOL
        info['by_lag'][lag] = {'held_name_days': held, 'missing_open_days': gaps,
                               'engine_missing_open_days': engine_gaps, 'dropped_targets_no_fill': dropped,
                               'missing_open_rate': gr, 'no_funding_days': nof, 'no_funding_rate': fr,
                               'attribution': walk[lag]}
    if dq_only:
        return {'passed': bool(ok), 'symbols': len(cols), 'data_quality': info}
    if not ok:
        return {'passed': False, 'refused': True, 'symbols': len(cols), 'data_quality': info}
    out = evaluate(res, dates, st, info)
    out.update({'passed': True, 'symbols': len(cols)})
    return out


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


def dq_summary(info):
    return {'backfill': {k: info.get(k) for k in ('backfill_klines_open_days_filled',
                                                  'backfill_funding_days_filled',
                                                  'funding_proxy_cells_all_symbols')},
            'by_lag': {lag: {k: v[k] for k in ('held_name_days', 'missing_open_days', 'engine_missing_open_days',
                                               'dropped_targets_no_fill', 'missing_open_rate', 'no_funding_days',
                                               'no_funding_rate')}
                       for lag, v in info.get('by_lag', {}).items()}}


def pseudo_mode():
    for s, e in PSEUDO:
        st = setup(pd.Timestamp(s), pd.Timestamp(e))
        assert st['end'] <= pd.Timestamp('2023-10-31') and st['load_to'] <= (2023, 10)
        out = run_path(st)
        if 'verdict' in out:
            rep = {'verdict': out['verdict'], 'criteria': out['criteria'], 'block_p': round(out['block_p'], 5)}
        else:
            rep = {'refused': True}
        rep['data_quality'] = dq_summary(out.get('data_quality', {}))
        print(f'PSEUDO {s}..{e}:', json.dumps(rep, default=float), flush=True)


def manifest_sha():
    man = BF / 'MANIFEST.json'
    return hashlib.sha256(man.read_bytes()).hexdigest() if man.exists() else None


def backfill_recorded(end):
    man = BF / 'MANIFEST.json'
    if not man.exists():
        return False
    jobs = json.loads(man.read_text(encoding='utf-8')).get('jobs', [])
    return any(j.get('end') == str(end.date()) and j.get('status', 'ok') == 'ok' for j in jobs)


def receipts(start, end):
    return sorted(DQ.glob(f'{start:%Y-%m-%d}_{end:%Y-%m-%d}__*.json'))


def dq_mode(start, end):
    if end > TEST_END:
        print('REFUSED, nothing written: window reaches past 2026-05-31 (sealed).', flush=True)
        sys.exit(2)
    if end >= GUARD and not APPROVAL.exists():
        print('REFUSED, nothing written: window reaches 2023-11-06 or later and the approval file is missing.', flush=True)
        sys.exit(2)
    st = setup(start, end, SPLIT_TEST if end == TEST_END else None)
    out = run_path(st, dq_only=True)
    utc = pd.Timestamp.now('UTC').strftime('%Y%m%dT%H%M%SZ')
    rec = {'window': [str(start.date()), str(end.date())], 'utc': utc, 'manifest_sha256': manifest_sha(),
           'passed': bool(out.get('passed')), 'symbols': out.get('symbols'),
           'data_quality': out.get('data_quality')}
    DQ.mkdir(parents=True, exist_ok=True)
    path = DQ / f'{start:%Y-%m-%d}_{end:%Y-%m-%d}__{utc}.json'
    path.write_text(json.dumps(rec, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print(json.dumps(rec, indent=1, default=float), flush=True)
    print(f'receipt: {path}', flush=True)


def test_mode():
    st = setup(TEST_START, TEST_END, SPLIT_TEST)
    if not APPROVAL.exists():
        print('REFUSED, nothing written: approval file docs/research/V58_TEST_APPROVAL.txt is missing.', flush=True)
        sys.exit(2)
    if (OUT / 'results.json').exists():
        print('REFUSED, nothing written: results.json exists. The V58 test is one-shot.', flush=True)
        sys.exit(2)
    rec_paths = receipts(TEST_START, TEST_END)
    if not rec_paths:
        print('REFUSED, nothing written: no dq-only receipt for the test window. Run --dq-only first.', flush=True)
        sys.exit(2)
    rec = json.loads(rec_paths[-1].read_text(encoding='utf-8'))
    if not rec.get('passed'):
        print('REFUSED, nothing written: the latest dq-only receipt did not pass (counts only, see the receipt).', flush=True)
        sys.exit(2)
    if rec.get('manifest_sha256') != manifest_sha():
        print('REFUSED, nothing written: backfill changed after the latest dq-only receipt. Run --dq-only again.', flush=True)
        sys.exit(2)
    if not backfill_recorded(TEST_END):
        print('REFUSED, nothing written: no successful backfill job for the test window is recorded.', flush=True)
        sys.exit(2)
    if not train_check()['reproduces_V42']:
        print('REFUSED, nothing written: TRAIN reproduction of V42 failed.', flush=True)
        sys.exit(2)
    out = run_path(st)
    if out.get('refused'):
        print('REFUSED, nothing written, data-quality counts only:', json.dumps(dq_summary(out['data_quality']),
                                                                              default=float), flush=True)
        sys.exit(2)
    out['prereg'] = 'docs/research/V58_PREREG_taker_test.md'
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print(json.dumps({k: out[k] for k in ('verdict', 'criteria', 'cells', 'block_p')}, indent=1, default=float), flush=True)


def parse_window(text):
    a, b = text.split(':')
    return pd.Timestamp(a), pd.Timestamp(b)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--train-dryrun', action='store_true')
    ap.add_argument('--pseudo-test', action='store_true')
    ap.add_argument('--dq-only', action='store_true')
    ap.add_argument('--window', default=None, help='START:END for --dq-only (default: the test window)')
    a = ap.parse_args()
    if a.train_dryrun:
        train_dryrun()
    elif a.pseudo_test:
        pseudo_mode()
    elif a.dq_only:
        start, end = parse_window(a.window) if a.window else (TEST_START, TEST_END)
        dq_mode(start, end)
    else:
        test_mode()


if __name__ == '__main__':
    main()
