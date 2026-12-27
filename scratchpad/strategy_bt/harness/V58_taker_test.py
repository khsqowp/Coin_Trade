#!/usr/bin/env python3
"""V58: one-shot confirmation test of F17 (= V42 config C_W28_K10_s+) on coin data 2023-11-06..2026-05-31.

Prereg: docs/research/V58_PREREG_taker_test.md. Rule and engine: forward_score_taker.py (F17), itself the V42_taker.py rule.
Modes:
  --train-dryrun  TRAIN only. Archive months <= 2023-10 (chosen by file name before any read), V25 panel universe,
                  panel funding. Reproduces the V42 numbers (H1 +165.8%, H2 +47.1% at 10bp, next open) and prints
                  the power estimate. Writes nothing. Needs no approval.
  (no flag)       TEST. Refuses unless docs/research/V58_TEST_APPROVAL.txt exists. This script never creates it.
                  Opens archive months 2023-09..2026-05 only (by file name). Rows after 2026-05-31 are never read.
                  Refuses if results.json already exists (one shot). Re-runs the TRAIN dry run first and refuses
                  unless it reproduces V42.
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
import ROT_orderlevel as RO  # noqa: E402  why_excluded (V25 exclusions)
import forward_score_taker as F  # noqa: E402  F17 engine, targets, backtest, kline loader (archive only when forward=False)

REPO = Path('/home/noroot/CODE/Coin_Trade')
TD = Path(os.environ['TRADING_DATA_DIR'])
assert TD == REPO / 'trading_data', 'TRADING_DATA_DIR must be /home/noroot/CODE/Coin_Trade/trading_data'
PANEL = TD / 'cache/v25_train/panel.pkl'
REF = TD / 'cache/v42_train/results.json'
OUT = TD / 'cache/v58_test'
APPROVAL = REPO / 'docs/research/V58_TEST_APPROVAL.txt'

TEST_START = pd.Timestamp('2023-11-06')
RET_END = pd.Timestamp('2026-05-30')  # last return day: needs the 2026-05-31 open, which is the last data day
TEST_END = pd.Timestamp('2026-05-31')
LOAD_FROM, LOAD_TO = (2023, 9), (2026, 5)  # archive months opened, by file name
SUB_A = (TEST_START, pd.Timestamp('2024-12-31'))
SUB_B = (pd.Timestamp('2025-01-01'), RET_END)
V42_H1, V42_H2 = 1.658, 0.471  # V42_RESULT.md, 10bp next open, compounded
TOL = 0.0005


def refuse(msg, code=2):
    print('REFUSED, nothing written:', msg, flush=True)
    sys.exit(code)


def full_block_test(net, dates, a, b):
    """One-sided t on 7-day blocks that lie entirely inside [a, b]. Partial edge blocks are dropped."""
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


def train_dryrun():
    ref = json.loads(REF.read_text(encoding='utf-8'))['configs'][F.CFG]
    pan = pickle.load(open(PANEL, 'rb'))
    keep = set(pan['C'].columns)
    per = F.kline_parts(lambda s: s in keep, lambda ym: ym <= (2023, 10), False, F.TRAIN_END)
    idx = pd.date_range(min(d.index.min() for d in per.values()), F.TRAIN_END, freq='D')
    cols, frames = F.frames_of(per, idx)
    Fv = pan['F'].loc[:F.TRAIN_END].reindex(index=idx, columns=cols).fillna(0.0).to_numpy(float)
    Hv = np.ones(Fv.shape, bool)
    res = F.run_engine(idx, cols, frames, Fv, Hv, 'v42')
    rep = F.check_items(res, idx)
    got = {'H1': rep['cell|10bp|next_open|H1'], 'H2': rep['cell|10bp|next_open|H2']}
    reproduced = abs(got['H1'] - V42_H1) <= TOL and abs(got['H2'] - V42_H2) <= TOL
    stored_ok = all(abs(rep[k] - v) < 1e-9 for k, v in F.stored_items(ref).items() if v is not None and k in rep)
    dates = pd.DatetimeIndex(idx)
    net10 = F.net_of(res['next_open'], F.FEES['10bp'])
    ft, fp, fn = full_block_test(net10, dates, F.ANCHOR, F.H2[1])
    d_train = ft / math.sqrt(fn)
    n_test = n_full_blocks(TEST_START, RET_END)
    d80 = brentq(lambda x: power(x, n_test) - 0.8, 1e-4, 3.0)
    out = {
        'symbols': len(cols), 'files_opened': len(per), 'max_date': str(idx.max().date()),
        'H1_10bp_next_open': got['H1'], 'H2_10bp_next_open': got['H2'], 'reproduces_V42': bool(reproduced),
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
    print(json.dumps(out, indent=1, default=float), flush=True)
    return out


def load_test_universe(end):
    classes = F.classes_map()
    per = F.kline_parts(lambda s: V.perp(s) and RO.why_excluded(s) is None,
                        lambda ym: LOAD_FROM <= ym <= LOAD_TO, False, end)
    unknown = sorted(s for s, d in per.items() if d.index.max() >= TEST_START - pd.Timedelta(days=30) and s not in classes)
    if unknown:
        refuse(f'contract class unknown for {len(unknown)} symbols in the PIT lookback, e.g. {unknown[:5]}')
    return {s: d for s, d in per.items() if classes.get(s) == 'PERPETUAL'}


def evaluate(res, idx):
    dates = pd.DatetimeIndex(idx)
    win = F.window(dates, TEST_START, RET_END)
    n10o = F.net_of(res['next_open'], F.FEES['10bp'])
    n20o = F.net_of(res['next_open'], F.FEES['20bp'])
    n10p = F.net_of(res['plus1d'], F.FEES['10bp'])
    cells = {'10bp_next_open': F.cell_ret(n10o, dates, TEST_START, RET_END),
             '20bp_next_open': F.cell_ret(n20o, dates, TEST_START, RET_END),
             '10bp_plus1d': F.cell_ret(n10p, dates, TEST_START, RET_END)}
    sub = {'A': F.cell_ret(n10o, dates, *SUB_A), 'B': F.cell_ret(n10o, dates, *SUB_B)}
    t, p, nb = full_block_test(n10o, dates, TEST_START, RET_END)
    gaps = int(res['next_open']['gaps'][win].sum() + res['plus1d']['gaps'][win].sum())
    nofund = int(res['next_open']['nofund'][win].sum())
    crit = {'P1': cells['10bp_next_open'] > 0 and cells['20bp_next_open'] > 0,
            'P2': cells['10bp_plus1d'] > 0,
            'P3': p < 0.05,
            'P4': sub['A'] > 0 and sub['B'] > 0}
    dq_ok = gaps == 0 and nofund == 0
    verdict = 'INVALID' if not dq_ok else ('PASS' if all(crit.values()) else 'FAIL')
    return {'verdict': verdict, 'criteria': crit, 'cells': cells, 'sub_halves_10bp_next_open': sub,
            'block_t': t, 'block_p': p, 'n_blocks': nb,
            'data_quality': {'held_missing_open_days': gaps, 'held_missing_funding_days': nofund, 'ok': dq_ok},
            'last_return_day': str(RET_END.date()), 'last_data_day': str(idx.max().date())}


def test_mode():
    if not APPROVAL.exists():
        refuse('approval file docs/research/V58_TEST_APPROVAL.txt is missing. The user must approve; this script does not create it.')
    if (OUT / 'results.json').exists():
        refuse('results.json already exists. The V58 test is one-shot.')
    if not train_dryrun()['reproduces_V42']:
        refuse('TRAIN dry run does not reproduce V42. No test run.')
    per = load_test_universe(TEST_END)
    if not per:
        refuse('empty universe')
    idx = pd.date_range(min(d.index.min() for d in per.values()), TEST_END, freq='D')
    assert idx.max() <= TEST_END
    cols, frames = F.frames_of(per, idx)
    bad = []
    for c in cols:
        for name in F.COLS:
            s = frames[name][c]
            a, b = s.first_valid_index(), s.last_valid_index()
            if a is not None and s.loc[a:b].isna().any():
                bad.append(f'{c}:{name}')
                break
    if bad:
        refuse(f'kline gaps inside a symbol series, e.g. {bad[:5]}')
    Fv, Fcnt = funding_archive(lambda s: s in set(cols), lambda ym: LOAD_FROM <= ym <= LOAD_TO, idx, cols, TEST_END)
    res = F.run_engine(idx, cols, frames, Fv, Fcnt > 0, 'prereg')
    out = evaluate(res, idx)
    out.update({'symbols': len(cols), 'prereg': 'docs/research/V58_PREREG_taker_test.md'})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print(json.dumps(out, indent=1, default=float), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--train-dryrun', action='store_true')
    a = ap.parse_args()
    if a.train_dryrun:
        train_dryrun()
    else:
        test_mode()


if __name__ == '__main__':
    main()
