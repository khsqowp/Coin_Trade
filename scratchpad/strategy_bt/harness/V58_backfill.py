#!/usr/bin/env python3
"""Backfill for V58 holes from the free public Binance USDT-M futures REST API (no key, no paid data).

Usage (under safe_run):  V58_backfill.py --job SYMBOL:funding|klines:START:END [--job ...]
START and END are UTC days, inclusive. Any job whose END is on or after 2023-11-06 is refused unless
docs/research/V58_TEST_APPROVAL.txt exists. The check runs before any network call.
Output: trading_data/external/crypto/binance_backfill/<kind>/<SYM>__<START>__<END>.csv
  funding: ts (ms, fundingTime), rate.   klines: ts (ms, 1d open time), open, close, qv, tbqv (archive columns).
Manifest: trading_data/external/crypto/binance_backfill/MANIFEST.json, one record per job, empty results included.
Stops on the first HTTP 403 or 429 (F17 helper raises StopFetch): writes the manifest with 'stopped', exits 2.
"""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import forward_score_taker as F  # noqa: E402  get() (raises StopFetch on 403/429), fetch_funding() (paged)

REPO = Path('/home/noroot/CODE/Coin_Trade')
TD = Path(os.environ['TRADING_DATA_DIR'])
assert TD == REPO / 'trading_data', 'TRADING_DATA_DIR must be /home/noroot/CODE/Coin_Trade/trading_data'
BF = TD / 'external/crypto/binance_backfill'
APPROVAL = REPO / 'docs/research/V58_TEST_APPROVAL.txt'
GUARD = pd.Timestamp('2023-11-06')
DAY_MS = 86_400_000
PAGE = 1500


def fetch_klines(sym, start_ms, end_ms):
    rows, cur = [], start_ms
    while True:
        kl = F.get('/fapi/v1/klines', {'symbol': sym, 'interval': '1d', 'startTime': cur,
                                       'endTime': end_ms, 'limit': PAGE})
        rows += kl
        if len(kl) < PAGE:
            return rows
        nxt = int(kl[-1][0]) + DAY_MS
        if nxt <= cur:
            return rows
        cur = nxt
        time.sleep(0.05)


def parse_job(text):
    sym, kind, a, b = text.split(':')
    assert kind in ('funding', 'klines'), kind
    start, end = pd.Timestamp(a), pd.Timestamp(b)
    assert start <= end, text
    return sym, kind, start, end


def run_job(sym, kind, start, end):
    s_ms = int(start.value // 10 ** 6)
    e_ms = int((end + pd.Timedelta(days=1)).value // 10 ** 6) - 1
    if kind == 'funding':
        rows = F.fetch_funding(sym, s_ms, e_ms)
        df = pd.DataFrame([(int(x['fundingTime']), float(x['fundingRate'])) for x in rows], columns=['ts', 'rate'])
        url_path = '/fapi/v1/fundingRate'
    else:
        rows = fetch_klines(sym, s_ms, e_ms)
        df = pd.DataFrame([(int(r[0]), float(r[1]), float(r[4]), float(r[7]), float(r[10])) for r in rows],
                          columns=['ts', 'open', 'close', 'qv', 'tbqv'])
        url_path = '/fapi/v1/klines'
    path = BF / kind / f'{sym}__{start:%Y-%m-%d}__{end:%Y-%m-%d}.csv'
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return {'symbol': sym, 'kind': kind, 'start': str(start.date()), 'end': str(end.date()),
            'endpoint': url_path, 'rows': int(len(df)), 'empty': bool(len(df) == 0),
            'first_ts': int(df['ts'].min()) if len(df) else None,
            'last_ts': int(df['ts'].max()) if len(df) else None,
            'file': str(path.relative_to(TD)), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'fetched_utc': pd.Timestamp.now('UTC').isoformat(timespec='seconds')}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--job', action='append', required=True)
    a = ap.parse_args()
    jobs = [parse_job(j) for j in a.job]
    if any(end >= GUARD for _, _, _, end in jobs) and not APPROVAL.exists():
        print('REFUSED, nothing fetched: a job reaches 2023-11-06 or later and the approval file is missing.', flush=True)
        sys.exit(2)
    man_path = BF / 'MANIFEST.json'
    man = json.loads(man_path.read_text(encoding='utf-8')) if man_path.exists() else {'jobs': []}
    stopped = None
    try:
        for sym, kind, start, end in jobs:
            rec = run_job(sym, kind, start, end)
            man['jobs'].append(rec)
            print(json.dumps({k: rec[k] for k in ('symbol', 'kind', 'start', 'end', 'rows', 'empty')}), flush=True)
    except F.StopFetch as e:
        stopped = str(e)
    man['last_run_utc'] = pd.Timestamp.now('UTC').isoformat(timespec='seconds')
    man['stopped'] = stopped
    BF.mkdir(parents=True, exist_ok=True)
    man_path.write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding='utf-8')
    if stopped:
        print('STOPPED:', stopped, flush=True)
        sys.exit(2)


if __name__ == '__main__':
    main()
