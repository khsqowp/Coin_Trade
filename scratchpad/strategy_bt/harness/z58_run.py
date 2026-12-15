import io
import json
import math
import os
import sys
from hashlib import sha256
from pathlib import Path
from time import process_time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / p) for p in ("orderblock_loop", "aws_sprint")]
from research_paths import require_trading_data_dir, require_within_trading_data as checked

ROOT = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
if Path.cwd() != ROOT.parent or HERE != ROOT.parent / "scratchpad/strategy_bt/harness":
    raise RuntimeError("server checkout required")

from collections import defaultdict
from datetime import date, timedelta
from functools import lru_cache
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from rm0_contract import TrialRecord, TrialLedger, TrialState, FailureCode

PIN = "15d3ffb796b5d82a4ca38f4d41ecb61d3044734775d8496386f32c489853e5bd"
PER = [(date.fromisoformat(a), date.fromisoformat(b)) for a,b in
       [('2017-08-17','2019-12-31'),('2020-01-02','2020-10-31'),('2020-11-02','2023-10-31')]]
DAY = timedelta(days=1)
BASE = "external/crypto/"
OUT = checked("cache/z58_20261215")
HASH = {}


def raw(path):
    blob = checked(path).read_bytes()
    HASH[str(path)] = sha256(blob).hexdigest()
    return io.BytesIO(blob)


def sources(future):
    return (BASE+'binance/'+('um' if future else 'spot')+'_klines_1m',
            BASE+'binance_delisted/data/'+('futures/um' if future else 'spot')+'/monthly/klines')


@lru_cache(None)
def monthly(sym, ym, future=False):
    if not '2017-08' <= ym <= '2023-10':
        raise ValueError(ym)
    p,z = sources(future)
    par = f'{p}/{sym}/{ym}.parquet'
    arc = f'{z}/{sym}/1m/{sym}-1m-{ym}.zip'
    if checked(par).is_file():
        f = pq.ParquetFile(raw(par)).read(columns=['open_time','open','close'],
                                          use_threads=False).to_pandas()
    elif checked(arc).is_file():
        f = pd.read_csv(raw(arc), compression='zip', header=None, usecols=[0,1,4],
                        names=['open_time','open','close'], low_memory=False)
    else:
        return {}, {}
    t = pd.to_datetime(pd.to_numeric(f.open_time, errors='coerce'), unit='ms')
    f.index = pd.DatetimeIndex(t)
    f = f.loc[t.notna().values].sort_index().astype(float)
    if f.empty or any(x.strftime('%Y-%m') != ym for x in [f.index.min(),f.index.max()]):
        raise ValueError((sym,ym))
    if f.index.has_duplicates or not (f.values > 0).all() or not np.isfinite(f.values).all():
        raise ValueError(sym)
    o = {x.date():v for x,v in f.open[f.index == f.index.normalize()].items()}
    d = f.resample('D').agg({'open':'first','close':'last'}).dropna()
    return o, {x.date():(v.open,v.close) for x,v in d.iterrows()}


def events():
    buf = raw('external/binance_vision_2017_2019/panel/coin_pre2020_daily.npz')
    if sha256(buf.getvalue()).hexdigest() != '6efc8b4532595864f724c5352e5896c43b21521aa9a3f7c19fcb84c75bb23b20':
        raise ValueError('Z50')
    z = np.load(buf, allow_pickle=False)
    m = json.loads(z['meta'].tobytes())
    dates = list(map(date.fromisoformat,m['dates']))
    if max(dates) > PER[0][1]:
        raise ValueError('dates')
    op,cl = z['opens'],z['closes']
    ev, panel = {}, {}
    for j,s in enumerate(m['symbols']):
        panel[s] = {d:v for d,v in zip(dates,op[:,j]) if v>0}
        i = np.flatnonzero(op[:,j]>0)[0]
        ev[s] = (dates[i],op[i,j],cl[i,j],'Z50')
    syms = {s.name for base in sources(False) for s in checked(base).iterdir()
            if s.name.endswith('USDT') and s.name.isalnum()}
    for s in sorted(syms):
        for ym in pd.period_range('2017-08','2023-10',freq='M'):
            if s in ev and str(ym)>ev[s][0].strftime('%Y-%m'):
                break
            _,bars = monthly(s,str(ym))
            if bars:
                d = min(bars)
                if s not in ev or d < ev[s][0]:
                    ev[s] = (d,*bars[d],'1m')
                break
    return ev,panel


def price(panel,s,d,um=False):
    if not um and d in panel.get(s,{}):
        return panel[s][d]
    return monthly(s,d.strftime('%Y-%m'),um)[0].get(d)


def order(rule,d,o,c):
    if rule == 'avoid' and c >= 1.3*o:
        return None
    return d + DAY*{'wait3':4,'wait7':8,'long':1,'avoid':1,'short':1}[rule]


def net(x,y,short=False,fee=.0006):
    if y is None:
        return -1.
    r = y/x
    return 1-r-fee*(1+r) if short else r*(1-fee)**2-1


