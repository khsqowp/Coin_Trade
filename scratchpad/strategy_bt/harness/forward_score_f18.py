#!/usr/bin/env python3
# UNFINISHED (2026-12-29): not reviewed; do not use for forward verdicts. See docs/research/FINAL_20261229.md.
"""Forward scorer for F18: the F17 rule (V42 C_W28_K10_s+ engine) at K = 5 on the point-in-time top 20.

Prereg: docs/research/F18_PREREG_forward_taker_top20.md (frozen). TRAIN figures: docs/research/F18_addendum_TRAIN_desc.md.
Reuses forward_score_taker (engine, fetch, refusal, live checks) and forward_score_rot.pit_mask. Only the globals
K, N_TOP, ANCHOR and WINDOW_START are changed, inside a context (as paper_f17.py does). F17 code and records are untouched.
Window: rebalances from 2027-01-03 (decision R, fill 2027-01-04), one review on 2027-12-31. The grid is the same 7-day grid
from 2020-03-01 (2027-01-03 is on it); ANCHOR is moved to 2027-01-03 so no position is carried in from December.
Before 2027-01-03 --score writes EMPTY_RECORD, fetches nothing and computes nothing.
  --selfcheck  TRAIN only (archive <= 2023-10, zero funding, prereg exit rule): reproduces the addendum table.
               Also prints the same figures with archive funding, for information (not the addendum basis).
  --fetch      the shared forward store used by F17 (public Binance REST). Stops on 403 or 429 (exit 2).
  --score      writes trading_data/cache/forward/F18.json.
Run by hand only.
"""
import argparse
import datetime as dt
import json
import sys
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import forward_score_taker as F  # noqa: E402
import forward_score_rot as FSR  # noqa: E402
import ROT_orderlevel as RO  # noqa: E402
import V12_mom as V  # noqa: E402

NAME = 'F18'
PREREG = 'docs/research/F18_PREREG_forward_taker_top20.md'
K, N_TOP = 5, 20
WINDOW = pd.Timestamp('2027-01-03')
# Addendum TRAIN figures (zero funding, prereg exit rule): (value, tolerance = half of the printed last digit)
ADDENDUM = {
    'cell|10bp|next_open|H1': (1.412, 0.0006), 'cell|10bp|next_open|H2': (-0.083, 0.0006),
    'cell|20bp|next_open|H1': (1.300, 0.0006), 'cell|20bp|next_open|H2': (-0.130, 0.0006),
    'cell|10bp|plus1d|H1': (1.053, 0.0006), 'cell|10bp|plus1d|H2': (-0.032, 0.0006),
    'block_t': (1.63, 0.005), 'block_p': (0.053, 0.0005), 'n_blocks': (192, 0),
    'gross_full': (1.447, 0.0006), 'avg_turnover_per_reb': (0.54, 0.005),
}


@contextmanager
def rule(window=False):
    """F18 globals for one run, restored after. Window runs anchor the grid at 2027-01-03 (on-grid, no carry-in)."""
    old = (F.K, FSR.N_TOP, F.ANCHOR, F.WINDOW_START)
    F.K, FSR.N_TOP = K, N_TOP
    if window:
        F.ANCHOR, F.WINDOW_START = WINDOW, WINDOW
    try:
        yield
    finally:
        F.K, FSR.N_TOP, F.ANCHOR, F.WINDOW_START = old


def univ_keep(s):
    return V.perp(s) and RO.why_excluded(s) is None


def selfcheck():
    per = F.kline_parts(univ_keep, lambda ym: ym <= (2023, 10), False, F.TRAIN_END)
    idx = pd.date_range(min(d.index.min() for d in per.values()), F.TRAIN_END, freq='D')
    cols, frames = F.frames_of(per, idx)
    keep = set(cols)
    with rule():
        zero = np.zeros((len(idx), len(cols)))
        items = F.check_items(F.run_engine(idx, cols, frames, zero, np.ones(zero.shape, bool), 'prereg'), idx)
        fsum, fcnt = F.funding_frames(lambda s: s in keep, lambda ym: ym <= (2023, 10), idx, cols, F.TRAIN_END)
        info = F.check_items(F.run_engine(idx, cols, frames, fsum, fcnt > 0, 'prereg'), idx)
    rows = {k: {'addendum': want, 'got': round(float(items[k]), 6), 'ok': bool(abs(items[k] - want) <= tol)}
            for k, (want, tol) in ADDENDUM.items()}
    ok = all(r['ok'] for r in rows.values())
    print(json.dumps({'span': [str(idx[0].date()), str(F.TRAIN_END.date())], 'symbols': len(cols),
                      'funding': 'zero (addendum basis)', 'checks': rows,
                      'archive_funding_info': {k: round(float(info[k]), 6) for k in ADDENDUM},
                      'selfcheck': 'PASS' if ok else 'FAIL'}, indent=1, default=float), flush=True)
    if not ok:
        sys.exit(1)


def score(end):
    F.OUT.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    base = {'label': 'FORWARD', 'rule': NAME, 'cfg': 'C_W28_K5_s+ on top 20 (F17 rule, capacity variant)',
            'as_of_utc': now.isoformat(timespec='seconds'), 'last_complete_day': str(end.date()),
            'window_start': str(WINDOW.date()), 'no_orders': True, 'prereg': PREREG, 'fill': 'next daily open',
            'universe': 'PERPETUAL USDT, RO exclusions, pit_mask f12 with N = 20 (30-day median quote volume)'}
    if end < WINDOW:
        rec = dict(base, status='EMPTY_RECORD', days_recorded=0,
                   note=f'no complete forward day yet; window starts {WINDOW.date()}; nothing fetched or computed')
    else:
        why = F.refusal(end)
        if why:
            F.refuse(why)
        with rule(window=True):
            rec = dict(base, status='OK', **F.live(end))
    if not FSR.emit(NAME, rec, now.strftime('%Y%m%dT%H%M%SZ')):
        sys.exit(2)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ('selfcheck', 'score', 'fetch'):
        ap.add_argument('--' + flag, action='store_true')
    a = ap.parse_args()
    if not any(vars(a).values()):
        ap.print_help()
        return
    end = FSR.last_complete_day()
    print('last complete UTC day', end.date(), flush=True)
    if a.fetch:
        F.fetch(end)
    if a.selfcheck:
        selfcheck()
    if a.score:
        score(end)


if __name__ == '__main__':
    main()
