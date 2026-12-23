#!/usr/bin/env python3
"""V11 PIT donchian70 hysteresis (prereg docs/research/V11_PREREG_donchian70_pit.md, commit 240366d). Run once."""
import glob, json, math, os, sys, zipfile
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
OUT = TD / 'cache/v11_20261223'
OUT.mkdir(parents=True, exist_ok=True)

from app.crypto_round13_extension import build
from app.technical_portfolio_engine import simulate_portfolio

CONFIG = {"family": "donchian", "btc_hysteresis": 0.03, "sizing": "inverse_vol", "target_vol": 1.0,
          "weight_cap": 0.25, "params": {"lookback": 70}, "hold_days": 25}
UTC = 'UTC'
WS, WE = pd.Timestamp('2023-11-01', tz=UTC), pd.Timestamp('2026-11-30', tz=UTC)
PS, PE = pd.Timestamp('2020-01-01', tz=UTC), pd.Timestamp('2023-10-31', tz=UTC)
END_EXCL = pd.Timestamp('2026-12-01', tz=UTC)
TOP, MIN_BARS, ROLL = 45, 200, 30
FEE = 0.10
EXCL_INDEX = {'BTCDOM', 'DEFI', 'ALTCOIN'}
EXCL_STABLE_FX = {'USDC', 'USTC', 'USDBRL', 'USDEX'}
EXCL_NONCRYPTO = set("""AAPL AAOI ABBV ACN ADBE AKAM ALAB AMAT AMC AMD AMDL AMGN AMZN ANTHROPIC OPENAI APLD APP
ARM ARTY ASML ASTS AVGO AXTI BABA BAC BILL BIRB BMNR BRKB BYD CCJ CEG CIEN CL COIN COHR COPPER COST CRCL CRDO
CRM CRML CRWD CRWV CSCO CSOPSAMSUNG2L CSOPSKHYNIX2L CVNA CVX CXMT DDOG DELL DIS DJT DKNG DRAM EBAY EIDO EWJ EWT
EWY EWZ EWZS FLNC GDX GEV GLW GME GOOGL GPRO GS HD HIMS HK0625 HK0700 HK0992 HK1810 HK1888 HOOD HPE HUT HYUNDAI
IBIT IBKR IBM IGV INTC IONQ IREN IWM JNJ JPM KLAC KO KODEX200 KORU KUAISHOU LGELECTRONICS LLY LRCX MARA MCD MDB
MDT MEITUAN MELI META MP MRK MRNA MRVL MSFT MSTR MSTU MU MUU NAVER NATGAS NBIS NFLX NIO NKE NOK NOW NVDA NVDL NVO
OKLO ONDS ORCL OXY OURA PANW PAXG PDD PFE PLTR POPMART PYPL QCOM QQQ RDDT RIVN RKLB SAMSUNG SAMSUNGEM SHOP SKHYNIX
SMCI SMH SNDK SNOW SNPS SOFI SOXL SOXS SOXX SPCX SPY SQQQ TBT TEM TENCENT TER TQQQ TSLA TSLL TSM TTWO TXN TZA UBER
UNH UNITREE URNM USAR UVXY VKTX WMT XAG XAU XAUT XBI XIAOMI XLE XOM XPD XPT ZM ZS""".split())


