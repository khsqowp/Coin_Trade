"""Rebuild round-14 daily cache (.screen_cache/binance_usdtm_1d) from public fapi klines. No keys."""
import csv, hashlib, time, json, urllib.request, urllib.error
from datetime import datetime, timezone
from pathlib import Path
import re
ROOT = Path('/home/noroot/CODE/Coin_Trade')
OUT = ROOT / '.screen_cache/binance_usdtm_1d'
UA = {'User-Agent': 'research-client'}
src = (ROOT / 'app/momentum_rotation_loop.py').read_text()
UNIVERSE = re.findall(r'"([A-Z0-9]+)"', src[src.index('UNIVERSE = ['):src.index(']', src.index('UNIVERSE = ['))])
START = int(datetime(2019, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
END = int(datetime(2026, 10, 6, tzinfo=timezone.utc).timestamp() * 1000)  # loader excludes 2026-10-06 onward
DAY = 86_400_000
def get(sym, start):
    url = ('https://fapi.binance.com/fapi/v1/klines?symbol=%sUSDT&interval=1d&startTime=%d&limit=1500' % (sym, start))
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (403, 451):
                raise SystemExit(f'REFUSED {e.code} {sym}')
            if e.code == 400:
                return []  # symbol not listed on fapi
            time.sleep(2 + attempt)
        except urllib.error.URLError:
            time.sleep(2 + attempt)
    raise SystemExit(f'FAILED {sym}')
OUT.mkdir(parents=True, exist_ok=True)
manifest = []
for base in UNIVERSE:
    rows = {}
    cur = START
    while cur < END:
        data = get(base, cur)
        if not data:
            break
        for k in data:
            rows[k[0]] = k
        cur = data[-1][0] + DAY
        time.sleep(0.15)
    if not rows:
        print(base, 'no data'); continue
    path = OUT / f'{base}_1d_20190101T000000Z.csv'
    with path.open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['timestamp', 'Open', 'High', 'Low', 'Close', 'Volume'])
        for t in sorted(rows):
            k = rows[t]
            ts = datetime.fromtimestamp(t / 1000, timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            w.writerow([ts, k[1], k[2], k[3], k[4], k[5]])
    manifest.append(dict(symbol=base, rows=len(rows), first=min(rows), last=max(rows),
                         sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    print(base, len(rows))
with (OUT / 'MANIFEST.csv').open('w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=['symbol', 'rows', 'first', 'last', 'sha256'])
    w.writeheader(); w.writerows(manifest)
print('done', len(manifest))
