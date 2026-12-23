"""D1 IN_SAMPLE_KILL_TEST (amendment A1): round-14 winner on 2023-11-01..2026-11-30, 0.10% one-way, actual funding, BTC comparison."""
import glob, json, math, sys, zipfile
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, '/home/noroot/CODE/Coin_Trade')
from app import crypto_round12_research as old
from app.crypto_round13_extension import build
from app.technical_portfolio_engine import simulate_portfolio
CACHE = Path('/home/noroot/CODE/Coin_Trade/.screen_cache/binance_usdtm_1d')
FUND = Path('/home/noroot/CODE/Coin_Trade/trading_data/external/crypto/binance_um_funding_all/zip')
OUT = Path('/home/noroot/CODE/Coin_Trade/trading_data/cache/v10_20261223/D1')
CONFIG = {"family": "donchian", "btc_hysteresis": 0.03, "sizing": "inverse_vol", "target_vol": 1.0,
          "weight_cap": 0.25, "params": {"lookback": 70}, "hold_days": 25}
START, END = '2023-11-01', '2026-11-30'
FEE = 0.10  # percent one way

frames = {}
for f in sorted(CACHE.glob('*_1d_20190101T000000Z.csv')):
    base = f.name.split('_1d_')[0]
    d = pd.read_csv(f, index_col='timestamp', parse_dates=True).sort_index()
    d = d[~d.index.duplicated()]
    d = d.loc[d.index < pd.Timestamp('2026-12-01', tz='UTC')]
    d = d.dropna(subset=['Open', 'High', 'Low', 'Close', 'Volume'])
    if len(d) >= 201 and (d[['Open', 'High', 'Low', 'Close']] > 0).all().all():
        frames[base] = d
assert 'BTC' in frames
p, kw, state = build(frames, CONFIG)
sub = {s: f.loc[START:END] for s, f in p.items() if len(f.loc[START:END])}
full = simulate_portfolio(sub, return_trace=True, fee_pct_one_way=FEE, **kw)
dates = sorted(set().union(*(f.index for f in sub.values())))
eq = pd.Series(full['equity'], index=dates)  # engine NAV, cost only, no funding

# actual funding from archive, months 2023-11..2026-11
rates = {}
for base in frames:
    tbl = {}
    for z in glob.glob(str(FUND / f'{base}USDT-fundingRate-*.zip')):
        with zipfile.ZipFile(z) as zf:
            raw = pd.read_csv(zf.open(zf.namelist()[0]))
        for t, r in zip(raw['calc_time'].to_numpy(np.int64) // 60000 * 60000, raw['last_funding_rate'].to_numpy(float)):
            tbl[int(t)] = r
    rates[base] = tbl
def settle_times(a, b):
    """8h UTC settlements strictly after a and strictly before b."""
    t = a.floor('8h'); out = []
    while t < b:
        if t > a:
            out.append(t)
        t += pd.Timedelta('8h')
    return out
missing = 0; paid = 0.0; cash_flow = pd.Series(0.0, index=dates)
for rec in full['records']:
    base = rec['symbol']
    ent, ext = pd.Timestamp(rec['entry_date']), pd.Timestamp(rec['exit_date'])
    for ts in settle_times(ent, ext):  # strictly after entry, before exit
        key = int(ts.value // 1_000_000)
        if key not in rates[base]:
            missing += 1; continue
        day = ts.normalize()
        if day not in frames[base].index:
            missing += 1; continue
        mark = frames[base].loc[day, 'Open']
        amount = -rec['qty'] * mark * rates[base][key]  # longs pay positive rate
        paid += amount
        if day in cash_flow.index:
            cash_flow.loc[day] += amount
net = eq + cash_flow.cumsum()
def stats(series):
    r = series.pct_change().fillna(0)
    years = (series.index[-1] - series.index[0]).days / 365.25
    cagr = (series.iloc[-1] / series.iloc[0]) ** (1 / years) - 1
    mdd = (1 - series / series.cummax()).max()
    sharpe = r.mean() / r.std() * math.sqrt(365) if r.std() > 0 else float('nan')
    return dict(cagr=float(cagr), mdd=float(mdd), sharpe=float(sharpe), final=float(series.iloc[-1]))
btc = frames['BTC'].loc[START:END]
btc_nav = btc.Close / btc.Open.iloc[0]
btc_nav = btc_nav.reindex(dates).ffill().bfill()
btc_stats = stats(btc_nav)
half = (0.5 * btc_nav.pct_change().fillna(0) + 0.5 * net.pct_change().fillna(0)).cumsum()
half_nav = pd.Series(np.exp(half.to_numpy()), index=dates)
result = dict(
    candidate='D1', label='IN_SAMPLE_KILL_TEST', window=[START, END], fee_pct_one_way=FEE,
    rule='round14 winner: donchian lookback 70, hold 25, btc hysteresis 0.03, inverse_vol, weight_cap 0.25 (registry row 76)',
    universe_symbols=len(frames), funding_settlements_missing=missing, funding_paid_sum=paid,
    engine_cost_only=stats(eq), net_cost_and_funding=stats(net), btc_hold=btc_stats, btc_plus_half_sleeve=stats(half_nav),
    trades=len(full['records']),
    verdict=None,
)
ok = result['net_cost_and_funding']['cagr'] > 0 and result['net_cost_and_funding']['cagr'] > btc_stats['cagr']
result['verdict'] = 'FORWARD_ONLY' if ok else 'REJECT'
result['verdict_rule'] = 'FORWARD_ONLY iff net CAGR (cost+funding) > 0 and > BTC hold CAGR; else REJECT. Not a pre-registered rule; kill test only.'
OUT.mkdir(parents=True, exist_ok=True)
print(json.dumps(result, indent=1, default=float))