def parse_zip(path):
    with zipfile.ZipFile(path) as z:
        raw = pd.read_csv(z.open(z.namelist()[0]), header=None, usecols=[0, 1, 2, 3, 4, 5, 7])
    t = pd.to_numeric(raw[0], errors='coerce')
    raw = raw.loc[t.notna()]
    ts = t.loc[t.notna()].astype('int64').to_numpy()
    ts = np.where(ts > 10**14, ts // 1000, ts)  # some archive files use microseconds
    return pd.DataFrame({'Open': raw[1].astype(float).to_numpy(), 'High': raw[2].astype(float).to_numpy(),
                         'Low': raw[3].astype(float).to_numpy(), 'Close': raw[4].astype(float).to_numpy(),
                         'Volume': raw[5].astype(float).to_numpy(), 'QV': raw[7].astype(float).to_numpy()},
                        index=pd.to_datetime(ts, unit='ms', utc=True))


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

# ---- 4. build round-14 rule on all candidates, then gate entries by membership
p, kw, state = build(F, CONFIG)
for s in p:
    mem = member[s].reindex(p[s].index).fillna(False).astype(bool)
    p[s]['SIGNAL'] = (p[s]['SIGNAL'].fillna(0).astype(bool) & mem).astype(float)
print('built', len(p), 'symbols', flush=True)

# ---- 5. funding and net stats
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

def run(frames, kw_, start, end, fee, drop=(), mult=1.0, dropped_pad=None):
    sub = {s: f.loc[start:end] for s, f in frames.items() if s not in drop and len(f.loc[start:end])}
    keys = sorted(sub)
    dates = sorted(set().union(*(f.index for f in sub.values())))
    pos = {d: i for i, d in enumerate(dates)}
    ex = np.zeros((len(dates), len(keys)))
    for j, s in enumerate(keys):
        if s in pad_info and pad_info[s] in pos:
            ex[pos[pad_info[s]], j] = 1
    full = simulate_portfolio(sub, return_trace=True, fee_pct_one_way=fee, exit_signals=ex, **kw_)
    eq = pd.Series(full['equity'], index=dates)
    cash = pd.Series(0.0, index=dates); paid = 0.0; missing = 0
    for rec in full['records']:
        base = rec['symbol']
        ent, ext = pd.Timestamp(rec['entry_date']), pd.Timestamp(rec['exit_date'])
        tbl = funding(base)
        for ts in settle_times(ent, ext):
            key = int(ts.value // 1_000_000)
            day = ts.normalize()
            if key not in tbl or day not in frames[base].index:
                missing += 1; continue
            amount = -rec['qty'] * frames[base].loc[day, 'Open'] * tbl[key] * mult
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

def btc_nav(frames, dates):
    b = frames['BTC'].loc[WS:WE]
    return (b.Close / b.Open.iloc[0]).reindex(dates).ffill().bfill()

def summarize(res, frames, start=WS, end=WE):
    st = stats(res['net'])
    btc = btc_nav(frames, res['dates'])
    yearly = {}
    prev = float(res['net'].iloc[0])
    for y, g in res['net'].groupby(res['net'].index.year):
        yearly[int(y)] = float(g.iloc[-1] / prev - 1); prev = float(g.iloc[-1])
    return dict(net=st, engine_cost_only=stats(res['eq']), btc_hold=stats(btc), trades=len(res['full']['records']),
                funding_missing=res['missing'], funding_paid=res['paid'], per_year=yearly,
                corr_btc_daily=float(res['net'].pct_change().corr(btc.pct_change())))

# ---- 6. window, 2x cost, pre-window
res_w = run(p, kw, WS, WE, FEE, mult=1.0)
sum_w = summarize(res_w, F)
res_2x = run(p, kw, WS, WE, 2 * FEE, mult=2.0)
sum_2x = summarize(res_2x, F)
res_pre = run(p, kw, PS, PE, FEE)
sum_pre = summarize(res_pre, F)
print('window net', sum_w['net'], flush=True)
print('2x net', sum_2x['net'], flush=True)
print('pre net', sum_pre['net'], flush=True)

# ---- 7. reported extras: ex-best-3 coins (window pnl), fixed 45 comparison
pnl = pd.Series([r['pnl'] for r in res_w['full']['records']], index=[r['symbol'] for r in res_w['full']['records']]).groupby(level=0).sum()
top3 = list(pnl.sort_values(ascending=False).index[:3])
res_x3 = run(p, kw, WS, WE, FEE, drop=top3)
sum_x3 = summarize(res_x3, F)

frames45 = {}
for f in sorted(CACHE45.glob('*_1d_20190101T000000Z.csv')):
    base = f.name.split('_1d_')[0]
    d = pd.read_csv(f, index_col='timestamp', parse_dates=True).sort_index()
    d = d[~d.index.duplicated()]
    d = d.loc[d.index < pd.Timestamp('2026-12-01', tz=UTC)]
    d = d.dropna(subset=['Open', 'High', 'Low', 'Close', 'Volume'])
    if len(d) >= 201 and (d[['Open', 'High', 'Low', 'Close']] > 0).all().all():
        frames45[base] = d
p45, kw45, _ = build(frames45, CONFIG)
res_45 = run(p45, kw45, WS, WE, FEE, mult=1.0)
sum_45 = summarize(res_45, frames45)
print('fixed45 net', sum_45['net'], flush=True)

verdict = 'REJECT' if (sum_w['net']['cagr'] <= sum_w['btc_hold']['cagr'] or sum_2x['net']['cagr'] <= sum_2x['btc_hold']['cagr']) else 'FORWARD_CANDIDATE'
result = dict(
    prereg='docs/research/V11_PREREG_donchian70_pit.md @240366d', label='PIT_TEST_ONCE',
    rule='round14 donchian lookback 70, hold 25, btc hysteresis 0.03, inverse_vol, weight_cap 0.25',
    data_last_archive_bar=str(all_last), data_end_used=str(WE.date()),
    universe=dict(rule='top 45 by 30d median quote volume, >=200 bars up to t, traded on t, USDT-M incl delisted',
                  archive_symbols=len(bars), excluded=excluded,
                  members_per_day_min=int(cnt[WS:WE].min()), members_per_day_max=int(cnt[WS:WE].max()),
                  delisted_pads=sorted(pad_info.keys()), delisted_pad_count=len(pad_info)),
    window_2023_11_2026_11=sum_w, window_2x_cost=sum_2x, pre_window_2020_2023_10=sum_pre,
    fixed45_comparison=sum_45, ex_best3=dict(dropped=top3, summary=sum_x3),
    not_run=['one-sided p from 1000 circular shifts (definition not in prereg)'],
    verdict=verdict,
    verdict_rule='REJECT if window net CAGR <= BTC hold, or 2x cost net CAGR <= BTC hold; else FORWARD_CANDIDATE',
    deviations=['2x cost run doubles both fee and funding', 'universe gated on bar traded on day t',
                'delisted coin closed at last close on the day after its last bar (1-bar pad)'],
)
(OUT / 'result.json').write_text(json.dumps(result, indent=1, default=float, ensure_ascii=False))
print('VERDICT', verdict, 'btc', sum_w['btc_hold']['cagr'], 'net', sum_w['net']['cagr'], '2x', sum_2x['net']['cagr'], flush=True)
