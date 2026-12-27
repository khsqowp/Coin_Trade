"""V59 downloader: Binance Vision 1h klines, TRAIN months only (<= 2023-10).
Spot BTCUSDT 2019-08..2023-10 and 13 USD-M quarterly BTCUSDT_YYMMDD contracts (4 months before expiry to expiry).
Checksum (SHA256) verified. 4 workers. Any 403/429 stops all workers. Resumable via MANIFEST.csv."""
import csv, hashlib, os, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'external/crypto/binance_v59_1h'
OUT.mkdir(parents=True, exist_ok=True)
BASE = 'https://data.binance.vision/data/{kind}/monthly/klines/{s}/1h/{s}-1h-{m}.zip'
UA = 'research-dataset-fetch/1.0'
CONTRACTS = ['200925','201225','210326','210625','210924','211231','220325','220624','220930','221230','230331','230630','230929']
MAN = OUT / 'MANIFEST.csv'
LOG = OUT / 'download.log'
lock = threading.Lock(); stop = threading.Event()

def ym_add(y, m, k):
    t = y * 12 + (m - 1) + k
    return t // 12, t % 12 + 1

def months_between(a, b):
    y, m = a; out = []
    while (y, m) <= b:
        out.append(f'{y}-{m:02d}'); y, m = ym_add(y, m, 1)
    return out

def jobs():
    items = [('spot', 'BTCUSDT', m) for m in months_between((2019, 8), (2023, 10))]
    for c in CONTRACTS:
        ey, em = 2000 + int(c[:2]), int(c[2:4])
        start = ym_add(ey, em, -4)
        for m in months_between(start, (ey, em)):
            if m <= '2023-10':
                items.append(('um', f'BTCUSDT_{c}', m))
    seen, out = set(), []
    for it in items:
        if it not in seen:
            seen.add(it); out.append(it)
    return out

def log(msg):
    line = time.strftime('%Y-%m-%d %H:%M:%S ') + msg
    with lock:
        print(line, flush=True)
        with LOG.open('a', encoding='utf-8') as f:
            f.write(line + '\n')

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def fetch(item):
    kind, s, m = item
    url = BASE.format(kind='spot' if kind == 'spot' else 'futures/um', s=s, m=m)
    url = url.replace('/data/spot/', '/data/spot/') if kind == 'spot' else url
    dest = OUT / kind / s / f'{s}-1h-{m}.zip'
    if dest.exists() and dest.stat().st_size > 0:
        return (kind, s, m, 'cached', 0, '', True)
    if stop.is_set():
        return (kind, s, m, 'skipped', 0, '', False)
    for attempt in range(4):
        try:
            data = get(url)
            cs = get(url + '.CHECKSUM').decode().split()[0]
            sha = hashlib.sha256(data).hexdigest()
            ok = sha == cs
            if not ok:
                return (kind, s, m, 'checksum_fail', 200, sha, False)
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix('.part'); tmp.write_bytes(data); tmp.rename(dest)
            return (kind, s, m, 'ok', 200, sha, True)
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                stop.set(); log(f'STOP http {e.code} at {url}')
                return (kind, s, m, f'http_{e.code}', e.code, '', False)
            if e.code == 404:
                return (kind, s, m, 'http_404', 404, '', False)
            time.sleep(2 ** attempt)
        except Exception as e:
            last = str(e); time.sleep(2 ** attempt)
    return (kind, s, m, 'error', 0, last, False)

def main():
    todo = jobs()
    log(f'jobs={len(todo)}')
    rows = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for r in ex.map(fetch, todo):
            rows.append(r)
            time.sleep(0.25)
    with MAN.open('w', newline='') as f:
        w = csv.writer(f); w.writerow(['kind', 'symbol', 'month', 'status', 'http', 'sha256', 'ok'])
        w.writerows(rows)
    from collections import Counter
    log('summary ' + str(dict(Counter(r[3] for r in rows))))

if __name__ == '__main__':
    main()
