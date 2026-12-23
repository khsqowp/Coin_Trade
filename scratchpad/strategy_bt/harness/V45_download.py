import csv, hashlib, os, sys, time, urllib.request, urllib.error, threading
from concurrent.futures import ThreadPoolExecutor
ROOT = '/home/noroot/CODE/Coin_Trade/trading_data/external/crypto/binance_um_metrics_train'
BASE = 'https://data.binance.vision/data/futures/um/daily/metrics'
UA = 'research-data-fetch/1.0'
LIMIT = '2023-10-31'
need = [l.strip().split(',') for l in open('/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/V45_need.csv')][1:]
need = [(s, d) for s, d in need if d <= LIMIT]
os.makedirs(ROOT, exist_ok=False)
man = open(os.path.join(ROOT, 'MANIFEST.csv'), 'w', newline='')
w = csv.writer(man); w.writerow(['symbol', 'date', 'status', 'bytes', 'sha256', 'url'])
lock = threading.Lock(); stop = threading.Event(); stopinfo = []
counts = {}
def fetch(sd):
    s, d = sd
    url = f'{BASE}/{s}/{s}-metrics-{d}.zip'
    out_dir = os.path.join(ROOT, s); os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f'{s}-metrics-{d}.zip')
    if stop.is_set(): return None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            with open(out, 'wb') as f: f.write(data)
            return ('ok', len(data), hashlib.sha256(data).hexdigest(), url)
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                stop.set(); stopinfo.append(f'HTTP {e.code} at {s} {d}')
                return ('STOP', 0, '', url)
            if e.code == 404: return ('404', 0, '', url)
            time.sleep(2 * (attempt + 1))
        except Exception:
            time.sleep(2 * (attempt + 1))
    return ('error', 0, '', url)
done = 0
with ThreadPoolExecutor(max_workers=4) as ex:
    for (s, d), res in zip(need, ex.map(fetch, need)):
        if res is None: continue
        with lock:
            w.writerow([s, d, res[0], res[1], res[2], res[3]]); done += 1
            counts[res[0]] = counts.get(res[0], 0) + 1
            if done % 2000 == 0:
                man.flush(); print('progress', done, counts, flush=True)
        if stop.is_set(): break
man.flush(); man.close()
print('DONE rows', done, 'of', len(need), counts, 'STOPINFO', stopinfo, flush=True)
