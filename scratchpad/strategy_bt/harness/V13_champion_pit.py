#!/usr/bin/env python3
"""V13 PIT volume-surge champion (prereg docs/research/V13_PREREG_volume_champion_pit.md, commit 07c245b). Run once.
Champion = round-5 volume_spike_cap5 (volume_prep: 3x 20-day volume, price change < 5%), engine defaults top_k 8, hold 20, equal sizing.
Universe/data/funding/costs copied from V11_pit.py (read only)."""
import glob, json, math, os, re, sys, zipfile
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
sys.path.insert(0, str(REPO))
TD = Path(os.environ['TRADING_DATA_DIR'])
CR = TD / 'external/crypto'
UM_ZIP = CR / 'binance_um_klines_1d_all/zip'
DL = CR / 'binance_delisted/data/futures/um/monthly'
FUND_UM = CR / 'binance_um_funding_all/zip'
CACHE45 = REPO / '.screen_cache/binance_usdtm_1d'
OUT = TD / 'cache/v13_20261223'
OUT.mkdir(parents=True, exist_ok=True)

from app.crypto_bucket_ensemble_research import volume_prep
from app.crypto_technical_ict_research import load_data
from app.crypto_round4_robustness import ledger_run
from app.technical_portfolio_engine import simulate_portfolio

UTC = 'UTC'
WS, WE = pd.Timestamp('2023-11-01', tz=UTC), pd.Timestamp('2026-11-30', tz=UTC)
PS, PE = pd.Timestamp('2020-01-01', tz=UTC), pd.Timestamp('2023-10-31', tz=UTC)
END_EXCL = pd.Timestamp('2026-12-01', tz=UTC)
TOP, MIN_BARS, ROLL = 45, 200, 30
FEE = 0.10
EXCL_INDEX = {'BTCDOM', 'DEFI', 'ALTCOIN'}
EXCL_STABLE_FX = {'USDC', 'USTC', 'USDBRL', 'USDEX'}
_src = Path('/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/V11_pit.py').read_text()
EXCL_NONCRYPTO = set(re.search(r'EXCL_NONCRYPTO = set\("""(.*?)"""', _src, re.S).group(1).split())


def parse_zip(path):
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


def write(name, data):
    (OUT / name).write_text(json.dumps(data, indent=1, default=str, ensure_ascii=False))


# ---- 0. parity gate: champion on the fixed 45 exactly as round-5 champion() runs it (load_data window)
frames45_old, manifest, skipped = load_data()
rep = ledger_run(volume_prep(frames45_old), {})[0]
ref = json.loads((REPO / 'docs/round4-results-2026-10-07.json').read_text())['baseline']
REPORTED = dict(cagr=62.4, mdd=53.4, sharpe=1.165)
rel = {k: abs(rep[k] - v) / abs(v) for k, v in REPORTED.items()}
exact = {k: abs(rep[k] - ref[k]) for k in ['cagr', 'mdd', 'sharpe']}
parity_ok = all(v <= 0.25 for v in rel.values()) and rep['trades'] == ref['trades']
parity = dict(prereg='docs/research/V13_PREREG_volume_champion_pit.md @07c245b', gate='V9 relative 25% vs reported',
              n_symbols=len(frames45_old), skipped=skipped, reproduced={k: rep[k] for k in ['cagr', 'mdd', 'sharpe', 'trades', 'final', 'years']},
              reported=REPORTED, rel_diff=rel, abs_diff_vs_round4_json=exact, passed=bool(parity_ok))
write('parity.json', parity)
print('PARITY', parity_ok, {k: round(v, 4) for k, v in rep.items() if k in ['cagr', 'mdd', 'sharpe', 'trades']}, flush=True)
if not parity_ok:
    write('result.json', dict(verdict='NOT_EVALUABLE', reason='parity gate failed', parity=parity))
    print('NOT_EVALUABLE', flush=True)
    sys.exit(0)

# ---- 1. load every USDT-M daily archive (listed + delisted), nothing at or after 2026-12-01
files = {}
for root in [UM_ZIP, DL / 'klines']:
    for p in root.rglob('*-1d-*.zip'):
        files.setdefault(p.name.split('-1d-')[0], []).append(p)
bars, excluded, all_last = {}, {}, None
for sym, paths in sorted(files.items()):
    if not sym.endswith('USDT'):
        continue
    base = sym[:-4]
    df = pd.concat([parse_zip(p) for p in sorted(paths)])
    df = df[~df.index.duplicated(keep='first')].sort_index()
    df = df.loc[df.index < END_EXCL]
    if not len(df):
        continue
    if base in EXCL_INDEX:
        excluded[base] = 'index contract'; continue
    if base in EXCL_STABLE_FX:
        excluded[base] = 'stablecoin/fx'; continue
    if base in EXCL_NONCRYPTO:
        excluded[base] = 'non-crypto (equity/ETF/commodity/fx)'; continue
    bars[base] = df
    all_last = max(all_last, df.index.max()) if all_last is not None else df.index.max()
