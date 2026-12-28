#!/usr/bin/env python3
"""Manual paper-signal generator for F17 (frozen prereg docs/research/F17_PREREG_forward_taker.md).

Imports the scorer's own functions (forward_score_taker as F, forward_score_rot as FSR, V12_mom, ROT_orderlevel),
so universe, signal, long/short targets and the rebalance calendar are the scorer's code. Computes no returns.
  --selftest     TRAIN data only: the scorer's full-history targets equal the as-of picks on two historical dates.
  --write        fetch completed days (scorer fetch), then append the entry for the current rebalance date if allowed.
  --show         print the latest ledger entry.
  --constraints  public exchange constraints for the latest entry's names (min notional, funding, status, depth).
  --pit-snapshot same constraints for the point-in-time top-45 universe on the last completed day (no signal).
"""
import argparse
import datetime as dt
import hashlib
from contextlib import contextmanager
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import forward_score_taker as F  # noqa: E402
import forward_score_rot as FSR  # noqa: E402
import ROT_orderlevel as RO  # noqa: E402
import V12_mom as V  # noqa: E402

REPO = HARNESS.parents[2]  # harness -> strategy_bt -> scratchpad -> repo root
assert (REPO / 'docs/research').is_dir(), f'bad repo root {REPO}'
LEDGER_DIR = REPO / 'docs/research/paper'
LEDGER = LEDGER_DIR / 'F17_ledger.jsonl'
DAY = pd.Timedelta(days=1)
LAG = pd.Timedelta(hours=12)  # entry allowed until 12h after the fill open
CAPS = (10_000, 100_000)  # account sizes for the liquidity table; 0.5 gross per leg, K names per leg
HARNESS_FILES = ['forward_score_taker.py', 'forward_score_rot.py', 'V12_mom.py', 'ROT_orderlevel.py', 'paper_f17.py']
# F17 is the frozen forward rule; F18 is the capacity variant (top 20, K = 5), frozen in its own prereg.
RULES = {
    'F17': {'name': 'F17', 'k': 10, 'n_top': 45, 'start': pd.Timestamp('2026-12-25'),
            'ledger': 'F17_ledger.jsonl', 'prereg': F.PREREG},
    'F18': {'name': 'F18', 'k': 5, 'n_top': 20, 'start': pd.Timestamp('2027-01-03'),
            'ledger': 'F18_ledger.jsonl', 'prereg': 'docs/research/F18_PREREG_forward_taker_top20.md'},
}
RULE = RULES['F17']


@contextmanager
def rule_ctx(r):
    """Scorer globals K and N_TOP set for one rule, restored after. Engine code is the scorer's, unchanged."""
    old = (F.K, FSR.N_TOP)
    F.K, FSR.N_TOP = r['k'], r['n_top']
    try:
        yield
    finally:
        F.K, FSR.N_TOP = old


def refuse(msg):
    print('REFUSED, nothing written:', msg, flush=True)
    sys.exit(1)


def now_utc():
    return pd.Timestamp.now(tz='UTC').tz_localize(None)


def univ_keep(s):
    return V.perp(s) and RO.why_excluded(s) is None


def signal_day(now):
    """Latest rebalance date on the scorer's calendar (every F.REB days from F.ANCHOR) that is <= today UTC."""
    k = (now.normalize() - F.ANCHOR).days // F.REB
    return F.ANCHOR + pd.Timedelta(days=k * F.REB)


def grid_on_or_after(s):
    k = math.ceil((pd.Timestamp(s) - F.ANCHOR).days / F.REB)
    return F.ANCHOR + pd.Timedelta(days=k * F.REB)


