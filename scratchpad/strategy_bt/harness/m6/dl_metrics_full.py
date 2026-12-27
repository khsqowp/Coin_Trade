"""Download every (symbol, day) metrics file in TRAIN for the panel symbols: V45 fetched only universe days,
whose presence leaks future top-45 membership. Free public archive; stops on 403/429."""
import csv, hashlib, io, os, re, sys, time, zipfile, glob, datetime as dt, urllib.request, urllib.error, threading
from concurrent.futures import ThreadPoolExecutor
import numpy as np
R = os.environ['TRADING_DATA_DIR'] + '/external/crypto/'
ROOT = R + 'binance_um_metrics_train'
BASE = 'https://data.binance.vision/data/futures/um/daily/metrics'
FIRST, LIMIT = '2021-12-01', '2023-10-31'
syms = [str(s) for s in np.load(os.environ['TRADING_DATA_DIR'] + '/cache/m6/panel.npz', allow_pickle=False)['sym']]
need = []
for s in syms:
    for f in sorted(glob.glob(f'{R}binance_um_klines_1d_all/zip/{s}-1d-*.zip')):
        m = re.search(r'-(\d{4}-\d\d)\.zip$', f)[1]
        if not FIRST[:7] <= m <= LIMIT[:7]:
            continue  # filtered by file name, later files are never opened
        z = zipfile.ZipFile(f)
        for line in z.read(z.namelist()[0]).decode().splitlines():
            t = line.split(',', 1)[0]
            if not t.isdigit():
                continue
            d = dt.datetime.fromtimestamp(int(t) / 1000, dt.timezone.utc).date().isoformat()
            if FIRST <= d <= LIMIT and not os.path.exists(f'{ROOT}/{s}/{s}-metrics-{d}.zip'):
                need.append((s, d))
print('symbols', len(syms), 'files to fetch', len(need), flush=True)
stop = threading.Event()
def fetch(sd):
    s, d = sd
    url = f'{BASE}/{s}/{s}-metrics-{d}.zip'
    for attempt in range(3):
        if stop.is_set():
            return s, d, 'skipped', 0, '', url
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'research-data-fetch/1.0'}), timeout=60) as r:
                data = r.read()
            os.makedirs(f'{ROOT}/{s}', exist_ok=True)
            out = f'{ROOT}/{s}/{s}-metrics-{d}.zip'
            with open(out + '.part', 'wb') as f:
                f.write(data)
            os.replace(out + '.part', out)
            return s, d, 'ok', len(data), hashlib.sha256(data).hexdigest(), url
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                stop.set()
                return s, d, f'STOP{e.code}', 0, '', url
            if e.code == 404:
                return s, d, '404', 0, '', url
        except Exception:
            pass
        time.sleep(2 * (attempt + 1))
    return s, d, 'error', 0, '', url
counts = {}
with open(f'{ROOT}/MANIFEST_m6_full.csv', 'w', newline='') as man, ThreadPoolExecutor(8) as ex:
    w = csv.writer(man)
    w.writerow(['symbol', 'date', 'status', 'bytes', 'sha256', 'url'])
    for i, row in enumerate(ex.map(fetch, need), 1):
        w.writerow(row)
        counts[row[2]] = counts.get(row[2], 0) + 1
        if i % 2000 == 0:
            man.flush()
            print('progress', i, counts, flush=True)
print('DONE', counts, 'stopped' if stop.is_set() else '', flush=True)
