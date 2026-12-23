#!/usr/bin/env python3
"""V26 family C (prereg docs/research/V26_PREREG_train_pit_reexamination.md). TRAIN only: rows on/after 2023-11-06 are dropped in the loader."""
import glob, json, os, re, sys, zipfile
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
HARNESS = REPO / 'scratchpad/strategy_bt/harness'
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(HARNESS))
TD = Path(os.environ['TRADING_DATA_DIR'])
UM_DIR = TD / 'external/crypto/binance_um_klines_1d_all/zip'
FUND_DIR = TD / 'external/crypto/binance_um_funding_all/zip'
OUT = TD / 'cache/v26_train/C'
UTC = 'UTC'
CUT = pd.Timestamp('2023-11-06', tz=UTC)
LAST = pd.Timestamp('2023-11-05', tz=UTC)
CUT_MS = int(CUT.value // 1_000_000)
SEL = (pd.Timestamp('2020-03-01', tz=UTC), pd.Timestamp('2021-12-31', tz=UTC))
CHK = (pd.Timestamp('2022-01-01', tz=UTC), LAST)
TOP, MIN_BARS, ROLL, TOPK, NBR_NEED = 45, 200, 30, 8, 0.7
FEES = {'10bp': 0.10, '20bp': 0.20}  # percent one way, V13 convention

from app.volume_spike_signal_core import find_signals
from app.technical_portfolio_engine import simulate_portfolio
import ROT_orderlevel as RO  # non-crypto exclusion, as V25_panel.py

grid = json.loads((OUT / 'grid.json').read_text())  # written before any computation
EXCL_INDEX = {'BTCDOM', 'DEFI', 'ALTCOIN'}
EXCL_STABLE_FX = {'USDC', 'USTC', 'USDBRL', 'USDEX'}
EXCL_NONCRYPTO = set(re.search(r'EXCL_NONCRYPTO = set\("""(.*?)"""', (HARNESS / 'V11_pit.py').read_text(), re.S).group(1).split())


def excluded(sym):
    base = sym[:-4]
    if base in EXCL_INDEX: return 'index'
    if base in EXCL_STABLE_FX: return 'stable_fx'
    if base in EXCL_NONCRYPTO: return 'non_crypto'
    return RO.why_excluded(sym)


def month_start(name):
    m = re.search(r'-(\d{4})-(\d{2})\.zip$', name)
    return pd.Timestamp(int(m[1]), int(m[2]), 1, tz=UTC)


def parse_zip(path):  # same parser as V13_champion_pit.py
    with zipfile.ZipFile(path) as z:
        raw = pd.read_csv(z.open(z.namelist()[0]), header=None, usecols=[0, 1, 2, 3, 4, 5, 7])
    t = pd.to_numeric(raw[0], errors='coerce')
    raw = raw.loc[t.notna()]
    ts = t.loc[t.notna()].astype('int64').to_numpy()
    ts = np.where(ts > 10**14, ts // 1000, ts)
    return pd.DataFrame({'Open': raw[1].astype(float).to_numpy(), 'High': raw[2].astype(float).to_numpy(),
                         'Low': raw[3].astype(float).to_numpy(), 'Close': raw[4].astype(float).to_numpy(),
                         'Volume': raw[5].astype(float).to_numpy(), 'QV': raw[7].astype(float).to_numpy()},
                        index=pd.to_datetime(ts, unit='ms', utc=True))


# ---- 1. loader: archive months after 2023-11 are never opened; rows >= CUT dropped
files, excl, opened = {}, {}, []
for p in UM_DIR.iterdir():
    if not p.name.endswith('.zip') or '-1d-' not in p.name: continue
    if month_start(p.name) > pd.Timestamp('2023-11-01', tz=UTC): continue
    files.setdefault(p.name.split('-1d-')[0], []).append(p)
bars = {}
for sym, paths in sorted(files.items()):
    if not sym.endswith('USDT'): continue
    why = excluded(sym)
    if why:
        excl[sym[:-4]] = why; continue
    parts = []
    for p in sorted(paths):
        opened.append(month_start(p.name)); parts.append(parse_zip(p))
    df = pd.concat(parts)
    df = df[~df.index.duplicated(keep='first')].sort_index()
    df = df.loc[df.index < CUT]
    if not len(df): continue
    assert df.index.max() <= LAST, sym
    bars[sym[:-4]] = df
assert max(opened) <= pd.Timestamp('2023-11-01', tz=UTC)
print('symbols', len(bars), 'excluded', len(excl), 'files opened', len(opened), 'max month opened', max(opened).date(), flush=True)

# ---- 2. calendar, delisting pads (V13 convention), PIT universe (V13 rule)
pad_info, F = {}, {}
for b, df in bars.items():
    f = df[['Open', 'High', 'Low', 'Close', 'Volume']].copy()
    L = df.index.max()
    if L < LAST:
        f.loc[L + pd.Timedelta('1D')] = [df.Close.iloc[-1]] * 4 + [0.0]
        pad_info[b] = L
    F[b] = f.sort_index()
assert all(f.index.max() <= LAST for f in F.values())
cal = pd.DatetimeIndex(sorted(set().union(*(f.index for f in F.values()))))
QV = pd.DataFrame({b: bars[b]['QV'] for b in bars}).reindex(cal)
has = QV.notna()
med = QV.rolling(ROLL, min_periods=1).median()
elig = ((has.astype(int).cumsum() >= MIN_BARS) & med.notna() & has)
rank = med.where(elig).rank(axis=1, ascending=False, method='first')
member = rank <= TOP
cnt = member.sum(axis=1)
print('calendar', cal.min().date(), cal.max().date(), 'members/day min', int(cnt.min()), 'max', int(cnt.max()), 'pads', len(pad_info), flush=True)
os.makedirs(OUT, exist_ok=True)
pd.to_pickle(dict(F=F, member=member, pad_info=pad_info, excluded=excl, last=str(LAST.date())), OUT / 'panel.pkl')

# ---- 3. families (signals on the TRAIN frames, gated by PIT membership)
def gate(d, s):
    mem = member[s].reindex(d.index).fillna(False).astype(bool)
    d = d.copy()
    d['SIGNAL'] = d['SIGNAL'].fillna(False).astype(bool) & mem
    d['VOL_RATIO'] = d['VOL_RATIO'].fillna(0.0)
    d['ATR14'] = 0.0; d['STOP_LEVEL'] = 0.0
    return d


def build_vol(p):
    return {s: gate(find_signals(f, volume_multiple=p['mult'], max_price_change_pct=p['cap']), s) for s, f in F.items()}


def btc_regime(w):
    b = F['BTC'].Close
    ma = b.rolling(200).mean().to_numpy()
    st = np.zeros(len(b), bool); state = False
    for i, (c, m) in enumerate(zip(b.to_numpy(), ma)):
        if np.isfinite(m):
            if c > m * (1 + w): state = True
            elif c < m * (1 - w): state = False
        st[i] = state
    return pd.Series(st, index=b.index)


def build_don(p):
    reg = btc_regime(p['hyst'])
    out = {}
    for s, f in F.items():
        c, h, l = f.Close, f.High, f.Low
        upper = h.shift(1).rolling(p['lb']).max()
        ma = c.rolling(200).mean()
        tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
        atr = tr.rolling(14).mean()
        r = reg.reindex(f.index, method='ffill').fillna(False).astype(bool)
        warm = np.arange(len(f)) >= 210
        d = f.copy()
        d['SIGNAL'] = (c > upper) & (c >= ma) & r & warm & upper.notna() & ma.notna()
        d['VOL_RATIO'] = ((c - upper) / atr).clip(lower=0)
        out[s] = gate(d, s)
    return out


def build_dt(p):
    P, K = p['period'], p['K']
    out = {}
    for s, f in F.items():
        o, h, l, c = f.Open, f.High, f.Low, f.Close
        hh = h.shift(1).rolling(P).max(); hc = c.shift(1).rolling(P).max()
        lc = c.shift(1).rolling(P).min(); ll = l.shift(1).rolling(P).min()
        rng = pd.concat([hh - lc, hc - ll], axis=1).max(axis=1)
        upper = o + K * rng
        d = f.copy()
        d['SIGNAL'] = (c > upper) & rng.notna() & (rng > 0)
        d['VOL_RATIO'] = ((c - upper) / rng).clip(lower=0)
        out[s] = gate(d, s)
    return out


BUILD = {'vol': build_vol, 'don': build_don, 'dt': build_dt}

# ---- 4. funding, simulation, stats (V13 accounting; funding rows >= CUT never loaded)
_ft = {}
def funding(base):
    if base not in _ft:
        tbl = {}
        for z in glob.glob(str(FUND_DIR / f'{base}USDT-fundingRate-*.zip')):
            if month_start(os.path.basename(z)) > pd.Timestamp('2023-11-01', tz=UTC): continue
            with zipfile.ZipFile(z) as zf:
                raw = pd.read_csv(zf.open(zf.namelist()[0]))
            t = raw['calc_time'].to_numpy(np.int64) // 60000 * 60000
            r = raw['last_funding_rate'].to_numpy(float)
            keep = t < CUT_MS
            tbl.update({int(a): b for a, b in zip(t[keep], r[keep])})
        _ft[base] = tbl
    return _ft[base]


def settle_times(a, b):
    t = a.floor('8h'); out = []
    while t < b:
        if t > a: out.append(t)
        t += pd.Timedelta('8h')
    return out


def run(prep, win, fee, hold):
    sub = {s: f.loc[win[0]:win[1]] for s, f in prep.items()}
    sub = {s: f for s, f in sub.items() if len(f)}
    keys = sorted(sub)
    dates = sorted(set().union(*(f.index for f in sub.values())))
    pos = {d: i for i, d in enumerate(dates)}
    ex = np.zeros((len(dates), len(keys)))
    for j, s in enumerate(keys):
        if s in pad_info and pad_info[s] in pos: ex[pos[pad_info[s]], j] = 1
    full = simulate_portfolio(sub, top_k=TOPK, hold_days=hold, return_trace=True, fee_pct_one_way=fee, exit_signals=ex)
    eq = pd.Series(full['equity'], index=dates)
    cash = pd.Series(0.0, index=dates); paid = 0.0; missing = 0
    for rec in full['records']:
        base = rec['symbol']
        ent, ext = pd.Timestamp(rec['entry_date']), pd.Timestamp(rec['exit_date'])
        tbl = funding(base)
        for ts in settle_times(ent, ext):
            key = int(ts.value // 1_000_000); day = ts.normalize()
            if key not in tbl or day not in prep[base].index:
                missing += 1; continue
            amt = -rec['qty'] * prep[base].loc[day, 'Open'] * tbl[key]
            paid += amt
            if day in cash.index: cash.loc[day] += amt
    return dict(net=eq + cash.cumsum(), trades=len(full['records']), paid=float(paid), missing=missing)


def cagr(series):
    years = (series.index[-1] - series.index[0]).days / 365.25
    return float((series.iloc[-1] / series.iloc[0]) ** (1 / years) - 1)


def mdd(series):
    return float((1 - series / series.cummax()).max())


def btc_hold(win):
    b = F['BTC'].loc[win[0]:win[1]]
    nav = b.Close / b.Open.iloc[0]
    return dict(cagr=cagr(nav), mdd=mdd(nav))


def delayed(prep):  # one-trading-day delay of every entry signal
    return {s: d.assign(SIGNAL=d['SIGNAL'].shift(1, fill_value=False).astype(bool)) for s, d in prep.items()}


# ---- 5. evaluate every configuration in grid order
results = {}
for cfg in grid['configs']:
    prep = BUILD[cfg['family']](cfg['params'])
    pd_ = delayed(prep)
    hold = cfg['params']['hold']
    cells, ok_all = {}, True
    for hname, win in (('select', SEL), ('check', CHK)):
        bh = btc_hold(win)
        for cname, fee in FEES.items():
            base = run(prep, win, fee, hold); dl = run(pd_, win, fee, hold)
            bc, dc = cagr(base['net']), cagr(dl['net'])
            cells[f'{hname}_{cname}'] = dict(cagr=bc, mdd=mdd(base['net']), trades=base['trades'],
                                              funding_paid=base['paid'], funding_missing=base['missing'],
                                              delay_cagr=dc, btc_cagr=bh['cagr'], btc_mdd=bh['mdd'],
                                              beats=bool(bc > bh['cagr'] and dc > bh['cagr']))
            ok_all &= cells[f'{hname}_{cname}']['beats']
    results[cfg['id']] = dict(params=cfg['params'], neighbours=cfg['neighbours'], cells=cells, pass_all=bool(ok_all))
    print(cfg['id'], 'pass', ok_all, {k: round(v['cagr'], 3) for k, v in cells.items()}, flush=True)

# ---- 6. neighbour rule, survivors, freezes (first two survivors in grid order)
for cid, r in results.items():
    nb = r['neighbours']
    r['neighbour_pass_frac'] = float(np.mean([results[n]['pass_all'] for n in nb])) if nb else 0.0
    r['survivor'] = bool(r['pass_all'] and r['neighbour_pass_frac'] >= NBR_NEED)
survivors = [c['id'] for c in grid['configs'] if results[c['id']]['survivor']]
out = dict(prereg='docs/research/V26_PREREG_train_pit_reexamination.md', family='C', label='TRAIN_ONLY',
           data_max_date=str(max(f.index.max() for f in F.values()).date()), symbols=len(F), excluded=excl,
           delisted_pads=len(pad_info), n_configs=len(grid['configs']), configs=results,
           survivors=survivors, frozen_for_forward=survivors[:2],
           deviations=['donchian: equal sizing via engine instead of inverse-vol risk budget; VOL_RATIO holds breakout strength for ranking',
                       'dual thrust: long leg only, hold 20 (catalog default), strength ranking',
                       'funding 1x in both cost runs (V13 doubled it at 20bp)',
                       'next best leader not included (see grid.json not_included)',
                       'bonferroni: prereg gives no per-config statistic, not computed'])
(OUT / 'results.json').write_text(json.dumps(out, indent=1, default=str, ensure_ascii=False))
print('SURVIVORS', survivors, 'FROZEN', survivors[:2], flush=True)