def git(*args):
    return subprocess.run(['git', *args], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()


def code_info():
    sha = {f: hashlib.sha256((HARNESS / f).read_bytes()).hexdigest()[:16] for f in HARNESS_FILES}
    paths = [f'scratchpad/strategy_bt/harness/{f}' for f in HARNESS_FILES] + [RULE['prereg']]
    return {'git_head': git('rev-parse', '--short=12', 'HEAD'), 'harness_dirty_paths': git('status', '--porcelain', '--', *paths).splitlines(),
            'file_sha256_16': sha}


def read_lines():
    return LEDGER.read_text(encoding='utf-8').splitlines() if LEDGER.exists() else []


def check_chain(lines):
    """Every line links to the previous one and rebalance dates strictly increase. Returns (last_sha, last_R)."""
    prev_sha, prev_r = None, None
    for line in lines:
        e = json.loads(line)
        if e['prev_sha256'] != prev_sha:
            raise SystemExit(f"ledger chain broken at {e['rebalance_date']}")
        if prev_r is not None and e['rebalance_date'] <= prev_r:
            raise SystemExit(f"ledger not increasing at {e['rebalance_date']}")
        prev_sha, prev_r = hashlib.sha256(line.encode('utf-8')).hexdigest(), e['rebalance_date']
    return prev_sha, (pd.Timestamp(prev_r) if prev_r else None)


def live_universe(end):
    """Scorer's live universe: PERPETUAL, V25/RO exclusions, bars through end, no gap inside any symbol's series."""
    classes = F.classes_map()
    per = F.kline_parts(univ_keep, lambda ym: ym >= F.WARM_YM, True, end)
    unknown = sorted(s for s, d in per.items() if d.index.max() >= end - pd.Timedelta(days=30) and s not in classes)
    if unknown:
        refuse(f'contract class unknown for {len(unknown)} symbols, e.g. {unknown[:5]}')
    per = {s: d for s, d in per.items() if classes.get(s) == 'PERPETUAL'}
    cal = pd.date_range(F.WARM, end, freq='D')
    bad = []
    for s, d in per.items():
        x = d.reindex(cal)
        for c in F.COLS:
            a, b = x[c].first_valid_index(), x[c].last_valid_index()
            if a is not None and x.loc[a:b, c].isna().any():
                bad.append(f'{s}:{c}')
                break
    if bad:
        refuse(f'kline gaps inside a symbol series, e.g. {bad[:5]}')
    return per


def picks(per, R, start):
    with rule_ctx(RULE):
        return _picks(per, R, start)


def _picks(per, R, start):
    """V42 targets at decision date R from bars up to R only (the scorer's targets(), its share and PIT mask)."""
    idx = pd.date_range(start, R, freq='D')
    cols, frames = F.frames_of(per, idx)
    S = (frames['tbqv'] / frames['qv']).where(frames['qv'] > 0)
    M = FSR.pit_mask(frames['close'], frames['qv'], 'f12')
    X = S.rolling(F.W, min_periods=F.W).mean()
    tg = F.targets(X, M, [R], cols)[R]
    xr = X.loc[R]
    qv30 = frames['qv'].loc[R - pd.Timedelta(days=29):R].median()

    def leg(sign):
        pos = [i for i in np.flatnonzero(np.sign(tg) == sign)]
        pos.sort(key=lambda i: xr.iloc[i], reverse=sign > 0)
        return [{'symbol': cols[i], 'weight': float(tg[i]), 'share28': float(xr.iloc[i]),
                 'qv30_median_usd': float(qv30.iloc[i]), 'last_bar': per[cols[i]].index.max().date().isoformat()} for i in pos]

    return {'universe_n': int(M.loc[R].sum()), 'long': leg(1), 'short': leg(-1)}


def cmd_selftest():
    with rule_ctx(RULE):
        return _selftest()


def _selftest():
    per = F.kline_parts(univ_keep, lambda ym: ym <= (2023, 10), False, F.TRAIN_END)
    start = min(d.index.min() for d in per.values())
    idx = pd.date_range(start, F.TRAIN_END, freq='D')
    cols, frames = F.frames_of(per, idx)
    Fv, Hv = np.zeros((len(idx), len(cols))), np.ones((len(idx), len(cols)), bool)
    captured, orig = {}, F.targets

    def capture(X, M, dec, cols_):
        out = orig(X, M, dec, cols_)
        captured.update(out)
        return out

    F.targets = capture  # the scorer's own run, with its targets() output recorded
    try:
        F.run_engine(idx, cols, frames, Fv, Hv, 'prereg')
    finally:
        F.targets = orig
    checks = []
    for t in (grid_on_or_after('2021-06-01'), grid_on_or_after('2023-03-01')):
        sc = {cols[i]: float(w) for i, w in enumerate(captured[t]) if w != 0}
        clipped = {s: d[d.index <= t] for s, d in per.items() if (d.index <= t).any()}
        pa = picks(clipped, t, start)
        mine = {r['symbol']: r['weight'] for r in pa['long'] + pa['short']}
        checks.append({'date': t.date().isoformat(), 'scorer_names': len(sc), 'paper_names': len(mine),
                       'equal': sc == mine, 'long': len(pa['long']), 'short': len(pa['short'])})
    ok = all(c['equal'] and c['long'] == F.K and c['short'] == F.K for c in checks)
    print(json.dumps({'selftest': 'PASS' if ok else 'FAIL', 'span': [str(start.date()), str(F.TRAIN_END.date())],
                      'symbols': len(cols), 'checks': checks}, indent=1), flush=True)
    if not ok:
        sys.exit(1)


def fetch_gate(R, man):
    """Scorer's refusal (F.refusal) with one exception: fetch errors on symbols Binance lists as not TRADING.
    Such a symbol has no usable bars, so it cannot enter the picks. Any error on a TRADING or unlisted symbol refuses."""
    if man.get('stopped'):
        refuse(f"last fetch stopped: {man['stopped']}")
    if man.get('through_day') != R.date().isoformat():
        refuse(f"last fetch runs through {man.get('through_day')}, not {R.date()}")
    errs = [e['symbol'] for e in man.get('errors', [])]
    if not errs:
        return {}
    st = {x['symbol']: x['status'] for x in F.get('/fapi/v1/exchangeInfo', {})['symbols']}
    bad = [s for s in errs if st.get(s, 'MISSING') in ('TRADING', 'MISSING')]
    if bad:
        refuse(f'fetch errors on trading or unlisted symbols: {bad[:5]}')
    return {s: st[s] for s in errs}


def cmd_write():
    now = now_utc()
    R = signal_day(now)
    deadline = R + DAY + LAG
    if R < RULE['start']:
        refuse(f"rebalance {R.date()} is before the {RULE['name']} window ({RULE['start'].date()})")
    if now < R + DAY:
        refuse(f'day {R.date()} is not complete; run after {(R + DAY).isoformat()} UTC (signal uses the completed day R)')
    if now >= deadline:
        refuse(f'late: entry window for {R.date()} closed at {deadline.isoformat()} UTC')
    prev_sha, prev_r = check_chain(read_lines())
    if prev_r is not None and R <= prev_r:
        refuse(f'entry for {R.date()} or a later date exists (last {prev_r.date()}); back-dated entries are refused')
    code = code_info()
    if code['harness_dirty_paths']:
        refuse('harness files not committed, commit them first: ' + ' '.join(code['harness_dirty_paths']))
    F.fetch(R)
    man = json.loads((F.FWD / 'MANIFEST.json').read_text(encoding='utf-8'))
    nontrading = fetch_gate(R, man)
    fetched = pd.Timestamp(man['fetched_utc']).tz_convert(None)
    if fetched < R + DAY:
        refuse(f'manifest fetched {fetched} before day {R.date()} closed')
    pk = picks(live_universe(R), R, F.WARM)
    if len(pk['long']) != RULE['k'] or len(pk['short']) != RULE['k']:
        refuse(f"universe too small: {len(pk['long'])} long, {len(pk['short'])} short")
    written = now_utc()
    if written >= deadline:
        refuse('late after fetch; entry not written')
    entry = {'rule': RULE['name'], 'cfg': F.CFG, 'prereg': RULE['prereg'], 'label': 'PAPER_MANUAL',
             'rebalance_date': R.date().isoformat(), 'decision_data_through': R.date().isoformat(),
             'fill': f'next daily open, {(R + DAY).isoformat()} UTC', 'fill_date': (R + DAY).date().isoformat(),
             'written_utc': written.isoformat(timespec='seconds'),
             'write_lag_min': round((written - (R + DAY)).total_seconds() / 60, 1),
             'data': {'fetch_manifest_utc': fetched.isoformat(timespec='seconds'),
                      'manifest_through_day': man['through_day'], 'symbols_requested': man['symbols_requested']},
             'universe_n': pk['universe_n'], 'gross_per_leg': 0.5, 'long': pk['long'], 'short': pk['short'],
             'fetch_errors_nontrading': nontrading, 'code': code, 'prev_sha256': prev_sha}
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + '\n')
    print(json.dumps({'appended': str(LEDGER), 'rebalance_date': entry['rebalance_date'], 'written_utc': entry['written_utc'],
                      'long': [(r['symbol'], r['weight']) for r in pk['long']],
                      'short': [(r['symbol'], r['weight']) for r in pk['short']]}, indent=1), flush=True)


