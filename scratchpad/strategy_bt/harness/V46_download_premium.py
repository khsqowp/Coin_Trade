"""V46 downloader: Binance UM premiumIndexKlines 1d monthly zips, 2020-01..2023-10 only (TRAIN).
Prereg: docs/research/V46_PREREG_basis_premium.md. Resumable via MANIFEST.csv. Stops on 403/429."""
import csv
import hashlib
import os
import pickle
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path('/home/noroot/CODE/Coin_Trade')
TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'external/crypto/binance_um_premium_1d_v46'
UA = 'research-dataset-fetch/1.0'
BASE = 'https://data.binance.vision/data/futures/um/monthly/premiumIndexKlines/{s}/1d/{s}-1d-{m}.zip'
MONTHS = [f'{y}-{mm:02d}' for y in range(2020, 2024) for mm in range(1, 13) if f'{y}-{mm:02d}' <= '2023-10']
FIELDS = ['key', 'status', 'http', 'bytes', 'sha256', 'checksum_ok', 'url']
MAN = OUT / 'MANIFEST.csv'
LOG = OUT / 'download.log'
DELAY = 0.2


def log(msg):
    line = time.strftime('%Y-%m-%d %H:%M:%S ') + msg
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as f:
        f.write(line + '\n')


def fetch(url):
    last = (None, b'')
    for attempt in range(4):
        req = urllib.request.Request(url, headers={'User-Agent': UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 429) or e.code == 404 or e.code < 500:
                return e.code, b''
            last = (e.code, b'')
        except (urllib.error.URLError, TimeoutError, OSError):
            last = (None, b'')
        time.sleep(5 * 3 ** attempt)
    return last


def main():
    panel = pickle.load(open(TD / 'cache/v25_train/panel.pkl', 'rb'))
    syms = list(panel['C'].columns)
    del panel
    OUT.mkdir(parents=True, exist_ok=True)
    done = {}
    if MAN.exists():
        with MAN.open(newline='') as f:
            for r in csv.DictReader(f):
                if r['status'] in ('OK', 'NOT_FOUND'):
                    done[r['key']] = r
    new_file = not MAN.exists()
    mf = MAN.open('a', newline='')
    w = csv.DictWriter(mf, fieldnames=FIELDS)
    if new_file:
        w.writeheader()
    log(f'start symbols={len(syms)} months={len(MONTHS)} resumed_done={len(done)}')
    counts = {}
    for s in syms:
        for m in MONTHS:
            key = f'{s}/{m}'
            if key in done:
                continue
            url = BASE.format(s=s, m=m)
            code, body = fetch(url)
            time.sleep(DELAY)
            row = {'key': key, 'http': code, 'bytes': len(body), 'sha256': '', 'checksum_ok': '', 'url': url}
            if code in (403, 429):
                row['status'] = f'STOP_HTTP_{code}'
                w.writerow(row)
                mf.flush()
                log(f'STOP on HTTP {code} at {key}; no further requests')
                sys.exit(3)
            if code == 200 and body:
                d = OUT / 'zip' / s
                d.mkdir(parents=True, exist_ok=True)
                p = d / f'{s}-1d-{m}.zip'
                p.write_bytes(body)
                sha = hashlib.sha256(body).hexdigest()
                ccode, cbody = fetch(url + '.CHECKSUM')
                time.sleep(DELAY)
                if ccode in (403, 429):
                    row['status'] = f'STOP_HTTP_{ccode}'
                    w.writerow(row)
                    mf.flush()
                    log(f'STOP on HTTP {ccode} at {key}.CHECKSUM')
                    sys.exit(3)
                want = cbody.decode('utf-8', 'replace').split()[0] if ccode == 200 and cbody.strip() else ''
                ok = (want == sha)
                row.update(sha256=sha, checksum_ok=ok, status='OK' if ok else 'CHECKSUM_FAIL')
                if not ok:
                    p.unlink()
            elif code == 404:
                row['status'] = 'NOT_FOUND'
            else:
                row['status'] = 'ERROR'
            counts[row['status']] = counts.get(row['status'], 0) + 1
            w.writerow(row)
            mf.flush()
    mf.close()
    log(f'DONE counts_this_run={counts}')


if __name__ == '__main__':
    main()