print('archive symbols loaded', len(bars), 'excluded', len(excluded), 'archive last bar', all_last, flush=True)

# ---- 2. calendar, delisting pads (last price carried one bar, then closed at that price)
pad_info, F = {}, {}
for b, df in bars.items():
    f = df[['Open', 'High', 'Low', 'Close', 'Volume']].copy()
    L = df.index.max()
    if L < WE:
        nxt = L + pd.Timedelta('1D')
        f.loc[nxt] = [df.Close.iloc[-1]] * 4 + [0.0]
        pad_info[b] = L
    F[b] = f.sort_index()
cal = pd.DatetimeIndex(sorted(set().union(*(f.index for f in F.values()))))
QV = pd.DataFrame({b: bars[b]['QV'] for b in bars}).reindex(cal)
has = QV.notna()

# ---- 3. point-in-time universe (data up to day t only)
med = QV.rolling(ROLL, min_periods=1).median()
nbars = has.astype(int).cumsum()
elig = (nbars >= MIN_BARS) & med.notna() & has
rank = med.where(elig).rank(axis=1, ascending=False, method='first')
member = (rank <= TOP)
cnt = member.sum(axis=1)
print('members/day min', cnt[WS:WE].min(), 'max', cnt[WS:WE].max(), 'pads', len(pad_info), flush=True)

# ---- 4. champion signal on all candidates, then gate entries by membership
p = volume_prep(F)
for s in p:
    mem = member[s].reindex(p[s].index).fillna(False).astype(bool)
    p[s]['SIGNAL'] = (p[s]['SIGNAL'].fillna(0).astype(bool) & mem)
print('built', len(p), 'symbols', flush=True)