def cmd_train_desc():
    """Descriptive only: F18 and F17 on TRAIN (archive <= 2023-10), same halves and costs, and their daily-net correlation."""
    per = F.kline_parts(univ_keep, lambda ym: ym <= (2023, 10), False, F.TRAIN_END)
    start = min(d.index.min() for d in per.values())
    idx = pd.date_range(start, F.TRAIN_END, freq='D')
    cols, frames = F.frames_of(per, idx)
    Fv, Hv = np.zeros((len(idx), len(cols))), np.ones((len(idx), len(cols)), bool)
    items, nets = {}, {}
    for name in ('F18', 'F17'):
        with rule_ctx(RULES[name]):
            res = F.run_engine(idx, cols, frames, Fv, Hv, 'prereg')
            items[name] = F.check_items(res, idx)
            nets[name] = F.net_of(res['next_open'], F.FEES['10bp'])
    m = F.window(idx, *F.FULL)
    corr = float(np.corrcoef(nets['F17'][m], nets['F18'][m])[0, 1])
    print(json.dumps({'descriptive_only': True, 'span': [str(start.date()), str(F.TRAIN_END.date())],
                      'corr_daily_net_10bp_next_open_FULL': corr, 'F18': items['F18'], 'F17_same_run': items['F17']},
                     indent=1, default=float), flush=True)