def trades(ev,panel,rule,n,a,b):
    um = rule == 'short'
    rows = []
    for s,(d,o,c,_) in ev.items():
        if s=='BTCUSDT' or d==PER[0][0] or not a<=d<=b:
            continue
        t = order(rule,d,o,c)
        if t is None or t+n*DAY>b:
            continue
        if um and d not in monthly(s,d.strftime('%Y-%m'),True)[1]:
            continue
        x = price(panel,s,t,um)
        if not x:
            continue
        u = t+n*DAY
        y = price(panel,s,u,um)
        btc,eth = [net(price(panel,k,t),price(panel,k,u)) for k in ('BTCUSDT','ETHUSDT')]
        rows.append((s,d,net(x,y,um),btc,(btc+eth)/2,btc/2,y is None))
    return rows


def signp(x):
    v = [r for r in x if r]
    return sum(math.comb(len(v),i) for i in range(sum(r>0 for r in v),len(v)+1))/2**len(v)


def ratio(v):
    return float(v.mean()/v.std(ddof=1)) if len(v)>1 and v.std(ddof=1)>0 else None


def metrics(rows,a,b):
    result = dict(n=len(rows),loss=sum(r[-1] for r in rows),p=1.,bench=[])
    if not rows:
        return result
    dates = [r[1] for r in rows]
    v = np.array([r[2:6] for r in rows])
    result.update(mean=v[:,0].mean(),ratio=ratio(v[:,0]))
    half = np.array([2*(d-a).days <= (b-a).days for d in dates])
    for ref in v[:,1:].T:
        e = v[:,0]-ref
        months,years = defaultdict(float),defaultdict(float)
        for d,r in zip(dates,e):
            months[str(d)[:7]] += r
            years[str(d.year)] += r
        result['bench'].append(dict(excess=e.mean(),ratio=ratio(ref),years=years,
            halves=[e[h].mean() if h.any() else None for h in (half,~half)],
            p=signp(months.values())))
    if len(rows)>=15:
        result['p'] = max(x['p'] for x in result['bench'])
    return result


def judge(cells):
    enough = all(c['n']>=15 for c in cells)
    pos = risk = halves = True
    shares = []
    for i in range(3):
        annual = defaultdict(float)
        for c in cells:
            if not c['n']:
                pos = risk = halves = False
                continue
            x = c['bench'][i]
            pos &= x['excess']>0
            risk &= None not in (c['ratio'],x['ratio']) and c['ratio']>x['ratio']
            halves &= all(h is not None and h>0 for h in x['halves'])
            for year,r in x['years'].items():
                annual[year] += r
        wins = [r for r in annual.values() if r>0]
        shares.append(max(wins)/sum(wins) if wins else None)
    return dict(enough=enough,pos=pos,risk=risk,halves=halves,shares=shares,
                p=max(c['p'] for c in cells))


def holm(stats,total):
    prev = 0
    for i,x in enumerate(sorted(stats.values(),key=lambda x:x['p'])):
        prev = min(1,max(prev,(total-i)*x['p']))
        x.setdefault('holm',{})[total] = prev


def run():
    if sha256((HERE/'z58_prereg.md').read_bytes()).hexdigest()!=PIN:
        raise ValueError('pin')
    # Preserve the first run. Only its 15 UM admissions used a faulty midnight check.
    original = checked(OUT/'ledger.json')
    repair = original.exists()
    if repair:
        prior = json.loads(original.read_bytes())
        assert prior['pin']==PIN and prior['ledger']['cells_counted_in_denominator']==75
        ev = {s:(date.fromisoformat(d),o,c,src) for s,(d,o,c,src) in prior['listing'].items()}
        panel = {}
        cells,stats = prior['cells'],prior['stats']
        HASH.update(prior['inputs'])
    else:
        ev,panel = events()
        cells,stats = {},{}
        OUT.mkdir()
    ledger = TrialLedger()
    target = checked(OUT/'corrected.json')
    if target.exists():
        raise FileExistsError(target)
    for rule in (('short',) if repair else ('long','avoid','wait3','wait7','short')):
        for n in (1,3,7,14,30):
            key = f'{rule}-{n}'
            cells[key] = []
            for a,b in PER:
                cid = sha256(f'{PIN}/v2/{key}/{a}'.encode()).hexdigest()
                ledger.admit(cid)
                start = process_time()
                rows = trades(ev,panel,rule,n,a,b)
                c = metrics(rows,a,b)
                if rule=='short':
                    c['p'] = 1.
                state = TrialState.SCREENED if len(rows)>=15 else TrialState.DATA_INSUFFICIENT
                codes = () if len(rows)>=15 else (FailureCode.DATA_SAMPLE,)
                rec = TrialRecord(cid,state,codes,process_time()-start)
                ledger.update(rec)
                c.update(id=cid,state=state.value,cpu=rec.cpu_seconds,events=rows)
                cells[key].append(c)
            stats[key] = judge(cells[key])
    total = (75 if repair else 0)+ledger.summary()['cells_counted_in_denominator']
    for x in stats.values():
        x.pop('holm',None)
    for den in (25,4327751,5205418,4327751+total,5205418+total):
        holm(stats,den)
    assert total==(90 if repair else 75)
    with target.open('x') as f:
        json.dump(dict(pin=PIN,inputs=HASH,listing=ev,cells=cells,stats=stats,total=total,
                       prior=sha256(original.read_bytes()).hexdigest() if repair else None,
                       ledger=ledger.summary()),f,allow_nan=False,
                  default=lambda x:str(x) if isinstance(x,date) else x.item())


if __name__=='__main__':
    run()
