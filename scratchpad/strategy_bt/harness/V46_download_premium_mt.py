"""V46 downloader (4 workers): Binance UM premiumIndexKlines 1d monthly zips, 2020-01..2023-10 only.
Prereg: docs/research/V46_PREREG_basis_premium.md. Resumable via MANIFEST.csv. Any 403/429 stops all workers."""
import csv
import hashlib
import os
import pickle
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'external/crypto/binance_um_premium_1d_v46'
UA = 'research-dataset-fetch/1.0'
BASE = 'https://data.binance.vision/data/futures/um/monthly/premiumIndexKlines/{s}/1d/{s}-1d-{m}.zip'
MONTHS = [f'{y}-{mm:02d}' for y in range(2020, 2024) for mm in range(1, 13) if f'{y}-{mm:02d}' <= '2023-10']
FIELDS = ['key', 'status', 'http', 'bytes', 'sha256', 'checksum_ok', 'url']
MAN = OUT / 'MANIFEST.csv'
LOG = OUT / 'download.log'
DELAY = 0.25
WORKERS = 4
lock = threading.Lock()
stop = threading.Event()


def log(msg):
    line = time.strftime('%Y-%m-%d %H:%M:%S ') + msg
    with lock:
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
            if e.code in (403, 429) or e.code < 500:
                return e.code, b''
            last = (e.code, b'')
        except (urllib.error.URLError, TimeoutError, OSError):
            last = (None, b'')
        if stop.wait(5 * 3 ** attempt):
            break
    return last


def work(item, w):
    s, m = item
    if stop.is_set():
        return
    key = f'{s}/{m}'
    url = BASE.format(s=s, m=m)
    code, body = fetch(url)
    time.sleep(DELAY)
    row = {'key': key, 'http': code, 'bytes': len(body), 'sha256': '', 'checksum_ok': '', 'url': url}
    if code in (403, 429):
        row['status'] = f'STOP_HTTP_{code}'
        with lock:
            w.writerow(row); mf.flush()
        stop.set()
        log(f'STOP on HTTP {code} at {key}; all workers halted, no further requests')
        return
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
            with lock:
                w.writerow(row); mf.flush()
            stop.set()
            log(f'STOP on HTTP {ccode} at {key}.CHECKSUM; all workers halted')
            return
        want = cbody.decode('utf-8', 'replace').split()[0] if ccode == 200 and cbody.strip() else ''
        ok = (want == sha)
        row.update(sha256=sha, checksum_ok=ok, status='OK' if ok else 'CHECKSUM_FAIL')
        if not ok:
            p.unlink()
    elif code == 404:
        row['status'] = 'NOT_FOUND'
    else:
        row['status'] = 'ERROR'
    with lock:
        w.writerow(row); mf.flush()
        counts[row['status']] = counts.get(row['status'], 0) + 1


def main():
    global mf, counts
    panel = pickle.load(open(TD / 'cache/v25_train/panel.pkl', 'rb'))
    syms = list(panel['C'].columns)
    del panel
    done = set()
    if MAN.exists():
        with MAN.open(newline='') as f:
            done = {r['key'] for r in csv.DictReader(f) if r['status'] in ('OK', 'NOT_FOUND')}
    todo = [(s, m) for s in syms for m in MONTHS if f'{s}/{m}' not in done]
    new_file = not MAN.exists() or MAN.stat().st_size == 0
    mf = MAN.open('a', newline='')
    w = csv.DictWriter(mf, fieldnames=FIELDS)
    if new_file:
        w.writeheader()
    counts = {}
    log(f'start workers={WORKERS} resumed_done={len(done)} todo={len(todo)}')
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(lambda it: work(it, w), todo))
    mf.close()
    log(f'DONE counts_this_run={counts} stopped={stop.is_set()}')
    if stop.is_set():
        os._exit(3)


if __name__ == '__main__':
    main()