def cmd_show():
    lines = read_lines()
    if not lines:
        refuse('ledger is empty')
    check_chain(lines)
    print(json.dumps(json.loads(lines[-1]), indent=1, ensure_ascii=False))


def constraints(names):
    info = {x['symbol']: x for x in F.get('/fapi/v1/exchangeInfo', {})['symbols']}
    fi = {x['symbol']: x for x in F.get('/fapi/v1/fundingInfo', {})}
    rows = []
    for s in names:
        x = info.get(s, {})
        flt = {q['filterType']: q for q in x.get('filters', [])}
        pi = F.get('/fapi/v1/premiumIndex', {'symbol': s})
        fr = F.get('/fapi/v1/fundingRate', {'symbol': s, 'limit': 21})
        dp = F.get('/fapi/v1/depth', {'symbol': s, 'limit': 500})
        mid = float(pi['markPrice'])
        bid = sum(float(p) * float(q) for p, q in dp['bids'] if float(p) >= mid * 0.998)
        ask = sum(float(p) * float(q) for p, q in dp['asks'] if float(p) <= mid * 1.002)
        book = min(bid, ask)
        row = {'symbol': s, 'status': x.get('status'), 'contract': x.get('contractType'), 'delivery': x.get('deliveryDate'),
               'min_notional': float(flt.get('MIN_NOTIONAL', {}).get('notional', 0)),
               'funding_interval_h': fi.get(s, {}).get('fundingIntervalHours'), 'funding_last': float(pi['lastFundingRate']),
               'funding_21_prints_sum': sum(float(r['fundingRate']) for r in fr), 'book_usd_20bp_min_side': round(book)}
        for cap in CAPS:
            leg = cap * 0.5 / RULE['k']
            row[f'leg_usd_{cap}'] = leg
            row[f'leg_pct_book_{cap}'] = round(100 * leg / book, 2) if book else None
        rows.append(row)
    return rows


def cmd_constraints(names_src):
    if names_src == 'ledger':
        lines = read_lines()
        if not lines:
            refuse('ledger is empty')
        e = json.loads(lines[-1])
        names = [r['symbol'] for r in e['long'] + e['short']]
    else:
        end = FSR.last_complete_day()
        per = live_universe(end)
        cols, frames = F.frames_of(per, pd.date_range(F.WARM, end, freq='D'))
        M = FSR.pit_mask(frames['close'], frames['qv'], 'f12')
        names = [c for c in cols if M.loc[end, c]]
    rows = constraints(names)
    print(json.dumps(rows, indent=1, ensure_ascii=False))


def main():
    global RULE, LEDGER
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ('selftest', 'write', 'show', 'constraints', 'pit_snapshot', 'train_desc'):
        ap.add_argument('--' + flag.replace('_', '-'), dest=flag, action='store_true')
    ap.add_argument('--rule', choices=list(RULES), default='F17')
    a = ap.parse_args()
    RULE = RULES[a.rule]
    LEDGER = LEDGER_DIR / RULE['ledger']
    if not any(v for k, v in vars(a).items() if k != 'rule'):
        ap.print_help()
        return
    try:
        if a.selftest:
            cmd_selftest()
        if a.write:
            cmd_write()
        if a.train_desc:
            cmd_train_desc()
        if a.show:
            cmd_show()
        if a.constraints:
            cmd_constraints('ledger')
        if a.pit_snapshot:
            cmd_constraints('pit')
    except F.StopFetch as e:
        print('STOPPED, no retry:', e, flush=True)
        sys.exit(2)


if __name__ == '__main__':
    main()