# ---- 5. funding and net stats (copied from V11_pit.py)
_ftab = {}
def funding(base):
    if base not in _ftab:
        tbl = {}
        paths = glob.glob(str(FUND_UM / f'{base}USDT-fundingRate-*.zip')) + \
            glob.glob(str(DL / 'fundingRate' / f'{base}USDT' / f'{base}USDT-fundingRate-*.zip'))
        for z in paths:
            with zipfile.ZipFile(z) as zf:
                raw = pd.read_csv(zf.open(zf.namelist()[0]))
            for t, r in zip(raw['calc_time'].to_numpy(np.int64) // 60000 * 60000, raw['last_funding_rate'].to_numpy(float)):
                tbl[int(t)] = r
        _ftab[base] = tbl
    return _ftab[base]

def settle_times(a, b):
    t = a.floor('8h'); out = []
    while t < b:
        if t > a:
            out.append(t)
        t += pd.Timedelta('8h')
    return out

def run(frames_, start, end, fee, mult=1.0, drop=(), pads=None):
    pads = pad_info if pads is None else pads
    sub = {s: f.loc[start:end] for s, f in frames_.items() if s not in drop and len(f.loc[start:end])}
    keys = sorted(sub)
    dates = sorted(set().union(*(f.index for f in sub.values())))
    pos = {d: i for i, d in enumerate(dates)}
    ex = np.zeros((len(dates), len(keys)))
    for j, s in enumerate(keys):
        if s in pads and pads[s] in pos:
            ex[pos[pads[s]], j] = 1
    full = simulate_portfolio(sub, return_trace=True, fee_pct_one_way=fee, exit_signals=ex)
    eq = pd.Series(full['equity'], index=dates)
    cash = pd.Series(0.0, index=dates); paid = 0.0; missing = 0
    for rec in full['records']:
        base = rec['symbol']
        ent, ext = pd.Timestamp(rec['entry_date']), pd.Timestamp(rec['exit_date'])
        tbl = funding(base)
        for ts in settle_times(ent, ext):
            key = int(ts.value // 1_000_000)
            day = ts.normalize()
            if key not in tbl or day not in frames_[base].index:
                missing += 1; continue
            amount = -rec['qty'] * frames_[base].loc[day, 'Open'] * tbl[key] * mult
            paid += amount
            if day in cash.index:
                cash.loc[day] += amount
    net = eq + cash.cumsum()
    return dict(full=full, eq=eq, net=net, dates=dates, missing=missing, paid=paid)

def stats(series):
    r = series.pct_change().fillna(0)
    years = (series.index[-1] - series.index[0]).days / 365.25
    cagr = (series.iloc[-1] / series.iloc[0]) ** (1 / years) - 1
    mdd = (1 - series / series.cummax()).max()
    sharpe = r.mean() / r.std() * math.sqrt(365) if r.std() > 0 else float('nan')
    return dict(cagr=float(cagr), mdd=float(mdd), sharpe=float(sharpe), final=float(series.iloc[-1]))

def btc_nav(frames_, dates):
    # benchmark over the run's own dates (V11 used the fixed window for every run)
    b = frames_['BTC'].loc[dates[0]:dates[-1]]
    return (b.Close / b.Open.iloc[0]).reindex(dates).ffill().bfill()

def summarize(res, frames_):
    st = stats(res['net'])
    btc = btc_nav(frames_, res['dates'])
    yearly = {}
    prev = float(res['net'].iloc[0])
    for y, g in res['net'].groupby(res['net'].index.year):
        yearly[int(y)] = float(g.iloc[-1] / prev - 1); prev = float(g.iloc[-1])
    return dict(net=st, engine_cost_only=stats(res['eq']), btc_hold=stats(btc), trades=len(res['full']['records']),
                funding_missing=res['missing'], funding_paid=res['paid'], per_year=yearly,
                corr_btc_daily=float(res['net'].pct_change().corr(btc.pct_change())))

# ---- 6. window, 2x cost, pre-window
res_w = run(p, WS, WE, FEE)
sum_w = summarize(res_w, F)
res_2x = run(p, WS, WE, 2 * FEE, mult=2.0)
sum_2x = summarize(res_2x, F)
res_pre = run(p, PS, PE, FEE)
sum_pre = summarize(res_pre, F)
print('window net', sum_w['net'], 'btc', sum_w['btc_hold']['cagr'], flush=True)
print('2x net', sum_2x['net'], flush=True)
print('pre net', sum_pre['net'], flush=True)

# ---- 7. reported extras: ex-best-3 coins (window pnl), fixed 45 comparison
pnl = pd.Series([r['pnl'] for r in res_w['full']['records']], index=[r['symbol'] for r in res_w['full']['records']]).groupby(level=0).sum()
top3 = list(pnl.sort_values(ascending=False).index[:3])
sum_x3 = summarize(run(p, WS, WE, FEE, drop=top3), F)

frames45 = {}
for f in sorted(CACHE45.glob('*_1d_20190101T000000Z.csv')):
    base = f.name.split('_1d_')[0]
    d = pd.read_csv(f, index_col='timestamp', parse_dates=True).sort_index()
    d = d[~d.index.duplicated()]
    d = d.loc[d.index < END_EXCL]
    d = d.dropna(subset=['Open', 'High', 'Low', 'Close', 'Volume'])
    if len(d) >= 201 and (d[['Open', 'High', 'Low', 'Close']] > 0).all().all():
        frames45[base] = d
p45 = volume_prep(frames45)
sum_45w = summarize(run(p45, WS, WE, FEE, pads={}), frames45)
sum_45pre = summarize(run(p45, PS, PE, FEE, pads={}), frames45)
print('fixed45 window', sum_45w['net'], 'n', len(frames45), flush=True)

verdict = 'REJECT' if (sum_w['net']['cagr'] <= sum_w['btc_hold']['cagr'] or sum_2x['net']['cagr'] <= sum_2x['btc_hold']['cagr']) else 'FORWARD_CANDIDATE'
result = dict(
    prereg='docs/research/V13_PREREG_volume_champion_pit.md @07c245b', label='PIT_TEST_ONCE', parity_passed=True,
    rule='round-5 volume_spike_cap5: volume >= 3x mean of prior 20 days (shift 1), price change < 5%, top_k 8, hold 20, equal sizing, no stop',
    data_last_archive_bar=str(all_last), data_end_used=str(WE.date()),
    universe=dict(rule='top 45 by 30d median quote volume, >=200 bars up to t, traded on t, USDT-M incl delisted',
                  archive_symbols=len(bars), excluded=excluded,
                  members_per_day_min=int(cnt[WS:WE].min()), members_per_day_max=int(cnt[WS:WE].max()),
                  delisted_pads=sorted(pad_info.keys()), delisted_pad_count=len(pad_info)),
    window_2023_11_2026_11=sum_w, window_2x_cost=sum_2x, pre_window_2020_2023_10=sum_pre,
    fixed45_window=sum_45w, fixed45_pre_window=sum_45pre, fixed45_symbols=sorted(frames45),
    ex_best3=dict(dropped=top3, summary=sum_x3),
    verdict=verdict,
    verdict_rule='REJECT if window net CAGR <= BTC hold, or 2x-cost net CAGR <= BTC hold; else FORWARD_CANDIDATE (never PASS)',
    deviations=['2x cost run doubles both fee and funding (as V11)',
                'delisted coin closed at last close on the day after its last bar (1-bar pad)',
                'BTC hold benchmark computed over each run own dates (V11 used the window for all runs)',
                'fixed-45 comparison uses .screen_cache through 2026-11-30 (load_data stops 2026-10-05); parity used load_data'],
)
write('result.json', result)
print('VERDICT', verdict, 'btc', sum_w['btc_hold']['cagr'], 'net', sum_w['net']['cagr'], '2x', sum_2x['net']['cagr'], flush=True)
